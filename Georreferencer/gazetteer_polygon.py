# -*- coding: utf-8 -*-
"""
Módulo 3: Jerarquía Darwin Core (de lo concreto a lo genérico), detección de
localidad genérica / etiqueta de gacetero, consulta de polígonos y restricción.
"""

import json
import os
import math
import os
import re
import tempfile
import time
import threading
import urllib.error
import urllib.parse
import urllib.request

from dwc_terms import DWC_HIERARCHY_KEYS
from geo_conversion import (
    haversine_meters,
    parse_polygon_coords,
    polygon_centroid_and_circumcircle_diameter,
    safe_float,
)

_GENERIC_ONLY_PATTERNS = [
    r"^(sierra|serra|cordillera|macizo|monte|pico|peña|pena|cerro|valle|cañón|canon|barranco|arroyo|rio|río|embalse|laguna|parque\s+natural|parque\s+nacional|reserva|comarca|provincia|municipio|término|termino|isla|archipiélago|archipielago|región|region|zona|costa|litoral|golfo|bahía|bahia|mar|océano|oceano)\b",
    r"\b(alrededores|cerca\s+de|proximidades|inmediaciones|zona\s+de|término\s+de|termino\s+de|provincia\s+de|comarca\s+de)\b",
]

_SPECIFIC_MODIFIER_PATTERNS = [
    r"\b\d+(?:[.,]\d+)?\s*(?:km|m|metros|kilómetros|kilometros)\b",
    r"\b(?:al\s+)?(?:n|s|e|o|w|ne|no|nw|se|so|sw|norte|sur|este|oeste|noroeste|noreste|sureste|suroeste)\s+(?:de|del)\b",
    r"\b\d{2,4}\s*(?:m\.?\s*s\.?\s*n\.?\s*m\.?|msnm|m\s+alt)\b",
    r"\b(?:cumbre|collado|puerto|fuente|manantial|cueva|sima|puente|molino|ermita|cortijo|finca|kilómetro|km\s*\d|ladera|umbría|solana)\b",
]

_POLYGON_CACHE_FILE = os.path.join(tempfile.gettempdir(), "gbif_dwc_polygon_cache.json")
_POLYGON_CACHE = {}
_LAST_NETWORK_ERROR = ""
_LAST_REQUEST_TS = 0.0
_CACHE_LOCK = threading.RLock()
_NOMINATIM_LOCK = threading.Lock()


def _load_cache():
    global _POLYGON_CACHE
    with _CACHE_LOCK:
        if _POLYGON_CACHE:
            return _POLYGON_CACHE
        try:
            if os.path.exists(_POLYGON_CACHE_FILE):
                with open(_POLYGON_CACHE_FILE, "r", encoding="utf-8") as fh:
                    _POLYGON_CACHE = json.load(fh)
        except Exception:
            _POLYGON_CACHE = {}
        return _POLYGON_CACHE


def _save_cache():
    try:
        with _CACHE_LOCK:
            with open(_POLYGON_CACHE_FILE, "w", encoding="utf-8") as fh:
                json.dump(_POLYGON_CACHE, fh, ensure_ascii=False)
    except Exception:
        pass


