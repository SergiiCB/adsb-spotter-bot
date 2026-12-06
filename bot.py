"""Bot de Telegram que avisa cuando un avión entra en tu zona."""
import re
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import config
import flights
from telegram_api import Telegram, TelegramError

ON, HERE, OFF = "🟢 Encender en casa", "📍 Encender aquí", "🔴 Apagar"
STATUS, NOW = "📊 Estado", "👀 Ver ahora"
KEYBOARD = {"keyboard": [[{"text": ON}, {"text": HERE, "request_location": True}],
                         [{"text": OFF}, {"text": STATUS}, {"text": NOW}]],
            "resize_keyboard": True, "is_persistent": True}
CONFIG_RE = re.compile(r"cfg:on=([01]);r=(\d+);alt=(\d+);lat=(-?[\d.]+);lon=(-?[\d.]+)")
HELP = ("Usa los botones, o estos comandos:\n"
        "/encender (en casa) · /apagar · /estado · /ahora\n"
        "📍 Encender aquí: usa tu ubicación actual (también puedes enviarme cualquier ubicación)\n"
        "/radio 60 → radio en km (5 a 200)\n"
        "/altura 6000 → solo aviones por debajo de esos metros (0 = todos)")


NO_HOME = ("Aún no sé dónde está tu casa. En Render → Environment añade HOME_LAT y HOME_LON "
           "(tus coordenadas), o pulsa 📍 Encender aquí para usar tu ubicación actual.")


class Bot:
    def __init__(self, tg, chat_id, fetch=flights.fetch, route=flights.get_route):
        self.tg, self.chat_id, self.fetch, self.route = tg, str(chat_id), fetch, route
        self.active = False
        self.radius = int(config.RADIUS_KM)
        self.max_alt_ft = config.MAX_ALT_FT
        self.lat, self.lon = config.HOME_LAT, config.HOME_LON
        self.seen = {}          # hex -> última vez visto dentro de la zona
        self.failures = 0
        self.pinned_id = None
        self.lock = threading.RLock()
        self.wake = threading.Event()

    # ---------- mensajes ----------
    def send(self, text, **extra):
        return self.tg.call("sendMessage", chat_id=self.chat_id, text=text, parse_mode="HTML",
                            link_preview_options={"is_disabled": True}, **extra)

    def summary(self):
        alt = f"por debajo de {round(self.max_alt_ft * 0.3048)} m" if self.max_alt_ft else "todas las alturas"
        state = "🟢 ENCENDIDO" if self.active else "🔴 APAGADO"
        if self.lat is None:
            place = "sin ubicación (falta configurar tu casa)"
        elif (self.lat, self.lon) == (config.HOME_LAT, config.HOME_LON):
            place = "casa"
        else:
            place = "tu ubicación"
        return f"Radar {state}\nZona: {place} · radio {self.radius} km · {alt}"

    # ---------- memoria: un mensaje fijado en tu propio chat ----------
    def save(self):
        """El hosting gratuito borra la memoria al reiniciar; Telegram la conserva."""
        text = (f"{self.summary()}\n\n(Memoria del bot, no desfijes este mensaje)\n"
                f"cfg:on={int(self.active)};r={self.radius};alt={self.max_alt_ft};"
                f"lat={self.lat or 0};lon={self.lon or 0}")
        try:
            if self.pinned_id:
                try:
                    self.tg.call("editMessageText", chat_id=self.chat_id,
                                 message_id=self.pinned_id, text=text)
                    return
                except TelegramError:
                    self.pinned_id = None
            message_id = self.tg.call("sendMessage", chat_id=self.chat_id, text=text,
                                      disable_notification=True)["message_id"]
            self.tg.call("pinChatMessage", chat_id=self.chat_id, message_id=message_id,
                         disable_notification=True)
            self.pinned_id = message_id
        except TelegramError as e:
            print("No se pudo guardar el estado:", e, flush=True)

    def restore(self):
        pinned = self.tg.call("getChat", chat_id=self.chat_id).get("pinned_message") or {}
        match = CONFIG_RE.search(pinned.get("text", ""))
        if match:
            self.pinned_id = pinned["message_id"]
            self.active = match[1] == "1"
            self.radius, self.max_alt_ft = int(match[2]), int(match[3])
            lat, lon = float(match[4]), float(match[5])
            if (lat, lon) != (0.0, 0.0):
                self.lat, self.lon = lat, lon

    # ---------- radar ----------
    def look(self):
        source, aircraft = self.fetch(self.lat, self.lon, self.radius)
        return source, flights.in_zone(aircraft, self.lat, self.lon, self.radius, self.max_alt_ft)

    def send_aircraft(self, aircraft):
        # Se agrupan de 5 en 5 para no superar los límites de Telegram
        for i in range(0, len(aircraft), 5):
            group = aircraft[i:i + 5]
            text = "\n\n".join(flights.describe(a, (self.lat, self.lon), self.route(a.get("flight")))
                                for a in group)
            try:   # botón que abre el mapa dentro de Telegram
                self.send(text, reply_markup=self.map_buttons(group, "web_app"))
            except TelegramError:   # si Telegram lo rechaza: botón normal que abre el navegador
                self.send(text, reply_markup=self.map_buttons(group, "url"))

    @staticmethod
    def map_buttons(group, kind):
        rows = []
        for a in group:
            url = flights.map_url(a)
            if url:
                name = str(a.get("flight") or "").strip() or str(a.get("hex"))
                button = {"text": f"🗺️ Mapa · {name}"}
                button[kind] = {"url": url} if kind == "web_app" else url
                rows.append([button])
        return {"inline_keyboard": rows}

    def scan(self, now=None):
        """Una pasada del radar: avisa solo de los aviones que acaban de entrar."""
        now = time.time() if now is None else now
        with self.lock:
            if not self.active:
                return
            try:
                _, inside = self.look()
            except flights.FlightError as e:
                self.failures += 1
                print("Fallo de datos:", e, flush=True)
                if self.failures == 6:
                    self.send(f"⚠️ No consigo datos de aviones ({e}). Sigo intentándolo.")
                return
            if self.failures >= 6:
                self.send("✅ Datos de aviones recuperados.")
            self.failures = 0
            self.seen = {k: t for k, t in self.seen.items() if now - t < config.FORGET_SECONDS}
            new = [a for a in inside if a["hex"] not in self.seen]
            if new:
                self.send_aircraft(new)
            # Se marcan como vistos solo después de enviar el aviso con éxito
            for a in inside:
                self.seen[a["hex"]] = now

    # ---------- comandos ----------
    def handle(self, update):
        message = update.get("message") or {}
        chat = str(message.get("chat", {}).get("id", ""))
        text = (message.get("text") or "").strip()
        place = message.get("location")
        if chat != self.chat_id or not (text or place):
            return
        words = text.split() or [""]
        command = words[0].lower().split("@")[0]
        with self.lock:
            if place:
                self.turn_on(place["latitude"], place["longitude"])
            elif text == ON or command == "/encender":
                if config.HOME_LAT is None or config.HOME_LON is None:
                    self.send(NO_HOME)
                    return
                self.turn_on(config.HOME_LAT, config.HOME_LON)
            elif text == OFF or command in ("/apagar", "/stop"):
                self.active = False
                self.lat, self.lon = config.HOME_LAT, config.HOME_LON   # vuelve a casa
                self.save()
                self.send(self.summary(), reply_markup=KEYBOARD)
            elif text == STATUS or command == "/estado":
                self.send(self.summary(), reply_markup=KEYBOARD)
            elif text == NOW or command == "/ahora":
                if self.lat is None:
                    self.send(NO_HOME)
                    return
                try:
                    source, inside = self.look()
                except flights.FlightError as e:
                    self.send(f"⚠️ No consigo datos de aviones: {e}")
                    return
                self.send(f"{len(inside)} avión(es) en la zona ahora (datos: {source}).")
                self.send_aircraft(inside[:15])
            elif command in ("/radio", "/altura"):
                if len(words) < 2 or not words[1].isdecimal():
                    self.send(HELP)
                    return
                value = int(words[1])
                if command == "/radio":
                    self.radius = min(200, max(5, value))
                else:
                    self.max_alt_ft = round(min(20000, value) / 0.3048)
                self.save()
                self.send(self.summary())
            else:
                self.send(HELP, reply_markup=KEYBOARD)

    def turn_on(self, lat, lon):
        self.active, self.failures = True, 0
        self.lat, self.lon = round(lat, 4), round(lon, 4)
        self.seen.clear()
        self.save()
        self.send(self.summary() + "\nTe avisaré de cada avión que entre.", reply_markup=KEYBOARD)
        self.wake.set()

    # ---------- bucles ----------
    def radar_loop(self):
        while True:
            try:
                self.scan()
            except Exception as e:
                print("Error en el radar:", e, flush=True)
            self.wake.wait(config.POLL_SECONDS)
            self.wake.clear()

    def command_loop(self):
        offset = 0
        while True:
            try:
                for update in self.tg.updates(offset):
                    offset = update["update_id"] + 1
                    self.handle(update)
            except Exception as e:
                print("Error leyendo Telegram:", e, flush=True)
                time.sleep(5)


