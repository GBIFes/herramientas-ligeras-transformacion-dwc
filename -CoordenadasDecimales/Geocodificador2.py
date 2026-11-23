"""
Autoría y referencias:
- Estándar Darwin Core (DwC) y pruebas de calidad de datos de biodiversidad:
  TDWG Biodiversity Data Quality (https://github.com/tdwg/bdq) y Darwin Core Terms.
- Método Punto-Radio (Point-Radius) para cálculo de incertidumbre espacial:
  Wieczorek, J., Guo, Q., & Hijmans, R. J. (2004). The point-radius method for
  georeferencing locality descriptions and calculating associated uncertainty.
  International Journal of Geographical Information Science, 18(8), 745-767.
- Patrones de acceso a GeoNames en Python:
  Documentación oficial de GeoNames Web Services (https://www.geonames.org/export/web-services.html)
  y ejemplos comunitarios en GitHub (ej. gist e1541d15699c4d2d8c98).
- Inspiración en herramientas open-source de incertidumbre DwC en GitHub:
  rtdeb/GeoPick (https://github.com/rtdeb/GeoPick).
- Nomenclátor Geográfico Básico de España (IGN) / API-Features IGN / CNIG:
  https://api-features.ign.es/
  https://www.ign.es/web/ign/portal/ngbe
  https://centrodedescargas.cnig.es

Propósito:
  Interfaz gráfica multihilo en Tkinter sobre el geolocalizador Darwin Core con
  método Punto-Radio. Analiza la codificación del archivo de entrada y la
  convierte a codificación de Windows (cp1252) antes de procesar; no reconsulta
  gaceteros para registros que ya tienen coordenadas, sino que usa sus
  coordenadas como referencia para comparar y apoyar registros con localidad
  compartida (aunque difiera en precisión textual); empieza explícitamente por
  `locality` y sube de forma ascendente hasta `country`; solicita descargar el
  ZIP de Access del CNIG, pide el archivo bajado (por defecto en Descargas),
  lo extrae sin preguntar en Descargas, usa el CSV y descarta el resto
  colocando su ruta en el formulario; busca en el CSV del CNIG por coincidencia
  de palabras (dando peso a palabras específicas y provincia/otros campos) y
  agrupa coincidencias parciales que apuntan al mismo lugar; consulta la
  API-Features del IGN (api-features.ign.es) y nomenclátor local del CNIG;
  lanza cada gacetero en su propio hilo para valorar soluciones por menor
  error; visualiza en tiempo real la búsqueda activa, el progreso y el
  resultado encontrado; y guarda siempre en UTF-8, separado por ';', con '.'
  decimal y '"' de texto.
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
import csv
import io
import json
import math
import os
import re
import threading
import time
import tkinter as tk
from tkinter import filedialog, messagebox, scrolledtext, ttk
import unicodedata
from typing import Any, Callable, Dict, List, Optional, Tuple
import webbrowser
import zipfile

import pandas as pd
import requests


DWC_TARGET_COLUMNS = [
    "decimalLatitude",
    "decimalLongitude",
    "geodeticDatum",
    "coordinateUncertaintyInMeters",
    "georeferenceSources",
    "georeferenceRemarks",
]

WINDOWS_ENCODING = "cp1252"

CONTINENTS = [
    "(No forzar / usar columna)",
    "África",
    "América del Norte",
    "América del Sur",
    "América Central y el Caribe",
    "Antártida",
    "Asia",
    "Europa",
    "Oceanía",
]

COUNTRY_SCHEMES: Dict[str, List[str]] = {
    "Estándar Darwin Core": [
        "locality",
        "verbatimLocality",
        "municipality",
        "county",
        "stateProvince",
        "country",
        "continent",
    ],
    "España (Parroquia / Municipio / Partido Judicial / Provincia / CCAA)": [
        "locality",
        "verbatimLocality",
        "parroquia",
        "municipio",
        "municipality",
        "partido_judicial",
        "partido judicial",
        "comarca",
        "county",
        "provincia",
        "province",
        "region",
        "ccaa",
        "comunidad_autonoma",
        "stateProvince",
        "country",
        "continent",
    ],
    "Latinoamérica (Localidad / Municipio / Provincia / Departamento o Región)": [
        "locality",
        "verbatimLocality",
        "parroquia",
        "corregimiento",
        "vereda",
        "municipio",
        "municipality",
        "canton",
        "provincia",
        "county",
        "departamento",
        "region",
        "estado",
        "stateProvince",
        "country",
        "continent",
    ],
    "Personalizado": [],
}

_ASCENDING_TERRITORIAL_RANK: Dict[str, int] = {
    "locality": 0,
    "verbatimlocality": 1,
    "parroquia": 2,
    "vereda": 2,
    "corregimiento": 2,
    "municipality": 3,
    "municipio": 3,
    "canton": 3,
    "county": 4,
    "comarca": 4,
    "partido_judicial": 4,
    "partido judicial": 4,
    "stateprovince": 5,
    "provincia": 5,
    "province": 5,
    "departamento": 5,
    "region": 5,
    "estado": 5,
    "ccaa": 6,
    "comunidad_autonoma": 6,
    "country": 7,
    "pais": 7,
    "país": 7,
    "countrycode": 7,
    "continent": 8,
    "continente": 8,
}

GAZETTEER_MODES = [
    "todos (API-Features IGN + CNIG Local + Open-Meteo + GeoNames + Nominatim + Wikidata)",
    "API-Features IGN + CNIG Local",
    "solo API-Features IGN",
    "solo CNIG Local",
    "solo Open-Meteo (rápido, sin clave)",
    "GeoNames + Nominatim",
    "solo GeoNames",
    "solo Nominatim",
    "solo Wikidata",
]

CNIG_DOWNLOAD_PORTAL_URL = "https://centrodedescargas.cnig.es/CentroDescargas/home"

_SPANISH_PROVINCES_NORM = {
    "alava",
    "araba",
    "albacete",
    "alicante",
    "alacant",
    "almeria",
    "asturias",
    "avila",
    "badajoz",
    "barcelona",
    "burgos",
    "caceres",
    "cadiz",
    "cantabria",
    "castellon",
    "castello",
    "ciudad real",
    "cordoba",
    "cuenca",
    "girona",
    "gerona",
    "granada",
    "guadalajara",
    "guipuzcoa",
    "gipuzkoa",
    "huelva",
    "huesca",
    "illes balears",
    "islas baleares",
    "jaen",
    "la coruna",
    "a coruna",
    "la rioja",
    "las palmas",
    "leon",
    "lleida",
    "lerida",
    "lugo",
    "madrid",
    "malaga",
    "murcia",
    "navarra",
    "ourense",
    "orense",
    "palencia",
    "pontevedra",
    "salamanca",
    "santa cruz de tenerife",
    "segovia",
    "sevilla",
    "soria",
    "tarragona",
    "teruel",
    "toledo",
    "valencia",
    "valladolid",
    "vizcaya",
    "bizkaia",
    "zamora",
    "zaragoza",
    "ceuta",
    "melilla",
}

_GENERIC_TOPO_WORDS = {
    "rio",
    "río",
    "lago",
    "laguna",
    "embalse",
    "arroyo",
    "reguero",
    "fuente",
    "manantial",
    "valle",
    "sierra",
    "monte",
    "montes",
    "pico",
    "pena",
    "peña",
    "alto",
    "bajo",
    "baja",
    "alta",
    "san",
    "santa",
    "los",
    "las",
    "del",
    "de",
    "el",
    "la",
}

_POLITE_LOCK = threading.Lock()
_LAST_POLITE_REQ = 0.0


def _polite_wait(min_interval: float) -> None:
    global _LAST_POLITE_REQ
    if min_interval <= 0:
        return
    with _POLITE_LOCK:
        now = time.monotonic()
        elapsed = now - _LAST_POLITE_REQ
        if elapsed < min_interval:
            time.sleep(min_interval - elapsed)
        _LAST_POLITE_REQ = time.monotonic()


def _is_missing(val: Any) -> bool:
    if val is None or (isinstance(val, float) and math.isnan(val)):
        return True
    s = str(val).strip()
    return s == "" or s.lower() in {"nan", "none", "null", "na", "n/a"}


def _parse_coord(val: Any) -> Optional[float]:
    if _is_missing(val):
        return None
    try:
        num = float(str(val).strip().strip('"').replace(",", "."))
        if math.isnan(num) or math.isinf(num):
            return None
        return num
    except (ValueError, TypeError):
        return None


def _normalize_text(val: str) -> str:
    """Normaliza texto (sin acentos, minúsculas, sin ruido descriptivo) para comparar localidades."""
    s = unicodedata.normalize("NFKD", val)
    s = "".join(ch for ch in s if not unicodedata.combining(ch))
    s = s.lower()
    s = re.sub(r"\b\d+(?:[.,]\d+)?\s*(?:km|kilometros?|m|metros?|h|horas?|min|minutos?)\b", " ", s)
    s = re.sub(r"\b\d+\s*(?:vueltas?|curvas?|meandros?|recodos?)\b", " ", s)
    s = re.sub(
        r"\b(?:s\.?n\.?m\.?|m\.a\.s\.l\.?|asl|aguas arriba|aguas abajo|cerca de|al norte de|al sur de|al este de|al oeste de)\b",
        " ",
        s,
    )
    s = re.sub(r"[^a-z0-9\s]", " ", s)
    s = re.sub(r"\s+", " ", s).strip()
    return s


def haversine_meters(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Distancia en metros entre dos coordenadas decimales WGS84."""
    r_earth = 6_371_000.0
    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    d_phi = math.radians(lat2 - lat1)
    d_lambda = math.radians(lon2 - lon1)
    a = math.sin(d_phi / 2.0) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(d_lambda / 2.0) ** 2
    c = 2.0 * math.atan2(math.sqrt(a), math.sqrt(max(0.0, 1.0 - a)))
    return r_earth * c


def detect_encoding_name(raw_bytes: bytes) -> str:
    """Detecta la codificación priorizando UTF-8/BOM cuando es válido."""
    if raw_bytes.startswith(b"\xef\xbb\xbf"):
        return "utf-8-sig"
    if raw_bytes.startswith((b"\xff\xfe", b"\xfe\xff")):
        return "utf-16"

    try:
        raw_bytes.decode("utf-8")
        return "utf-8"
    except UnicodeDecodeError:
        pass

    for optional_lib in ("charset_normalizer", "chardet"):
        try:
            mod = __import__(optional_lib)
            if optional_lib == "charset_normalizer":
                best = mod.from_bytes(raw_bytes).best()
                if best and best.encoding:
                    return str(best.encoding)
            elif optional_lib == "chardet":
                res = mod.detect(raw_bytes)
                if res and res.get("encoding"):
                    return str(res["encoding"])
        except Exception:
            pass

    for candidate in ("cp1252", "latin-1"):
        try:
            raw_bytes.decode(candidate)
            return candidate
        except UnicodeDecodeError:
            continue

    return "latin-1"


def detect_and_convert_to_windows_encoding(
    file_path: str,
    log_cb: Optional[Callable[[str], None]] = None,
) -> Tuple[str, bytes]:
    """Analiza la codificación de entrada y la transforma a codificación Windows (cp1252)."""
    with open(file_path, "rb") as f:
        raw_bytes = f.read()

    detected_enc = detect_encoding_name(raw_bytes)
    try:
        decoded_text = raw_bytes.decode(detected_enc)
    except Exception:
        decoded_text = raw_bytes.decode("latin-1", errors="replace")
        detected_enc = f"{detected_enc} (con reemplazo latin-1)"

    windows_bytes = decoded_text.encode(WINDOWS_ENCODING, errors="replace")

    if log_cb:
        log_cb(
            f"Codificación de entrada detectada: {detected_enc} -> "
            f"transformada a codificación de Windows ({WINDOWS_ENCODING})."
        )

    return detected_enc, windows_bytes


def _detect_delimiter(text: str) -> str:
    """Detecta el delimitador más probable (\t, ;, ,, |) ignorando líneas sin separador."""
    sample_lines = [ln for ln in text.splitlines()[:100] if ln.strip()]
    if not sample_lines:
        return ";"

    candidates = ["\t", ";", ",", "|"]
    best_sep: Optional[str] = None
    best_score = 0

    for sep in candidates:
        counts = [ln.count(sep) for ln in sample_lines]
        non_zero = [c for c in counts if c > 0]
        if not non_zero:
            continue
        most_common_count = max(set(non_zero), key=non_zero.count)
        matching_lines = sum(1 for c in counts if c == most_common_count)
        score = sum(non_zero) + matching_lines * 3
        if score > best_score:
            best_score = score
            best_sep = sep

    if best_sep is not None:
        return best_sep

    return ";" if ";" in text[:2000] else ","