def classify_locality_genericity(locality_text, location_remarks=""):
    txt = f"{locality_text or ''} {location_remarks or ''}".strip()
    if not txt:
        return "EMPTY", {}
    low = txt.lower().strip()
    modifiers = {}

    m_dist = re.search(r"(\d+(?:[.,]\d+)?)\s*(km|kilómetros|kilometros|m|metros)\b", low)
    if m_dist:
        val = float(m_dist.group(1).replace(",", "."))
        modifiers["distance_m"] = val * 1000.0 if m_dist.group(2).startswith("k") else val

    m_bearing = re.search(r"\b(noroeste|noreste|sureste|suroeste|norte|sur|este|oeste|nw|ne|se|sw|no|so)\b", low)
    if m_bearing:
        b_map = {
            "norte": 0.0, "n": 0.0, "noreste": 45.0, "ne": 45.0,
            "este": 90.0, "e": 90.0, "sureste": 135.0, "se": 135.0,
            "sur": 180.0, "s": 180.0, "suroeste": 225.0, "so": 225.0, "sw": 225.0,
            "oeste": 270.0, "o": 270.0, "w": 270.0,
            "noroeste": 315.0, "no": 315.0, "nw": 315.0,
        }
        modifiers["bearing_deg"] = b_map.get(m_bearing.group(1))

    m_alt = re.search(r"(\d{2,4})\s*(?:m\.?\s*s\.?\s*n\.?\s*m\.?|msnm|metros\s+de\s+altitud|m\s+alt)", low)
    if m_alt:
        modifiers["elevation_m"] = float(m_alt.group(1))

    has_specific = any(re.search(p, low) for p in _SPECIFIC_MODIFIER_PATTERNS)
    # La brevedad no implica genericidad: Tamón, Tanes o Noreña son topónimos específicos.
    is_generic_name = any(re.search(p, low) for p in _GENERIC_ONLY_PATTERNS)

    if has_specific and (is_generic_name or modifiers):
        return "GENERIC_RESTRICTED", modifiers
    if is_generic_name and not has_specific:
        return "GENERIC_PURE", modifiers
    return "SPECIFIC", modifiers


def is_gazetteer_label_coordinate(lat, lon, gazetteer_points=None, tolerance_m=75.0):
    if lat is None or lon is None or not gazetteer_points:
        return None
    for gp in gazetteer_points:
        glat = gp.get("lat") if isinstance(gp, dict) else gp[0]
        glon = gp.get("lon") if isinstance(gp, dict) else gp[1]
        if glat is None or glon is None:
            continue
        dist = haversine_meters(lat, lon, glat, glon)
        if dist <= tolerance_m:
            return {
                "matched": True,
                "distance_m": round(dist, 2),
                "source": gp.get("source", "Gacetero") if isinstance(gp, dict) else "Gacetero",
                "name": gp.get("name", "") if isinstance(gp, dict) else "",
                "label_lat": glat,
                "label_lon": glon,
            }
    return None


def _fetch_getty_tgn_point(query_name, timeout=6):
    """Busca una coordenada puntual en Getty TGN mediante su endpoint SPARQL."""
    safe_name = str(query_name).replace("\\", "\\\\").replace('"', '\\"')
    sparql = f'''PREFIX skos: <http://www.w3.org/2004/02/skos/core#>
PREFIX foaf: <http://xmlns.com/foaf/0.1/>
PREFIX wgs: <http://www.w3.org/2003/01/geo/wgs84_pos#>
PREFIX tgn: <http://vocab.getty.edu/tgn/>
SELECT ?subject ?label ?lat ?long WHERE {{
  ?subject a skos:Concept ; skos:inScheme tgn: ; skos:prefLabel ?label ; foaf:focus ?place .
  ?place wgs:lat ?lat ; wgs:long ?long .
  FILTER(LCASE(STR(?label)) = LCASE("{safe_name}"))
}} LIMIT 3'''
    url = "https://vocab.getty.edu/sparql.json?" + urllib.parse.urlencode({"query": sparql})
    req = urllib.request.Request(url, headers={"Accept": "application/sparql-results+json", "User-Agent": os.environ.get("GBIF_GEOCODER_USER_AGENT", "ConversorGBIF-DWC/4.0")})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        payload = json.loads(resp.read().decode("utf-8"))
    bindings = payload.get("results", {}).get("bindings", [])
    if not bindings:
        return None
    item = bindings[0]
    lat = safe_float(item.get("lat", {}).get("value"))
    lon = safe_float(item.get("long", {}).get("value"))
    if lat is None or lon is None:
        return None
    return {"coords": [], "label_lat": lat, "label_lon": lon,
            "source": "Getty TGN", "display_name": item.get("label", {}).get("value", ""),
            "tgn_uri": item.get("subject", {}).get("value", "")}


