"""
================================================================================
CONVERSOR DE COORDENADAS GEOREFERENCIADAS A DECIMALES (ESTÁNDAR DARWIN CORE / GBIF)
CON VISUALIZADOR INTERACTIVO LEAFLET (VENTANA EMERGENTE / NAVEGADOR)
================================================================================

1. PROPÓSITO:
   Aplicación de escritorio desarrollada en Python con Tkinter para estandarizar
   coordenadas geográficas heterogéneas (grados decimales, DMS, UTM, MGRS) a
   grados decimales en WGS84 (EPSG:4326), calcular incertidumbre espacial
   (radio/precisión), conservar los datos originales para GBIF.ES y visualizar
   en un mapa interactivo Leaflet tanto el conjunto completo como registros
   individuales mediante doble clic.

2. QUÉ HACE:
   - Analiza archivos CSV/TSV con distintas codificaciones y separadores.
   - Autodetecta columnas participantes (ID, X/Lat, Y/Lon, Huso UTM, Precisión/Radio,
     Datum) y sugiere el ámbito geográfico (Península/Baleares vs. Canarias).
   - Incluye selectores desplegables (Combobox) para asignar cada columna y un
     selector de Datum / SRS con explicación detallada de cada sistema.
   - Soporta múltiples columnas desglosadas (incluyendo DMS en columnas separadas:
     grados, minutos, segundos y hemisferio).
   - Reproyecta entre Datums (WGS84, ETRS89, ED50 y husos UTM 28N-31N) usando pyproj
     (con respaldo matemático integrado si se compila sin dependencias externas).
   - Calcula la incertidumbre espacial (coordinateUncertaintyInMeters) desde
     columna explícita o resolución de cuadrícula MGRS, y genera WKT opcional.
   - Presenta la tabla de resultados convertidos en la vista previa y habilita:
     * Botón "Ver mapa Leaflet (Todos)": abre una ventana emergente con el mapa
       interactivo (o el navegador del sistema si no está instalado pywebview)
       mostrando las coordenadas convertidas (verde), las originales si eran
       geográficas distintas (naranja/ámbar) con línea de desplazamiento, y
       círculos con degradado radial SVG para representar el radio de
       precisión/incertidumbre.
     * Doble clic sobre cualquier fila de resultados: abre el mapa Leaflet
       centrado exclusivamente en ese registro individual.

3. CÓMO USARLO Y COMPILARLO:
   Ejecución en Python:
     python conversor_gbif_compilable-v2.py

   Dependencias recomendadas (para ventana emergente embebida y proyecciones):
     pip install pillow pyproj mgrs pywebview

   Compilación a ejecutable independiente con PyInstaller:
     pip install pyinstaller pillow pyproj mgrs pywebview
     pyinstaller --noconfirm --onefile --windowed --name "ConversorGBIF" conversor_gbif_compilable-v2.py

4. FUENTES Y REFERENCIAS DE GITHUB CITADAS:
   - Leaflet.js (visualización cartográfica interactiva, capas y círculos):
     https://github.com/Leaflet/Leaflet
   - r0x0r/pywebview (ventana emergente nativa HTML/JS para mostrar Leaflet):
     https://github.com/r0x0r/pywebview
   - PyInstaller (empaquetado de apps Tkinter y resolución de rutas sys._MEIPASS):
     https://github.com/pyinstaller/pyinstaller
   - pyproj4/pyproj (transformaciones geodésicas entre EPSG / Datum / UTM):
     https://github.com/pyproj4/pyproj
   - hobuinc/mgrs (conversión de cuadrículas MGRS a Lat/Lon WGS84):
     https://github.com/hobuinc/mgrs
   - ThomasG77/dms2dec.py y tsemerad/dms_to_dd.py (patrones de parseo DMS a decimal):
     https://gist.github.com/2173c6b6c178b6356a7b6d9722f6645d
     https://gist.github.com/tsemerad/5053378
   - Formulación transversal de Mercator (UTM -> Lat/Lon respaldo sin dependencias):
     Basado en Karney / Snyder (https://github.com/Turbo87/utm)
================================================================================
"""

import csv
import html
import json
import math
import os
import re
import sys
import tempfile
import threading
import tkinter as tk
import webbrowser
from tkinter import filedialog, messagebox, ttk

# Carga opcional de Pillow
try:
    from PIL import Image, ImageTk
    _PIL_AVAILABLE = True
except ImportError:
    _PIL_AVAILABLE = False

# Carga opcional de pyproj (https://github.com/pyproj4/pyproj)
try:
    from pyproj import CRS, Transformer
    _PYPROJ_AVAILABLE = True
except ImportError:
    _PYPROJ_AVAILABLE = False

# Carga opcional de mgrs (https://github.com/hobuinc/mgrs)
try:
    import mgrs as _mgrs_lib
    _MGRS_CONVERTER = _mgrs_lib.MGRS()
except ImportError:
    _MGRS_CONVERTER = None

# Carga opcional de pywebview para ventana emergente nativa con Leaflet
# Fuente GitHub: https://github.com/r0x0r/pywebview
try:
    import webview as _webview
    _WEBVIEW_AVAILABLE = True
except ImportError:
    _WEBVIEW_AVAILABLE = False


# ============================================================
# 0. UTILIDAD DE RUTAS PARA COMPILACIÓN CON PYINSTALLER
# Fuente: https://github.com/pyinstaller/pyinstaller
# ============================================================

def resource_path(relative_path):
    """Devuelve la ruta absoluta del recurso, compatible con PyInstaller (--onefile)."""
    base_path = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(base_path, relative_path)


# ============================================================
# 1. CATÁLOGO DE DATUMS / SRS Y EXPLICACIONES
# ============================================================

DATUM_CATALOG = {
    "WGS84 (EPSG:4326) - Geográficas Lat/Lon": {
        "epsg": 4326,
        "type": "geographic",
        "explanation": (
            "WGS 84 (EPSG:4326): Sistema geográfico global estándar usado por GPS y GBIF. "
            "Coordenadas en grados decimales o DMS (Latitud, Longitud). No requiere transformación de datum."
        ),
    },
    "ETRS89 (EPSG:4258) - Geográficas Lat/Lon (Península/Baleares)": {
        "epsg": 4258,
        "type": "geographic",
        "explanation": (
            "ETRS89 (EPSG:4258): Marco geodésico oficial en Europa, Península Ibérica y Baleares "
            "(para Canarias se usa REGCAN95/WGS84). La diferencia con WGS84 es sub-métrica; se normaliza a EPSG:4326."
        ),
    },
    "ED50 (EPSG:4230) - Geográficas Lat/Lon (Cartografía Histórica)": {
        "epsg": 4230,
        "type": "geographic",
        "explanation": (
            "ED50 / European Datum 1950 (EPSG:4230): Datum histórico habitual en mapas topográficos antiguos "
            "y colecciones previas a 2007. En la Península desplaza ~100-200 m respecto a WGS84; se reproyecta a EPSG:4326."
        ),
    },
    "ETRS89 / UTM zona 28N (EPSG:25828) - Canarias": {
        "epsg": 25828,
        "type": "projected",
        "explanation": (
            "ETRS89 / REGCAN95 UTM zona 28N (EPSG:25828): Coordenadas planas en metros (X Este, Y Norte) "
            "para el huso 28 Norte (Islas Canarias). Se convierte a Lat/Lon WGS84 (EPSG:4326)."
        ),
    },
    "ETRS89 / UTM zona 29N (EPSG:25829) - Oeste Península": {
        "epsg": 25829,
        "type": "projected",
        "explanation": (
            "ETRS89 / UTM zona 29N (EPSG:25829): Coordenadas proyectadas en metros (X Este, Y Norte) "
            "para huso 29 Norte (Galicia, oeste de Castilla y León, Extremadura, Huelva y Portugal)."
        ),
    },
    "ETRS89 / UTM zona 30N (EPSG:25830) - Centro Península": {
        "epsg": 25830,
        "type": "projected",
        "explanation": (
            "ETRS89 / UTM zona 30N (EPSG:25830): Coordenadas proyectadas en metros (X Este, Y Norte) "
            "para huso 30 Norte (franja central de España, de Asturias/Cantabria a Andalucía/Murcia)."
        ),
    },
    "ETRS89 / UTM zona 31N (EPSG:25831) - Este Península/Baleares": {
        "epsg": 25831,
        "type": "projected",
        "explanation": (
            "ETRS89 / UTM zona 31N (EPSG:25831): Coordenadas proyectadas en metros (X Este, Y Norte) "
            "para huso 31 Norte (Cataluña, Islas Baleares y extremo oriental de Aragón/Comunidad Valenciana)."
        ),
    },
    "ED50 / UTM zona 30N (EPSG:23030) - Histórico": {
        "epsg": 23030,
        "type": "projected",
        "explanation": (
            "ED50 / UTM zona 30N (EPSG:23030): Coordenadas UTM antiguas en metros sobre elipsoide Internacional 1924. "
            "Aplica transformación de datum ED50 -> WGS84 y proyección inversa a grados decimales."
        ),
    },
    "MGRS (Cuadrícula militar -> Centroide WGS84)": {
        "epsg": 4326,
        "type": "mgrs",
        "explanation": (
            "MGRS (Military Grid Reference System): Referencia de cuadrícula (ej. 30TVK4175). "
            "Calcula el centroide en WGS84 y estima automáticamente la incertidumbre radial según el tamaño de celda."
        ),
    },
}