def read_csv_from_windows_bytes(
    windows_bytes: bytes,
    log_cb: Optional[Callable[[str], None]] = None,
) -> pd.DataFrame:
    """Lee una tabla desde bytes en codificación Windows (cp1252) con dtype=object."""
    text_win = windows_bytes.decode(WINDOWS_ENCODING)
    sep = _detect_delimiter(text_win)
    if log_cb:
        sep_label = "TAB (\\t)" if sep == "\t" else f"'{sep}'"
        log_cb(f"Delimitador de entrada detectado: {sep_label}")

    try:
        df = pd.read_csv(
            io.StringIO(text_win),
            sep=sep,
            dtype=object,
            on_bad_lines="warn",
        )
    except Exception:
        df = pd.read_csv(
            io.StringIO(text_win),
            sep=sep,
            dtype=object,
            engine="python",
            on_bad_lines="warn",
        )

    return df.astype(object)


def save_dwc_csv(df: pd.DataFrame, out_path: str) -> None:
    """
    Guarda siempre el archivo de salida en UTF-8, separado por ';',
    con '.' como separador decimal y '"' como delimitador de texto.
    """
    out_df = df.copy().astype(object)

    for num_col in ("decimalLatitude", "decimalLongitude", "coordinateUncertaintyInMeters"):
        if num_col in out_df.columns:
            def _fmt_num(v: Any) -> Any:
                if _is_missing(v):
                    return ""
                if isinstance(v, str):
                    cleaned = v.strip().replace(",", ".")
                    try:
                        val_f = float(cleaned)
                        if num_col == "coordinateUncertaintyInMeters":
                            return int(round(val_f))
                        return round(val_f, 6)
                    except ValueError:
                        return v
                return v

            out_df[num_col] = out_df[num_col].apply(_fmt_num)

    out_df = out_df.fillna("")

    with open(out_path, "w", encoding="utf-8", newline="") as f:
        writer = csv.writer(
            f,
            delimiter=";",
            quotechar='"',
            quoting=csv.QUOTE_NONNUMERIC,
            lineterminator="\n",
        )
        writer.writerow([str(c) for c in out_df.columns])

        for _, row in out_df.iterrows():
            formatted_row: List[Any] = []
            for col in out_df.columns:
                val = row[col]
                if col in ("decimalLatitude", "decimalLongitude") and val != "":
                    try:
                        formatted_row.append(round(float(val), 6))
                        continue
                    except (ValueError, TypeError):
                        pass
                if col == "coordinateUncertaintyInMeters" and val != "":
                    try:
                        formatted_row.append(int(round(float(val))))
                        continue
                    except (ValueError, TypeError):
                        pass
                formatted_row.append(str(val))
            writer.writerow(formatted_row)


def ensure_dwc_columns(df: pd.DataFrame) -> pd.DataFrame:
    """Crea las columnas Darwin Core necesarias con dtype=object para evitar errores de tipo."""
    out = df.copy().astype(object)
    for col in DWC_TARGET_COLUMNS:
        if col not in out.columns:
            out[col] = pd.Series([None] * len(out), index=out.index, dtype=object)
        else:
            out[col] = out[col].astype(object)
    return out


def resolve_ordered_search_columns(
    df_columns: List[str],
    scheme_name: str,
    custom_columns: Optional[List[str]] = None,
) -> List[str]:
    """
    Devuelve las columnas ordenadas empezando explícitamente por `locality`
    y subiendo de forma ascendente en jerarquía territorial hasta `country`.
    """
    col_map = {c.strip().lower(): c for c in df_columns}

    if custom_columns:
        base_cols = [
            col_map.get(c.strip().lower(), c)
            for c in custom_columns
            if c in df_columns or c.strip().lower() in col_map
        ]
    else:
        scheme_cols = COUNTRY_SCHEMES.get(scheme_name) or COUNTRY_SCHEMES["Estándar Darwin Core"]
        base_cols = []
        for candidate in scheme_cols:
            actual = col_map.get(candidate.lower())
            if actual and actual not in base_cols:
                base_cols.append(actual)

    if not base_cols:
        base_cols = [c for c in df_columns if c not in DWC_TARGET_COLUMNS]

    locality_col = col_map.get("locality")
    ordered: List[str] = []
    if locality_col and locality_col in base_cols:
        ordered.append(locality_col)

    remaining = [c for c in base_cols if c not in ordered]
    remaining.sort(
        key=lambda c: (
            _ASCENDING_TERRITORIAL_RANK.get(c.strip().lower(), 2),
            base_cols.index(c),
        )
    )
    ordered.extend(remaining)
    return ordered


# =====================================================================
# API-Features IGN (api-features.ign.es) y Nomenclátor local CNIG (CSV)
# =====================================================================

def get_default_downloads_dir() -> str:
    """Devuelve la ruta de la carpeta Descargas del usuario si existe."""
    home = os.path.expanduser("~")
    for cand in (
        os.path.join(home, "Downloads"),
        os.path.join(home, "Descargas"),
    ):
        if os.path.isdir(cand):
            return cand
    return home if os.path.isdir(home) else os.getcwd()


def _extent_from_ign_feature_type(ftype_code: str) -> float:
    """Estima radio base en metros según clase/tipo de entidad del Nomenclátor IGN."""
    ft = (ftype_code or "").upper().strip()
    if ft in {"A", "MUN", "PROV", "CCAA"}:
        return 12_000.0
    if ft in {"P", "ENT", "NUC"}:
        return 2_500.0
    if ft in {"H", "RIO", "ARR", "EMB", "LAG"}:
        return 5_000.0
    if ft in {"T", "MON", "PICO", "SIERRA", "VALLE", "PARAJE"}:
        return 4_000.0
    return 3_500.0


def _extract_lon_lat_from_item(item: Dict[str, Any]) -> Tuple[Optional[float], Optional[float]]:
    lat_val: Optional[float] = None
    lon_val: Optional[float] = None

    for lat_k in ("lat", "latitude", "y", "coordY"):
        if item.get(lat_k) is not None:
            lat_val = _parse_coord(item.get(lat_k))
            if lat_val is not None:
                break
    for lon_k in ("lng", "lon", "longitude", "x", "coordX"):
        if item.get(lon_k) is not None:
            lon_val = _parse_coord(item.get(lon_k))
            if lon_val is not None:
                break

    if (lat_val is None or lon_val is None) and isinstance(item.get("geometry"), dict):
        geom = item["geometry"]
        gtype = str(geom.get("type") or "")
        coords = geom.get("coordinates")
        if gtype == "Point" and isinstance(coords, (list, tuple)) and len(coords) >= 2:
            lon_val = _parse_coord(coords[0])
            lat_val = _parse_coord(coords[1])
        elif isinstance(coords, (list, tuple)) and coords:
            pt = coords
            while isinstance(pt, (list, tuple)) and pt and isinstance(pt[0], (list, tuple)):
                pt = pt[0]
            if isinstance(pt, (list, tuple)) and len(pt) >= 2:
                lon_val = _parse_coord(pt[0])
                lat_val = _parse_coord(pt[1])

    return lon_val, lat_val


def query_ign_nomenclator(query_text: str) -> Tuple[Optional[Dict[str, Any]], Optional[str]]:
    """
    Consulta la API-Features del IGN España (https://api-features.ign.es/,
    colección `namedplace`) y, si es necesario, CartoCiudad como respaldo.
    """
    clean_q = query_text.strip()
    if not clean_q:
        return None, None

    main_name = clean_q.split(",")[0].strip()
    norm_main = _normalize_text(main_name)

    _polite_wait(0.35)
    headers = {
        "User-Agent": "dwc-point-radius-tk/ign-api-features",
        "Accept": "application/geo+json, application/json",
    }

    last_err: Optional[str] = None

    try:
        resp = requests.get(
            "https://api-features.ign.es/collections/namedplace/items",
            params={"f": "json", "limit": 10},
            headers=headers,
            timeout=15,
        )
        if resp.status_code >= 400:
            last_err = f"IGN API-Features HTTP {resp.status_code}"
        else:
            data = resp.json()
            feats = data.get("features") if isinstance(data, dict) else []
            matched_feat: Optional[Dict[str, Any]] = None
            for feat in feats or []:
                if not isinstance(feat, dict):
                    continue
                props = feat.get("properties") or {}
                candidate_names = [
                    str(props.get("name") or ""),
                    str(props.get("nombre") or ""),
                    str(props.get("toponimo") or ""),
                    str(props.get("text") or ""),
                ]
                if any(norm_main and norm_main in _normalize_text(cn) for cn in candidate_names if cn):
                    matched_feat = feat
                    break

            if matched_feat is not None:
                lon_v, lat_v = _extract_lon_lat_from_item(matched_feat)
                if lon_v is not None and lat_v is not None:
                    props = matched_feat.get("properties") or {}
                    nm_txt = (
                        props.get("name")
                        or props.get("nombre")
                        or props.get("toponimo")
                        or main_name
                    )
                    ft_txt = str(props.get("localType") or props.get("type") or props.get("clase") or "")
                    return {
                        "lat": lat_v,
                        "lng": lon_v,
                        "extent_m": _extent_from_ign_feature_type(ft_txt),
                        "source": f"IGN-APIFeatures ({str(nm_txt)[:55]})",
                    }, None
    except Exception as exc:
        last_err = f"IGN API-Features: {exc}"

    try:
        resp = requests.get(
            "https://www.cartociudad.es/geocoder/api/geocoder/findNomenclator",
            params={"q": clean_q, "max": 1, "type": "Nomenclator"},
            headers=headers,
            timeout=12,
        )
        if resp.status_code < 400:
            data = resp.json()
            items = data if isinstance(data, list) else (data.get("results") or data.get("features") or [])
            if items and isinstance(items[0], dict):
                top = items[0]
                lon_v, lat_v = _extract_lon_lat_from_item(top)
                if lon_v is not None and lat_v is not None:
                    nm_txt = top.get("name") or top.get("nombre") or main_name
                    ft_txt = str(top.get("type") or top.get("clase") or "")
                    return {
                        "lat": lat_v,
                        "lng": lon_v,
                        "extent_m": _extent_from_ign_feature_type(ft_txt),
                        "source": f"IGN-Nomenclator ({str(nm_txt)[:55]})",
                    }, None
    except Exception as exc:
        last_err = f"IGN: {exc}"

    return None, last_err


def unpack_access_zip_to_csv(
    zip_path: str,
    dest_dir: Optional[str] = None,
    log_cb: Optional[Callable[[str], None]] = None,
) -> Optional[str]:
    """
    Extrae el ZIP descargado sin preguntar en `dest_dir` (por defecto Descargas),
    conserva el archivo CSV para buscar topónimos y descarta el resto.
    Devuelve la ruta del CSV extraído.
    """
    target_dir = dest_dir or get_default_downloads_dir()
    os.makedirs(target_dir, exist_ok=True)
    base_real = os.path.realpath(target_dir)

    csv_candidates: List[str] = []
    discarded_count = 0

    with zipfile.ZipFile(zip_path, "r") as zf:
        for info in zf.infolist():
            if info.is_dir():
                continue
            rel_name = info.filename.lstrip("/\\")
            out_file = os.path.realpath(os.path.join(base_real, rel_name))
            if not out_file.startswith(base_real + os.sep) and out_file != base_real:
                discarded_count += 1
                continue

            if out_file.lower().endswith(".csv"):
                os.makedirs(os.path.dirname(out_file), exist_ok=True)
                with zf.open(info, "r") as src, open(out_file, "wb") as dst:
                    dst.write(src.read())
                csv_candidates.append(out_file)
            else:
                discarded_count += 1

    if not csv_candidates:
        if log_cb:
            log_cb(f"Aviso: no se encontró ningún archivo .csv dentro de {zip_path}.")
        return None

    chosen_csv = max(csv_candidates, key=lambda p: os.path.getsize(p))
    for extra_csv in csv_candidates:
        if extra_csv != chosen_csv:
            try:
                os.remove(extra_csv)
                discarded_count += 1
            except Exception:
                pass

    if log_cb:
        log_cb(
            f"ZIP extraído en '{target_dir}': usando '{chosen_csv}' "
            f"({discarded_count} archivo(s) restante(s) descartado(s))."
        )

    return chosen_csv


