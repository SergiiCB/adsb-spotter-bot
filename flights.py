"""Consulta de aviones en APIs ADS-B comunitarias, gratuitas y sin clave."""
import html
import json
import math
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


def _download(url):
    request = urllib.request.Request(
        url, headers={"User-Agent": USER_AGENT, "Accept": "application/json"})
    with urllib.request.urlopen(request, timeout=10) as response:
        return json.load(response)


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


def describe(a, center):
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
    link = f"https://globe.adsb.fi/?icao={clean(a.get('hex'), '').lstrip('~')}"
    return (f"✈️ <b>{callsign}</b> · {airline}\n"
            f"Modelo: {model}\n"
            f"Matrícula: {registration}\n"
            f"Altitud: {altitude}\n"
            f"Velocidad: {speed}\n"
            f"Rumbo: {heading}\n"
            f"A {d:.0f} km de ti · <a href=\"{link}\">ver en el mapa</a>")