_TRANSFORMER_CACHE = {}


def get_transformer_to_wgs84(src_epsg):
    if not _PYPROJ_AVAILABLE or src_epsg == 4326:
        return None
    if src_epsg not in _TRANSFORMER_CACHE:
        _TRANSFORMER_CACHE[src_epsg] = Transformer.from_crs(
            CRS.from_epsg(src_epsg),
            CRS.from_epsg(4326),
            always_xy=True,
        )
    return _TRANSFORMER_CACHE[src_epsg]


def utm_to_latlon_fallback(easting, northing, zone_number, northern=True):
    """
    Conversión matemática pura UTM -> Lat/Lon (WGS84) como respaldo sin pyproj.
    Basado en fórmulas estándar de Snyder / Karney (https://github.com/Turbo87/utm).
    """
    a = 6378137.0
    e = 0.08181919084262149
    e1sq = 0.006739496742276434
    k0 = 0.9996

    x = easting - 500000.0
    y = northing if northern else northing - 10000000.0

    m = y / k0
    mu = m / (a * (1.0 - (e ** 2) / 4.0 - 3.0 * (e ** 4) / 64.0 - 5.0 * (e ** 6) / 256.0))

    e1 = (1.0 - math.sqrt(1.0 - e ** 2)) / (1.0 + math.sqrt(1.0 - e ** 2))
    j1 = 3.0 * e1 / 2.0 - 27.0 * (e1 ** 3) / 32.0
    j2 = 21.0 * (e1 ** 2) / 16.0 - 55.0 * (e1 ** 4) / 32.0
    j3 = 151.0 * (e1 ** 3) / 96.0
    j4 = 1097.0 * (e1 ** 4) / 512.0

    fp = mu + j1 * math.sin(2.0 * mu) + j2 * math.sin(4.0 * mu) + j3 * math.sin(6.0 * mu) + j4 * math.sin(8.0 * mu)

    c1 = e1sq * (math.cos(fp) ** 2)
    t1 = math.tan(fp) ** 2
    r1 = a * (1.0 - e ** 2) / ((1.0 - (e * math.sin(fp)) ** 2) ** 1.5)
    n1 = a / math.sqrt(1.0 - (e * math.sin(fp)) ** 2)
    d = x / (n1 * k0)

    q1 = n1 * math.tan(fp) / r1
    q2 = (d ** 2) / 2.0
    q3 = (5.0 + 3.0 * t1 + 10.0 * c1 - 4.0 * (c1 ** 2) - 9.0 * e1sq) * (d ** 4) / 24.0
    q4 = (61.0 + 90.0 * t1 + 298.0 * c1 + 45.0 * (t1 ** 2) - 3.0 * (c1 ** 2) - 252.0 * e1sq) * (d ** 6) / 720.0
    lat = fp - q1 * (q2 - q3 + q4)

    q5 = d
    q6 = (1.0 + 2.0 * t1 + c1) * (d ** 3) / 6.0
    q7 = (5.0 - 2.0 * c1 + 28.0 * t1 - 3.0 * (c1 ** 2) + 8.0 * e1sq + 24.0 * (t1 ** 2)) * (d ** 5) / 120.0
    lon = (q5 - q6 + q7) / math.cos(fp)

    lon_origin = (zone_number - 1) * 6.0 - 180.0 + 3.0
    return math.degrees(lat), lon_origin + math.degrees(lon)


def datum_epsg_from_text(text):
    if not text:
        return None
    t = str(text).strip().upper()
    if "4326" in t or "WGS84" in t or "WGS 84" in t:
        return 4326
    if "4258" in t or "ETRS89" in t or "ETRS 89" in t:
        return 4258
    if "4230" in t or "ED50" in t or "ED 50" in t:
        return 4230
    m = re.search(r"(25828|25829|25830|25831|23028|23029|23030|23031)", t)
    return int(m.group(1)) if m else None


def utm_epsg_from_zone(zone_str, datum_label):
    if not zone_str:
        return None
    z = str(zone_str).strip().upper()
    m = re.match(r"^(28|29|30|31)", z)
    if not m:
        return None
    zone_num = int(m.group(1))
    return (23000 + zone_num) if "ED50" in datum_label else (25800 + zone_num)


# ============================================================
# 2. CONVERSIÓN, PRECISIÓN / RADIO Y WKT
# ============================================================

def _safe_float(val):
    if val is None:
        return None
    s = str(val).strip().replace(",", ".")
    if not s:
        return None
    try:
        num = float(s)
        return num if math.isfinite(num) else None
    except ValueError:
        return None


def _valid_lat_lon(lat, lon):
    if lat is None or lon is None:
        return False
    return -90.0 <= lat <= 90.0 and -180.0 <= lon <= 180.0


def dms_to_decimal(dms, is_lat=True):
    """
    Convierte cadenas DMS a grados decimales.
    Referencias GitHub:
    - https://gist.github.com/2173c6b6c178b6356a7b6d9722f6645d
    - https://gist.github.com/tsemerad/5053378
    """
    if not dms:
        return None
    cleaned = str(dms).strip().replace(",", ".")
    hemi = re.search(r"[NS]" if is_lat else r"[EW]", cleaned, flags=re.IGNORECASE)
    sign = 1.0
    if hemi:
        sign = 1.0 if hemi.group().upper() in ("N", "E") else -1.0

    nums = re.findall(r"[-+]?\d+(?:\.\d+)?", cleaned)
    if not nums:
        return None

    grads = float(nums[0])
    if grads < 0:
        sign = -1.0
        grads = abs(grads)

    mins = float(nums[1]) if len(nums) > 1 else 0.0
    secs = float(nums[2]) if len(nums) > 2 else 0.0
    if mins >= 60.0 or secs >= 60.0:
        return None

    return sign * (grads + mins / 60.0 + secs / 3600.0)


def dms_parts_to_decimal(deg_val, min_val="", sec_val="", hemi_val="", is_lat=True):
    """Convierte columnas separadas (Grados, Minutos, Segundos, Hemisferio) a decimal."""
    d = _safe_float(deg_val)
    if d is None:
        return None
    sign = -1.0 if d < 0 else 1.0
    d = abs(d)
    m = _safe_float(min_val) or 0.0
    s = _safe_float(sec_val) or 0.0
    if m < 0 or m >= 60.0 or s < 0 or s >= 60.0:
        return None
    h = str(hemi_val or "").strip().upper()
    if h:
        valid_h = ("N", "S") if is_lat else ("E", "W", "O")
        if h[0] not in valid_h:
            return None
        sign = -1.0 if h[0] in ("S", "W", "O") else 1.0
    return sign * (d + m / 60.0 + s / 3600.0)


def mgrs_cell_size_meters(mgrs_str):
    compact = re.sub(r"[^A-Z0-9]", "", str(mgrs_str).upper())
    m = re.match(r"^\d{1,2}[C-HJ-NP-X][A-HJ-NP-Z]{2}(\d*)$", compact)
    if not m:
        return None
    pair_len = len(m.group(1)) // 2
    sizes = {0: 100000.0, 1: 10000.0, 2: 1000.0, 3: 100.0, 4: 10.0, 5: 1.0}
    return sizes.get(pair_len)


def mgrs_to_latlon_and_uncertainty(mgrs_str):
    if _MGRS_CONVERTER is None or not mgrs_str:
        return None, None, None
    compact = re.sub(r"\s+", "", str(mgrs_str).strip().upper())
    try:
        lat, lon = _MGRS_CONVERTER.toLatLon(compact)
        cell_m = mgrs_cell_size_meters(compact)
        uncertainty_m = round((cell_m / math.sqrt(2.0)), 2) if cell_m else None
        return float(lat), float(lon), uncertainty_m
    except Exception:
        return None, None, None


def build_circle_wkt(lat, lon, radius_m, segments=24):
    if not _valid_lat_lon(lat, lon) or radius_m is None or radius_m <= 0:
        return ""
    d_lat = radius_m / 111320.0
    cos_lat = max(math.cos(math.radians(lat)), 1e-6)
    d_lon = radius_m / (111320.0 * cos_lat)
    pts = []
    for i in range(segments + 1):
        ang = (2.0 * math.pi * i) / segments
        pts.append(f"{lon + d_lon * math.cos(ang):.6f} {lat + d_lat * math.sin(ang):.6f}")
    return f"POLYGON (({', '.join(pts)}))"