def _records_from_cnig_dataframe(
    df: pd.DataFrame,
    log_cb: Optional[Callable[[str], None]] = None,
) -> List[Dict[str, Any]]:
    col_map = {str(c).strip().strip('"').lower(): c for c in df.columns}

    name_col = next(
        (
            col_map[k]
            for k in (
                "nombre",
                "toponimo",
                "topónimo",
                "nombre_geo",
                "denominacion",
                "denominación",
                "texto",
                "etiqueta",
                "name",
            )
            if k in col_map
        ),
        None,
    )
    if not name_col:
        name_col = next((orig for low, orig in col_map.items() if "nombre" in low or "toponim" in low), None)

    lat_col = next(
        (
            col_map[k]
            for k in (
                "latitud",
                "latitud_etrs89",
                "latitud_wgs84",
                "lat",
                "decimallatitude",
                "coord_y",
                "y",
            )
            if k in col_map
        ),
        None,
    )
    if not lat_col:
        lat_col = next((orig for low, orig in col_map.items() if "lat" in low), None)

    lon_col = next(
        (
            col_map[k]
            for k in (
                "longitud",
                "longitud_etrs89",
                "longitud_wgs84",
                "lon",
                "lng",
                "decimallongitude",
                "coord_x",
                "x",
            )
            if k in col_map
        ),
        None,
    )
    if not lon_col:
        lon_col = next((orig for low, orig in col_map.items() if "lon" in low or "lng" in low), None)

    muni_col = next(
        (col_map[k] for k in ("municipio", "municipality", "nombremunicipio", "nom_mun") if k in col_map),
        None,
    )
    prov_col = next(
        (col_map[k] for k in ("provincia", "province", "nombreprovincia", "nom_prov", "stateprovince") if k in col_map),
        None,
    )

    if not name_col or not lat_col or not lon_col:
        if log_cb:
            log_cb(
                f"Aviso CNIG: no se identificaron columnas de nombre/lat/lon. "
                f"Columnas detectadas: {list(df.columns)[:12]}"
            )
        return []

    out: List[Dict[str, Any]] = []
    for _, r in df.iterrows():
        nm = "" if _is_missing(r.get(name_col)) else str(r.get(name_col)).strip().strip('"')
        lat_v = _parse_coord(r.get(lat_col))
        lon_v = _parse_coord(r.get(lon_col))
        if not nm or lat_v is None or lon_v is None:
            continue
        out.append(
            {
                "name": nm,
                "muni": "" if not muni_col or _is_missing(r.get(muni_col)) else str(r.get(muni_col)).strip().strip('"'),
                "prov": "" if not prov_col or _is_missing(r.get(prov_col)) else str(r.get(prov_col)).strip().strip('"'),
                "lat": lat_v,
                "lon": lon_v,
            }
        )
    return out


def _extract_cnig_records_from_bytes(
    raw_bytes: bytes,
    log_cb: Optional[Callable[[str], None]] = None,
) -> List[Dict[str, Any]]:
    """Extrae registros (nombre, municipio, provincia, lat, lon) desde un CSV de nomenclátor."""
    enc = detect_encoding_name(raw_bytes)
    try:
        txt = raw_bytes.decode(enc)
    except Exception:
        txt = raw_bytes.decode("latin-1", errors="replace")
    sep = _detect_delimiter(txt)
    try:
        df_cnig = pd.read_csv(io.StringIO(txt), sep=sep, dtype=object, on_bad_lines="warn")
    except Exception:
        df_cnig = pd.read_csv(
            io.StringIO(txt),
            sep=sep,
            dtype=object,
            engine="python",
            on_bad_lines="warn",
        )
    return _records_from_cnig_dataframe(df_cnig, log_cb=log_cb)


def load_cnig_local_gazetteer(
    file_path: str,
    log_cb: Optional[Callable[[str], None]] = None,
) -> Dict[str, List[Dict[str, Any]]]:
    """
    Carga un nomenclátor del CNIG desde archivo CSV local e indexa sus topónimos
    normalizados junto con un índice invertido por palabra (`__word_map__`).
    """
    if not file_path or not os.path.isfile(file_path):
        return {}

    with open(file_path, "rb") as f:
        raw_bytes = f.read()

    records = _extract_cnig_records_from_bytes(raw_bytes, log_cb=log_cb)
    index: Dict[str, List[Dict[str, Any]]] = {}
    word_map: Dict[str, List[Dict[str, Any]]] = {}

    for rec in records:
        norm_name = _normalize_text(rec["name"])
        if len(norm_name) < 2:
            continue
        norm_muni = _normalize_text(rec["muni"])
        norm_prov = _normalize_text(rec["prov"])
        words = [w for w in norm_name.split() if len(w) >= 3 or w.isdigit()]
        entry = {
            "lat": rec["lat"],
            "lng": rec["lon"],
            "extent_m": 2_500.0,
            "source": f"CNIG ({rec['name']})",
            "norm_name": norm_name,
            "words": words,
            "muni": norm_muni,
            "prov": norm_prov,
        }
        index.setdefault(norm_name, []).append(entry)
        for w in set(words):
            word_map.setdefault(w, []).append(entry)

    index["__word_map__"] = word_map  # type: ignore[assignment]

    if log_cb:
        log_cb(
            f"Nomenclátor CNIG cargado: {len(records)} topónimos ({len(index) - 1} claves) desde {file_path}"
        )

    return index


def _detect_province_in_parts(norm_parts: List[str]) -> Optional[str]:
    """Detecta una provincia mencionada en cualquiera de las partes/columnas de la consulta."""
    for part in norm_parts:
        if not part:
            continue
        if part in _SPANISH_PROVINCES_NORM:
            return part
        for prov in _SPANISH_PROVINCES_NORM:
            if re.search(rf"\b{re.escape(prov)}\b", part):
                return prov
    return None


def _score_word_and_fields_candidate(
    cand: Dict[str, Any],
    place_words: List[str],
    all_context_text: str,
    target_prov: Optional[str],
) -> Tuple[float, float, str]:
    """
    Evalúa un candidato del CNIG comprobando coincidencia de palabras específicas,
    provincia y demás campos disponibles sin penalizar que el registro CNIG
    carezca de columna de municipio.
    """
    cand_name = cand.get("norm_name") or ""
    cand_words: List[str] = cand.get("words") or cand_name.split()
    c_muni = cand.get("muni") or ""
    c_prov = cand.get("prov") or ""

    place_set = set(place_words)
    cand_set = set(cand_words)

    shared_words = place_set & cand_set
    specific_shared = [w for w in shared_words if w not in _GENERIC_TOPO_WORDS]
    place_specific = [w for w in place_set if w not in _GENERIC_TOPO_WORDS]

    overlap_ratio = (len(shared_words) / len(place_set)) if place_set else 0.0
    specific_ratio = (len(specific_shared) / len(place_specific)) if place_specific else overlap_ratio
    cand_coverage = (len(shared_words) / len(cand_set)) if cand_set else 0.0

    ctx_tokens = [
        t for t in all_context_text.split()
        if (len(t) >= 3 or t.isdigit()) and t != target_prov and t not in place_set
    ]
    other_field_hits = sum(
        1 for tok in ctx_tokens
        if (c_muni and tok in c_muni) or (tok in cand_name)
    )

    prov_match = False
    if target_prov:
        prov_match = (
            (target_prov in c_prov)
            or (target_prov in cand_name)
            or (target_prov in c_muni)
        )

    all_place_words_matched = bool(place_set) and (len(shared_words) == len(place_set))
    all_specific_matched = bool(place_specific) and (len(specific_shared) == len(place_specific))

    score = (
        len(specific_shared) * 10.0
        + len(shared_words) * 2.0
        + specific_ratio * 8.0
        + overlap_ratio * 4.0
        + cand_coverage * 4.0
        + other_field_hits * 2.0
        + (6.0 if prov_match else 0.0)
        + (8.0 if all_place_words_matched else 0.0)
        + (6.0 if all_specific_matched else 0.0)
    )

    if all_place_words_matched and prov_match:
        label = "palabras_completas+provincia"
    elif all_place_words_matched:
        label = "palabras_completas"
    elif all_specific_matched and prov_match:
        label = "especificas+provincia"
    elif prov_match:
        label = "parcial+provincia"
    else:
        label = "palabras_parciales"

    return score, float(cand.get("extent_m") or 2_500.0), label


def query_cnig_local(
    query_text: str,
    cnig_index: Dict[str, List[Dict[str, Any]]],
) -> Tuple[Optional[Dict[str, Any]], Optional[str]]:
    """
    Busca en el CSV del CNIG por coincidencia de palabras en todas las columnas/partes,
    selecciona por provincia cuando aplica, comprueba los demás campos y agrupa
    coincidencias parciales que apuntan al mismo lugar.
    """
    if not cnig_index or not query_text:
        return None, None

    parts = [p.strip() for p in query_text.split(",") if p.strip()]
    if not parts:
        return None, None

    norm_parts = [_normalize_text(p) for p in parts if _normalize_text(p)]
    if not norm_parts:
        return None, None

    target_prov = _detect_province_in_parts(norm_parts)
    all_text_norm = " ".join(norm_parts)

    all_words: List[str] = []
    for p in norm_parts:
        for w in p.split():
            if (len(w) >= 3 or w.isdigit()) and w != target_prov and w not in all_words:
                all_words.append(w)

    specific_words = [w for w in all_words if w not in _GENERIC_TOPO_WORDS]
    generic_words = [w for w in all_words if w in _GENERIC_TOPO_WORDS]

    first_part_words = [
        w for w in norm_parts[0].split()
        if (len(w) >= 3 or w.isdigit()) and w != target_prov
    ]
    first_specific = [w for w in first_part_words if w not in _GENERIC_TOPO_WORDS]

    if first_specific:
        place_words = first_specific
    elif specific_words:
        place_words = specific_words
    else:
        place_words = first_part_words or (all_words[:2] if all_words else norm_parts[0].split())

    word_map: Dict[str, List[Dict[str, Any]]] = cnig_index.get("__word_map__") or {}  # type: ignore[assignment]

    raw_candidates: List[Dict[str, Any]] = []
    seen_ids: set[int] = set()

    for p in norm_parts:
        for c in cnig_index.get(p) or []:
            oid = id(c)
            if oid not in seen_ids:
                seen_ids.add(oid)
                raw_candidates.append(c)

    for w in specific_words:
        for c in word_map.get(w) or []:
            oid = id(c)
            if oid not in seen_ids:
                seen_ids.add(oid)
                raw_candidates.append(c)

    for w in generic_words:
        for c in word_map.get(w) or []:
            oid = id(c)
            if oid not in seen_ids:
                seen_ids.add(oid)
                raw_candidates.append(c)
                if len(raw_candidates) >= 400:
                    break
        if len(raw_candidates) >= 400:
            break

    if not raw_candidates:
        return None, None

    if target_prov:
        prov_filtered = [
            c
            for c in raw_candidates
            if (target_prov in (c.get("prov") or ""))
            or (target_prov in (c.get("norm_name") or ""))
            or (target_prov in (c.get("muni") or ""))
        ]
        if prov_filtered:
            raw_candidates = prov_filtered

    scored: List[Tuple[float, float, str, Dict[str, Any]]] = []
    for c in raw_candidates:
        sc, ext_m, lbl = _score_word_and_fields_candidate(
            c,
            place_words=place_words,
            all_context_text=all_text_norm,
            target_prov=target_prov,
        )
        if sc > 0:
            scored.append((sc, ext_m, lbl, c))

    if not scored:
        return None, None

    scored.sort(key=lambda item: (-item[0], item[1]))
    top_scored = scored[:30]

    cluster_radius_m = 3_000.0
    clusters: List[Dict[str, Any]] = []

    for sc, ext_m, lbl, c in top_scored:
        lat_c = float(c["lat"])
        lon_c = float(c["lng"])
        placed = False
        for cl in clusters:
            dist = haversine_meters(cl["center_lat"], cl["center_lon"], lat_c, lon_c)
            if dist <= cluster_radius_m:
                cl["members"].append((sc, ext_m, lbl, c))
                n_m = len(cl["members"])
                cl["center_lat"] = sum(float(x[3]["lat"]) for x in cl["members"]) / n_m
                cl["center_lon"] = sum(float(x[3]["lng"]) for x in cl["members"]) / n_m
                cl["total_score"] += sc
                placed = True
                break
        if not placed:
            clusters.append(
                {
                    "center_lat": lat_c,
                    "center_lon": lon_c,
                    "total_score": sc,
                    "members": [(sc, ext_m, lbl, c)],
                }
            )

    clusters.sort(key=lambda cl: (-cl["total_score"], -len(cl["members"])))
    best_cluster = clusters[0]
    _, best_member_ext, best_member_lbl, best_member_c = max(
        best_cluster["members"], key=lambda x: (x[0], -x[1])
    )

    n_same_place = len(best_cluster["members"])
    spread_m = 0.0
    for _, _, _, m_c in best_cluster["members"]:
        d = haversine_meters(
            best_cluster["center_lat"],
            best_cluster["center_lon"],
            float(m_c["lat"]),
            float(m_c["lng"]),
        )
        if d > spread_m:
            spread_m = d

    cluster_bonus = 0.85 if n_same_place >= 2 else 1.0
    final_extent = max(800.0, best_member_ext * cluster_bonus + spread_m)

    prov_tag = f", prov={target_prov}" if target_prov else ""
    return {
        "lat": round(best_cluster["center_lat"], 6),
        "lng": round(best_cluster["center_lon"], 6),
        "extent_m": final_extent,
        "source": (
            f"{best_member_c['source']} "
            f"[coincidencia:{best_member_lbl}, mismo_lugar={n_same_place}, disp={spread_m:.0f}m{prov_tag}]"
        ),
    }, None


