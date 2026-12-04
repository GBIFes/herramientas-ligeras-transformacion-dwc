# -*- coding: utf-8 -*-
"""
Módulo 2: Reproyección entre Datums/SRS, parseo DMS/MGRS/UTM/Decimal,
Haversine, centroide de polígono y diámetro de circunferencia circunscrita.
"""

import json
import math
import re

try:
    from pyproj import CRS, Transformer
    _PYPROJ_AVAILABLE = True
except ImportError:
    _PYPROJ_AVAILABLE = False

try:
    import mgrs as _mgrs_lib
    _MGRS_CONVERTER = _mgrs_lib.MGRS()
except ImportError:
    _MGRS_CONVERTER = None

DATUM_CATALOG = {
    "WGS84 (EPSG:4326) - Geográficas Lat/Lon": {
        "epsg": 4326,
        "type": "geographic",
        "explanation": (
            "WGS 84 (EPSG:4326): Sistema geográfico global estándar usado por GPS y GBIF. "
            "Coordenadas en grados decimales o DMS (Latitud, Longitud)."
        ),
    },
    "ETRS89 (EPSG:4258) - Geográficas Lat/Lon (Península/Baleares)": {
        "epsg": 4258,
        "type": "geographic",
        "explanation": (
            "ETRS89 (EPSG:4258): Marco geodésico oficial en Europa, Península Ibérica y Baleares. "
            "Se normaliza a WGS84 (EPSG:4326)."
        ),
    },
    "ED50 (EPSG:4230) - Geográficas Lat/Lon (Cartografía Histórica)": {
        "epsg": 4230,
        "type": "geographic",
        "explanation": (
            "ED50 (EPSG:4230): Datum histórico en mapas topográficos antiguos. "
            "Se reproyecta a WGS84 (EPSG:4326)."
        ),
    },
    "ETRS89 / UTM zona 28N (EPSG:25828) - Canarias": {
        "epsg": 25828,
        "type": "projected",
        "explanation": "ETRS89 / REGCAN95 UTM zona 28N (EPSG:25828) -> WGS84 (EPSG:4326).",
    },
    "ETRS89 / UTM zona 29N (EPSG:25829) - Oeste Península": {
        "epsg": 25829,
        "type": "projected",
        "explanation": "ETRS89 / UTM zona 29N (EPSG:25829) -> WGS84 (EPSG:4326).",
    },
    "ETRS89 / UTM zona 30N (EPSG:25830) - Centro Península": {
        "epsg": 25830,
        "type": "projected",
        "explanation": "ETRS89 / UTM zona 30N (EPSG:25830) -> WGS84 (EPSG:4326).",
    },
    "ETRS89 / UTM zona 31N (EPSG:25831) - Este Península/Baleares": {
        "epsg": 25831,
        "type": "projected",
        "explanation": "ETRS89 / UTM zona 31N (EPSG:25831) -> WGS84 (EPSG:4326).",
    },
    "ED50 / UTM zona 30N (EPSG:23030) - Histórico": {
        "epsg": 23030,
        "type": "projected",
        "explanation": "ED50 / UTM zona 30N (EPSG:23030) -> WGS84 (EPSG:4326).",
    },
    "MGRS (Cuadrícula militar -> Centroide WGS84)": {
        "epsg": 4326,
        "type": "mgrs",
        "explanation": "MGRS -> Centroide en WGS84 e incertidumbre radial c / sqrt(2).",
    },
}

_TRANSFORMER_CACHE = {}


def safe_float(val):
    if val is None:
        return None
    s = str(val).strip().strip("`\"'").replace("\u00a0", " ").replace(",", ".").strip()
    if not s:
        return None
    try:
        num = float(s)
        return num if math.isfinite(num) else None
    except ValueError:
        return None


def valid_lat_lon(lat, lon):
    if lat is None or lon is None:
        return False
    return -90.0 <= lat <= 90.0 and -180.0 <= lon <= 180.0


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
    m = re.match(r"^(28|29|30|31)", str(zone_str).strip().upper())
    if not m:
        return None
    zone_num = int(m.group(1))
    return (23000 + zone_num) if "ED50" in datum_label else (25800 + zone_num)


def dms_to_decimal(dms, is_lat=True):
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
    d = safe_float(deg_val)
    if d is None:
        return None
    sign = -1.0 if d < 0 else 1.0
    d = abs(d)
    m = safe_float(min_val) or 0.0
    s = safe_float(sec_val) or 0.0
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
    return {0: 100000.0, 1: 10000.0, 2: 1000.0, 3: 100.0, 4: 10.0, 5: 1.0}.get(pair_len)


