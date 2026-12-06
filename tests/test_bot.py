import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

os.environ["HOME_LAT"], os.environ["HOME_LON"] = "41.9", "1.8"   # punto de prueba genérico

import config
import flights
import urllib.error
from bot import Bot, ON, OFF
from telegram_api import TelegramError


class FakeTelegram:
    def __init__(self):
        self.sent, self.pinned, self.next_id, self.markups = [], None, 0, []

    def call(self, method, **p):
        if method == "sendMessage":
            self.next_id += 1
            self.last = {"message_id": self.next_id, "text": p["text"]}
            self.sent.append(p["text"])
            self.markups.append(p.get("reply_markup"))
            return self.last
        if method == "pinChatMessage":
            self.pinned = self.last
        if method == "editMessageText":
            self.pinned["text"] = p["text"]
        if method == "getChat":
            return {"pinned_message": self.pinned} if self.pinned else {}
        return True


def plane(hex_id="abc123", lat=config.HOME_LAT, **extra):
    return {"hex": hex_id, "lat": lat, "lon": config.HOME_LON, "alt_baro": 10000,
            "gs": 300, "flight": "VLG123 ", **extra}


def message(text, chat=1):
    return {"message": {"chat": {"id": chat}, "text": text}}


def location(lat, lon, chat=1):
    return {"message": {"chat": {"id": chat}, "location": {"latitude": lat, "longitude": lon}}}