# =====================================================================
# Referencia de coordenadas existentes y localidad compartida
# =====================================================================

def _extract_locality_match_keys(row: pd.Series, ordered_columns: List[str]) -> List[str]:
    """Genera claves normalizadas para relacionar registros que comparten localidad."""
    keys: List[str] = []
    norm_parts: List[str] = []

    for col in ordered_columns:
        if col in row.index and not _is_missing(row[col]):
            n = _normalize_text(str(row[col]))
            if len(n) >= 3:
                norm_parts.append(n)
                keys.append(f"{col.lower()}:{n}")

    if norm_parts:
        keys.append("full:" + " | ".join(norm_parts))
        head = norm_parts[0]
        tokens = [t for t in head.split() if len(t) >= 3]
        if len(tokens) >= 2:
            keys.append("prefix2:" + " ".join(tokens[:2]))
            keys.append("prefix3:" + " ".join(tokens[: min(3, len(tokens))]))
        if len(norm_parts) >= 2:
            keys.append("head_parent:" + f"{head} | {norm_parts[-1]}")

    return list(dict.fromkeys(keys))


def build_existing_coord_index(
    df: pd.DataFrame,
    ordered_columns: List[str],
) -> Dict[str, List[Dict[str, Any]]]:
    """Construye un índice con las coordenadas ya presentes en el archivo de entrada."""
    index: Dict[str, List[Dict[str, Any]]] = {}
    for idx, row in df.iterrows():
        lat = _parse_coord(row.get("decimalLatitude"))
        lon = _parse_coord(row.get("decimalLongitude"))
        if lat is None or lon is None:
            continue
        unc = _parse_coord(row.get("coordinateUncertaintyInMeters"))
        loc_raw = ""
        for col in ordered_columns:
            if col in row.index and not _is_missing(row[col]):
                loc_raw = str(row[col]).strip()
                break

        entry = {
            "row_idx": idx,
            "lat": lat,
            "lon": lon,
            "unc_m": int(round(unc)) if unc is not None else 1000,
            "locality": loc_raw,
        }
        for k in _extract_locality_match_keys(row, ordered_columns):
            index.setdefault(k, []).append(entry)

    return index


def find_shared_locality_reference(
    row: pd.Series,
    ordered_columns: List[str],
    coord_index: Dict[str, List[Dict[str, Any]]],
) -> Optional[Dict[str, Any]]:
    """Busca registros de referencia ya georreferenciados que compartan localidad."""
    keys = _extract_locality_match_keys(row, ordered_columns)
    matches: List[Dict[str, Any]] = []
    seen_rows: set[Any] = set()
    matched_key: Optional[str] = None

    for k in keys:
        if k in coord_index:
            for item in coord_index[k]:
                if item["row_idx"] not in seen_rows:
                    seen_rows.add(item["row_idx"])
                    matches.append(item)
            if matches and matched_key is None:
                matched_key = k

    if not matches:
        return None

    avg_lat = sum(m["lat"] for m in matches) / len(matches)
    avg_lon = sum(m["lon"] for m in matches) / len(matches)

    max_dist_m = 0.0
    for m in matches:
        d = haversine_meters(avg_lat, avg_lon, m["lat"], m["lon"])
        if d > max_dist_m:
            max_dist_m = d

    max_ref_unc = max(m["unc_m"] for m in matches)
    ref_radius_m = max(100, int(math.ceil(max(max_ref_unc, max_dist_m + 0.5 * max_ref_unc))))

    return {
        "lat": avg_lat,
        "lng": avg_lon,
        "radius_m": ref_radius_m,
        "count": len(matches),
        "max_spread_m": round(max_dist_m, 1),
        "matched_key": matched_key or "",
        "sample_localities": [m["locality"] for m in matches[:3] if m["locality"]],
    }


def parse_free_ai_locality_hints(
    locality_text: str,
    context_text: str,
    provider: Optional[str] = None,
    api_key: Optional[str] = None,
) -> Optional[Dict[str, Any]]:
    """Extrae pistas estructuradas de localidad con IA gratuita (Gemini o Groq)."""
    prov = (provider or "").lower().strip()
    gemini_key = (api_key if prov == "gemini" and api_key else os.getenv("GEMINI_API_KEY", "")).strip()
    groq_key = (api_key if prov == "groq" and api_key else os.getenv("GROQ_API_KEY", "")).strip()

    if not prov:
        if gemini_key:
            prov = "gemini"
        elif groq_key:
            prov = "groq"
        else:
            return None

    prompt = (
        "Extrae pistas de geolocalización de la localidad (NO inventes coordenadas).\n"
        "Devuelve SOLO un JSON válido con las claves:\n"
        '{"target_place": str|null, "distance_meters": float|null, '
        '"movement_type": "river"|"river_bends"|"flight"|"walk"|"road"|"generic"|null, '
        '"river_bends": int|null, "flight_hours": float|null, '
        '"elevation_range_m": float|null, "notes": str}\n'
        f"Contexto administrativo: {context_text}\n"
        f"Localidad: {locality_text}"
    )

    try:
        if prov == "gemini" and gemini_key:
            url = (
                "https://generativelanguage.googleapis.com/v1beta/models/"
                f"gemini-2.5-flash:generateContent?key={gemini_key}"
            )
            payload = {
                "contents": [{"parts": [{"text": prompt}]}],
                "generationConfig": {"temperature": 0.0, "responseMimeType": "application/json"},
            }
            resp = requests.post(url, json=payload, timeout=20)
            resp.raise_for_status()
            raw_text = resp.json()["candidates"][0]["content"]["parts"][0]["text"]
            return json.loads(raw_text)

        if prov == "groq" and groq_key:
            url = "https://api.groq.com/openai/v1/chat/completions"
            headers = {
                "Authorization": f"Bearer {groq_key}",
                "Content-Type": "application/json",
            }
            payload = {
                "model": "llama-3.3-70b-versatile",
                "temperature": 0.0,
                "response_format": {"type": "json_object"},
                "messages": [{"role": "user", "content": prompt}],
            }
            resp = requests.post(url, headers=headers, json=payload, timeout=20)
            resp.raise_for_status()
            raw_text = resp.json()["choices"][0]["message"]["content"]
            return json.loads(raw_text)
    except Exception:
        return None

    return None


def heuristic_locality_hints(locality_text: str, row: pd.Series) -> Dict[str, Any]:
    """Analizador local sin IA para distancias, vueltas de río, vuelo y altitud."""
    text = locality_text or ""
    low = text.lower()

    distance_meters: Optional[float] = None
    movement_type: Optional[str] = None
    river_bends: Optional[int] = None
    flight_hours: Optional[float] = None
    notes: List[str] = []

    for m in re.finditer(r"(\d+(?:[.,]\d+)?)\s*(km|kil[oó]metros?|m|metros?)\b", low):
        val = float(m.group(1).replace(",", "."))
        unit = m.group(2)
        meters = val * 1000.0 if unit.startswith("k") else val
        distance_meters = max(distance_meters or 0.0, meters)
        notes.append(f"distancia: {val} {unit}")

    m_bends = re.search(
        r"(\d+)\s*(?:vueltas?|curvas?|meandros?|recodos?)\b.*?\b(?:r[ií]o|quebrada|ca[ñn][oó]n|arroyo)?",
        low,
    )
    if m_bends:
        river_bends = int(m_bends.group(1))
        movement_type = "river_bends"
        bend_meters = river_bends * 600.0
        distance_meters = max(distance_meters or 0.0, bend_meters)
        notes.append(f"{river_bends} vueltas de río (~{bend_meters:.0f} m)")
    elif any(k in low for k in ["río", "rio", "aguas arriba", "aguas abajo", "river", "upstream", "downstream"]):
        movement_type = "river"
        if distance_meters is not None:
            distance_meters *= 1.35
            notes.append("sinuosidad fluvial (x1.35)")

    m_flight_h = re.search(r"(\d+(?:[.,]\d+)?)\s*(?:h|hr|hrs|horas?)\s*(?:de\s*)?vuelo", low)
    m_flight_m = re.search(r"(\d+(?:[.,]\d+)?)\s*(?:min|minutos?)\s*(?:de\s*)?vuelo", low)
    if m_flight_h or m_flight_m:
        hours = 0.0
        if m_flight_h:
            hours += float(m_flight_h.group(1).replace(",", "."))
        if m_flight_m:
            hours += float(m_flight_m.group(1).replace(",", ".")) / 60.0
        flight_hours = hours
        movement_type = "flight"
        flight_meters = hours * 180_000.0 * 0.25
        distance_meters = max(distance_meters or 0.0, flight_meters)
        notes.append(f"vuelo ~{hours:.2f} h (~{flight_meters:.0f} m)")

    elevation_range_m: Optional[float] = None
    min_el = pd.to_numeric(row.get("minimumElevationInMeters"), errors="coerce")
    max_el = pd.to_numeric(row.get("maximumElevationInMeters"), errors="coerce")
    if pd.notna(min_el) and pd.notna(max_el) and max_el >= min_el:
        elevation_range_m = float(max_el - min_el)
    else:
        m_el_range = re.search(
            r"(\d+(?:[.,]\d+)?)\s*(?:a|-|–)\s*(\d+(?:[.,]\d+)?)\s*m(?:\s*(?:s\.?n\.?m\.?|asl|m\.a\.s\.l\.?))?",
            low,
        )
        if m_el_range:
            e1 = float(m_el_range.group(1).replace(",", "."))
            e2 = float(m_el_range.group(2).replace(",", "."))
            elevation_range_m = abs(e2 - e1)
            notes.append(f"rango altitudinal ~{elevation_range_m:.0f} m")
        elif re.search(r"\b(\d{3,4})\s*m(?:\s*(?:s\.?n\.?m\.?|asl|m\.a\.s\.l\.?))", low):
            elevation_range_m = 200.0
            notes.append("altitud puntual (banda ~200 m)")

    target_place: Optional[str] = None
    if text:
        m_place = re.search(
            r"(?:cerca de|en|hacia|desde|al norte de|al sur de|al este de|al oeste de|near|in|from)\s+([A-ZÁÉÍÓÚÑa-záéíóúñ][\w\s\-]{1,50}?)(?:,|;|\.| a \d|\s+\d+\s*km|\s+\d+\s*m\b|$)",
            text,
        )
        if m_place:
            target_place = m_place.group(1).strip()

    return {
        "target_place": target_place,
        "distance_meters": distance_meters,
        "movement_type": movement_type,
        "river_bends": river_bends,
        "flight_hours": flight_hours,
        "elevation_range_m": elevation_range_m,
        "notes": "; ".join(notes),
    }


def _clean_place_for_gazetteer(val: str) -> str:
    """Limpia expresiones descriptivas para mejorar aciertos en gaceteros."""
    s = re.sub(
        r"\b\d+(?:[.,]\d+)?\s*(?:km|kil[oó]metros?|m|metros?|h|horas?|min|minutos?)\b",
        " ",
        val,
        flags=re.I,
    )
    s = re.sub(r"\b\d+\s*(?:vueltas?|curvas?|meandros?|recodos?)\b", " ", s, flags=re.I)
    s = re.sub(
        r"\b(?:s\.?n\.?m\.?|m\.a\.s\.l\.?|asl|aguas arriba|aguas abajo|junto al?|cerca de|al norte de|al sur de|al este de|al oeste de)\b",
        " ",
        s,
        flags=re.I,
    )
    s = re.sub(r"\s+", " ", s).strip(" ,;-")
    return s