def mgrs_to_latlon_and_uncertainty(mgrs_str):
    if _MGRS_CONVERTER is None or not mgrs_str:
        return None, None, None
    compact = re.sub(r"\s+", "", str(mgrs_str).strip().upper())
    try:
        lat, lon = _MGRS_CONVERTER.toLatLon(compact)
        cell_m = mgrs_cell_size_meters(compact)
        unc_m = round((cell_m / math.sqrt(2.0)), 2) if cell_m else None
        return float(lat), float(lon), unc_m
    except Exception:
        return None, None, None


def haversine_meters(lat1, lon1, lat2, lon2):
    r_earth = 6371008.8
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlambda = math.radians(lon2 - lon1)
    a = math.sin(dphi / 2.0) ** 2 + math.cos(phi1) * math.cos(phi2) * (math.sin(dlambda / 2.0) ** 2)
    return 2.0 * r_earth * math.atan2(math.sqrt(a), math.sqrt(max(0.0, 1.0 - a)))


def polygon_centroid_and_circumcircle_diameter(coords_latlon):
    """Calcula centroide geométrico y diámetro de la circunferencia circunscrita (2 * r_max)."""
    if not coords_latlon or len(coords_latlon) < 3:
        return None, None, None
    pts = list(coords_latlon)
    if pts[0] != pts[-1]:
        pts.append(pts[0])

    area2 = 0.0
    cx_sum = 0.0
    cy_sum = 0.0
    for i in range(len(pts) - 1):
        y0, x0 = pts[i]
        y1, x1 = pts[i + 1]
        cross = (x0 * y1) - (x1 * y0)
        area2 += cross
        cx_sum += (x0 + x1) * cross
        cy_sum += (y0 + y1) * cross

    if abs(area2) > 1e-12:
        centroid_lon = cx_sum / (3.0 * area2)
        centroid_lat = cy_sum / (3.0 * area2)
    else:
        centroid_lat = sum(p[0] for p in pts[:-1]) / len(pts[:-1])
        centroid_lon = sum(p[1] for p in pts[:-1]) / len(pts[:-1])

    max_radius_m = max(haversine_meters(centroid_lat, centroid_lon, lat_v, lon_v) for lat_v, lon_v in pts[:-1])
    return round(centroid_lat, 6), round(centroid_lon, 6), round(2.0 * max_radius_m, 2)


def parse_polygon_coords(poly_text, swap_xy=False):
    if not poly_text:
        return []
    s = str(poly_text).strip()
    if s.startswith("["):
        try:
            raw_list = json.loads(s)
            out = []
            for item in raw_list:
                if isinstance(item, (list, tuple)) and len(item) >= 2:
                    a, b = float(item[0]), float(item[1])
                    out.append((b, a) if swap_xy else (a, b))
            return out
        except Exception:
            pass
    m = re.search(r"POLYGON\s*\(\((.+?)\)\)", s, flags=re.IGNORECASE | re.DOTALL)
    body = m.group(1) if m else s
    pairs = []
    for token in body.split(","):
        nums = re.findall(r"[-+]?\d+(?:[.,]\d+)?", token.replace(",", "."))
        if len(nums) >= 2:
            x_val, y_val = float(nums[0]), float(nums[1])
            if abs(x_val) <= 90 and abs(y_val) > 90:
                lat_v, lon_v = x_val, y_val
            else:
                lat_v, lon_v = (x_val, y_val) if swap_xy else (y_val, x_val)
            pairs.append((lat_v, lon_v))
    return pairs