class Health(BaseHTTPRequestHandler):
    """Página mínima: la necesita Render y la visita UptimeRobot."""
    def do_HEAD(self):
        self.send_response(200)
        self.send_header("Content-Type", "text/plain")
        self.end_headers()

    def do_GET(self):
        self.do_HEAD()
        self.wfile.write(b"OK")

    def log_message(self, *args):
        pass


def setup_mode(tg):
    """Sin CHAT_ID: el bot solo te dice cuál es."""
    offset = 0
    while True:
        try:
            for update in tg.updates(offset):
                offset = update["update_id"] + 1
                chat = (update.get("message") or {}).get("chat", {}).get("id")
                if chat:
                    tg.call("sendMessage", chat_id=chat,
                            text=f"Tu CHAT_ID es: {chat}\nAñádelo en Render → Environment.")
        except TelegramError as e:
            print(e, flush=True)
            time.sleep(5)


def main():
    if not config.TELEGRAM_TOKEN:
        raise SystemExit("Falta la variable de entorno TELEGRAM_TOKEN")
    server = ThreadingHTTPServer(("0.0.0.0", config.PORT), Health)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    tg = Telegram(config.TELEGRAM_TOKEN)
    if not config.CHAT_ID:
        print("Modo configuración: escribe cualquier cosa a tu bot.", flush=True)
        setup_mode(tg)
    bot = Bot(tg, config.CHAT_ID)
    while True:
        try:
            bot.restore()
            break
        except TelegramError as e:
            print("Esperando a Telegram (¿has pulsado Iniciar en tu bot?):", e, flush=True)
            time.sleep(10)
    threading.Thread(target=bot.radar_loop, daemon=True).start()
    print("Bot en marcha.", flush=True)
    bot.command_loop()


if __name__ == "__main__":
    main()