def build_query_hierarchy(
    row: pd.Series,
    hints: Dict[str, Any],
    ordered_columns: List[str],
    default_continent: Optional[str] = None,
) -> List[Tuple[str, str]]:
    """
    Construye consultas empezando explícitamente por `locality` como primer término
    y subiendo de forma ascendente (municipio -> provincia/estado -> ... -> country).
    """
    col_lower_map = {c.strip().lower(): c for c in row.index}

    locality_val: Optional[str] = None
    loc_col = col_lower_map.get("locality")
    if loc_col and not _is_missing(row[loc_col]):
        locality_val = str(row[loc_col]).strip()

    ascending_pairs: List[Tuple[str, str]] = []
    seen_cols: set[str] = set()

    if locality_val:
        ascending_pairs.append(("locality", locality_val))
        seen_cols.add((loc_col or "locality").lower())

    for col in ordered_columns:
        low_c = col.strip().lower()
        if low_c in seen_cols:
            continue
        if col in row.index and not _is_missing(row[col]):
            ascending_pairs.append((col, str(row[col]).strip()))
            seen_cols.add(low_c)

    country_val: Optional[str] = None
    for c_key in ("country", "pais", "país", "countrycode"):
        actual_c = col_lower_map.get(c_key)
        if actual_c and not _is_missing(row[actual_c]):
            country_val = str(row[actual_c]).strip()
            if actual_c.lower() not in seen_cols:
                ascending_pairs.append((actual_c, country_val))
                seen_cols.add(actual_c.lower())
            break

    continent_val: Optional[str] = None
    cont_col = col_lower_map.get("continent") or col_lower_map.get("continente")
    if cont_col and not _is_missing(row[cont_col]):
        continent_val = str(row[cont_col]).strip()
    elif default_continent and default_continent != "(No forzar / usar columna)":
        continent_val = default_continent

    if not ascending_pairs:
        return []

    queries: List[Tuple[str, str]] = []
    seen_q: set[str] = set()

    def _add(level: str, parts: List[str]) -> None:
        q = ", ".join([p.strip() for p in parts if p and p.strip()])
        if q and q.lower() not in seen_q:
            seen_q.add(q.lower())
            queries.append((level, q))

    if locality_val:
        loc_clean = _clean_place_for_gazetteer(locality_val)
        higher_vals = [v for c, v in ascending_pairs if c.lower() != "locality"]
        higher_clean = [_clean_place_for_gazetteer(v) for v in higher_vals]

        for k in range(1, len(ascending_pairs) + 1):
            step_col, _ = ascending_pairs[k - 1]
            step_parts_raw = [v for _, v in ascending_pairs[:k]]
            step_parts_clean = [_clean_place_for_gazetteer(v) for v in step_parts_raw]
            _add(f"asc_to_{step_col}_raw", step_parts_raw)
            if step_parts_clean != step_parts_raw:
                _add(f"asc_to_{step_col}_clean", step_parts_clean)

        if hints.get("target_place"):
            tp = _clean_place_for_gazetteer(str(hints["target_place"]))
            if tp:
                _add("locality_target_plus_context", [tp] + higher_clean)
                _add("locality_target_only", [tp])

        if loc_clean and loc_clean.lower() != locality_val.lower():
            _add("locality_clean_plus_context", [loc_clean] + higher_clean)
            _add("locality_only_clean", [loc_clean])
        _add("locality_only", [locality_val])

    start_idx = 1 if locality_val else 0
    for idx in range(start_idx, len(ascending_pairs)):
        col_name, val = ascending_pairs[idx]
        val_clean = _clean_place_for_gazetteer(val)
        prefix_higher = [_clean_place_for_gazetteer(v) for _, v in ascending_pairs[start_idx : idx + 1]]
        _add(f"up_{col_name}", prefix_higher)
        if val_clean and val_clean != val:
            _add(f"up_{col_name}_clean", [val_clean])

    if country_val:
        _add("country", [country_val])
    if continent_val:
        _add("continent", [continent_val])

    return queries


def query_open_meteo_geocoding(query_text: str) -> Tuple[Optional[Dict[str, Any]], Optional[str]]:
    """Gacetero gratuito Open-Meteo Geocoding API (no requiere clave API)."""
    main_name = query_text.split(",")[0].strip()
    if not main_name:
        return None, None
    url = "https://geocoding-api.open-meteo.com/v1/search"
    params = {"name": main_name, "count": 1, "language": "es", "format": "json"}
    resp = requests.get(url, params=params, timeout=15)
    if resp.status_code >= 400:
        return None, f"Open-Meteo HTTP {resp.status_code}"
    data = resp.json()
    results = data.get("results") or []
    if not results:
        return None, None

    top = results[0]
    lat = float(top["latitude"])
    lon = float(top["longitude"])
    fcode = str(top.get("feature_code") or "")
    if fcode in {"PCLI"}:
        extent_m = 250_000.0
    elif fcode in {"ADM1"}:
        extent_m = 60_000.0
    elif fcode in {"ADM2"}:
        extent_m = 25_000.0
    else:
        extent_m = 5_000.0

    return {
        "lat": lat,
        "lng": lon,
        "extent_m": extent_m,
        "source": f"Open-Meteo:{top.get('id', '')} ({top.get('name', main_name)})",
    }, None


def query_geonames(query_text: str, username: str) -> Tuple[Optional[Dict[str, Any]], Optional[str]]:
    if not username:
        return None, None
    url = "http://api.geonames.org/searchJSON"
    params = {"q": query_text, "maxRows": 1, "username": username, "style": "MEDIUM"}
    resp = requests.get(url, params=params, timeout=15)
    if resp.status_code >= 400:
        return None, f"GeoNames HTTP {resp.status_code}"
    data = resp.json()
    if isinstance(data, dict) and "status" in data:
        st = data["status"]
        return None, f"GeoNames API: {st.get('message', st)}"
    geonames = data.get("geonames") or []
    if not geonames:
        return None, None

    top = geonames[0]
    lat = float(top["lat"])
    lng = float(top["lng"])
    fcl = str(top.get("fcl") or "")
    fcode = str(top.get("fcode") or "")

    if fcode == "PCLI":
        extent_m = 250_000.0
    elif fcode == "ADM1":
        extent_m = 60_000.0
    elif fcode == "ADM2":
        extent_m = 25_000.0
    elif fcode in {"ADM3", "ADM4", "PPLA", "PPLA2"}:
        extent_m = 10_000.0
    elif fcl == "P":
        extent_m = 3_000.0
    else:
        extent_m = 5_000.0

    return {
        "lat": lat,
        "lng": lng,
        "extent_m": extent_m,
        "source": f"GeoNames:{top.get('geonameId', '')} ({top.get('name', query_text)})",
    }, None


def query_nominatim(
    query_text: str,
    user_agent: str,
    sleep_sec: float,
) -> Tuple[Optional[Dict[str, Any]], Optional[str]]:
    _polite_wait(max(1.1, sleep_sec))
    url = "https://nominatim.openstreetmap.org/search"
    params = {"q": query_text, "format": "jsonv2", "limit": 1}
    headers = {"User-Agent": user_agent}
    resp = requests.get(url, params=params, headers=headers, timeout=15)
    if resp.status_code >= 400:
        return None, f"Nominatim HTTP {resp.status_code}"
    results = resp.json()
    if not results:
        return None, None

    top = results[0]
    lat = float(top["lat"])
    lon = float(top["lon"])
    extent_m = 5_000.0

    bbox = top.get("boundingbox")
    if bbox and len(bbox) == 4:
        s_lat, n_lat, w_lon, e_lon = map(float, bbox)
        d_lat = abs(n_lat - s_lat) * 111_320.0
        d_lon = abs(e_lon - w_lon) * 111_320.0 * math.cos(math.radians(lat))
        extent_m = max(500.0, 0.5 * math.hypot(d_lat, d_lon))

    return {
        "lat": lat,
        "lng": lon,
        "extent_m": extent_m,
        "source": f"Nominatim ({top.get('display_name', query_text)[:60]})",
    }, None


def query_wikidata(query_text: str, user_agent: str) -> Tuple[Optional[Dict[str, Any]], Optional[str]]:
    """Consulta Wikidata API + SPARQL para obtener coordenadas geográficas."""
    _polite_wait(0.6)
    search_url = "https://www.wikidata.org/w/api.php"
    params = {
        "action": "wbsearchentities",
        "search": query_text,
        "language": "es",
        "limit": 1,
        "format": "json",
    }
    headers = {"User-Agent": user_agent}
    resp = requests.get(search_url, params=params, headers=headers, timeout=15)
    if resp.status_code >= 400:
        return None, f"Wikidata API HTTP {resp.status_code}"
    items = resp.json().get("search") or []
    if not items:
        return None, None

    qid = items[0]["id"]
    label = items[0].get("label", query_text)

    sparql = f"""
    SELECT ?coord WHERE {{
      wd:{qid} wdt:P625 ?coord .
    }} LIMIT 1
    """
    _polite_wait(0.8)
    w_resp = requests.get(
        "https://query.wikidata.org/sparql",
        params={"query": sparql, "format": "json"},
        headers={"User-Agent": user_agent, "Accept": "application/sparql-results+json"},
        timeout=15,
    )
    if w_resp.status_code >= 400:
        return None, f"Wikidata SPARQL HTTP {w_resp.status_code}"
    bindings = w_resp.json().get("results", {}).get("bindings", [])
    if not bindings:
        return None, None

    wkt = bindings[0]["coord"]["value"]
    m = re.search(r"Point\(\s*([+-]?\d+(?:\.\d+)?)\s+([+-]?\d+(?:\.\d+)?)\s*\)", wkt)
    if not m:
        return None, None

    lon = float(m.group(1))
    lat = float(m.group(2))
    return {
        "lat": lat,
        "lng": lon,
        "extent_m": 6_000.0,
        "source": f"Wikidata:{qid} ({label})",
    }, None


def compute_point_radius_uncertainty(
    extent_m: float,
    hints: Dict[str, Any],
    granularity_level: str,
) -> Tuple[int, str]:
    """Calcula coordinateUncertaintyInMeters bajo Punto-Radio."""
    if granularity_level in {"country", "continent"}:
        level_multiplier = 1.5
    elif granularity_level.startswith("up_"):
        level_multiplier = 1.35
    elif granularity_level in {
        "locality_clean_plus_context",
        "locality_target_plus_context",
    }:
        level_multiplier = 1.15
    elif granularity_level in {"locality_only_clean", "locality_only", "locality_target_only"}:
        level_multiplier = 1.25
    else:
        level_multiplier = 1.0

    base_radius = extent_m * level_multiplier
    centering_error = 0.25 * base_radius
    dist_m = hints.get("distance_meters")
    distance_uncertainty = float(dist_m) if dist_m is not None else 0.0
    elev_range = hints.get("elevation_range_m")
    elevation_uncertainty = (float(elev_range) * 3.5) if elev_range is not None else 0.0

    combined = max(
        base_radius + centering_error,
        math.sqrt((base_radius + centering_error) ** 2 + distance_uncertainty**2 + elevation_uncertainty**2),
    )
    uncertainty_m = max(100, int(math.ceil(combined)))

    parts = [
        f"nivel={granularity_level}",
        f"ext_base={extent_m:.0f}m",
        f"centrado={centering_error:.0f}m",
    ]
    if distance_uncertainty > 0:
        parts.append(f"distancia_desc={distance_uncertainty:.0f}m")
    if elevation_uncertainty > 0:
        parts.append(f"altitud_est={elevation_uncertainty:.0f}m")
    if hints.get("notes"):
        parts.append(f"pistas=[{hints['notes']}]")

    return uncertainty_m, "; ".join(parts)


def _query_gazetteers_in_parallel_threads(
    gazetteer_mode: str,
    q_text: str,
    level: str,
    hints: Dict[str, Any],
    geonames_user: Optional[str],
    cnig_index: Optional[Dict[str, List[Dict[str, Any]]]],
    sleep_sec: float,
    user_agent: str,
    stop_event: Optional[threading.Event],
    status_cb: Optional[Callable[[str], None]] = None,
) -> Tuple[Optional[Dict[str, Any]], List[str], List[str]]:
    """
    Lanza un hilo por cada gacetero activo para consultar `q_text`, valora cada
    candidato por su incertidumbre (menor error en metros) y devuelve el ganador.
    """
    tasks: List[Tuple[str, Callable[[], Tuple[Optional[Dict[str, Any]], Optional[str]]]]] = []
    mode_low = gazetteer_mode.lower()

    if "ign" in mode_low or mode_low.startswith("todos"):
        tasks.append(("IGN-APIFeatures", lambda qt=q_text: query_ign_nomenclator(qt)))
    if ("cnig" in mode_low or mode_low.startswith("todos")) and cnig_index:
        tasks.append(("CNIG", lambda qt=q_text, idx=cnig_index: query_cnig_local(qt, idx)))
    if "open-meteo" in mode_low or mode_low.startswith("todos"):
        tasks.append(("Open-Meteo", lambda qt=q_text: query_open_meteo_geocoding(qt)))
    if "geonames" in mode_low and geonames_user:
        tasks.append(("GeoNames", lambda qt=q_text, u=geonames_user: query_geonames(qt, u)))
    if "nominatim" in mode_low:
        tasks.append(
            (
                "Nominatim",
                lambda qt=q_text, ua=user_agent, sl=sleep_sec: query_nominatim(qt, user_agent=ua, sleep_sec=sl),
            )
        )
    if "wikidata" in mode_low:
        tasks.append(("Wikidata", lambda qt=q_text, ua=user_agent: query_wikidata(qt, user_agent=ua)))

    if not tasks:
        return None, [], []

    evaluated_candidates: List[Dict[str, Any]] = []
    candidate_summaries: List[str] = []
    errors_seen: List[str] = []

    with ThreadPoolExecutor(max_workers=len(tasks)) as g_pool:
        future_map = {g_pool.submit(fn): g_name for g_name, fn in tasks}
        for fut in as_completed(future_map):
            if stop_event and stop_event.is_set():
                break
            g_name = future_map[fut]
            try:
                res, err = fut.result()
                if err:
                    errors_seen.append(err)
                if res is not None:
                    unc_m, remark = compute_point_radius_uncertainty(
                        extent_m=res["extent_m"],
                        hints=hints,
                        granularity_level=level,
                    )
                    cand = dict(res)
                    cand["uncertainty_m"] = unc_m
                    cand["remark"] = remark
                    cand["level"] = level
                    cand["gazetteer"] = g_name
                    evaluated_candidates.append(cand)
                    candidate_summaries.append(f"{g_name}:±{unc_m}m")
                    if status_cb:
                        status_cb(
                            f"{g_name} -> ({round(float(res['lat']), 5)}, {round(float(res['lng']), 5)}) ±{unc_m}m"
                        )
            except Exception as exc:
                errors_seen.append(f"{g_name}: {exc}")

    if not evaluated_candidates:
        return None, candidate_summaries, errors_seen

    best = min(evaluated_candidates, key=lambda c: (c["uncertainty_m"], c["extent_m"]))
    return best, candidate_summaries, errors_seen


