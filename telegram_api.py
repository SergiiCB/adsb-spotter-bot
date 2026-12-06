"""Cliente mínimo de la API de Telegram (solo librería estándar)."""
import json
import urllib.error
import urllib.request


class TelegramError(Exception):
    pass


class Telegram:
    def __init__(self, token):
        self._base = f"https://api.telegram.org/bot{token}/"

    def call(self, method, http_timeout=15, **params):
        # Los mensajes de error nunca incluyen la URL, porque contiene el token.
        try:
            request = urllib.request.Request(
                self._base + method, data=json.dumps(params).encode(),
                headers={"Content-Type": "application/json"})
            with urllib.request.urlopen(request, timeout=http_timeout) as response:
                return json.load(response)["result"]
        except urllib.error.HTTPError as e:
            raise TelegramError(f"{method}: HTTP {e.code}") from None
        except Exception as e:
            raise TelegramError(f"{method}: {type(e).__name__}") from None

    def updates(self, offset):
        """Long polling: Telegram mantiene la petición abierta hasta 30 s."""
        return self.call("getUpdates", http_timeout=40, offset=offset, timeout=30)