def build_circle_wkt(lat, lon, radius_m, segments=24):
    if not valid_lat_lon(lat, lon) or radius_m is None or radius_m <= 0:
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
    datum_info = DATUM_CATALOG.get(selected_datum_label, DATUM_CATALOG["WGS84 (EPSG:4326) - Geográficas Lat/Lon"])
    effective_datum = selected_datum_label
    src_epsg = datum_info["epsg"]

    row_epsg = datum_epsg_from_text(row_datum_val)
    if row_epsg is not None:
        src_epsg = row_epsg
        effective_datum = f"{row_datum_val.strip()} (EPSG:{row_epsg})"

    explicit_uncertainty = safe_float(precision_val)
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

    if dms_split is not None:
        verb = f"DMS({dms_split['lat']} | {dms_split['lon']})"
        lat = dms_parts_to_decimal(*dms_split["lat"], is_lat=True)
        lon = dms_parts_to_decimal(*dms_split["lon"], is_lat=False)
        if not valid_lat_lon(lat, lon):
            return make_res(None, None, None, None, verb, effective_datum, explicit_uncertainty, "", "DMS_COLUMNAS_INVALIDO")
        orig_lat, orig_lon = lat, lon
        if src_epsg != 4326 and _PYPROJ_AVAILABLE:
            lon, lat = get_transformer_to_wgs84(src_epsg).transform(lon, lat)
            effective_datum = f"{effective_datum} -> WGS84 (EPSG:4326)"
        wkt = build_circle_wkt(lat, lon, explicit_uncertainty) if generate_wkt else ""
        return make_res(lat, lon, orig_lat, orig_lon, verb, effective_datum, explicit_uncertainty, wkt, "OK")

    x_str = str(coord_x_val).strip() if coord_x_val is not None else ""
    y_str = str(coord_y_val).strip() if coord_y_val is not None else ""
    combined = f"{x_str} {y_str}".strip() if y_str else x_str
    if not combined:
        return make_res(None, None, None, None, "", effective_datum, explicit_uncertainty, "", "VACIA")

    if datum_info["type"] == "mgrs" or re.match(r"^\d{1,2}[C-HJ-NP-X]\s*[A-HJ-NP-Z]{2}\s*\d*$", combined.upper()):
        lat, lon, mgrs_unc = mgrs_to_latlon_and_uncertainty(combined)
        if not valid_lat_lon(lat, lon):
            return make_res(None, None, None, None, combined, effective_datum, explicit_uncertainty, "", "MGRS_NO_CONVERTIDO")
        unc = explicit_uncertainty if explicit_uncertainty is not None else mgrs_unc
        wkt = build_circle_wkt(lat, lon, unc) if generate_wkt else ""
        return make_res(lat, lon, None, None, combined, "WGS84 (EPSG:4326) [desde MGRS]", unc, wkt, "OK")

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
        if not valid_lat_lon(lat, lon):
            return make_res(None, None, None, None, combined, effective_datum, explicit_uncertainty, "", "DMS_FUERA_DE_RANGO")
        orig_lat, orig_lon = lat, lon
        if src_epsg != 4326 and _PYPROJ_AVAILABLE:
            lon, lat = get_transformer_to_wgs84(src_epsg).transform(lon, lat)
            effective_datum = f"{effective_datum} -> WGS84 (EPSG:4326)"
        wkt = build_circle_wkt(lat, lon, explicit_uncertainty) if generate_wkt else ""
        return make_res(lat, lon, orig_lat, orig_lon, combined, effective_datum, explicit_uncertainty, wkt, "OK")

    if y_str:
        val_a = safe_float(x_str)
        val_b = safe_float(y_str)
    else:
        cleaned = re.sub(r"lat\s*:|long?\s*:", " ", combined, flags=re.IGNORECASE)
        nums = re.findall(r"[-+]?\d+(?:[.,]\d+)?", cleaned)
        if len(nums) < 2:
            return make_res(None, None, None, None, combined, effective_datum, explicit_uncertainty, "", "FORMATO_NO_RECONOCIDO")
        val_a = safe_float(nums[0])
        val_b = safe_float(nums[1])

    if val_a is None or val_b is None:
        return make_res(None, None, None, None, combined, effective_datum, explicit_uncertainty, "", "VALOR_NO_NUMERICO")

    zone_epsg = utm_epsg_from_zone(zone_val, effective_datum)
    is_projected = datum_info["type"] == "projected" or zone_epsg is not None or abs(val_a) > 180.0 or abs(val_b) > 180.0

    orig_lat, orig_lon = None, None
    if is_projected:
        proj_epsg = zone_epsg if zone_epsg is not None else (src_epsg if src_epsg not in (4326, 4258, 4230) else 25830)
        easting, northing = (val_b, val_a) if swap_xy else (val_a, val_b)
        if _PYPROJ_AVAILABLE:
            lon, lat = get_transformer_to_wgs84(proj_epsg).transform(easting, northing)
            effective_datum = f"EPSG:{proj_epsg} -> WGS84 (EPSG:4326)"
        else:
            zone_num = proj_epsg % 100
            lat, lon = utm_to_latlon_fallback(easting, northing, zone_num, northern=True)
            effective_datum = f"UTM {zone_num}N (respaldo) -> WGS84 (EPSG:4326)"
    else:
        lat, lon = (val_b, val_a) if swap_xy else (val_a, val_b)
        orig_lat, orig_lon = lat, lon
        if src_epsg != 4326 and _PYPROJ_AVAILABLE:
            lon, lat = get_transformer_to_wgs84(src_epsg).transform(lon, lat)
            effective_datum = f"{effective_datum} -> WGS84 (EPSG:4326)"

    if not valid_lat_lon(lat, lon):
        return make_res(None, None, None, None, combined, effective_datum, explicit_uncertainty, "", "COORD_FUERA_DE_RANGO")

    wkt = build_circle_wkt(lat, lon, explicit_uncertainty) if generate_wkt else ""
    return make_res(lat, lon, orig_lat, orig_lon, combined, effective_datum, explicit_uncertainty, wkt, "OK")