def _search_single_row(
    idx: Any,
    row: pd.Series,
    ordered_columns: List[str],
    default_continent: Optional[str],
    gazetteer_mode: str,
    geonames_user: Optional[str],
    cnig_index: Optional[Dict[str, List[Dict[str, Any]]]],
    ai_provider: Optional[str],
    ai_api_key: Optional[str],
    sleep_sec: float,
    user_agent: str,
    coord_index: Dict[str, List[Dict[str, Any]]],
    stop_event: Optional[threading.Event],
    status_cb: Optional[Callable[[str], None]] = None,
    result_cb: Optional[Callable[[str], None]] = None,
    detail_log_cb: Optional[Callable[[str], None]] = None,
) -> Tuple[Any, Dict[str, Any], str]:
    """Procesa una fila individual respetando coordenadas ya existentes y comparando localidades."""
    if stop_event and stop_event.is_set():
        return idx, {}, "Detenido"

    existing_lat = _parse_coord(row.get("decimalLatitude"))
    existing_lon = _parse_coord(row.get("decimalLongitude"))
    if existing_lat is not None and existing_lon is not None:
        lat_e = round(existing_lat, 6)
        lon_e = round(existing_lon, 6)
        if result_cb:
            result_cb(f"Fila {idx} (existente): ({lat_e}, {lon_e}) [sin consulta a gaceteros]")
        return idx, {}, f"Fila {idx}: ya tiene coordenadas ({lat_e}, {lon_e}); usada como referencia sin buscar."

    locality_str = ""
    for col in ordered_columns:
        if col in row.index and not _is_missing(row[col]):
            locality_str = str(row[col]).strip()
            break

    if status_cb:
        status_cb(f"Fila {idx}: '{locality_str or '(sin localidad)'}'")

    admin_context = " | ".join(
        f"{c}={row[c]}" for c in ordered_columns if c in row.index and not _is_missing(row[c])
    )
    if default_continent and default_continent != "(No forzar / usar columna)":
        admin_context = f"{admin_context} | continent={default_continent}".strip(" |")

    ai_hints = parse_free_ai_locality_hints(
        locality_str, admin_context, provider=ai_provider, api_key=ai_api_key
    )
    heur_hints = heuristic_locality_hints(locality_str, row)

    hints = dict(heur_hints)
    if ai_hints:
        if ai_hints.get("target_place"):
            hints["target_place"] = ai_hints["target_place"]
        if ai_hints.get("distance_meters") is not None:
            hints["distance_meters"] = max(
                float(hints.get("distance_meters") or 0.0),
                float(ai_hints["distance_meters"]),
            )
        if ai_hints.get("elevation_range_m") is not None:
            hints["elevation_range_m"] = max(
                float(hints.get("elevation_range_m") or 0.0),
                float(ai_hints["elevation_range_m"]),
            )
        if ai_hints.get("notes"):
            hints["notes"] = f"{hints.get('notes', '')}; IA: {ai_hints['notes']}".strip("; ")

    shared_ref = find_shared_locality_reference(row, ordered_columns, coord_index)

    queries = build_query_hierarchy(
        row=row,
        hints=hints,
        ordered_columns=ordered_columns,
        default_continent=default_continent,
    )

    best_hit: Optional[Dict[str, Any]] = None
    best_summaries: List[str] = []
    errors_seen: List[str] = []

    for level, q_text in queries:
        if stop_event and stop_event.is_set():
            break

        if status_cb:
            status_cb(f"Fila {idx} [{level}]: \"{q_text}\"")

        hit, summaries, errs = _query_gazetteers_in_parallel_threads(
            gazetteer_mode=gazetteer_mode,
            q_text=q_text,
            level=level,
            hints=hints,
            geonames_user=geonames_user,
            cnig_index=cnig_index,
            sleep_sec=sleep_sec,
            user_agent=user_agent,
            stop_event=stop_event,
            status_cb=status_cb,
        )
        errors_seen.extend(errs)
        if hit is not None:
            best_hit = hit
            best_summaries = summaries
            break
        if detail_log_cb and level.startswith(("asc_", "locality")):
            err_part = f" ({', '.join(errs)})" if errs else ""
            detail_log_cb(f"   · Fila {idx} [{level}] sin coincidencia para \"{q_text}\"{err_part}")

    if best_hit is not None:
        unc_m = int(best_hit["uncertainty_m"])
        remark = str(best_hit["remark"])
        lat_r = round(float(best_hit["lat"]), 6)
        lng_r = round(float(best_hit["lng"]), 6)
        comp_txt = f" | evaluados: {', '.join(best_summaries)}" if len(best_summaries) > 1 else ""

        cmp_note = ""
        if shared_ref is not None:
            dist_ref = haversine_meters(
                float(best_hit["lat"]),
                float(best_hit["lng"]),
                float(shared_ref["lat"]),
                float(shared_ref["lng"]),
            )
            cmp_note = (
                f" | comparado con {shared_ref['count']} reg. de localidad compartida "
                f"(ref=({round(shared_ref['lat'], 5)}, {round(shared_ref['lng'], 5)}), "
                f"dif={dist_ref:.0f}m, dispersion_ref={shared_ref['max_spread_m']:.0f}m)"
            )
            if dist_ref > unc_m:
                unc_m = int(math.ceil(max(unc_m, dist_ref + shared_ref["max_spread_m"])))

        updates: Dict[str, Any] = {
            "decimalLatitude": lat_r,
            "decimalLongitude": lng_r,
            "coordinateUncertaintyInMeters": unc_m,
            "georeferenceSources": best_hit["source"],
            "georeferenceRemarks": (
                f"Metodo Punto-Radio (6 decimales solo por formato, no indican precision). "
                f"{remark}{comp_txt}{cmp_note}"
            ),
        }
        if _is_missing(row.get("geodeticDatum")):
            updates["geodeticDatum"] = "WGS84"

        res_line = (
            f"Fila {idx}: ({lat_r}, {lng_r}) | error=±{unc_m} m | "
            f"{best_hit['source']}{comp_txt}{cmp_note}"
        )
        if result_cb:
            result_cb(res_line)
        return idx, updates, res_line

    if shared_ref is not None:
        lat_s = round(float(shared_ref["lat"]), 6)
        lng_s = round(float(shared_ref["lng"]), 6)
        unc_s = int(shared_ref["radius_m"])
        updates = {
            "decimalLatitude": lat_s,
            "decimalLongitude": lng_s,
            "coordinateUncertaintyInMeters": unc_s,
            "georeferenceSources": f"Referencia localidad compartida ({shared_ref['count']} registros)",
            "georeferenceRemarks": (
                f"Metodo Punto-Radio por localidad compartida (clave={shared_ref['matched_key']}, "
                f"dispersion={shared_ref['max_spread_m']:.0f}m, muestras={shared_ref['sample_localities']})."
            ),
        }
        if _is_missing(row.get("geodeticDatum")):
            updates["geodeticDatum"] = "WGS84"

        res_line = (
            f"Fila {idx}: ({lat_s}, {lng_s}) | error=±{unc_s} m | "
            f"Localidad compartida ({shared_ref['count']} reg., disp={shared_ref['max_spread_m']:.0f}m)"
        )
        if result_cb:
            result_cb(res_line)
        return idx, updates, res_line

    err_detail = f" ({' | '.join(dict.fromkeys(errors_seen))})" if errors_seen else ""
    updates = {
        "georeferenceRemarks": (
            f"No se encontro coincidencia en gaceteros{err_detail}; revise columnas elegidas o localidad."
        )
    }
    if result_cb:
        result_cb(f"Fila {idx}: sin coincidencia{err_detail}.")
    return idx, updates, f"Fila {idx}: sin coincidencia{err_detail}."


def georeference_dataframe(
    df: pd.DataFrame,
    ordered_columns: Optional[List[str]] = None,
    scheme_name: str = "Estándar Darwin Core",
    default_continent: Optional[str] = None,
    gazetteer_mode: str = GAZETTEER_MODES[0],
    geonames_user: Optional[str] = None,
    cnig_index: Optional[Dict[str, List[Dict[str, Any]]]] = None,
    ai_provider: Optional[str] = None,
    ai_api_key: Optional[str] = None,
    sleep_sec: float = 1.1,
    max_workers: int = 4,
    log_cb: Optional[Callable[[str], None]] = None,
    status_cb: Optional[Callable[[str], None]] = None,
    result_cb: Optional[Callable[[str], None]] = None,
    progress_cb: Optional[Callable[[int, int], None]] = None,
    stop_event: Optional[threading.Event] = None,
) -> pd.DataFrame:
    """Georreferencia un DataFrame en paralelo usando múltiples hilos y gaceteros."""
    out_df = ensure_dwc_columns(df)
    cols_to_use = resolve_ordered_search_columns(
        list(out_df.columns),
        scheme_name=scheme_name,
        custom_columns=ordered_columns,
    )
    coord_index = build_existing_coord_index(out_df, cols_to_use)
    ref_count = sum(len(v) for v in coord_index.values())

    if log_cb:
        log_cb(f"Columnas de búsqueda (locality -> ascendente -> country): {' -> '.join(cols_to_use)}")
        log_cb(f"Referencias con coordenadas previas indexadas: {ref_count} entradas de localidad.")
        log_cb(f"Gaceteros activos (1 hilo por gacetero): {gazetteer_mode} | Filas en paralelo: {max_workers}")
        if "GeoNames" in gazetteer_mode and not geonames_user:
            log_cb("Aviso: GeoNames seleccionado sin usuario; se omitirá GeoNames.")

    user_agent = f"dwc-point-radius-tk/2.18 ({geonames_user or 'research-dwc@example.org'})"
    total = len(out_df)
    completed_count = 0
    lock = threading.Lock()

    if progress_cb:
        progress_cb(0, total)

    workers = max(1, min(max_workers, 12))
    with ThreadPoolExecutor(max_workers=workers) as executor:
        futures = {
            executor.submit(
                _search_single_row,
                idx=idx,
                row=row,
                ordered_columns=cols_to_use,
                default_continent=default_continent,
                gazetteer_mode=gazetteer_mode,
                geonames_user=geonames_user,
                cnig_index=cnig_index,
                ai_provider=ai_provider,
                ai_api_key=ai_api_key,
                sleep_sec=sleep_sec,
                user_agent=user_agent,
                coord_index=coord_index,
                stop_event=stop_event,
                status_cb=status_cb,
                result_cb=result_cb,
                detail_log_cb=log_cb,
            ): idx
            for idx, row in out_df.iterrows()
        }

        for future in as_completed(futures):
            if stop_event and stop_event.is_set():
                executor.shutdown(wait=False, cancel_futures=True)
                break

            try:
                idx, updates, msg = future.result()
            except Exception as exc:
                idx = futures[future]
                updates = {}
                msg = f"Fila {idx}: error en hilo -> {exc}"

            with lock:
                for col, val in updates.items():
                    out_df.at[idx, col] = val
                completed_count += 1
                curr = completed_count

            if log_cb:
                log_cb(f"[{curr}/{total}] {msg}")
            if progress_cb:
                progress_cb(curr, total)

    return out_df