def convert_record_coordinates(
    coord_x_val,
    coord_y_val="",
    zone_val="",
    precision_val="",
    row_datum_val="",
    selected_datum_label="WGS84 (EPSG:4326) - Geográficas Lat/Lon",
    swap_xy=False,
    generate_wkt=False,
    dms_split=None,
):
    """
    Convierte un registro y devuelve:
    {
        "lat": float | None,
        "lon": float | None,
        "orig_lat": float | None,   # Coordenada geográfica previa a cambio de datum (si aplica)
        "orig_lon": float | None,
        "verbatim": str,            # Cadena original de entrada
        "datum": str,
        "uncertainty_m": float | None,
        "wkt": str,
        "status": str,
    }
    """
    datum_info = DATUM_CATALOG.get(selected_datum_label, DATUM_CATALOG["WGS84 (EPSG:4326) - Geográficas Lat/Lon"])
    effective_datum = selected_datum_label
    src_epsg = datum_info["epsg"]

    row_epsg = datum_epsg_from_text(row_datum_val)
    if row_epsg is not None:
        src_epsg = row_epsg
        effective_datum = f"{row_datum_val.strip()} (EPSG:{row_epsg})"

    explicit_uncertainty = _safe_float(precision_val)
    if explicit_uncertainty is not None and explicit_uncertainty <= 0:
        explicit_uncertainty = None

    def make_res(lat, lon, o_lat, o_lon, verb, dat, unc, wkt, st):
        return {
            "lat": lat,
            "lon": lon,
            "orig_lat": o_lat,
            "orig_lon": o_lon,
            "verbatim": verb,
            "datum": dat,
            "uncertainty_m": unc,
            "wkt": wkt,
            "status": st,
        }

    # Modo DMS desglosado en 8 columnas
    if dms_split is not None:
        verb = f"DMS({dms_split['lat']} | {dms_split['lon']})"
        lat = dms_parts_to_decimal(*dms_split["lat"], is_lat=True)
        lon = dms_parts_to_decimal(*dms_split["lon"], is_lat=False)
        if not _valid_lat_lon(lat, lon):
            return make_res(None, None, None, None, verb, effective_datum, explicit_uncertainty, "", "DMS_COLUMNAS_INVALIDO")
        orig_lat, orig_lon = lat, lon
        if src_epsg != 4326 and _PYPROJ_AVAILABLE:
            transformer = get_transformer_to_wgs84(src_epsg)
            lon, lat = transformer.transform(lon, lat)
            effective_datum = f"{effective_datum} -> WGS84 (EPSG:4326)"
        wkt = build_circle_wkt(lat, lon, explicit_uncertainty) if generate_wkt else ""
        return make_res(lat, lon, orig_lat, orig_lon, verb, effective_datum, explicit_uncertainty, wkt, "OK")

    x_str = str(coord_x_val).strip() if coord_x_val is not None else ""
    y_str = str(coord_y_val).strip() if coord_y_val is not None else ""
    combined = f"{x_str} {y_str}".strip() if y_str else x_str

    if not combined:
        return make_res(None, None, None, None, "", effective_datum, explicit_uncertainty, "", "VACIA")

    # 1. MGRS
    if datum_info["type"] == "mgrs" or re.match(r"^\d{1,2}[C-HJ-NP-X]\s*[A-HJ-NP-Z]{2}\s*\d*$", combined.upper()):
        lat, lon, mgrs_unc = mgrs_to_latlon_and_uncertainty(combined)
        if not _valid_lat_lon(lat, lon):
            return make_res(None, None, None, None, combined, effective_datum, explicit_uncertainty, "", "MGRS_NO_CONVERTIDO")
        unc = explicit_uncertainty if explicit_uncertainty is not None else mgrs_unc
        wkt = build_circle_wkt(lat, lon, unc) if generate_wkt else ""
        return make_res(lat, lon, None, None, combined, "WGS84 (EPSG:4326) [desde MGRS]", unc, wkt, "OK")

    # 2. DMS en una o dos columnas
    if re.search(r"[º°d].*[NS]", combined, flags=re.IGNORECASE) or re.search(r"\d.*[NS]\s+\d.*[EW]", combined, flags=re.IGNORECASE):
        if y_str:
            lat = dms_to_decimal(x_str, is_lat=True)
            lon = dms_to_decimal(y_str, is_lat=False)
            if swap_xy:
                lat, lon = lon, lat
        else:
            matches = re.findall(
                r"""[-+]?\d+(?:[.,]\d+)?\s*[º°d]?\s*\d*(?:[.,]\d+)?\s*['m′]?\s*\d*(?:[.,]\d+)?\s*(?:"|''|″|s)?\s*[NSEW]""",
                combined,
                flags=re.IGNORECASE,
            )
            if len(matches) < 2:
                return make_res(None, None, None, None, combined, effective_datum, explicit_uncertainty, "", "DMS_INCOMPLETO")
            lat = dms_to_decimal(matches[0], is_lat=True)
            lon = dms_to_decimal(matches[1], is_lat=False)
            if swap_xy:
                lat, lon = lon, lat

        if not _valid_lat_lon(lat, lon):
            return make_res(None, None, None, None, combined, effective_datum, explicit_uncertainty, "", "DMS_FUERA_DE_RANGO")
        orig_lat, orig_lon = lat, lon
        if src_epsg != 4326 and _PYPROJ_AVAILABLE:
            transformer = get_transformer_to_wgs84(src_epsg)
            lon, lat = transformer.transform(lon, lat)
            effective_datum = f"{effective_datum} -> WGS84 (EPSG:4326)"
        wkt = build_circle_wkt(lat, lon, explicit_uncertainty) if generate_wkt else ""
        return make_res(lat, lon, orig_lat, orig_lon, combined, effective_datum, explicit_uncertainty, wkt, "OK")

    # 3. Numérico (geográfico o UTM proyectado)
    if y_str:
        val_a = _safe_float(x_str)
        val_b = _safe_float(y_str)
    else:
        cleaned = re.sub(r"lat\s*:|long?\s*:", " ", combined, flags=re.IGNORECASE)
        nums = re.findall(r"[-+]?\d+(?:[.,]\d+)?", cleaned)
        if len(nums) < 2:
            return make_res(None, None, None, None, combined, effective_datum, explicit_uncertainty, "", "FORMATO_NO_RECONOCIDO")
        val_a = _safe_float(nums[0])
        val_b = _safe_float(nums[1])

    if val_a is None or val_b is None:
        return make_res(None, None, None, None, combined, effective_datum, explicit_uncertainty, "", "VALOR_NO_NUMERICO")

    zone_epsg = utm_epsg_from_zone(zone_val, effective_datum)
    is_projected = (
        datum_info["type"] == "projected"
        or zone_epsg is not None
        or abs(val_a) > 180.0
        or abs(val_b) > 180.0
    )

    orig_lat, orig_lon = None, None
    if is_projected:
        proj_epsg = zone_epsg if zone_epsg is not None else (src_epsg if src_epsg not in (4326, 4258, 4230) else 25830)
        easting, northing = (val_b, val_a) if swap_xy else (val_a, val_b)
        if _PYPROJ_AVAILABLE:
            transformer = get_transformer_to_wgs84(proj_epsg)
            lon, lat = transformer.transform(easting, northing)
            effective_datum = f"EPSG:{proj_epsg} -> WGS84 (EPSG:4326)"
        else:
            zone_num = proj_epsg % 100
            lat, lon = utm_to_latlon_fallback(easting, northing, zone_num, northern=True)
            effective_datum = f"UTM {zone_num}N (respaldo) -> WGS84 (EPSG:4326)"
    else:
        lat, lon = (val_b, val_a) if swap_xy else (val_a, val_b)
        orig_lat, orig_lon = lat, lon
        if src_epsg != 4326 and _PYPROJ_AVAILABLE:
            transformer = get_transformer_to_wgs84(src_epsg)
            lon, lat = transformer.transform(lon, lat)
            effective_datum = f"{effective_datum} -> WGS84 (EPSG:4326)"

    if not _valid_lat_lon(lat, lon):
        return make_res(None, None, None, None, combined, effective_datum, explicit_uncertainty, "", "COORD_FUERA_DE_RANGO")

    wkt = build_circle_wkt(lat, lon, explicit_uncertainty) if generate_wkt else ""
    return make_res(lat, lon, orig_lat, orig_lon, combined, effective_datum, explicit_uncertainty, wkt, "OK")


# ============================================================
# 3. GENERADOR DE MAPA INTERACTIVO LEAFLET (DEGRADADOS + POPUPS)
# Referencia GitHub: https://github.com/Leaflet/Leaflet
# ============================================================

