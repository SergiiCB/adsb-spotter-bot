"""Consulta de aviones en APIs ADS-B comunitarias, gratuitas y sin clave."""
import html
import json
import math
import re
import time
import urllib.error
import urllib.request

USER_AGENT = "radar-aviones-bot/1.0 (bot personal no comercial)"
NM_KM = 1.852

# Se prueban en orden: si la primera falla, se usa la siguiente.
SOURCES = [
    ("adsb.fi", "https://opendata.adsb.fi/api/v2/lat/{lat}/lon/{lon}/dist/{nm}"),
    ("adsb.lol", "https://api.adsb.lol/v2/lat/{lat}/lon/{lon}/dist/{nm}"),
]


class FlightError(Exception):
    pass


def distance_km(lat1, lon1, lat2, lon2):
    p1, p2 = math.radians(lat1), math.radians(lat2)
    a = (math.sin((p2 - p1) / 2) ** 2
         + math.cos(p1) * math.cos(p2) * math.sin(math.radians(lon2 - lon1) / 2) ** 2)
    return 6371.0 * 2 * math.asin(math.sqrt(a))


def _download(url, timeout=10):
    request = urllib.request.Request(
        url, headers={"User-Agent": USER_AGENT, "Accept": "application/json"})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return json.load(response)


# ---------- ruta del vuelo (origen y destino) vía adsbdb.com, gratuita y sin clave ----------
ROUTE_URL = "https://api.adsbdb.com/v0/callsign/{}"
COUNTRIES = {
    "France": "Francia", "Italy": "Italia", "Germany": "Alemania", "Spain": "España",
    "United Kingdom": "Reino Unido", "Switzerland": "Suiza", "Netherlands": "Países Bajos",
    "Belgium": "Bélgica", "Morocco": "Marruecos", "Algeria": "Argelia", "Tunisia": "Túnez",
    "Ireland": "Irlanda", "Greece": "Grecia", "Turkey": "Turquía", "Poland": "Polonia",
    "Denmark": "Dinamarca", "Sweden": "Suecia", "Norway": "Noruega", "Egypt": "Egipto",
    "United States": "Estados Unidos", "Qatar": "Catar", "Czech Republic": "Chequia",
    "United Arab Emirates": "Emiratos Árabes Unidos", "Finland": "Finlandia",
}
_route_cache = {}


def _place(p):
    city = p.get("municipality") or p.get("name") or "?"
    code = p.get("iata_code") or p.get("icao_code")
    country = COUNTRIES.get(p.get("country_name"), p.get("country_name"))
    text = f"{city} ({code})" if code else city
    return f"{text}, {country}" if country else text


def get_route(callsign, download=lambda url: _download(url, 4), clock=time.time):
    """Devuelve {'origin': ..., 'destination': ...} o None. Con caché en memoria."""
    cs = str(callsign or "").strip().upper()
    if not re.fullmatch(r"[A-Z0-9]{3,8}", cs):
        return None
    hit = _route_cache.get(cs)
    if hit and clock() < hit[0]:
        return hit[1]
    route, ttl = None, 600            # si falla, no se reintenta durante 10 minutos
    try:
        flight = download(ROUTE_URL.format(cs))["response"]["flightroute"]
        route = {"origin": _place(flight["origin"]), "destination": _place(flight["destination"])}
        ttl = 6 * 3600
    except urllib.error.HTTPError as e:
        ttl = 3600 if e.code == 404 else 600
    except Exception:
        pass
    if len(_route_cache) > 500:
        _route_cache.clear()
    _route_cache[cs] = (clock() + ttl, route)
    return route


def map_url(a):
    icao = str(a.get("hex") or "").lstrip("~")
    return f"https://globe.adsb.fi/?icao={icao}" if re.fullmatch(r"[0-9a-fA-F]{6}", icao) else None


def fetch(lat, lon, radius_km, download=_download):
    """Devuelve (nombre_de_fuente, lista_de_aviones)."""
    nm = math.ceil(radius_km / NM_KM)
    errors = []
    for name, template in SOURCES:
        try:
            data = download(template.format(lat=lat, lon=lon, nm=nm))
            aircraft = data.get("ac", data.get("aircraft"))
            if not isinstance(aircraft, list):
                raise ValueError("respuesta inesperada")
            return name, aircraft
        except urllib.error.HTTPError as e:
            errors.append(f"{name}: HTTP {e.code}")
        except Exception as e:
            errors.append(f"{name}: {type(e).__name__}")
    raise FlightError(" | ".join(errors))