class LoadingPopup(tk.Toplevel):
    """Ventana emergente de carga mientras se extrae o carga el nomenclátor."""

    def __init__(self, parent: tk.Tk, title: str, message: str) -> None:
        super().__init__(parent)
        self.title(title)
        self.geometry("440x125")
        self.resizable(False, False)
        self.transient(parent)
        self.protocol("WM_DELETE_WINDOW", lambda: None)

        self.var_msg = tk.StringVar(value=message)
        ttk.Label(self, textvariable=self.var_msg, wraplength=400, justify="center").pack(
            padx=16, pady=(18, 10)
        )
        pbar = ttk.Progressbar(self, mode="indeterminate", length=370)
        pbar.pack(padx=16, pady=(0, 14))
        pbar.start(12)


class ColumnOrderDialog(tk.Toplevel):
    """Diálogo para elegir y ordenar las columnas de búsqueda por nivel de precisión."""

    def __init__(
        self,
        parent: tk.Tk,
        all_columns: List[str],
        initial_selected: List[str],
        on_apply: Callable[[List[str]], None],
    ) -> None:
        super().__init__(parent)
        self.title("Configurar columnas y orden de búsqueda")
        self.geometry("560x420")
        self.transient(parent)
        self.grab_set()

        self._all_columns = [c for c in all_columns if c not in DWC_TARGET_COLUMNS]
        self._on_apply = on_apply

        self._check_vars: Dict[str, tk.BooleanVar] = {}
        ordered_init = [c for c in initial_selected if c in self._all_columns]
        for c in self._all_columns:
            if c not in ordered_init:
                ordered_init.append(c)

        self._ordered_list = ordered_init
        selected_set = set(initial_selected)

        ttk.Label(
            self,
            text="Marca las columnas a usar y ordénalas desde locality ascendentemente hasta country:",
            wraplength=520,
        ).pack(anchor="w", padx=10, pady=(10, 6))

        frm_main = ttk.Frame(self)
        frm_main.pack(fill="both", expand=True, padx=10, pady=4)

        canvas = tk.Canvas(frm_main, highlightthickness=0)
        scrollbar = ttk.Scrollbar(frm_main, orient="vertical", command=canvas.yview)
        self.frm_rows = ttk.Frame(canvas)

        self.frm_rows.bind(
            "<Configure>",
            lambda e: canvas.configure(scrollregion=canvas.bbox("all")),
        )
        canvas.create_window((0, 0), window=self.frm_rows, anchor="nw")
        canvas.configure(yscrollcommand=scrollbar.set)

        canvas.pack(side="left", fill="both", expand=True)
        scrollbar.pack(side="right", fill="y")

        for col in self._ordered_list:
            self._check_vars[col] = tk.BooleanVar(value=(col in selected_set))

        self._rebuild_rows()

        frm_btns = ttk.Frame(self)
        frm_btns.pack(fill="x", padx=10, pady=10)
        ttk.Button(frm_btns, text="Aplicar orden", command=self._apply).pack(side="right", padx=(6, 0))
        ttk.Button(frm_btns, text="Cancelar", command=self.destroy).pack(side="right")

    def _rebuild_rows(self) -> None:
        for widget in self.frm_rows.winfo_children():
            widget.destroy()

        for i, col in enumerate(self._ordered_list):
            row_f = ttk.Frame(self.frm_rows)
            row_f.pack(fill="x", pady=2)

            ttk.Checkbutton(row_f, text=col, variable=self._check_vars[col]).pack(side="left", padx=4)
            btn_down = ttk.Button(
                row_f,
                text="↓",
                width=3,
                command=lambda idx=i: self._move(idx, 1),
            )
            btn_down.pack(side="right", padx=2)
            if i == len(self._ordered_list) - 1:
                btn_down.configure(state="disabled")

            btn_up = ttk.Button(
                row_f,
                text="↑",
                width=3,
                command=lambda idx=i: self._move(idx, -1),
            )
            btn_up.pack(side="right", padx=2)
            if i == 0:
                btn_up.configure(state="disabled")

    def _move(self, idx: int, delta: int) -> None:
        new_idx = idx + delta
        if 0 <= new_idx < len(self._ordered_list):
            self._ordered_list[idx], self._ordered_list[new_idx] = (
                self._ordered_list[new_idx],
                self._ordered_list[idx],
            )
            self._rebuild_rows()

    def _apply(self) -> None:
        chosen = [c for c in self._ordered_list if self._check_vars[c].get()]
        if not chosen:
            messagebox.showwarning("Sin columnas", "Selecciona al menos una columna para buscar.", parent=self)
            return
        self._on_apply(chosen)
        self.destroy()