def build_leaflet_html(records, title="Mapa de Coordenadas GBIF.ES"):
    """
    Genera un documento HTML autocontenido con Leaflet.js que representa:
    - Coordenadas convertidas WGS84 (marcador verde GBIF).
    - Coordenadas originales geográficas (marcador naranja/ámbar) y línea discontinua
      de desplazamiento cuando existe diferencia entre original y convertida.
    - Círculos con degradado radial SVG (<radialGradient>) proporcionales al radio de
      precisión o incertidumbre (coordinateUncertaintyInMeters).
    """
    safe_title = html.escape(title)
    records_json = json.dumps(records, ensure_ascii=False)

    return f"""<!DOCTYPE html>
<html lang="es">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>{safe_title}</title>
  <link rel="stylesheet" href="https://unpkg.com/leaflet@1.9.4/dist/leaflet.css"
        integrity="sha256-p4NxAoJBhIIN+hmNHrzRCf9tD/miZyoHS5obTRR9BMY=" crossorigin="" />
  <script src="https://unpkg.com/leaflet@1.9.4/dist/leaflet.js"
          integrity="sha256-20nQCchB9co0qIjJZRGuk2/Z9VM+kNiyxNV1lvTlZBo=" crossorigin=""></script>
  <style>
    html, body {{
      height: 100%;
      margin: 0;
      padding: 0;
      font-family: "Segoe UI", Arial, sans-serif;
      background: #f5f7f5;
    }}
    #header {{
      background: #289530;
      color: #ffffff;
      padding: 10px 16px;
      display: flex;
      justify-content: space-between;
      align-items: center;
      box-shadow: 0 2px 6px rgba(0,0,0,0.18);
      z-index: 1000;
    }}
    #header h1 {{
      margin: 0;
      font-size: 16px;
      font-weight: 600;
    }}
    #header .meta {{
      font-size: 12px;
      opacity: 0.95;
    }}
    #map {{
      height: calc(100% - 44px);
      width: 100%;
    }}
    .legend {{
      background: rgba(255, 255, 255, 0.95);
      padding: 10px 12px;
      border-radius: 6px;
      box-shadow: 0 1px 6px rgba(0,0,0,0.25);
      font-size: 12px;
      line-height: 1.6;
      color: #333;
    }}
    .legend-title {{
      font-weight: 700;
      margin-bottom: 4px;
      color: #289530;
    }}
    .dot {{
      display: inline-block;
      width: 11px;
      height: 11px;
      border-radius: 50%;
      margin-right: 6px;
      vertical-align: middle;
    }}
    .grad-dot {{
      background: radial-gradient(circle, rgba(220,38,38,0.85) 0%, rgba(245,158,11,0.45) 55%, rgba(40,149,48,0.15) 100%);
      border: 1px solid #dc2626;
    }}
  </style>
</head>
<body>
  <div id="header">
    <h1>{safe_title}</h1>
    <div class="meta" id="counter"></div>
  </div>
  <div id="map"></div>

  <script>
    const RECORDS = {records_json};
    document.getElementById("counter").textContent = `Registros representados: ${{RECORDS.length}}`;

    const osm = L.tileLayer("https://{{s}}.tile.openstreetmap.org/{{z}}/{{x}}/{{y}}.png", {{
      maxZoom: 20,
      attribution: "&copy; OpenStreetMap contributors | GBIF.ES"
    }});

    const ignBase = L.tileLayer.wms("https://www.ign.es/wms-inspire/ign-base?", {{
      layers: "IGNBaseTodo",
      format: "image/png",
      transparent: false,
      attribution: "&copy; Instituto Geográfico Nacional (IGN)"
    }});

    const esriSat = L.tileLayer("https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{{z}}/{{y}}/{{x}}", {{
      maxZoom: 19,
      attribution: "Tiles &copy; Esri"
    }});

    const map = L.map("map", {{
      center: [40.4168, -3.7038],
      zoom: 6,
      layers: [osm]
    }});

    const layerConverted = L.layerGroup().addTo(map);
    const layerOriginal = L.layerGroup().addTo(map);
    const layerUncertainty = L.layerGroup().addTo(map);
    const layerShiftLines = L.layerGroup().addTo(map);

    // Inyectar definiciones SVG de degradados radiales en el renderer SVG de Leaflet
    const svgRenderer = L.svg().addTo(map);
    function ensureRadialGradients() {{
      const svgEl = svgRenderer._container;
      if (!svgEl) return;
      let defs = svgEl.querySelector("defs");
      if (!defs) {{
        defs = document.createElementNS("http://www.w3.org/2000/svg", "defs");
        svgEl.insertBefore(defs, svgEl.firstChild);
      }}
      if (!svgEl.querySelector("#gbifUncertaintyGrad")) {{
        const grad = document.createElementNS("http://www.w3.org/2000/svg", "radialGradient");
        grad.setAttribute("id", "gbifUncertaintyGrad");
        grad.setAttribute("cx", "50%");
        grad.setAttribute("cy", "50%");
        grad.setAttribute("r", "50%");

        const stops = [
          {{ offset: "0%", color: "#dc2626", opacity: "0.62" }},
          {{ offset: "45%", color: "#f59e0b", opacity: "0.38" }},
          {{ offset: "80%", color: "#289530", opacity: "0.20" }},
          {{ offset: "100%", color: "#289530", opacity: "0.06" }}
        ];
        stops.forEach(s => {{
          const stop = document.createElementNS("http://www.w3.org/2000/svg", "stop");
          stop.setAttribute("offset", s.offset);
          stop.setAttribute("stop-color", s.color);
          stop.setAttribute("stop-opacity", s.opacity);
          grad.appendChild(stop);
        }});
        defs.appendChild(grad);
      }}
    }}
    ensureRadialGradients();
    map.on("zoomend moveend", ensureRadialGradients);

    const bounds = [];

    RECORDS.forEach((rec) => {{
      const lat = rec.lat;
      const lon = rec.lon;
      if (lat === null || lon === null) return;

      bounds.push([lat, lon]);

      const popupHtml = `
        <div style="font-size:12px; line-height:1.45; min-width:210px;">
          <strong style="color:#289530; font-size:13px;">ID: ${{rec.id || "(Sin ID)"}}</strong><br/>
          <b>Original:</b> ${{rec.verbatim || "-"}}<br/>
          <b>Convertida (WGS84):</b> ${{lat.toFixed(6)}}, ${{lon.toFixed(6)}}<br/>
          <b>Datum / CRS:</b> ${{rec.datum || "-"}}<br/>
          <b>Radio / Incertidumbre:</b> ${{rec.uncertainty_m ? rec.uncertainty_m + " m" : "No especificada"}}
        </div>
      `;

      // 1. Círculo de incertidumbre / punto-radio con degradado radial
      if (rec.uncertainty_m && rec.uncertainty_m > 0) {{
        const uncCircle = L.circle([lat, lon], {{
          radius: rec.uncertainty_m,
          renderer: svgRenderer,
          color: "#b91c1c",
          weight: 1.5,
          dashArray: "4, 3",
          fillColor: "url(#gbifUncertaintyGrad)",
          fillOpacity: 1.0
        }}).bindPopup(popupHtml);

        uncCircle.on("add", () => {{
          ensureRadialGradients();
          if (uncCircle._path) {{
            uncCircle._path.setAttribute("fill", "url(#gbifUncertaintyGrad)");
          }}
        }});
        uncCircle.addTo(layerUncertainty);
      }}

      // 2. Coordenada original (si era geográfica y distinta o presente)
      if (rec.orig_lat !== null && rec.orig_lon !== null) {{
        bounds.push([rec.orig_lat, rec.orig_lon]);
        const origMarker = L.circleMarker([rec.orig_lat, rec.orig_lon], {{
          radius: 6,
          color: "#9a3412",
          weight: 2,
          fillColor: "#f97316",
          fillOpacity: 0.9
        }}).bindPopup(`<b>Coordenada Original</b><br/>ID: ${{rec.id}}<br/>${{rec.orig_lat.toFixed(6)}}, ${{rec.orig_lon.toFixed(6)}}`);
        origMarker.addTo(layerOriginal);

        const dist = Math.hypot(lat - rec.orig_lat, lon - rec.orig_lon);
        if (dist > 1e-7) {{
          L.polyline([[rec.orig_lat, rec.orig_lon], [lat, lon]], {{
            color: "#ea580c",
            weight: 2,
            dashArray: "5, 5"
          }}).addTo(layerShiftLines);
        }}
      }}

      // 3. Coordenada convertida final WGS84
      const convMarker = L.circleMarker([lat, lon], {{
        radius: 7,
        color: "#14532d",
        weight: 2,
        fillColor: "#289530",
        fillOpacity: 0.95
      }}).bindPopup(popupHtml);
      convMarker.addTo(layerConverted);

      if (RECORDS.length === 1) {{
        convMarker.openPopup();
      }}
    }});

    if (bounds.length === 1) {{
      map.setView(bounds[0], RECORDS[0].uncertainty_m ? 14 : 15);
    }} else if (bounds.length > 1) {{
      map.fitBounds(bounds, {{ padding: [40, 40] }});
    }}

    L.control.layers(
      {{ "OpenStreetMap": osm, "IGN España (Base)": ignBase, "Satélite (Esri)": esriSat }},
      {{
        "Coordenadas Convertidas (WGS84)": layerConverted,
        "Coordenadas Originales": layerOriginal,
        "Desplazamiento Datum": layerShiftLines,
        "Radio / Incertidumbre (Degradado)": layerUncertainty
      }},
      {{ collapsed: false }}
    ).addTo(map);

    const legend = L.control({{ position: "bottomright" }});
    legend.onAdd = function() {{
      const div = L.DomUtil.create("div", "legend");
      div.innerHTML = `
        <div class="legend-title">Leyenda GBIF.ES</div>
        <div><span class="dot" style="background:#289530; border:1px solid #14532d;"></span>Convertida (WGS84)</div>
        <div><span class="dot" style="background:#f97316; border:1px solid #9a3412;"></span>Original (Geográfica)</div>
        <div><span class="dot grad-dot"></span>Punto-Radio / Incertidumbre (degradado)</div>
      `;
      return div;
    }};
    legend.addTo(map);
  </script>
</body>
</html>
"""