def fetch_polygon_for_place(query_name, context_parts=None, timeout=6, local_gazetteer=None):
    global _LAST_NETWORK_ERROR, _LAST_REQUEST_TS

    if not query_name or not str(query_name).strip():
        return None
    clean_name = str(query_name).strip()
    ctx_list = [str(x).strip() for x in (context_parts or []) if x and str(x).strip()]
    full_query = ", ".join([clean_name] + ctx_list)

    if isinstance(local_gazetteer, dict):
        for candidate_key in (full_query.lower(), clean_name.lower()):
            if candidate_key in local_gazetteer:
                entry = local_gazetteer[candidate_key]
                coords = entry.get("coords", []) if isinstance(entry, dict) else entry
                return {
                    "coords": [tuple(pt) for pt in coords] if coords else [],
                    "label_lat": entry.get("label_lat") if isinstance(entry, dict) else None,
                    "label_lon": entry.get("label_lon") if isinstance(entry, dict) else None,
                    "source": entry.get("source", "GaceteroLocal") if isinstance(entry, dict) else "GaceteroLocal",
                }

    # Adaptador de nomenclátores locales normalizados (por ejemplo, descarga
    # IGN/CNIG convertida a CSV UTF-8 con name,lat,lon,polygon_wkt,source).
    local_csv = os.environ.get("GBIF_LOCAL_GAZETTEER_CSV", "").strip()
    if local_csv and os.path.isfile(local_csv):
        try:
            import csv
            from geo_conversion import parse_polygon_coords
            norm = lambda value: re.sub(r"\s+", " ", str(value or "").casefold()).strip()
            with open(local_csv, encoding="utf-8-sig", newline="") as fh:
                matches = [entry for entry in csv.DictReader(fh) if norm(entry.get("name")) == norm(clean_name)]
            context_norm = [norm(part) for part in ctx_list]
            scored = []
            for entry in matches:
                admin_values = [norm(entry.get(k)) for k in ("municipality", "county", "stateProvince", "province", "country") if entry.get(k)]
                score = sum(1 for value in admin_values if any(value == ctx or value in ctx or ctx in value for ctx in context_norm))
                scored.append((score, entry))
            if scored:
                best_score = max(score for score, _ in scored)
                best = [entry for score, entry in scored if score == best_score]
                # Si el topónimo se repite y el contexto no permite distinguirlo,
                # no se elige arbitrariamente.
                if len(best) == 1 and (len(matches) == 1 or best_score > 0):
                    entry = best[0]
                    coords = parse_polygon_coords(entry.get("polygon_wkt", ""))
                    return {"coords": coords, "label_lat": safe_float(entry.get("lat")),
                            "label_lon": safe_float(entry.get("lon")),
                            "source": entry.get("source") or "Gacetero local (CSV)"}
        except Exception as exc:
            _LAST_NETWORK_ERROR = f"Gacetero local: {exc}"

    cache = _load_cache()
    key = full_query.lower()
    point_fallback = None
    with _CACHE_LOCK:
        cached = cache.get(key)
    if cached is not None:
        if cached and cached.get("coords"):
            return {
                "coords": [tuple(pt) for pt in cached.get("coords", [])],
                "label_lat": cached.get("label_lat"),
                "label_lon": cached.get("label_lon"),
                "source": cached.get("source", "Cache"),
            }
        if cached and cached.get("label_lat") is not None:
            point_fallback = cached
        # Una caché negativa antigua no impide probar un proveedor alternativo.

    # Fuentes de autoridad de puntos: se consultan antes que OSM, pero no
    # impiden que OSM aporte un polígono más útil.
    geonames_user = os.environ.get("GEONAMES_USERNAME", "").strip()
    if geonames_user:
        try:
            params = urllib.parse.urlencode({"q": full_query, "maxRows": "1", "username": geonames_user, "style": "FULL"})
            req = urllib.request.Request("https://api.geonames.org/searchJSON?" + params,
                headers={"User-Agent": os.environ.get("GBIF_GEOCODER_USER_AGENT", "ConversorGBIF-DWC/4.0")})
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                payload = json.loads(resp.read().decode("utf-8"))
            ge = (payload.get("geonames") or [None])[0]
            if ge and safe_float(ge.get("lat")) is not None and safe_float(ge.get("lng")) is not None:
                point_fallback = {"coords": [], "label_lat": safe_float(ge.get("lat")),
                    "label_lon": safe_float(ge.get("lng")), "source": "GeoNames",
                    "display_name": ge.get("name", ""), "geoname_id": ge.get("geonameId", "")}
        except Exception as exc:
            _LAST_NETWORK_ERROR = f"GeoNames: {exc}"

    if os.environ.get("GBIF_ENABLE_GETTY_TGN", "0").strip().lower() in ("1", "true", "yes") and point_fallback is None:
        try:
            point_fallback = _fetch_getty_tgn_point(clean_name, timeout=timeout)
        except Exception as exc:
            _LAST_NETWORK_ERROR = f"Getty TGN: {exc}"

    try:
        # La búsqueda por registros usa varios hilos, pero el servicio público
        # Nominatim exige como máximo una petición por segundo. Serializamos
        # exclusivamente esta llamada; GeoNames, conversiones y cálculos sí
        # pueden ejecutarse concurrentemente.
        with _NOMINATIM_LOCK:
            elapsed = time.time() - _LAST_REQUEST_TS
            if elapsed < 1.05:
                time.sleep(1.05 - elapsed)
            params = urllib.parse.urlencode({"q": full_query, "format": "jsonv2", "polygon_geojson": "1", "limit": "5"})
            url = f"https://nominatim.openstreetmap.org/search?{params}"
            req = urllib.request.Request(url, headers={
                "User-Agent": os.environ.get("GBIF_GEOCODER_USER_AGENT", "ConversorGBIF-DWC/4.0"),
                "Accept": "application/json",
            })
            _LAST_REQUEST_TS = time.time()
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                data = json.loads(resp.read().decode("utf-8"))

        _LAST_NETWORK_ERROR = ""
        if not data:
            data = []

        for top in data:
            gj = top.get("geojson") or {}
            gtype = gj.get("type", "")
            raw_coords = gj.get("coordinates")
            ring_lonlat = []
            if gtype == "Polygon" and raw_coords:
                ring_lonlat = raw_coords[0]
            elif gtype == "MultiPolygon" and raw_coords:
                ring_lonlat = max((p[0] for p in raw_coords if p and p[0]), key=len, default=[])
            coords_latlon = [(float(pair[1]), float(pair[0])) for pair in ring_lonlat if len(pair) >= 2]
            if len(coords_latlon) >= 3:
                res = {
                    "coords": coords_latlon,
                    "label_lat": safe_float(top.get("lat")),
                    "label_lon": safe_float(top.get("lon")),
                    "source": "Nominatim/OSM",
                    "display_name": top.get("display_name", ""),
                    "osm_type": top.get("osm_type", ""),
                    "osm_id": top.get("osm_id", ""),
                }
                with _CACHE_LOCK:
                    cache[key] = res
                _save_cache()
                return res
    except urllib.error.HTTPError as exc:
        _LAST_NETWORK_ERROR = f"HTTP {exc.code} al consultar gacetero"
    except Exception as exc:
        _LAST_NETWORK_ERROR = f"Error de red gacetero: {exc}"

    if point_fallback:
        with _CACHE_LOCK:
            cache[key] = point_fallback
        _save_cache()
        return point_fallback
    return None