class GeorefApp(tk.Tk):
    """Ventana principal multihilo de la aplicación Tkinter."""

    def __init__(self) -> None:
        super().__init__()
        self.title("Georreferenciador Darwin Core - Punto-Radio Multihilo (API-Features IGN)")
        self.geometry("1040x810")
        self.minsize(840, 680)

        self._stop_event = threading.Event()
        self._worker_thread: Optional[threading.Thread] = None
        self._loaded_columns: List[str] = []
        self._custom_columns: Optional[List[str]] = None
        self._cnig_index: Dict[str, List[Dict[str, Any]]] = {}
        self._loading_popup: Optional[LoadingPopup] = None

        self.var_input = tk.StringVar()
        self.var_output = tk.StringVar()
        self.var_cnig_file = tk.StringVar()
        self.var_continent = tk.StringVar(value=CONTINENTS[0])
        self.var_scheme = tk.StringVar(value="Estándar Darwin Core")
        self.var_gazetteer = tk.StringVar(value=GAZETTEER_MODES[0])
        self.var_geonames = tk.StringVar(value=os.getenv("GEONAMES_USERNAME", ""))
        self.var_threads = tk.StringVar(value="4")
        self.var_sleep = tk.StringVar(value="1.1")
        self.var_ai_provider = tk.StringVar(value="ninguna")
        self.var_ai_key = tk.StringVar(value="")
        self.var_cols_summary = tk.StringVar(value="Columnas: locality -> ascendente -> country")
        self.var_current_search = tk.StringVar(value="Búsqueda activa: en espera...")
        self.var_last_result = tk.StringVar(value="Último resultado: ninguno todavía")
        self.var_progress_pct = tk.StringVar(value="0 / 0 (0%)")
        self.var_bottom_status = tk.StringVar(
            value="Listo — Baja el ZIP de Access del CNIG y usa 'Anotar ubicación...' (en Descargas)"
        )

        self._build_ui()

    def _build_ui(self) -> None:
        pad = {"padx": 10, "pady": 4}

        frm_files = ttk.LabelFrame(
            self,
            text="Archivos (Entrada -> Windows cp1252 | IGN API-Features en línea / CNIG ZIP Access -> CSV en Descargas | Salida -> UTF-8, ';', '.' decimal, '\"' texto)",
        )
        frm_files.pack(fill="x", **pad)

        ttk.Label(frm_files, text="Archivo Entrada:").grid(row=0, column=0, sticky="w", padx=6, pady=3)
        ttk.Entry(frm_files, textvariable=self.var_input).grid(row=0, column=1, sticky="ew", padx=4, pady=3)
        ttk.Button(frm_files, text="Examinar...", command=self._pick_input).grid(row=0, column=2, padx=6, pady=3)

        ttk.Label(frm_files, text="Nomenclátor CNIG (CSV):").grid(row=1, column=0, sticky="w", padx=6, pady=3)
        ttk.Entry(frm_files, textvariable=self.var_cnig_file).grid(row=1, column=1, sticky="ew", padx=4, pady=3)

        frm_cnig_btns = ttk.Frame(frm_files)
        frm_cnig_btns.grid(row=1, column=2, padx=6, pady=3, sticky="e")
        ttk.Button(frm_cnig_btns, text="Abrir descargador CNIG", command=self._open_cnig_downloader).pack(
            side="left", padx=(0, 4)
        )
        ttk.Button(frm_cnig_btns, text="Anotar ubicación...", command=self._on_cnig_button).pack(
            side="left"
        )

        ttk.Label(frm_files, text="CSV Salida:").grid(row=2, column=0, sticky="w", padx=6, pady=3)
        ttk.Entry(frm_files, textvariable=self.var_output).grid(row=2, column=1, sticky="ew", padx=4, pady=3)
        ttk.Button(frm_files, text="Guardar como...", command=self._pick_output).grid(row=2, column=2, padx=6, pady=3)
        frm_files.columnconfigure(1, weight=1)

        frm_geo = ttk.LabelFrame(self, text="Esquema territorial, continente y orden ascendente de columnas")
        frm_geo.pack(fill="x", **pad)

        ttk.Label(frm_geo, text="Continente (si falta):").grid(row=0, column=0, sticky="w", padx=6, pady=4)
        ttk.Combobox(
            frm_geo,
            textvariable=self.var_continent,
            values=CONTINENTS,
            state="readonly",
            width=26,
        ).grid(row=0, column=1, sticky="w", padx=4, pady=4)

        ttk.Label(frm_geo, text="Esquema / País:").grid(row=0, column=2, sticky="e", padx=6, pady=4)
        cmb_scheme = ttk.Combobox(
            frm_geo,
            textvariable=self.var_scheme,
            values=list(COUNTRY_SCHEMES.keys()),
            state="readonly",
            width=36,
        )
        cmb_scheme.grid(row=0, column=3, sticky="w", padx=4, pady=4)
        cmb_scheme.bind("<<ComboboxSelected>>", lambda _e: self._on_scheme_changed())

        ttk.Button(
            frm_geo,
            text="Configurar campos y orden...",
            command=self._open_columns_dialog,
        ).grid(row=0, column=4, sticky="e", padx=6, pady=4)

        ttk.Label(frm_geo, textvariable=self.var_cols_summary, foreground="#2c5282").grid(
            row=1, column=0, columnspan=5, sticky="w", padx=6, pady=(0, 4)
        )

        frm_cfg = ttk.LabelFrame(self, text="Gaceteros (1 hilo por gacetero), concurrencia e IA gratuita opcional")
        frm_cfg.pack(fill="x", **pad)

        ttk.Label(frm_cfg, text="Gaceteros:").grid(row=0, column=0, sticky="w", padx=6, pady=4)
        ttk.Combobox(
            frm_cfg,
            textvariable=self.var_gazetteer,
            values=GAZETTEER_MODES,
            state="readonly",
            width=52,
        ).grid(row=0, column=1, sticky="w", padx=4, pady=4)

        ttk.Label(frm_cfg, text="Usuario GeoNames:").grid(row=0, column=2, sticky="e", padx=6, pady=4)
        ttk.Entry(frm_cfg, textvariable=self.var_geonames, width=14).grid(row=0, column=3, sticky="w", padx=4, pady=4)

        ttk.Label(frm_cfg, text="Hilos:").grid(row=0, column=4, sticky="e", padx=4, pady=4)
        ttk.Entry(frm_cfg, textvariable=self.var_threads, width=4).grid(row=0, column=5, sticky="w", padx=2, pady=4)

        ttk.Label(frm_cfg, text="Pausa (s):").grid(row=0, column=6, sticky="e", padx=4, pady=4)
        ttk.Entry(frm_cfg, textvariable=self.var_sleep, width=5).grid(row=0, column=7, sticky="w", padx=4, pady=4)

        ttk.Label(frm_cfg, text="IA gratuita:").grid(row=1, column=0, sticky="w", padx=6, pady=4)
        ttk.Combobox(
            frm_cfg,
            textvariable=self.var_ai_provider,
            values=["ninguna", "gemini", "groq"],
            state="readonly",
            width=14,
        ).grid(row=1, column=1, sticky="w", padx=4, pady=4)

        ttk.Label(frm_cfg, text="API Key IA:").grid(row=1, column=2, sticky="e", padx=6, pady=4)
        ttk.Entry(frm_cfg, textvariable=self.var_ai_key, show="*", width=36).grid(
            row=1, column=3, columnspan=5, sticky="ew", padx=4, pady=4
        )
        frm_cfg.columnconfigure(7, weight=1)

        frm_live = ttk.Frame(self)
        frm_live.pack(fill="x", padx=10, pady=(2, 2))

        tk.Label(
            frm_live,
            textvariable=self.var_current_search,
            font=("TkDefaultFont", 9, "bold"),
            bg="#ebf8ff",
            fg="#1a365d",
            anchor="w",
            padx=8,
            pady=4,
            relief="solid",
            bd=1,
        ).pack(fill="x", pady=(0, 3))

        tk.Label(
            frm_live,
            textvariable=self.var_last_result,
            font=("TkDefaultFont", 9, "bold"),
            bg="#f0fff4",
            fg="#22543d",
            anchor="w",
            padx=8,
            pady=4,
            relief="solid",
            bd=1,
        ).pack(fill="x")

        frm_act = ttk.Frame(self)
        frm_act.pack(fill="x", padx=10, pady=4)

        self.btn_run = ttk.Button(frm_act, text="Iniciar geolocalización", command=self._start_job)
        self.btn_run.pack(side="left", padx=(0, 6))

        self.btn_stop = ttk.Button(frm_act, text="Detener", command=self._stop_job, state="disabled")
        self.btn_stop.pack(side="left", padx=(0, 10))

        self.progress = ttk.Progressbar(frm_act, mode="determinate", maximum=100, value=0)
        self.progress.pack(side="left", fill="x", expand=True, padx=(0, 8))

        ttk.Label(frm_act, textvariable=self.var_progress_pct, width=16, anchor="e").pack(side="right")

        frm_log = ttk.LabelFrame(self, text="Registro del proceso Punto-Radio y valoración por gacetero")
        frm_log.pack(fill="both", expand=True, **pad)

        self.txt_log = scrolledtext.ScrolledText(frm_log, height=14, state="disabled", wrap="word")
        self.txt_log.pack(fill="both", expand=True, padx=6, pady=6)

        tk.Label(
            self,
            textvariable=self.var_bottom_status,
            bg="#edf2f7",
            fg="#2d3748",
            anchor="w",
            padx=10,
            pady=5,
            relief="groove",
            bd=1,
        ).pack(fill="x", side="bottom")

    def _show_loading_popup(self, title: str, message: str) -> None:
        def _open() -> None:
            self._close_loading_popup()
            self._loading_popup = LoadingPopup(self, title, message)

        self.after(0, _open)

    def _update_loading_status(self, message: str) -> None:
        def _upd() -> None:
            self.var_bottom_status.set(f"Cargando: {message}")
            if self._loading_popup is not None and self._loading_popup.winfo_exists():
                self._loading_popup.var_msg.set(message)

        self.after(0, _upd)

    def _close_loading_popup(self) -> None:
        if self._loading_popup is not None and self._loading_popup.winfo_exists():
            try:
                self._loading_popup.destroy()
            except Exception:
                pass
        self._loading_popup = None

    def _inspect_input_columns(self, path: str) -> None:
        try:
            _, win_bytes = detect_and_convert_to_windows_encoding(path)
            df_peek = read_csv_from_windows_bytes(win_bytes)
            self._loaded_columns = list(df_peek.columns)
            self._custom_columns = None
            resolved = resolve_ordered_search_columns(
                self._loaded_columns,
                scheme_name=self.var_scheme.get(),
            )
            self.var_cols_summary.set(f"Columnas activas ({len(resolved)}): {' -> '.join(resolved)}")
        except Exception:
            self._loaded_columns = []

    def _on_scheme_changed(self) -> None:
        self._custom_columns = None
        if self._loaded_columns:
            resolved = resolve_ordered_search_columns(
                self._loaded_columns,
                scheme_name=self.var_scheme.get(),
            )
            self.var_cols_summary.set(f"Columnas activas ({len(resolved)}): {' -> '.join(resolved)}")

    def _open_columns_dialog(self) -> None:
        in_path = self.var_input.get().strip()
        if not self._loaded_columns and in_path and os.path.isfile(in_path):
            self._inspect_input_columns(in_path)

        if not self._loaded_columns:
            messagebox.showinfo(
                "Carga un archivo primero",
                "Selecciona primero el archivo CSV/TXT de entrada para detectar sus columnas.",
            )
            return

        current_ordered = resolve_ordered_search_columns(
            self._loaded_columns,
            scheme_name=self.var_scheme.get(),
            custom_columns=self._custom_columns,
        )

        def _apply_cols(chosen: List[str]) -> None:
            self._custom_columns = chosen
            self.var_scheme.set("Personalizado")
            self.var_cols_summary.set(f"Columnas personalizadas ({len(chosen)}): {' -> '.join(chosen)}")

        ColumnOrderDialog(self, self._loaded_columns, current_ordered, _apply_cols)

    def _pick_input(self) -> None:
        path = filedialog.askopenfilename(
            title="Seleccionar archivo CSV o TXT de entrada",
            filetypes=[("Archivos CSV / TXT", "*.csv *.txt"), ("Todos los archivos", "*.*")],
        )
        if path:
            self.var_input.set(path)
            if not self.var_output.get().strip():
                base, _ = os.path.splitext(path)
                self.var_output.set(f"{base}_dwc_georef.csv")
            self._inspect_input_columns(path)

    def _open_cnig_downloader(self) -> None:
        """Abre el descargador del CNIG solicitando bajar el ZIP correspondiente a Access."""
        webbrowser.open(CNIG_DOWNLOAD_PORTAL_URL)
        msg = (
            "Descarga el ZIP correspondiente a Access en el navegador (suele quedar en Descargas) "
            "y luego pulsa 'Anotar ubicación...'."
        )
        self.var_bottom_status.set(msg)
        self._append_log(
            f"Abierto {CNIG_DOWNLOAD_PORTAL_URL} — Solicitud: descarga el ZIP de Access y usa 'Anotar ubicación...'."
        )

    def _process_cnig_selection(self, picked_path: str) -> None:
        """
        Si se selecciona un ZIP, lo extrae sin preguntar en Descargas, toma el CSV
        (descartando el resto) y anota esa ruta en el formulario antes de cargarlo.
        """
        downloads_dir = get_default_downloads_dir()
        self._show_loading_popup(
            "Preparando Nomenclátor CNIG",
            f"Procesando archivo:\n{os.path.basename(picked_path)}",
        )
        self._update_loading_status(f"Procesando {os.path.basename(picked_path)}...")

        def _run() -> None:
            target_csv = picked_path
            try:
                if picked_path.lower().endswith(".zip"):
                    self._update_loading_status("Extrayendo ZIP en Descargas...")
                    extracted_csv = unpack_access_zip_to_csv(
                        picked_path,
                        dest_dir=downloads_dir,
                        log_cb=self._append_log,
                    )
                    if not extracted_csv:
                        self.after(
                            0,
                            lambda: self.var_bottom_status.set(
                                "No se halló un CSV dentro del ZIP seleccionado."
                            ),
                        )
                        return
                    target_csv = extracted_csv

                self.after(0, lambda p=target_csv: self.var_cnig_file.set(p))
                self._update_loading_status(f"Cargando topónimos desde {os.path.basename(target_csv)}...")
                idx = load_cnig_local_gazetteer(target_csv, log_cb=self._append_log)
                self._cnig_index = idx
                self.after(
                    0,
                    lambda p=target_csv, n=len(idx): self.var_bottom_status.set(
                        f"Nomenclátor CNIG listo ({max(0, n - 1)} topónimos): {p}"
                    ),
                )
            finally:
                self.after(0, self._close_loading_popup)

        threading.Thread(target=_run, daemon=True).start()

    def _on_cnig_button(self) -> None:
        """Pide el archivo ZIP de Access bajado (por defecto en Descargas) y anota el CSV extraído."""
        downloads_dir = get_default_downloads_dir()
        picked = filedialog.askopenfilename(
            title="Selecciona el archivo ZIP de Access descargado (en Descargas)",
            initialdir=downloads_dir,
            filetypes=[
                ("ZIP de Access / CSV", "*.zip *.csv"),
                ("Archivos ZIP", "*.zip"),
                ("Archivos CSV", "*.csv"),
                ("Todos los archivos", "*.*"),
            ],
        )
        if picked:
            self._process_cnig_selection(picked)

    def _pick_output(self) -> None:
        path = filedialog.asksaveasfilename(
            title="Guardar CSV resultante",
            defaultextension=".csv",
            filetypes=[("Archivos CSV", "*.csv"), ("Todos los archivos", "*.*")],
        )
        if path:
            self.var_output.set(path)

    def _set_current_search(self, text: str) -> None:
        def _upd() -> None:
            self.var_current_search.set(f"Búsqueda activa: {text}")
            self.var_bottom_status.set(f"Procesando: {text}")

        self.after(0, _upd)

    def _set_last_result(self, text: str) -> None:
        def _upd() -> None:
            self.var_last_result.set(f"Último resultado: {text}")

        self.after(0, _upd)

    def _append_log(self, msg: str) -> None:
        def _write() -> None:
            self.txt_log.configure(state="normal")
            self.txt_log.insert("end", msg + "\n")
            self.txt_log.see("end")
            self.txt_log.configure(state="disabled")

        self.after(0, _write)

    def _set_progress(self, current: int, total: int) -> None:
        def _upd() -> None:
            safe_total = max(1, total)
            self.progress.configure(mode="determinate", maximum=safe_total, value=min(current, safe_total))
            pct = int(round((min(current, safe_total) / safe_total) * 100)) if total > 0 else 0
            self.var_progress_pct.set(f"{current} / {total} ({pct}%)")
            self.progress.update_idletasks()

        self.after(0, _upd)

    def _start_job(self) -> None:
        in_path = self.var_input.get().strip()
        out_path = self.var_output.get().strip()
        if not in_path or not os.path.isfile(in_path):
            messagebox.showwarning("Archivo faltante", "Selecciona un archivo CSV o TXT de entrada válido.")
            return
        if not out_path:
            messagebox.showwarning("Salida faltante", "Indica una ruta para el CSV de salida.")
            return

        try:
            sleep_sec = max(0.0, float(self.var_sleep.get().strip() or "1.1"))
        except ValueError:
            messagebox.showwarning("Pausa inválida", "El tiempo de pausa debe ser un número (ej. 1.1).")
            return

        try:
            max_workers = max(1, min(12, int(self.var_threads.get().strip() or "4")))
        except ValueError:
            messagebox.showwarning("Hilos inválidos", "El número de hilos debe ser un entero (ej. 4).")
            return

        provider = self.var_ai_provider.get().strip()
        ai_provider = None if provider == "ninguna" else provider
        ai_key = self.var_ai_key.get().strip() or None
        geonames_user = self.var_geonames.get().strip() or None
        gazetteer_mode = self.var_gazetteer.get().strip()
        default_continent = self.var_continent.get().strip()
        scheme_name = self.var_scheme.get().strip()
        custom_cols = list(self._custom_columns) if self._custom_columns else None
        selected_cnig = self.var_cnig_file.get().strip()

        self._stop_event.clear()
        self.btn_run.configure(state="disabled")
        self.btn_stop.configure(state="normal")
        self._set_progress(0, 1)
        self._set_current_search("analizando archivo y codificación...")
        self._set_last_result("esperando primera coincidencia...")
        self._append_log(f"Analizando y cargando {in_path}...")

        def _worker() -> None:
            try:
                if selected_cnig and os.path.isfile(selected_cnig) and not self._cnig_index:
                    self._update_loading_status(f"Cargando {os.path.basename(selected_cnig)}...")
                    self._cnig_index = load_cnig_local_gazetteer(selected_cnig, log_cb=self._append_log)

                _, win_bytes = detect_and_convert_to_windows_encoding(
                    in_path, log_cb=self._append_log
                )
                df_in = read_csv_from_windows_bytes(win_bytes, log_cb=self._append_log)
                self._set_progress(0, len(df_in))
                df_out = georeference_dataframe(
                    df=df_in,
                    ordered_columns=custom_cols,
                    scheme_name=scheme_name,
                    default_continent=default_continent,
                    gazetteer_mode=gazetteer_mode,
                    geonames_user=geonames_user,
                    cnig_index=self._cnig_index,
                    ai_provider=ai_provider,
                    ai_api_key=ai_key,
                    sleep_sec=sleep_sec,
                    max_workers=max_workers,
                    log_cb=self._append_log,
                    status_cb=self._set_current_search,
                    result_cb=self._set_last_result,
                    progress_cb=self._set_progress,
                    stop_event=self._stop_event,
                )
                save_dwc_csv(df_out, out_path)
                self._set_current_search("completado.")
                self.after(0, lambda: self.var_bottom_status.set(f"Completado — Guardado en {out_path}"))
                self._append_log(
                    f"Guardado completado en UTF-8 (sep=';', dec='.', quote='\"'): {out_path}"
                )
                self.after(0, lambda: messagebox.showinfo("Listo", f"Proceso finalizado.\nArchivo: {out_path}"))
            except Exception as exc:
                self.after(0, self._close_loading_popup)
                err_msg = str(exc)
                self._set_current_search(f"error ({err_msg})")
                self.after(0, lambda m=err_msg: self.var_bottom_status.set(f"Error: {m}"))
                self._append_log(f"Error: {err_msg}")
                self.after(0, lambda msg=err_msg: messagebox.showerror("Error", msg))
            finally:
                self.after(0, self._close_loading_popup)
                self.after(0, self._reset_buttons)

        self._worker_thread = threading.Thread(target=_worker, daemon=True)
        self._worker_thread.start()

    def _stop_job(self) -> None:
        self._stop_event.set()
        self._set_current_search("deteniendo...")
        self._append_log("Solicitando detención...")

    def _reset_buttons(self) -> None:
        self.btn_run.configure(state="normal")
        self.btn_stop.configure(state="disabled")


if __name__ == "__main__":
    app = GeorefApp()
    app.mainloop()