def in_zone(aircraft, lat, lon, radius_km, max_alt_ft=0):
    """Filtra los aviones en vuelo dentro del círculo, del más cercano al más lejano."""
    result = []
    for a in aircraft:
        if not a.get("hex") or a.get("lat") is None or a.get("lon") is None:
            continue
        alt = a.get("alt_baro", a.get("alt_geom"))
        if alt == "ground" or (a.get("seen_pos") or 0) > 60:
            continue
        if max_alt_ft and isinstance(alt, (int, float)) and alt > max_alt_ft:
            continue
        d = distance_km(lat, lon, a["lat"], a["lon"])
        if d <= radius_km:
            result.append((d, a))
    return [a for _, a in sorted(result, key=lambda item: item[0])]


# Aerolíneas habituales en la zona: prefijo del indicativo (3 letras) -> nombre.
# Solo se usa si la fuente de datos no trae el operador (campo ownOp).
AIRLINES = {
    "VLG": "Vueling", "RYR": "Ryanair", "IBE": "Iberia", "IBS": "Iberia Express",
    "AEA": "Air Europa", "EZY": "easyJet", "EJU": "easyJet Europe", "AFR": "Air France",
    "DLH": "Lufthansa", "BAW": "British Airways", "KLM": "KLM", "TAP": "TAP Air Portugal",
    "IBK": "Iberia Regional", "ANE": "Air Nostrum", "VOE": "Volotea", "TRA": "Transavia",
    "TVF": "Transavia France", "WZZ": "Wizz Air", "NSZ": "Norwegian", "SWR": "Swiss",
    "AUA": "Austrian", "UAE": "Emirates", "QTR": "Qatar Airways", "UPS": "UPS",
    "FDX": "FedEx", "DHL": "DHL", "BCS": "European Air Transport", "TUI": "TUI",
    "TOM": "TUI Airways", "JAF": "TUI fly Belgium", "EXS": "Jet2", "SAS": "SAS",
    "ABR": "ASL Airlines", "CLX": "Cargolux", "MSR": "EgyptAir", "RAM": "Royal Air Maroc",
}


def airline_name(a):
    owner = str(a.get("ownOp") or "").strip()
    if owner:
        return owner
    callsign = str(a.get("flight") or "").strip().upper()
    if len(callsign) > 3 and callsign[:3].isalpha() and callsign[3].isdigit():
        return AIRLINES.get(callsign[:3])
    return None


DIRECTIONS = [("⬆️", "norte"), ("↗️", "noreste"), ("➡️", "este"), ("↘️", "sureste"),
              ("⬇️", "sur"), ("↙️", "suroeste"), ("⬅️", "oeste"), ("↖️", "noroeste")]


def heading_text(track):
    """Rumbo en grados -> flecha + punto cardinal."""
    if not isinstance(track, (int, float)):
        return "rumbo desconocido"
    arrow, name = DIRECTIONS[round(track / 45) % 8]
    return f"{arrow} hacia el {name} ({round(track)}°)"


def describe(a, center, route=None):
    """Texto HTML de un avión para Telegram."""
    def clean(value, default):
        return html.escape(str(value or "").strip() or default)

    callsign = clean(a.get("flight"), "Sin indicativo")
    type_name = str(a.get("desc") or "").strip()
    type_code = str(a.get("t") or "").strip()
    if type_name and type_code:
        model = f"{html.escape(type_name)} ({html.escape(type_code)})"
    else:
        model = clean(type_name or type_code, "modelo desconocido")
    registration = clean(a.get("r"), "matrícula desconocida")
    airline = clean(airline_name(a), "aerolínea desconocida")
    alt = a.get("alt_baro", a.get("alt_geom"))
    altitude = (f"{round(alt * 0.3048)} m ({round(alt)} ft)"
                if isinstance(alt, (int, float)) else "desconocida")
    gs = a.get("gs")
    speed = f"{round(gs * NM_KM)} km/h ({round(gs)} kt)" if isinstance(gs, (int, float)) else "desconocida"
    heading = heading_text(a.get("track", a.get("true_heading")))
    d = distance_km(center[0], center[1], a["lat"], a["lon"])
    if route:
        trip = (f"Viene de: {html.escape(route['origin'])}\n"
                f"Va hacia: {html.escape(route['destination'])}\n")
    else:
        trip = "Ruta: no disponible\n"
    return (f"✈️ <b>{callsign}</b> · {airline}\n"
            f"Modelo: {model}\n"
            f"Matrícula: {registration}\n"
            f"Altitud: {altitude}\n"
            f"Velocidad: {speed}\n"
            f"{trip}"
            f"Rumbo: {heading}\n"
            f"A {d:.0f} km de ti")