class Tests(unittest.TestCase):
    def setUp(self):
        self.tg = FakeTelegram()
        self.planes = [plane()]
        self.bot = Bot(self.tg, 1, fetch=lambda *a: ("test", self.planes), route=lambda cs: None)

    def alerts(self):
        return [t for t in self.tg.sent if "VLG123" in t]

    def test_on_off_and_no_duplicates(self):
        self.bot.scan(0)
        self.assertEqual(self.alerts(), [])
        self.bot.handle(message(ON))
        self.bot.scan(0)
        self.bot.scan(20)
        self.assertEqual(len(self.alerts()), 1)
        self.planes = []
        self.bot.scan(1000)
        self.planes = [plane()]
        self.bot.scan(1020)
        self.assertEqual(len(self.alerts()), 2)
        self.bot.handle(message(OFF))
        self.bot.scan(5000)
        self.assertEqual(len(self.alerts()), 2)

    def test_strangers_ignored(self):
        self.bot.handle(message(ON, chat=999))
        self.assertFalse(self.bot.active)
        self.assertEqual(self.tg.sent, [])

    def test_state_survives_restart(self):
        for text in (ON, "/radio 70", "/altura 6000"):
            self.bot.handle(message(text))
        other = Bot(self.tg, 1)
        other.restore()
        self.assertTrue(other.active)
        self.assertEqual((other.radius, other.max_alt_ft), (70, 19685))

    def test_filters(self):
        items = [plane("a"), plane("b", lat=44), plane("c", alt_baro="ground"),
                 plane("d", alt_baro=40000), plane("e", seen_pos=120)]
        got = flights.in_zone(items, config.HOME_LAT, config.HOME_LON, 55, 20000)
        self.assertEqual([a["hex"] for a in got], ["a"])

    def test_map_button_opens_inside_telegram(self):
        self.bot.handle(message(ON))
        self.planes = [plane("abc123")]
        self.bot.scan(0)
        button = self.tg.markups[-1]["inline_keyboard"][0][0]
        self.assertEqual(button["web_app"]["url"], "https://globe.adsb.fi/?icao=abc123")
        self.assertIn("VLG123", button["text"])

    def test_map_button_falls_back_to_normal_link(self):
        class Strict(FakeTelegram):
            def call(self, method, **p):
                if "web_app" in str(p.get("reply_markup")):
                    raise TelegramError("sendMessage: HTTP 400")
                return super().call(method, **p)
        tg = Strict()
        bot = Bot(tg, 1, fetch=lambda *a: ("t", [plane()]), route=lambda cs: None)
        bot.handle(message(ON))
        bot.scan(0)
        self.assertEqual(len(self.alerts_in(tg)), 1)
        self.assertIn("url", tg.markups[-1]["inline_keyboard"][0][0])

    def alerts_in(self, tg):
        return [t for t in tg.sent if "VLG123" in t]

    def test_route_shown_and_failure_tolerated(self):
        route = {"origin": "Paris (CDG), Francia", "destination": "Barcelona (BCN), España"}
        text = flights.describe(plane(), (42, 1.8), route)
        self.assertIn("Viene de: Paris (CDG), Francia", text)
        self.assertIn("Va hacia: Barcelona (BCN), España", text)
        self.assertIn("Ruta: no disponible", flights.describe(plane(), (42, 1.8), None))

    def test_get_route_parsing_cache_and_errors(self):
        flights._route_cache.clear()
        calls = []
        reply = {"response": {"flightroute": {
            "origin": {"municipality": "Paris", "iata_code": "CDG", "country_name": "France"},
            "destination": {"municipality": "Barcelona", "iata_code": "BCN", "country_name": "Spain"}}}}
        def download(url):
            calls.append(url)
            return reply
        now = [0]
        route = flights.get_route("vlg8374", download, lambda: now[0])
        self.assertEqual(route["origin"], "Paris (CDG), Francia")
        self.assertEqual(route["destination"], "Barcelona (BCN), España")
        flights.get_route("VLG8374", download, lambda: now[0])
        self.assertEqual(len(calls), 1)                         # segunda vez: caché
        def not_found(url):
            raise urllib.error.HTTPError(url, 404, "nf", {}, None)
        self.assertIsNone(flights.get_route("ZZZ999", not_found, lambda: now[0]))
        self.assertIsNone(flights.get_route("", download, lambda: now[0]))      # sin indicativo
        self.assertIsNone(flights.get_route("../x", download, lambda: now[0]))  # indicativo raro
        self.assertEqual(len(calls), 1)
        def broken(url):
            raise OSError()
        self.assertIsNone(flights.get_route("AAA111", broken, lambda: now[0]))

    def test_without_home_asks_to_configure(self):
        saved = config.HOME_LAT, config.HOME_LON
        config.HOME_LAT = config.HOME_LON = None
        try:
            self.bot.handle(message(ON))
            self.assertFalse(self.bot.active)
            self.assertIn("HOME_LAT", self.tg.sent[-1])
        finally:
            config.HOME_LAT, config.HOME_LON = saved

    def test_location_then_off_returns_home(self):
        self.bot.handle(location(41.39, 2.17))
        self.assertTrue(self.bot.active)
        self.assertEqual((self.bot.lat, self.bot.lon), (41.39, 2.17))
        self.assertIn("tu ubicación", self.bot.summary())
        other = Bot(self.tg, 1)
        other.restore()
        self.assertEqual((other.lat, other.lon), (41.39, 2.17))
        self.bot.handle(message(OFF))
        self.assertEqual((self.bot.lat, self.bot.lon), (config.HOME_LAT, config.HOME_LON))
        self.assertIn("casa", self.bot.summary())

    def test_stranger_location_ignored(self):
        self.bot.handle(location(41.39, 2.17, chat=999))
        self.assertFalse(self.bot.active)

    def test_message_has_altitude_speed_heading(self):
        self.bot.handle(message(ON))
        self.planes = [plane(track=90, alt_baro=10000, gs=300)]
        self.bot.scan(0)
        text = self.alerts()[0]
        for expected in ("3048 m (10000 ft)", "556 km/h (300 kt)", "hacia el este (90°)"):
            self.assertIn(expected, text)
        self.assertEqual(flights.airline_name({"flight": "VLG123 "}), "Vueling")
        self.assertEqual(flights.airline_name({"flight": "VLG123", "ownOp": "Mi Operador"}), "Mi Operador")
        self.assertIsNone(flights.airline_name({"flight": "EC-ABC"}))
        full = flights.describe(plane(desc="AIRBUS A-320", t="A320", r="EC-MXY"), (42, 1.8))
        for expected in ("Vueling", "Modelo: AIRBUS A-320 (A320)", "Matrícula: EC-MXY"):
            self.assertIn(expected, full)
        self.assertEqual(flights.heading_text(350), "⬆️ hacia el norte (350°)")
        self.assertEqual(flights.heading_text(None), "rumbo desconocido")

    def test_fallback_source(self):
        def download(url):
            if "adsb.fi" in url:
                raise OSError()
            return {"ac": []}
        self.assertEqual(flights.fetch(42, 1, 55, download)[0], "adsb.lol")
        with self.assertRaises(flights.FlightError):
            flights.fetch(42, 1, 55, lambda u: {})


if __name__ == "__main__":
    unittest.main()