def restrict_polygon_by_modifiers(coords_latlon, modifiers):
    if not coords_latlon or len(coords_latlon) < 3 or not modifiers:
        return coords_latlon, []
    clat, clon, _ = polygon_centroid_and_circumcircle_diameter(coords_latlon)
    if clat is None or clon is None:
        return coords_latlon, []

    notes = []
    filtered = list(coords_latlon)
    dist_target = modifiers.get("distance_m")
    bearing_target = modifiers.get("bearing_deg")

    if dist_target is not None or bearing_target is not None:
        candidates = []
        for lat_v, lon_v in coords_latlon:
            d = haversine_meters(clat, clon, lat_v, lon_v)
            dy = math.radians(lat_v - clat) * 6371008.8
            dx = math.radians(lon_v - clon) * 6371008.8 * math.cos(math.radians(clat))
            ang_deg = (math.degrees(math.atan2(dx, dy)) + 360.0) % 360.0

            ok_dist = (abs(d - dist_target) <= max(dist_target * 0.35, 500.0)) if dist_target is not None else True
            ok_bearing = (abs((ang_deg - bearing_target + 180.0) % 360.0 - 180.0) <= 45.0) if bearing_target is not None else True
            if ok_dist and ok_bearing:
                candidates.append((lat_v, lon_v))

        if len(candidates) >= 3:
            filtered = candidates
            notes.append(f"Polígono restringido por rumbo/distancia ({len(candidates)} vértices).")
        elif dist_target is not None and bearing_target is not None:
            r_rad = dist_target / 6371008.8
            b_rad = math.radians(bearing_target)
            lat1, lon1 = math.radians(clat), math.radians(clon)
            lat2 = math.asin(math.sin(lat1) * math.cos(r_rad) + math.cos(lat1) * math.sin(r_rad) * math.cos(b_rad))
            lon2 = lon1 + math.atan2(
                math.sin(b_rad) * math.sin(r_rad) * math.cos(lat1),
                math.cos(r_rad) - math.sin(lat1) * math.sin(lat2),
            )
            plat, plon = math.degrees(lat2), math.degrees(lon2)
            d_lat = max(dist_target * 0.25, 250.0) / 111320.0
            d_lon = max(dist_target * 0.25, 250.0) / (111320.0 * max(math.cos(lat2), 1e-6))
            filtered = [
                (plat - d_lat, plon - d_lon), (plat - d_lat, plon + d_lon),
                (plat + d_lat, plon + d_lon), (plat + d_lat, plon - d_lon),
            ]
            notes.append(f"Área restringida a {dist_target:.0f} m rumbo {bearing_target:.0f}° desde centroide.")

    if "elevation_m" in modifiers:
        notes.append(f"Referencia altitudinal: {modifiers['elevation_m']:.0f} m.")
    if "depth_range" in modifiers:
        notes.append(f"Rango batimétrico: {modifiers['depth_range']}.")
    return filtered, notes


