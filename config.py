"""Configuración. Los secretos se leen de variables de entorno, nunca del código."""
import os


def _load_dotenv(path=".env"):
    """Solo para pruebas en tu PC: carga un archivo .env si existe."""
    if not os.path.exists(path):
        return
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                key, value = line.split("=", 1)
                os.environ.setdefault(key.strip(), value.strip())


_load_dotenv()


def _num(name, default):
    raw = os.environ.get(name, "").strip().replace(",", ".")
    return float(raw) if raw else default


# Secretos
TELEGRAM_TOKEN = os.environ.get("TELEGRAM_TOKEN", "").strip()
CHAT_ID = os.environ.get("CHAT_ID", "").strip()

# Tu casa: se define en las variables de entorno de Render (HOME_LAT y HOME_LON),
# así tus coordenadas no aparecen en el repositorio público.
# Al apagar el bot se vuelve a esta ubicación.
HOME_LAT = _num("HOME_LAT", None)
HOME_LON = _num("HOME_LON", None)
RADIUS_KM = _num("RADIUS_KM", 65)
MAX_ALT_FT = int(_num("MAX_ALT_FT", 0))    # 0 = sin filtro de altitud

POLL_SECONDS = max(10, _num("POLL_SECONDS", 20))
FORGET_SECONDS = 600                       # vuelve a avisar si sale y regresa tras 10 min
PORT = int(_num("PORT", 10000))