def open_leaflet_popup(records, title="Mapa de Coordenadas GBIF.ES"):
    """
    Abre el mapa Leaflet en una ventana emergente nativa (si pywebview está disponible)
    o en el navegador web predeterminado del sistema como alternativa universal.
    """
    if not records:
        messagebox.showwarning("Sin datos cartografiables", "No hay coordenadas válidas para representar en el mapa.")
        return

    html_content = build_leaflet_html(records, title=title)
    tmp = tempfile.NamedTemporaryFile(delete=False, suffix=".html", prefix="gbif_leaflet_", mode="w", encoding="utf-8")
    tmp.write(html_content)
    tmp.close()
    file_url = f"file:///{tmp.name.replace(os.sep, '/')}"

    if _WEBVIEW_AVAILABLE:
        def _launch_wv():
            try:
                _webview.create_window(title, url=file_url, width=1020, height=720)
                _webview.start()
            except Exception:
                webbrowser.open(file_url)

        threading.Thread(target=_launch_wv, daemon=True).start()
    else:
        webbrowser.open(file_url)


# ============================================================
# 4. AUTODETECCIÓN DE ESQUEMA Y ÁMBITO GEOGRÁFICO
# ============================================================

def autodetect_csv_schema(filepath, encoding="utf-8", delimiter=",", has_header=True, sample_rows=60):
    result = {
        "col_id": "0",
        "col_x": "1",
        "col_y": "",
        "col_zone": "",
        "col_precision": "",
        "col_datum": "",
        "suggested_datum": "WGS84 (EPSG:4326) - Geográficas Lat/Lon",
        "notes": [],
    }

    with open(filepath, encoding=encoding, newline="") as f:
        reader = csv.reader(f, delimiter=delimiter)
        rows = [r for _, r in zip(range(sample_rows + 1), reader) if any(c.strip() for c in r)]

    if not rows:
        return result

    headers = [h.strip().lower() for h in rows[0]] if has_header else [f"col_{i}" for i in range(len(rows[0]))]
    data_rows = rows[1:] if (has_header and len(rows) > 1) else rows
    num_cols = max(len(r) for r in rows)

    def match_header(patterns):
        for i, h in enumerate(headers):
            for p in patterns:
                if re.search(p, h):
                    return i
        return None

    idx_id = match_header([r"id", "catalog", "occurrence", "codigo", "código", "registro"])
    idx_lat = match_header([r"lat", "latitude", "latitud", r"y", "northing", "norte"])
    idx_lon = match_header([r"lon", r"lng", "longitude", "longitud", r"x", "easting", "este"])
    idx_single = match_header(["coord", "mgrs", "utm", "georef", "ubicacion", "ubicación"])
    idx_zone = match_header(["zone", "huso", "band", "cuadricula", "cuadrícula", "utm_zone"])
    idx_prec = match_header(["precis", "uncertain", "incertid", "error", "radio", "radius", "accur"])
    idx_datum = match_header(["datum", "srs", "crs", "epsg", "geodetic"])

    col_samples = [[r[c].strip() for r in data_rows if len(r) > c and r[c].strip()][:30] for c in range(num_cols)]

    if idx_id is not None:
        result["col_id"] = str(idx_id)

    if idx_lat is not None and idx_lon is not None and idx_lat != idx_lon:
        result["col_x"] = str(idx_lat)
        result["col_y"] = str(idx_lon)
        result["notes"].append(f"Detectadas dos columnas de coordenadas: {idx_lat} y {idx_lon}.")
    elif idx_single is not None:
        result["col_x"] = str(idx_single)
        result["col_y"] = ""
        result["notes"].append(f"Detectada columna única de coordenadas: {idx_single}.")
    else:
        num_cols_candidates = []
        for c, vals in enumerate(col_samples):
            if c == idx_id or not vals:
                continue
            nums = [_safe_float(v) for v in vals]
            valid = [n for n in nums if n is not None]
            if len(valid) >= max(1, len(vals) // 2):
                num_cols_candidates.append((c, valid))
        if len(num_cols_candidates) >= 2:
            result["col_x"] = str(num_cols_candidates[0][0])
            result["col_y"] = str(num_cols_candidates[1][0])
            result["notes"].append(
                f"Detectadas columnas numéricas candidatas: {num_cols_candidates[0][0]} y {num_cols_candidates[1][0]}."
            )

    if idx_zone is not None:
        result["col_zone"] = str(idx_zone)
    if idx_prec is not None:
        result["col_precision"] = str(idx_prec)
    if idx_datum is not None:
        result["col_datum"] = str(idx_datum)

    cx = int(result["col_x"]) if result["col_x"].isdigit() else None
    cy = int(result["col_y"]) if result["col_y"].isdigit() else None

    if idx_datum is not None and col_samples[idx_datum]:
        epsg = datum_epsg_from_text(col_samples[idx_datum][0])
        for lbl, info in DATUM_CATALOG.items():
            if info["epsg"] == epsg:
                result["suggested_datum"] = lbl
                result["notes"].append(f"Datum leído desde columna '{headers[idx_datum]}'.")
                return result

    if cx is not None and col_samples[cx]:
        sample0 = col_samples[cx][0].upper()
        if re.match(r"^\d{1,2}[C-HJ-NP-X]\s*[A-HJ-NP-Z]{2}", sample0):
            result["suggested_datum"] = "MGRS (Cuadrícula militar -> Centroide WGS84)"
            result["notes"].append("Formato MGRS detectado automáticamente.")
            return result

        nums_x = [n for n in (_safe_float(v) for v in col_samples[cx]) if n is not None]
        nums_y = [n for n in (_safe_float(v) for v in col_samples[cy]) if n is not None] if cy is not None else []
        if nums_x and nums_y:
            avg_x = sum(nums_x) / len(nums_x)
            avg_y = sum(nums_y) / len(nums_y)
            if abs(avg_x) > 180 or abs(avg_y) > 180:
                if idx_zone is not None and col_samples[idx_zone]:
                    z_txt = col_samples[idx_zone][0]
                    if z_txt.startswith("28"):
                        result["suggested_datum"] = "ETRS89 / UTM zona 28N (EPSG:25828) - Canarias"
                    elif z_txt.startswith("29"):
                        result["suggested_datum"] = "ETRS89 / UTM zona 29N (EPSG:25829) - Oeste Península"
                    elif z_txt.startswith("31"):
                        result["suggested_datum"] = "ETRS89 / UTM zona 31N (EPSG:25831) - Este Península/Baleares"
                    else:
                        result["suggested_datum"] = "ETRS89 / UTM zona 30N (EPSG:25830) - Centro Península"
                else:
                    result["suggested_datum"] = "ETRS89 / UTM zona 30N (EPSG:25830) - Centro Península"
                result["notes"].append("Coordenadas métricas UTM detectadas (>180).")
            elif 27.0 <= avg_x <= 29.6 and -18.6 <= avg_y <= -13.2:
                result["suggested_datum"] = "WGS84 (EPSG:4326) - Geográficas Lat/Lon"
                result["notes"].append("Ámbito geográfico detectado: Islas Canarias.")
            elif 35.8 <= avg_x <= 44.0 and -9.6 <= avg_y <= 4.5:
                result["suggested_datum"] = "ETRS89 (EPSG:4258) - Geográficas Lat/Lon (Península/Baleares)"
                result["notes"].append("Ámbito geográfico detectado: Península Ibérica / Baleares.")

    return result


# ============================================================
# 5. INTERFAZ GRÁFICA TKINTER CON RESULTADOS Y MAPA LEAFLET
# ============================================================

GBIF_GREEN = "#289530"
GBIF_BLUE = "#1D6FA5"
GBIF_GRAY = "#333333"
GBIF_FONT = ("Segoe UI", 10)
NONE_OPTION = "(Ninguna / No aplica)"


class ConversorGBIFApp:
    def __init__(self, root):
        self.root = root
        root.title("Conversor de Coordenadas GBIF.ES + Visor Leaflet")
        root.geometry("1180x850")
        root.configure(bg="white")

        try:
            ico_path = resource_path("gbifes.ico")
            if os.path.exists(ico_path):
                root.iconbitmap(ico_path)
        except Exception:
            pass

        self.logo_img = None
        self.load_logo(resource_path("gbifes_logo.png"))

        self.filepath = tk.StringVar()
        self.output_path = tk.StringVar()
        self.encoding = tk.StringVar(value="utf-8")
        self.delimiter = tk.StringVar(value=",")
        self.has_header = tk.BooleanVar(value=True)
        self.swap_xy = tk.BooleanVar(value=False)
        self.keep_original_cols = tk.BooleanVar(value=True)
        self.generate_wkt = tk.BooleanVar(value=False)
        self.use_split_dms = tk.BooleanVar(value=False)

        self.col_id_sel = tk.StringVar(value="0")
        self.col_x_sel = tk.StringVar(value="1")
        self.col_y_sel = tk.StringVar(value=NONE_OPTION)
        self.col_zone_sel = tk.StringVar(value=NONE_OPTION)
        self.col_precision_sel = tk.StringVar(value=NONE_OPTION)
        self.col_datum_sel = tk.StringVar(value=NONE_OPTION)

        self.dms_lat_g = tk.StringVar(value=NONE_OPTION)
        self.dms_lat_m = tk.StringVar(value=NONE_OPTION)
        self.dms_lat_s = tk.StringVar(value=NONE_OPTION)
        self.dms_lat_h = tk.StringVar(value=NONE_OPTION)
        self.dms_lon_g = tk.StringVar(value=NONE_OPTION)
        self.dms_lon_m = tk.StringVar(value=NONE_OPTION)
        self.dms_lon_s = tk.StringVar(value=NONE_OPTION)
        self.dms_lon_h = tk.StringVar(value=NONE_OPTION)

        self.datum_sel = tk.StringVar(value="WGS84 (EPSG:4326) - Geográficas Lat/Lon")

        self.headers = []
        self.column_choices = ["0: Columna 0", "1: Columna 1", "2: Columna 2"]
        self.combos = {}

        # Almacén de registros procesados para el mapa Leaflet y doble clic
        self.converted_records = []
        self.tree_item_to_record = {}
        self.showing_converted = False

        self.build_menu()
        self.build_welcome()

    def load_logo(self, path):
        if not _PIL_AVAILABLE or not os.path.exists(path):
            self.logo_img = None
            return
        try:
            img = Image.open(path)
            img = img.resize((100, 100), Image.LANCZOS)
            self.logo_img = ImageTk.PhotoImage(img)
        except Exception:
            self.logo_img = None

    def clear_body(self):
        for w in self.root.winfo_children():
            if not isinstance(w, tk.Menu):
                w.destroy()

    def build_menu(self):
        menubar = tk.Menu(self.root)
        file_menu = tk.Menu(menubar, tearoff=0)
        file_menu.add_command(label="Abrir CSV/TSV...", command=self.select_file)
        file_menu.add_command(label="Autodetectar columnas...", command=self.run_autodetect)
        file_menu.add_command(label="Seleccionar salida TSV...", command=self.select_output_file)
        file_menu.add_separator()
        file_menu.add_command(label="Salir", command=self.root.quit)
        menubar.add_cascade(label="Archivo", menu=file_menu)

        map_menu = tk.Menu(menubar, tearoff=0)
        map_menu.add_command(label="Abrir mapa Leaflet (Todos los registros)", command=self.show_all_on_map)
        map_menu.add_command(label="Abrir mapa Leaflet (Registro seleccionado)", command=self.show_selected_on_map)
        menubar.add_cascade(label="Mapa Leaflet", menu=map_menu)

        help_menu = tk.Menu(menubar, tearoff=0)
        help_menu.add_command(label="Ayuda y compilación", command=self.build_help)
        menubar.add_cascade(label="Ayuda", menu=help_menu)
        self.root.config(menu=menubar)

    def build_welcome(self):
        self.clear_body()
        frame = tk.Frame(self.root, bg="white")
        frame.pack(expand=True)

        if self.logo_img:
            tk.Label(frame, image=self.logo_img, bg="white").pack(pady=12)

        tk.Label(frame, text="GBIF.ES", fg=GBIF_GREEN, bg="white", font=("Segoe UI", 30, "bold")).pack(pady=6)
        tk.Label(frame, text="Conversor de Coordenadas y Visor Leaflet", fg=GBIF_GRAY, bg="white", font=("Segoe UI", 16)).pack(pady=4)

        mods = (
            f"pyproj={'OK' if _PYPROJ_AVAILABLE else 'respaldo'} | "
            f"mgrs={'OK' if _MGRS_CONVERTER else 'opcional'} | "
            f"pywebview={'ventana embebida' if _WEBVIEW_AVAILABLE else 'navegador web'}"
        )
        tk.Label(frame, text=mods, fg="#666666", bg="white", font=("Segoe UI", 9)).pack(pady=4)
        tk.Button(frame, text="Entrar", bg=GBIF_GREEN, fg="white", font=GBIF_FONT, width=18, command=self.build_main).pack(pady=20)

    def build_main(self):
        self.clear_body()
        self.combos = {}

        frame = tk.Frame(self.root, bg="white")
        frame.pack(expand=True, fill="both", padx=14, pady=10)

        top = tk.Frame(frame, bg="white")
        top.pack(fill="x")
        if self.logo_img:
            tk.Label(top, image=self.logo_img, bg="white").pack(side="left", padx=8)
        tk.Label(
            top,
            text="Conversor de Coordenadas GBIF.ES",
            fg=GBIF_GRAY,
            bg="white",
            font=("Segoe UI", 16, "bold"),
        ).pack(side="left", padx=8)

        # 1. Archivos
        io_box = tk.LabelFrame(frame, text="1. Archivo de entrada, salida y formato", bg="white", fg=GBIF_GRAY, font=("Segoe UI", 10, "bold"), padx=8, pady=6)
        io_box.pack(fill="x", pady=4)

        tk.Label(io_box, text="Entrada CSV/TSV:", bg="white", fg=GBIF_GRAY, font=GBIF_FONT).grid(row=0, column=0, sticky="w")
        tk.Entry(io_box, textvariable=self.filepath, width=60).grid(row=0, column=1, sticky="w", padx=4)
        tk.Button(io_box, text="Seleccionar...", bg=GBIF_GREEN, fg="white", font=GBIF_FONT, command=self.select_file).grid(row=0, column=2, padx=4)
        tk.Button(io_box, text="Autodetectar", bg=GBIF_GRAY, fg="white", font=GBIF_FONT, command=self.run_autodetect).grid(row=0, column=3, padx=4)

        tk.Label(io_box, text="Salida TSV:", bg="white", fg=GBIF_GRAY, font=GBIF_FONT).grid(row=1, column=0, sticky="w", pady=4)
        tk.Entry(io_box, textvariable=self.output_path, width=60).grid(row=1, column=1, sticky="w", padx=4)
        tk.Button(io_box, text="Seleccionar...", bg=GBIF_GREEN, fg="white", font=GBIF_FONT, command=self.select_output_file).grid(row=1, column=2, padx=4)

        opts = tk.Frame(io_box, bg="white")
        opts.grid(row=2, column=0, columnspan=4, sticky="w", pady=2)
        tk.Label(opts, text="Codificación:", bg="white", fg=GBIF_GRAY).pack(side="left")
        ttk.Combobox(opts, textvariable=self.encoding, values=["utf-8", "utf-8-sig", "latin-1", "cp1252"], width=10, state="readonly").pack(side="left", padx=(2, 8))
        tk.Label(opts, text="Separador:", bg="white", fg=GBIF_GRAY).pack(side="left")
        ttk.Combobox(opts, textvariable=self.delimiter, values=[",", ";", "	"], width=4, state="readonly").pack(side="left", padx=(2, 10))
        tk.Checkbutton(opts, text="Tiene cabecera", variable=self.has_header, bg="white", fg=GBIF_GRAY, command=self._refresh_column_choices).pack(side="left", padx=4)
        tk.Checkbutton(opts, text="Invertir X,Y (Lon,Lat)", variable=self.swap_xy, bg="white", fg=GBIF_GRAY).pack(side="left", padx=4)
        tk.Checkbutton(opts, text="Conservar cols. originales", variable=self.keep_original_cols, bg="white", fg=GBIF_GRAY).pack(side="left", padx=4)
        tk.Checkbutton(opts, text="Generar WKT radio", variable=self.generate_wkt, bg="white", fg=GBIF_GRAY).pack(side="left", padx=4)

        # 2 y 3. Columnas y Datum
        mid = tk.Frame(frame, bg="white")
        mid.pack(fill="x", pady=4)

        cols_box = tk.LabelFrame(mid, text="2. Selección de columnas participantes", bg="white", fg=GBIF_GRAY, font=("Segoe UI", 10, "bold"), padx=8, pady=6)
        cols_box.pack(side="left", fill="both", expand=True, padx=(0, 6))

        field_specs = [
            ("Columna ID:", self.col_id_sel, False),
            ("Coordenada X / Única:", self.col_x_sel, False),
            ("Coordenada Y (opcional):", self.col_y_sel, True),
            ("Huso / Zona UTM (opcional):", self.col_zone_sel, True),
            ("Precisión / Radio m (opcional):", self.col_precision_sel, True),
            ("Datum por fila (opcional):", self.col_datum_sel, True),
        ]
        for r_idx, (lbl, var, allow_none) in enumerate(field_specs):
            tk.Label(cols_box, text=lbl, bg="white", fg=GBIF_GRAY, font=GBIF_FONT).grid(row=r_idx, column=0, sticky="w", pady=2)
            cb = ttk.Combobox(cols_box, textvariable=var, width=32, state="readonly")
            cb.grid(row=r_idx, column=1, sticky="w", padx=6, pady=2)
            self.combos[lbl] = (cb, allow_none)

        tk.Checkbutton(
            cols_box,
            text="Usar columnas DMS desglosadas (G / M / S / Hemisferio)",
            variable=self.use_split_dms,
            bg="white",
            fg=GBIF_GREEN,
            font=("Segoe UI", 9, "bold"),
            command=self._toggle_dms_panel,
        ).grid(row=6, column=0, columnspan=2, sticky="w", pady=(4, 0))

        datum_box = tk.LabelFrame(mid, text="3. Datum / Sistema de Referencia (SRS)", bg="white", fg=GBIF_GRAY, font=("Segoe UI", 10, "bold"), padx=8, pady=6)
        datum_box.pack(side="left", fill="both", expand=True)

        tk.Label(datum_box, text="Datum / CRS de origen:", bg="white", fg=GBIF_GRAY, font=GBIF_FONT).pack(anchor="w")
        datum_cb = ttk.Combobox(
            datum_box,
            textvariable=self.datum_sel,
            values=list(DATUM_CATALOG.keys()),
            width=46,
            state="readonly",
        )
        datum_cb.pack(anchor="w", pady=(2, 6))
        datum_cb.bind("<<ComboboxSelected>>", self._update_datum_explanation)

        self.datum_explanation_lbl = tk.Label(
            datum_box,
            text="",
            bg="#F6F9F6",
            fg=GBIF_GRAY,
            font=("Segoe UI", 9),
            justify="left",
            wraplength=440,
            padx=8,
            pady=8,
        )
        self.datum_explanation_lbl.pack(fill="both", expand=True)
        self._update_datum_explanation()

        # Panel opcional DMS desglosado
        self.dms_box = tk.LabelFrame(frame, text="2b. Columnas DMS desglosadas (Latitud y Longitud por separado)", bg="white", fg=GBIF_GRAY, font=("Segoe UI", 9, "bold"), padx=8, pady=4)
        dms_specs = [
            ("Lat Grados:", self.dms_lat_g, 0, 0),
            ("Lat Min:", self.dms_lat_m, 0, 2),
            ("Lat Seg:", self.dms_lat_s, 0, 4),
            ("Lat N/S:", self.dms_lat_h, 0, 6),
            ("Lon Grados:", self.dms_lon_g, 1, 0),
            ("Lon Min:", self.dms_lon_m, 1, 2),
            ("Lon Seg:", self.dms_lon_s, 1, 4),
            ("Lon E/W:", self.dms_lon_h, 1, 6),
        ]
        for lbl, var, r, c in dms_specs:
            tk.Label(self.dms_box, text=lbl, bg="white", fg=GBIF_GRAY, font=("Segoe UI", 9)).grid(row=r, column=c, sticky="w", padx=2, pady=2)
            cb = ttk.Combobox(self.dms_box, textvariable=var, width=16, state="readonly")
            cb.grid(row=r, column=c + 1, sticky="w", padx=(0, 6), pady=2)
            self.combos[f"dms_{lbl}"] = (cb, True)

        self._refresh_column_choices()
        self._toggle_dms_panel()

        # Botones de acción y visualización Leaflet
        actions = tk.Frame(frame, bg="white")
        actions.pack(fill="x", pady=6)
        tk.Button(actions, text="Vista previa entrada", bg=GBIF_GRAY, fg="white", font=GBIF_FONT, command=self.validate_and_preview).pack(side="left", padx=4)
        tk.Button(actions, text="Procesar y exportar TSV", bg=GBIF_GREEN, fg="white", font=("Segoe UI", 10, "bold"), command=self.process).pack(side="left", padx=4)

        self.btn_map_all = tk.Button(
            actions,
            text="Ver mapa Leaflet (Todos)",
            bg=GBIF_BLUE,
            fg="white",
            font=("Segoe UI", 10, "bold"),
            state="disabled",
            command=self.show_all_on_map,
        )
        self.btn_map_all.pack(side="left", padx=(14, 4))

        self.btn_map_one = tk.Button(
            actions,
            text="Ver registro seleccionado en mapa",
            bg="#2B7A78",
            fg="white",
            font=GBIF_FONT,
            state="disabled",
            command=self.show_selected_on_map,
        )
        self.btn_map_one.pack(side="left", padx=4)

        # Tabla de datos / resultados
        preview_frame = tk.Frame(frame, bg="white")
        preview_frame.pack(fill="both", expand=True)

        self.table_title_lbl = tk.Label(
            preview_frame,
            text="Vista previa del archivo de entrada:",
            bg="white",
            fg=GBIF_GRAY,
            font=("Segoe UI", 10, "bold"),
        )
        self.table_title_lbl.pack(anchor="w")

        tree_container = tk.Frame(preview_frame, bg="white")
        tree_container.pack(fill="both", expand=True)
        self.tree = ttk.Treeview(tree_container, show="headings")
        sy = ttk.Scrollbar(tree_container, orient="vertical", command=self.tree.yview)
        sx = ttk.Scrollbar(tree_container, orient="horizontal", command=self.tree.xview)
        self.tree.configure(yscrollcommand=sy.set, xscrollcommand=sx.set)
        self.tree.grid(row=0, column=0, sticky="nsew")
        sy.grid(row=0, column=1, sticky="ns")
        sx.grid(row=1, column=0, sticky="ew")
        tree_container.rowconfigure(0, weight=1)
        tree_container.columnconfigure(0, weight=1)

        # Evento de doble clic sobre cualquier registro para representarlo individualmente
        self.tree.bind("<Double-1>", self._on_tree_double_click)

    def _toggle_dms_panel(self):
        if not hasattr(self, "dms_box"):
            return
        if self.use_split_dms.get():
            self.dms_box.pack(fill="x", pady=4)
        else:
            self.dms_box.pack_forget()

    def _update_datum_explanation(self, _event=None):
        info = DATUM_CATALOG.get(self.datum_sel.get())
        if info and hasattr(self, "datum_explanation_lbl"):
            self.datum_explanation_lbl.config(text=info["explanation"])

    def _refresh_column_choices(self):
        if not hasattr(self, "combos"):
            return
        for _, (cb, allow_none) in self.combos.items():
            vals = ([NONE_OPTION] if allow_none else []) + self.column_choices
            cb["values"] = vals
            if cb.get() not in vals and vals:
                cb.set(vals[0])

    def _extract_index(self, sel_str, allow_none=False):
        s = (sel_str or "").strip()
        if allow_none and (not s or s == NONE_OPTION):
            return None
        m = re.match(r"^(\d+)", s)
        if not m:
            raise ValueError(f"Selección de columna inválida: '{s}'")
        return int(m.group(1))

    def _inspect_columns_from_file(self):
        archivo = self.filepath.get().strip()
        if not archivo or not os.path.isfile(archivo):
            return
        with open(archivo, encoding=self.encoding.get(), newline="") as f:
            reader = csv.reader(f, delimiter=self.delimiter.get())
            first = next(reader, None)
            if not first:
                return
            if self.has_header.get():
                self.headers = first
                self.column_choices = [f"{i}: {name.strip() or f'Col_{i}'}" for i, name in enumerate(first)]
            else:
                self.headers = []
                self.column_choices = [f"{i}: Columna {i}" for i in range(len(first))]
        self._refresh_column_choices()

    def _set_combo_by_index(self, var, idx_str, allow_none=False):
        if idx_str == "" and allow_none:
            var.set(NONE_OPTION)
            return
        for choice in self.column_choices:
            if choice.startswith(f"{idx_str}:"):
                var.set(choice)
                return

    def run_autodetect(self):
        archivo = self.filepath.get().strip()
        if not archivo or not os.path.isfile(archivo):
            messagebox.showerror("Error", "Selecciona primero un archivo CSV/TSV válido.")
            return
        try:
            self._inspect_columns_from_file()
            detected = autodetect_csv_schema(
                archivo,
                encoding=self.encoding.get(),
                delimiter=self.delimiter.get(),
                has_header=self.has_header.get(),
            )
            self._set_combo_by_index(self.col_id_sel, detected["col_id"], allow_none=False)
            self._set_combo_by_index(self.col_x_sel, detected["col_x"], allow_none=False)
            self._set_combo_by_index(self.col_y_sel, detected["col_y"], allow_none=True)
            self._set_combo_by_index(self.col_zone_sel, detected["col_zone"], allow_none=True)
            self._set_combo_by_index(self.col_precision_sel, detected["col_precision"], allow_none=True)
            self._set_combo_by_index(self.col_datum_sel, detected["col_datum"], allow_none=True)
            self.datum_sel.set(detected["suggested_datum"])
            self._update_datum_explanation()

            notes = "\n".join(f"• {n}" for n in detected["notes"]) or "• Autodetección completada."
            messagebox.showinfo("Autodetección completada", f"{notes}\n\nDatum sugerido: {detected['suggested_datum']}")
            self.validate_and_preview()
        except Exception as e:
            messagebox.showerror("Error en autodetección", f"No se pudo analizar el archivo:\n{e}")

    def select_file(self):
        f = filedialog.askopenfilename(filetypes=[("CSV/TSV files", "*.csv *.tsv *.txt"), ("All files", "*.*")])
        if f:
            self.filepath.set(f)
            base, _ = os.path.splitext(f)
            self.output_path.set(f"{base}_DecimalCoord.tsv")
            self.run_autodetect()

    def select_output_file(self):
        f = filedialog.asksaveasfilename(defaultextension=".tsv", filetypes=[("TSV files", "*.tsv")])
        if f:
            self.output_path.set(f)

    def validate_and_preview(self):
        archivo = self.filepath.get().strip()
        if not archivo or not os.path.isfile(archivo):
            messagebox.showerror("Error", "Selecciona un archivo de entrada válido.")
            return
        try:
            self._inspect_columns_from_file()
            with open(archivo, encoding=self.encoding.get(), newline="") as f:
                reader = csv.reader(f, delimiter=self.delimiter.get())
                preview = [r for _, r in zip(range(30), reader)]
        except Exception as e:
            messagebox.showerror("Error", f"No se pudo leer el archivo:\n{e}")
            return

        if not preview:
            return
        self.showing_converted = False
        self.tree_item_to_record.clear()
        self.table_title_lbl.config(text="Vista previa del archivo de entrada:")

        max_cols = max(len(r) for r in preview)
        self.tree["columns"] = [f"c{i}" for i in range(max_cols)]
        for i in range(max_cols):
            title = self.headers[i] if (self.has_header.get() and i < len(self.headers)) else f"Col {i}"
            self.tree.heading(f"c{i}", text=f"{i}: {title}")
            self.tree.column(f"c{i}", width=120)

        for item in self.tree.get_children():
            self.tree.delete(item)

        start = 1 if (self.has_header.get() and len(preview) > 1) else 0
        for r in preview[start:]:
            self.tree.insert("", "end", values=r + [""] * (max_cols - len(r)))

    def process(self):
        archivo = self.filepath.get().strip()
        salida = self.output_path.get().strip()
        if not archivo or not salida:
            messagebox.showerror("Error", "Selecciona archivo de entrada y archivo de salida.")
            return

        try:
            col_id = self._extract_index(self.col_id_sel.get(), allow_none=False)
            col_x = self._extract_index(self.col_x_sel.get(), allow_none=False)
            col_y = self._extract_index(self.col_y_sel.get(), allow_none=True)
            col_zone = self._extract_index(self.col_zone_sel.get(), allow_none=True)
            col_prec = self._extract_index(self.col_precision_sel.get(), allow_none=True)
            col_datum = self._extract_index(self.col_datum_sel.get(), allow_none=True)

            dms_indices = None
            if self.use_split_dms.get():
                dms_indices = {
                    "lat": (
                        self._extract_index(self.dms_lat_g.get(), False),
                        self._extract_index(self.dms_lat_m.get(), True),
                        self._extract_index(self.dms_lat_s.get(), True),
                        self._extract_index(self.dms_lat_h.get(), True),
                    ),
                    "lon": (
                        self._extract_index(self.dms_lon_g.get(), False),
                        self._extract_index(self.dms_lon_m.get(), True),
                        self._extract_index(self.dms_lon_s.get(), True),
                        self._extract_index(self.dms_lon_h.get(), True),
                    ),
                }
        except ValueError as e:
            messagebox.showerror("Error", str(e))
            return

        out_rows = []
        self.converted_records = []
        ok_count = 0
        err_count = 0

        def cell(row, idx):
            return row[idx].strip() if (idx is not None and len(row) > idx) else ""

        try:
            with open(archivo, encoding=self.encoding.get(), newline="") as f:
                reader = csv.reader(f, delimiter=self.delimiter.get())
                raw_header = next(reader, None) if self.has_header.get() else None

                for row in reader:
                    id_val = cell(row, col_id)
                    x_val = cell(row, col_x)
                    y_val = cell(row, col_y)
                    z_val = cell(row, col_zone)
                    p_val = cell(row, col_prec)
                    d_val = cell(row, col_datum)

                    dms_split = None
                    if dms_indices is not None:
                        dms_split = {
                            "lat": tuple(cell(row, i) for i in dms_indices["lat"]),
                            "lon": tuple(cell(row, i) for i in dms_indices["lon"]),
                        }

                    conv = convert_record_coordinates(
                        coord_x_val=x_val,
                        coord_y_val=y_val,
                        zone_val=z_val,
                        precision_val=p_val,
                        row_datum_val=d_val,
                        selected_datum_label=self.datum_sel.get(),
                        swap_xy=self.swap_xy.get(),
                        generate_wkt=self.generate_wkt.get(),
                        dms_split=dms_split,
                    )

                    lat_str = f"{conv['lat']:.6f}" if conv["lat"] is not None else ""
                    lon_str = f"{conv['lon']:.6f}" if conv["lon"] is not None else ""
                    unc_str = f"{conv['uncertainty_m']:g}" if conv["uncertainty_m"] is not None else ""

                    if conv["status"] == "OK":
                        ok_count += 1
                    else:
                        err_count += 1

                    dw_cols = [
                        id_val,
                        conv["verbatim"],
                        lat_str,
                        lon_str,
                        conv["datum"],
                        unc_str,
                        conv["wkt"],
                        conv["status"],
                    ]
                    final_row = (row + dw_cols) if self.keep_original_cols.get() else dw_cols
                    out_rows.append(final_row)

                    self.converted_records.append({
                        "id": id_val,
                        "verbatim": conv["verbatim"],
                        "lat": conv["lat"],
                        "lon": conv["lon"],
                        "orig_lat": conv["orig_lat"],
                        "orig_lon": conv["orig_lon"],
                        "datum": conv["datum"],
                        "uncertainty_m": conv["uncertainty_m"],
                        "status": conv["status"],
                        "display_row": final_row,
                    })

            dw_headers = [
                "occurrenceID_or_ID",
                "verbatimCoordinates",
                "decimalLatitude",
                "decimalLongitude",
                "geodeticDatum",
                "coordinateUncertaintyInMeters",
                "footprintWKT",
                "conversionStatus",
            ]
            if self.keep_original_cols.get():
                base_len = max((len(r) - len(dw_headers)) for r in out_rows) if out_rows else 0
                base_headers = raw_header if raw_header else [f"col_{i}" for i in range(base_len)]
                final_headers = list(base_headers) + dw_headers
            else:
                final_headers = dw_headers

            with open(salida, "w", encoding="utf-8", newline="") as f:
                writer = csv.writer(f, delimiter="\t")
                writer.writerow(final_headers)
                writer.writerows(out_rows)

            # Mostrar inmediatamente el documento convertido en la tabla y habilitar botones Leaflet
            self._populate_converted_table(final_headers)
            has_valid = any(r["lat"] is not None and r["lon"] is not None for r in self.converted_records)
            state_btn = "normal" if has_valid else "disabled"
            self.btn_map_all.config(state=state_btn)
            self.btn_map_one.config(state=state_btn)

            messagebox.showinfo(
                "Proceso completado",
                f"Archivo generado:\n{salida}\n\n"
                f"Convertidos OK: {ok_count}\nSin convertir / Revisar: {err_count}\n\n"
                "Sugerencia: Haz doble clic sobre cualquier fila de la tabla para ver ese registro en Leaflet, "
                "o pulsa 'Ver mapa Leaflet (Todos)'.",
            )
        except Exception as e:
            messagebox.showerror("Error", f"No se pudo procesar el archivo:\n{e}")

    def _populate_converted_table(self, headers):
        self.showing_converted = True
        self.tree_item_to_record.clear()
        self.table_title_lbl.config(
            text="Documento convertido (haz DOBLE CLIC sobre cualquier registro para verlo solo en el mapa Leaflet):"
        )

        ncols = len(headers)
        self.tree["columns"] = [f"c{i}" for i in range(ncols)]
        for i, h in enumerate(headers):
            self.tree.heading(f"c{i}", text=str(h))
            self.tree.column(f"c{i}", width=130)

        for item in self.tree.get_children():
            self.tree.delete(item)

        for rec in self.converted_records:
            vals = rec["display_row"] + [""] * (ncols - len(rec["display_row"]))
            item_id = self.tree.insert("", "end", values=vals)
            self.tree_item_to_record[item_id] = rec

    def _on_tree_double_click(self, _event=None):
        if not self.showing_converted:
            return
        self.show_selected_on_map()

    def show_selected_on_map(self):
        selected = self.tree.selection()
        if not selected:
            messagebox.showinfo("Selecciona un registro", "Haz clic o doble clic sobre una fila convertida de la tabla.")
            return
        rec = self.tree_item_to_record.get(selected[0])
        if not rec or rec["lat"] is None or rec["lon"] is None:
            messagebox.showwarning("Registro sin coordenadas", "El registro seleccionado no tiene coordenadas válidas.")
            return
        open_leaflet_popup([rec], title=f"Registro individual - ID: {rec['id'] or 'Sin ID'}")

    def show_all_on_map(self):
        valid_recs = [r for r in self.converted_records if r["lat"] is not None and r["lon"] is not None]
        open_leaflet_popup(valid_recs, title=f"Mapa GBIF.ES - Todos los registros ({len(valid_recs)})")

    def build_help(self):
        self.clear_body()
        frame = tk.Frame(self.root, bg="white")
        frame.pack(expand=True, fill="both", padx=20, pady=20)
        if self.logo_img:
            tk.Label(frame, image=self.logo_img, bg="white").pack(pady=8)
        tk.Label(frame, text="Ayuda y Visor Leaflet - GBIF.ES", fg=GBIF_GREEN, bg="white", font=("Segoe UI", 20, "bold")).pack(pady=8)
        txt = (
            "1. Selecciona tu archivo CSV/TSV: se autodetectarán columnas, ámbito y Datum.\n"
            "2. Pulsa 'Procesar y exportar TSV': el resultado se mostrará en la tabla inferior.\n"
            "3. Visualización en Leaflet:\n"
            "   • Botón 'Ver mapa Leaflet (Todos)': abre ventana emergente con todos los registros,\n"
            "     coordenadas originales (naranja), convertidas (verde) y círculos con degradado para la incertidumbre.\n"
            "   • Doble clic en cualquier fila de resultados: abre el mapa Leaflet mostrando únicamente ese registro."
        )
        tk.Label(frame, text=txt, bg="white", fg=GBIF_GRAY, font=GBIF_FONT, justify="left").pack(pady=10)
        tk.Button(frame, text="Volver", bg=GBIF_GREEN, fg="white", font=GBIF_FONT, command=self.build_main).pack(pady=14)


def main():
    root = tk.Tk()
    ConversorGBIFApp(root)
    root.mainloop()


if __name__ == "__main__":
    main()
