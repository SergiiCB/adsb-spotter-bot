# ✈️ Radar de aviones para Telegram

Bot que avisa en el móvil cada vez que un avión entra en una zona. Por defecto,
un círculo de 50 km alrededor de tu casa (o de donde estés tú). Se enciende y apaga desde Telegram.

- Hosting: Render (plan Free) + UptimeRobot (plan Free)
- Datos: [adsb.fi](https://adsb.fi) y, de reserva, [adsb.lol](https://adsb.lol) (ODbL). Rutas (origen y destino): [adsbdb.com](https://www.adsbdb.com). Sin claves. Uso personal no comercial.
- Sin dependencias externas

## Instalación

### 1. Crear el bot
1. En Telegram abre **@BotFather**, envía `/newbot` y sigue las preguntas.
2. Copia el **token**. Es secreto: no lo pegues en el código ni en GitHub.
3. Abre tu nuevo bot y pulsa **Iniciar**.

### 2. Subir a GitHub
1. Descomprime el ZIP.
2. En github.com: **New repository**, nombre `radar-aviones-bot`, **Public**, sin añadir README.
3. Pulsa **uploading an existing file**, arrastra el *contenido* de la carpeta y haz **Commit changes**.

Los archivos que empiezan por punto pueden estar ocultos (Mac: `Cmd+Shift+.`).
**Nunca subas un archivo `.env`**: la subida desde la web no respeta `.gitignore`.

### 3. Desplegar en Render
1. Regístrate en [render.com](https://render.com) con GitHub.
2. **New → Web Service** y elige el repositorio.
3. Configura:

| Campo | Valor |
|---|---|
| Language | Python 3 |
| Region | Frankfurt (la única de Europa) |
| Build Command | `pip install -r requirements.txt` |
| Start Command | `python bot.py` |
| Instance Type | **Free** |

4. En **Environment Variables** añade:
   - `TELEGRAM_TOKEN`: tu token.
   - `HOME_LAT` y `HOME_LON`: las coordenadas de tu casa (en Google Maps, clic derecho sobre el punto y se copian). Se ponen aquí y no en el código para que no sean públicas.
5. Pulsa **Deploy** y espera a que ponga *Live*.

### 4. Obtener tu CHAT_ID
1. Escribe cualquier cosa a tu bot. Te responderá con tu `CHAT_ID`.
2. En Render → **Environment**, añade `CHAT_ID` con ese número y guarda y redespliega.

Desde ese momento el bot solo te obedece a ti.

### 5. Evitar que se duerma
Render apaga los servicios gratuitos tras 15 minutos sin visitas.
1. Regístrate en [uptimerobot.com](https://uptimerobot.com).
2. **Add New Monitor → HTTP(s)**, pega la URL `https://....onrender.com` de tu servicio, intervalo **5 minutos**.

### 6. Probar
En Telegram envía `/estado`, luego pulsa **👀 Ver ahora** (comprueba que llegan datos) y **🟢 Encender**.

## Uso

| Botón / comando | Qué hace |
|---|---|
| 🟢 Encender en casa / `/encender` | Vigila alrededor de `HOME_LAT`/`HOME_LON` |
| 📍 Encender aquí | Vigila alrededor de tu ubicación actual (Telegram te pide permiso). También vale enviar cualquier ubicación desde el clip 📎 |
| 🔴 Apagar / `/apagar` | Deja de vigilar y vuelve a casa como ubicación por defecto |
| 📊 Estado / `/estado` | Muestra la configuración |
| 👀 Ver ahora / `/ahora` | Lista los aviones que hay ahora (máx. 15) |
| `/radio 70` | Cambia el radio (km, de 5 a 200) |
| `/altura 6000` | Solo aviones por debajo de 6000 m (`0` = todos) |

Cada aviso lleva un botón **🗺️ Mapa** que abre el mapa en directo dentro de Telegram.
El origen y destino salen de una base de datos de rutas programadas: pueden faltar o no coincidir si el vuelo se desvía.

El estado se guarda en un mensaje fijado del chat, así sobrevive a los reinicios. No lo desfijes.

## Variables de entorno
Ver `.env.example`. `HOME_LAT` y `HOME_LON` son tu ubicación por defecto: ponlas solo en Render, no en el repositorio.

## Problemas

| Síntoma | Solución |
|---|---|
| El bot no contesta | Revisa **Logs** en Render y el token |
| `getUpdates: HTTP 409` | Hay dos copias del bot en marcha. Durante un despliegue es normal unos segundos |
| Datos: `HTTP 403` o `429` | La fuente bloquea o limita la IP compartida de Render. Prueba más tarde o crea el servicio en otra región |
| Tarda en responder | Comprueba que el monitor de UptimeRobot está activo |

## Límites del plan gratuito
- Render da 750 horas al mes: suficiente para **un** servicio encendido todo el mes.
- Render puede reiniciar o suspender servicios gratuitos (por ejemplo, por mucho tráfico saliente). Las condiciones pueden cambiar.
- Solo aparecen aviones que emiten señal y que captan los receptores voluntarios; en valles y a baja altura puede faltar alguno.

## Pruebas
`python -m unittest discover tests`