def _polygon_to_wkt(coords_latlon):
    if not coords_latlon or len(coords_latlon) < 3:
        return ""
    pts = list(coords_latlon)
    if pts[0] != pts[-1]:
        pts.append(pts[0])
    return "POLYGON ((" + ", ".join(f"{lon:.8f} {lat:.8f}" for lat, lon in pts) + "))"


def _polygon_area_m2(coords_latlon):
    """Área aproximada en m² mediante proyección equirectangular local."""
    if not coords_latlon or len(coords_latlon) < 3:
        return ""
    lat0 = math.radians(sum(p[0] for p in coords_latlon) / len(coords_latlon))
    pts = [(math.radians(lon) * 6371008.8 * math.cos(lat0), math.radians(lat) * 6371008.8) for lat, lon in coords_latlon]
    area2 = 0.0
    for i, (x0, y0) in enumerate(pts):
        x1, y1 = pts[(i + 1) % len(pts)]
        area2 += x0 * y1 - x1 * y0
    return round(abs(area2) / 2.0, 2)


def resolve_dwc_hierarchy_and_uncertainty(
    dwc_fields,
    base_lat,
    base_lon,
    base_uncertainty,
    gazetteer_points=None,
    polygon_provider=None,
    swap_xy=False,
    allow_country_fallback=False,
):
    provider = polygon_provider or fetch_polygon_for_place
    locality_val = (dwc_fields.get("locality") or dwc_fields.get("verbatimLocality") or "").strip()
    remarks_val = (dwc_fields.get("locationRemarks") or "").strip()
    loc_mode, modifiers = classify_locality_genericity(locality_val, remarks_val)

    min_elev = safe_float(dwc_fields.get("minimumElevationInMeters"))
    max_elev = safe_float(dwc_fields.get("maximumElevationInMeters"))
    verb_elev = (dwc_fields.get("verbatimElevation") or "").strip()
    if min_elev is not None or max_elev is not None:
        modifiers["elevation_m"] = ((min_elev + max_elev) / 2.0) if (min_elev is not None and max_elev is not None) else (min_elev if min_elev is not None else max_elev)
        if loc_mode == "GENERIC_PURE":
            loc_mode = "GENERIC_RESTRICTED"
    elif verb_elev:
        m_ve = re.search(r"(\d{1,4})", verb_elev)
        if m_ve:
            modifiers["elevation_m"] = float(m_ve.group(1))
            if loc_mode == "GENERIC_PURE":
                loc_mode = "GENERIC_RESTRICTED"

    min_depth = safe_float(dwc_fields.get("minimumDepthInMeters"))
    max_depth = safe_float(dwc_fields.get("maximumDepthInMeters"))
    if min_depth is not None or max_depth is not None:
        modifiers["depth_range"] = (min_depth, max_depth)
        if loc_mode == "GENERIC_PURE":
            loc_mode = "GENERIC_RESTRICTED"

    existing_wkt = (dwc_fields.get("footprintWKT") or "").strip()
    if existing_wkt and (base_lat is None or base_lon is None or loc_mode in ("EMPTY", "GENERIC_PURE", "GENERIC_RESTRICTED")):
        wkt_poly = parse_polygon_coords(existing_wkt, swap_xy=swap_xy)
        if len(wkt_poly) >= 3:
            wkt_work, wkt_notes = restrict_polygon_by_modifiers(wkt_poly, modifiers) if loc_mode == "GENERIC_RESTRICTED" else (wkt_poly, [])
            clat, clon, diam_m = polygon_centroid_and_circumcircle_diameter(wkt_work)
            if clat is not None and clon is not None:
                return {
                    "lat": clat,
                    "lon": clon,
                    "uncertainty_m": (diam_m / 2.0) if diam_m is not None else base_uncertainty,
                    "polygon": wkt_work,
                    "label_point": (base_lat, base_lon) if (base_lat is not None and base_lon is not None) else None,
                    "protocol": "Centroide y diámetro circunscrito desde footprintWKT existente",
                    "sources": "footprintWKT (Darwin Core)",
                    "remarks": " ".join([f"Diámetro circunscrito={diam_m} m."] + wkt_notes),
                }

    label_match = is_gazetteer_label_coordinate(base_lat, base_lon, gazetteer_points=gazetteer_points)

    # Secuencia exclusivamente geográfica. Las observaciones, elevaciones y
    # profundidades no se concatenan a la consulta del topónimo.
    geographic_keys = [
        "verbatimLocality", "locality", "municipality", "county", "stateProvince",
        "island", "islandGroup", "waterBody", "higherGeography",
        "country", "countryCode", "continent",
    ]
    ordered_levels = [k for k in geographic_keys if str(dwc_fields.get(k) or "").strip()]
    search_levels = ordered_levels if allow_country_fallback else [
        k for k in ordered_levels if k not in ("country", "countryCode", "continent")
    ]
    # El nombre literal puede contener más contexto; locality se prueba también
    # como alternativa independiente y los siguientes niveles sirven de contexto.
    chosen_poly = []
    chosen_level = None
    chosen_name = ""
    chosen_label_pt = None
    chosen_source = ""
    tried_levels = []
    point_fallback = None

    for idx, lvl in enumerate(search_levels):
        if lvl == "locationRemarks" and loc_mode == "EMPTY":
            continue
        candidate_name = dwc_fields[lvl].strip()
        tried_levels.append(f"{lvl}='{candidate_name}'")
        context_vals = [str(dwc_fields[k]).strip() for k in ordered_levels[idx + 1:] if str(dwc_fields.get(k) or "").strip()]
        # Si se prueba un nivel administrativo, no añadir niveles más generales
        # duplicados o ajenos a la jerarquía que ya identifica el topónimo.
        poly_info = provider(candidate_name, context_parts=context_vals)
        if poly_info and poly_info.get("label_lat") is not None and poly_info.get("label_lon") is not None and point_fallback is None:
            point_fallback = (poly_info, lvl, candidate_name)
        if poly_info and len(poly_info.get("coords", [])) >= 3:
            chosen_poly = poly_info["coords"]
            chosen_level = lvl
            chosen_name = candidate_name
            chosen_source = poly_info.get("source", "")
            if poly_info.get("label_lat") is not None and poly_info.get("label_lon") is not None:
                chosen_label_pt = (poly_info["label_lat"], poly_info["label_lon"])
            break

    if chosen_poly:
        working_poly, mod_notes = restrict_polygon_by_modifiers(chosen_poly, modifiers) if loc_mode == "GENERIC_RESTRICTED" else (chosen_poly, [])
        clat, clon, diam_m = polygon_centroid_and_circumcircle_diameter(working_poly)
        if clat is not None and clon is not None:
            remark_items = [f"Nivel DwC aplicado: {chosen_level}='{chosen_name}' ({chosen_source})."]
            if label_match:
                remark_items.append(f"Coordenada original coincide a {label_match['distance_m']} m con etiqueta de gacetero; centroide guardado por separado.")
            elif base_lat is None or base_lon is None:
                remark_items.append("Sin coordenada inicial: calculado centroide del polígono.")
            else:
                remark_items.append("Centroide del polígono calculado como referencia auxiliar; no sustituye coordenadas originales.")
            if diam_m is not None:
                remark_items.append(f"Radio máximo desde centroide hasta vértices: {diam_m / 2.0:.2f} m.")
            remark_items.extend(mod_notes)

            proto = "Polígono restringido (centroide + diámetro circunscrito)" if mod_notes else "Polígono gacetero/jerarquía DwC (centroide + diámetro circunscrito)"
            return {
                "lat": clat,
                "lon": clon,
                "uncertainty_m": (diam_m / 2.0) if diam_m is not None else base_uncertainty,
                "polygon": working_poly,
                "label_point": chosen_label_pt or ((base_lat, base_lon) if label_match else None),
                "protocol": proto,
                "sources": chosen_source or dwc_fields.get("georeferenceSources") or "Gacetero/OSM",
                "remarks": " ".join(remark_items),
                "polygon_wkt": _polygon_to_wkt(working_poly),
                "polygon_area_m2": _polygon_area_m2(working_poly),
                "match_level": chosen_level,
                "match_name": chosen_name,
            }

    if point_fallback:
        point_info, point_level, point_name = point_fallback
        return {
            "lat": point_info["label_lat"], "lon": point_info["label_lon"],
            "uncertainty_m": base_uncertainty, "polygon": [], "label_point": (point_info["label_lat"], point_info["label_lon"]),
            "protocol": "Punto de gacetero (sin polígono disponible)",
            "sources": point_info.get("source", "GeoNames"),
            "remarks": f"Coincidencia puntual {point_name} en {point_level}; no se ha obtenido polígono ni radio de cobertura.",
            "polygon_wkt": "", "polygon_area_m2": "", "match_level": point_level, "match_name": point_name,
        }

    if label_match and base_uncertainty is None:
        return {
            "lat": base_lat,
            "lon": base_lon,
            "uncertainty_m": 5000.0,
            "polygon": [],
            "label_point": (base_lat, base_lon),
            "protocol": "Etiqueta de gacetero detectada (sin polígono disponible)",
            "sources": label_match["source"],
            "remarks": f"Coincidencia con etiqueta ({label_match['source']}) a {label_match['distance_m']} m.",
        }

    err_detail = f" [{_LAST_NETWORK_ERROR}]" if _LAST_NETWORK_ERROR else ""
    tried_txt = f" Estratificados probados: {', '.join(tried_levels)}." if tried_levels else ""
    return {
        "lat": base_lat,
        "lon": base_lon,
        "uncertainty_m": base_uncertainty,
        "polygon": [],
        "label_point": None,
        "protocol": "Conversión directa estándar (WGS84)" if (base_lat is not None and base_lon is not None) else "Sin polígono / sin coordenada válida",
        "sources": dwc_fields.get("georeferenceSources") or "",
        "remarks": f"Modo localidad={loc_mode}; sin polígono adicional.{tried_txt}{err_detail}".strip(),
    }