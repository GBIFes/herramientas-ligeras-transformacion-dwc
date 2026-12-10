"""
RegistroDelIPT
==============
Aplicación de escritorio (Python + tkinter) para el seguimiento de los
datasets del IPT de GBIF.es (https://ipt.gbif.es), instalada en el Registro
de GBIF con la clave 2a3f6a56-7591-4f05-8c4c-a1bb77aa4ea6.

QUÉ HACE EL PROGRAMA
--------------------
1. Sincronización: descarga del Registro de GBIF todos los datasets de la
   instalación y, además, consulta el catálogo HTML del propio IPT
   (ipt/resource?limit=1000) para obtener el subtipo (que el Registro de
   GBIF no publica) y añadir los recursos que el registro no indexa
   (claves internas "ipt:<alias>"). Cada dataset se guarda con su gbif_key,
   DOI, alias, nombre, versión, tipo, subtipo, organización, licencia,
   número de registros, fechas (primera publicación, última publicación y
   renovación) y URLs (recurso, archive, EML y RTF).
2. Base de datos local (SQLite, registro_ipt.db): conserva el estado entre
   sesiones y permite actualizaciones incrementales sin perder datos.
3. DIGITAL.CSIC: consulta el catálogo OAI-PMH de digital.csic.es y marca
   para cada dataset si está depositado allí (Sí/No) y su fecha de
   referencia para el informe del CSIC.
4. Filtros: por fechas de publicación y de actualización (aceptan AAAA,
   AAAA-MM o AAAA-MM-DD; vacío = extremo abierto) y por estado
   (NUEVO, REVISADO, SIN CAMBIO, ACTUALIZADO, SIN VERSION). Cuando un
   dataset no tiene fechas, el estado se deduce de la versión
   (1.0 = SIN CAMBIO, >1.0 = ACTUALIZADO).
5. Informes CSIC: botón "Datasets Nuevos y Actualizados" (todos los
   datasets) y botón "Datasets CSIC" (solo organizaciones del CSIC).
   Clasificación por fechas respecto a la fecha de referencia
   (por defecto 2023-04-26):
     - primera publicación >= referencia  -> nueva incorporación
       (solo se envía la última versión);
     - primera publicación < referencia y última > referencia -> actualización;
     - resto -> no se envía.
   Genera un ZIP (csic_<fecha>.zip) con los EML renombrados como
   eml-<alias>-v<version>.xml.
6. Exportación: CSV y ZIP con los datasets seleccionados en la tabla.
7. Visualización: panel con gráficos de barras (datasets por año,
   por organización y por tipo/subtipo) con desplazamiento vertical y
   horizontal, respetando los filtros activos.
8. Ayuda: texto integrado con el detalle de fuentes, botones y lógica.

INTERFAZ
--------
- Tabla principal con una columna de selección (clic en la cabecera para
  marcar/desmarcar todas las visibles) y ordenación por cualquier columna.
- Doble clic sobre un dataset con DOI abre su página de destino.
- Barra de estado y barra de progreso para las tareas de red, que se
  ejecutan en segundo plano y pueden cancelarse.

REQUISITOS
----------
Solo biblioteca estándar de Python 3.10+ (tkinter, sqlite3, requests no
es necesario: usa urllib). Ejecutar con:  python RegistroDelIPT.py
"""

from calendar import monthrange
from concurrent.futures import ThreadPoolExecutor, as_completed
import csv
from datetime import date, datetime
import io
import json
import os
from pathlib import Path
import re
import sqlite3
import threading
import time
import tkinter as tk
from tkinter import filedialog, font as tkfont, messagebox, ttk
from urllib.parse import quote, urljoin
import webbrowser
import xml.etree.ElementTree as ET
import zipfile

try:
    import requests
    HAS_REQUESTS = True
except ImportError:
    HAS_REQUESTS = False
    import urllib.error
    import urllib.request


APP_DIR = Path(__file__).resolve().parent
DB_FILE = APP_DIR / "registro_ipt.db"

IPT_INSTALLATION_KEY = "2a3f6a56-7591-4f05-8c4c-a1bb77aa4ea6"
REGISTRY_API = "https://api.gbif.org/v1"
IPT_BASE_URL = "https://ipt.gbif.es"
DIGITAL_CSIC_OAI_BASE = "https://digital.csic.es/oai/request"
USER_AGENT = "RegistroDelIPT/2.0"

SORTABLE_COLUMNS = {
    "estado": "estado",
    "digital_csic": "digital_csic COLLATE NOCASE",
    "gbif_key": "gbif_key",
    "alias": "alias COLLATE NOCASE",
    "nombre": "nombre COLLATE NOCASE",
    "version": "version",
    "tipo": "tipo",
    "subtipo": "subtipo",
    "organizacion": "organizacion COLLATE NOCASE",
    "registros": "COALESCE(registros, -1)",
    "fecha_primera_publicacion": "fecha_primera_publicacion",
    "fecha_publicacion": "fecha_publicacion",
    "fecha_renovacion": "fecha_renovacion",
    "doi": "doi",
}

SCHEMA = """
CREATE TABLE IF NOT EXISTS datasets (
    gbif_key TEXT PRIMARY KEY,
    doi TEXT,
    nombre TEXT,
    version TEXT,
    fecha_publicacion TEXT,
    fecha_primera_publicacion TEXT,
    fecha_renovacion TEXT,
    tipo TEXT,
    subtipo TEXT,
    organizacion TEXT,
    licencia TEXT,
    alias TEXT,
    resource_url TEXT,
    archive_url TEXT,
    eml_url TEXT,
    rtf_url TEXT,
    registros INTEGER,
    digital_csic TEXT,
    csic_fecha TEXT,
    sincronizado TEXT
);
CREATE INDEX IF NOT EXISTS idx_datasets_fpub ON datasets (fecha_publicacion);
CREATE INDEX IF NOT EXISTS idx_datasets_fcrea ON datasets (fecha_primera_publicacion);
CREATE INDEX IF NOT EXISTS idx_datasets_fren ON datasets (fecha_renovacion);
"""

DESIRED_COLUMNS = {
    "gbif_key": "TEXT",
    "doi": "TEXT",
    "nombre": "TEXT",
    "version": "TEXT",
    "fecha_publicacion": "TEXT",
    "fecha_primera_publicacion": "TEXT",
    "fecha_renovacion": "TEXT",
    "tipo": "TEXT",
    "subtipo": "TEXT",
    "organizacion": "TEXT",
    "licencia": "TEXT",
    "alias": "TEXT",
    "resource_url": "TEXT",
    "archive_url": "TEXT",
    "eml_url": "TEXT",
    "rtf_url": "TEXT",
    "registros": "INTEGER",
    "digital_csic": "TEXT",
    "csic_fecha": "TEXT",
    "sincronizado": "TEXT",
}

DATE_RE = re.compile(r"^(\d{4})(?:-(\d{1,2})(?:-(\d{1,2}))?)?$")

ROW_IDX = {
    "gbif_key": 0,
    "doi": 1,
    "nombre": 2,
    "version": 3,
    "fecha_publicacion": 4,
    "fecha_primera_publicacion": 5,
    "fecha_renovacion": 6,
    "tipo": 7,
    "subtipo": 8,
    "organizacion": 9,
    "licencia": 10,
    "alias": 11,
    "resource_url": 12,
    "archive_url": 13,
    "eml_url": 14,
    "rtf_url": 15,
    "registros": 16,
    "digital_csic": 17,
    "csic_fecha": 18,
    "sincronizado": 19,
}

REQUIRED_IDX = (
    ROW_IDX["doi"],
    ROW_IDX["nombre"],
    ROW_IDX["version"],
    ROW_IDX["fecha_publicacion"],
    ROW_IDX["fecha_primera_publicacion"],
    ROW_IDX["fecha_renovacion"],
    ROW_IDX["tipo"],
    ROW_IDX["organizacion"],
    ROW_IDX["alias"],
    ROW_IDX["resource_url"],
    ROW_IDX["archive_url"],
    ROW_IDX["eml_url"],
    ROW_IDX["rtf_url"],
    ROW_IDX["registros"],
)

# Orden devuelto por RegistroDatabase.query():
# 0: estado, 1: digital_csic, 2: gbif_key, 3: alias, 4: nombre,
# 5: version, 6: tipo, 7: subtipo, 8: organizacion, 9: registros,
# 10: fecha_primera_publicacion, 11: fecha_publicacion,
# 12: fecha_renovacion, 13: doi, 14: resource_url, 15: archive_url,
# 16: eml_url, 17: rtf_url, 18: csic_fecha
QUERY_ROW_IDX = {
    "gbif_key": 2,
    "doi": 13,
    "nombre": 4,
    "version": 5,
    "fecha_publicacion": 11,
    "fecha_primera_publicacion": 10,
    "fecha_renovacion": 12,
    "tipo": 6,
    "subtipo": 7,
    "organizacion": 8,
    "licencia": None,
    "alias": 3,
    "resource_url": 14,
    "archive_url": 15,
    "eml_url": 16,
    "rtf_url": 17,
    "registros": 9,
    "digital_csic": 1,
    "csic_fecha": 18,
    "sincronizado": None,
}

ZIP_FORMATS = {
    "dwca": {
        "label": "Datos como un archivo DwC-A",
        "folder": "datos",
        "ext": ".zip",
    },
    "eml": {
        "label": "Metadatos como un archivo EML",
        "folder": "metadatos",
        "ext": ".xml",
    },
    "rtf": {
        "label": "Metadatos como un archivo RTF",
        "folder": "metadatos",
        "ext": ".rtf",
    },
}

HELP_TEXT = """GUIA COMPLETA - REGISTRO DEL IPT DE GBIF.ES

QUE DATOS RECUPERA Y DE DONDE
  - Registro GBIF (api.gbif.org, instalacion 'GBIF Spain IPT'):
    los datasets indexados (537). Da codigo, DOI, version, fechas,
    tipo, organizacion y endpoints. IMPORTANTE: el registro GBIF
    NO publica el subtipo; por eso la columna Subtipo se rellena
    desde el propio IPT (ver abajo).
  - Tabla HTML del IPT (ipt.gbif.es/ipt/resource): los 603 recursos
    alojados. De ahi salen el SUBTIPO y los ~66 recursos que el
    registro GBIF no indexa (normalmente metadata-only nunca
    publicados hacia GBIF); estos se guardan con codigo 'ipt:<alias>'
    y con las fechas de la tabla del IPT (sin primera publicacion).
  - DIGITAL.CSIC (OAI-PMH): para marcar si el dataset ya esta
    depositado (columna Digital-CSIC: Si / No).

BOTONES
  - Sincronizar recursos del IPT: descarga el listado GBIF + detalle
    por dataset + catalogo HTML del IPT (subtipo y recursos solo-IPT)
    + versiones del RSS + cruce con DIGITAL.CSIC.
  - Completar huecos: reintenta registros con campos vacios sin
    sobrescribir datos ya presentes.
  - Comprobar DIGITAL.CSIC: consulta OAI-PMH de digital.csic.es y
    actualiza la columna Digital-CSIC (Si / No). Si hay fallo de
    comunicacion, deja vacio ("") para no inducir a error.
  - Datasets Nuevos y Actualizados: INFORME GENERAL del IPT. Si el
    dataset tiene Digital-CSIC = 'No', va a nuevas_incorporaciones;
    si tiene Digital-CSIC = 'Si' y su fecha del IPT es posterior a
    la fecha registrada en DIGITAL.CSIC, va a actualizaciones. Si no
    se pudo verificar en DIGITAL.CSIC (vacio), usa como respaldo la
    fecha de referencia solicitada en el dialogo.
  - Datasets CSIC: el mismo informe restringido a los institutos del
    CSIC. Se identifican porque la organizacion termina en '(CSIC)'
    (o por la lista de institutos conocidos: EBD, IBB, CEAB, RJB,
    EEZ, EEZA, CIFOR/INIA, ICM, centros oceanograficos del IEO,
    IMEDEA, IPE, MNCN, IATS, IREC, ICMAN).
  - Doble clic sobre un registro: abre el enlace del DOI.
"""


def _is_empty(val) -> bool:
    return val is None or (isinstance(val, str) and not val.strip())


def row_is_complete(row: tuple) -> bool:
    return not any(_is_empty(row[i]) for i in REQUIRED_IDX)


def merge_rows(old: tuple, new: tuple) -> tuple:
    return tuple(
        new_val if _is_empty(old_val) and not _is_empty(new_val) else old_val
        for old_val, new_val in zip(old, new)
    )


def row_from_query(qrow: tuple) -> tuple:
    return tuple(
        None if QUERY_ROW_IDX[name] is None else qrow[QUERY_ROW_IDX[name]]
        for name in ROW_IDX
    )


# ------------------------------------------------------------------
# Resolucion y generalizacion de fechas (AAAA, AAAA-MM, AAAA-MM-DD)
# ------------------------------------------------------------------

def _prev_month(year: int, month: int) -> tuple[int, int]:
    return (year - 1, 12) if month == 1 else (year, month - 1)


def _next_month(year: int, month: int) -> tuple[int, int]:
    return (year + 1, 1) if month == 12 else (year, month + 1)


def resolve_start_date(raw: str | None) -> str | None:
    if raw is None:
        return None
    val = raw.strip()
    if not val:
        return None

    m = DATE_RE.match(val)
    if not m:
        raise ValueError(
            f"Fecha inicial no valida ('{val}'). Use AAAA, AAAA-MM o AAAA-MM-DD."
        )

    year = int(m.group(1))
    month_str = m.group(2)
    day_str = m.group(3)

    if day_str is not None:
        month = int(month_str)
        day = int(day_str)
        try:
            return date(year, month, day).isoformat()
        except ValueError as exc:
            raise ValueError(f"Fecha inicial inexistente ('{val}').") from exc

    if month_str is not None:
        month = int(month_str)
        if not 1 <= month <= 12:
            raise ValueError(f"Mes no valido en fecha inicial ('{val}').")
        ny, nm = _next_month(year, month)
        return date(ny, nm, 1).isoformat()

    return date(year + 1, 1, 1).isoformat()


def resolve_end_date(raw: str | None) -> str | None:
    if raw is None:
        return None
    val = raw.strip()
    if not val:
        return None

    m = DATE_RE.match(val)
    if not m:
        raise ValueError(
            f"Fecha final no valida ('{val}'). Use AAAA, AAAA-MM o AAAA-MM-DD."
        )

    year = int(m.group(1))
    month_str = m.group(2)
    day_str = m.group(3)

    if day_str is not None:
        month = int(month_str)
        day = int(day_str)
        try:
            return date(year, month, day).isoformat()
        except ValueError as exc:
            raise ValueError(f"Fecha final inexistente ('{val}').") from exc

    if month_str is not None:
        month = int(month_str)
        if not 1 <= month <= 12:
            raise ValueError(f"Mes no valido en fecha final ('{val}').")
        py, pm = _prev_month(year, month)
        last_day = monthrange(py, pm)[1]
        return date(py, pm, last_day).isoformat()

    return date(year - 1, 12, 31).isoformat()


def parse_reference_date(raw: str | None) -> str:
    val = (raw or "").strip()
    m = DATE_RE.match(val)
    if not m:
        raise ValueError(
            f"Fecha de referencia no valida ('{val}'). Use AAAA-MM-DD."
        )
    year = int(m.group(1))
    month = int(m.group(2)) if m.group(2) else 1
    day = int(m.group(3)) if m.group(3) else 1
    if not 1 <= month <= 12:
        raise ValueError(f"Mes no valido en la fecha ('{val}').")
    try:
        return date(year, month, day).isoformat()
    except ValueError as exc:
        raise ValueError(f"Fecha inexistente ('{val}').") from exc


def _norm_date_expr(col: str) -> str:
    return f"SUBSTR(TRIM(COALESCE({col}, '')), 1, 10)"


def _in_range_sql(
    col: str, p_ini: str, p_fin: str, has_ini: bool, has_fin: bool
) -> str:
    norm = _norm_date_expr(col)
    parts = [f"{norm} <> ''"]
    if has_ini:
        parts.append(f"{norm} >= :{p_ini}")
    if has_fin:
        parts.append(f"{norm} <= :{p_fin}")
    return "(" + " AND ".join(parts) + ")"


def _pub_estado_sql(pub_ini: str | None, pub_fin: str | None) -> tuple[str, dict]:
    if not pub_ini and not pub_fin:
        norm_ver = "TRIM(COALESCE(version, ''))"
        expr = (
            f"CASE WHEN {norm_ver} = '' THEN 'SIN VERSION' "
            f"WHEN {norm_ver} IN ('1', '1.0', 'v1.0', 'V1.0') THEN 'SIN CAMBIO' "
            f"ELSE 'ACTUALIZADO' END"
        )
        return expr, {}

    params = {"pub_ini": pub_ini, "pub_fin": pub_fin}
    first_in = _in_range_sql(
        "fecha_primera_publicacion", "pub_ini", "pub_fin", bool(pub_ini), bool(pub_fin)
    )
    last_in = _in_range_sql(
        "fecha_publicacion", "pub_ini", "pub_fin", bool(pub_ini), bool(pub_fin)
    )

    norm_first = _norm_date_expr("fecha_primera_publicacion")
    if pub_ini:
        first_before = f"({norm_first} <> '' AND {norm_first} < :pub_ini)"
    else:
        first_before = f"({norm_first} <> '' AND {norm_first} <= :pub_fin)"

    expr = (
        f"CASE WHEN {first_in} THEN 'NUEVO' "
        f"WHEN {first_before} AND {last_in} THEN 'REVISADO' "
        f"ELSE 'SIN CAMBIO' END"
    )
    return expr, params


# ------------------------------------------------------------------
# Utilidades de datos, DOI, endpoints y nombres de salida
# ------------------------------------------------------------------

CSIC_ORG_KEYWORDS = (
    "estacion biologica de donana",
    "institut botanic de barcelona",
    "instituto botanico de barcelona",
    "centro de estudios avanzados de blanes",
    "real jardin botanico",
    "estacion experimental del zaidin",
    "estacion experimental de zonas aridas",
    "ciencias forestales",
    "recursos fitogeneticos",
    "ciencias del mar",
    "ciencias marinas de andalucia",
    "acuicultura de torre de la sal",
    "oceanografico",
    "pirenaico de ecologia",
    "mediterraneo de estudios avanzados",
    "ciencias naturales",
    "cinegeticos",
)


def _norm_text(val: str) -> str:
    replacements = {
        "á": "a", "é": "e", "í": "i",
        "ó": "o", "ú": "u", "à": "a",
        "è": "e", "ò": "o", "ï": "i",
        "ü": "u", "ç": "c", "ñ": "n",
    }
    lower = (val or "").lower()
    return "".join(
        replacements.get(ch, ch) for ch in lower
    )


def is_csic_organization(organizacion: str | None) -> bool:
    """
    True si la organizacion pertenece al CSIC. Regla
    principal: nombre con '(CSIC)'. Respaldo: lista de
    institutos CSIC conocidos (por si el nombre cambia).
    """
    norm = _norm_text(organizacion or "")

    if not norm:
        return False

    if "(csic)" in norm or "csic_" in norm:
        return True

    return any(kw in norm for kw in CSIC_ORG_KEYWORDS)


def clean_doi(raw_doi: str | None) -> str | None:
    if not raw_doi:
        return None
    val = raw_doi.strip()
    if not val:
        return None
    lower = val.lower()
    for prefix in (
        "https://doi.org/",
        "http://doi.org/",
        "https://dx.doi.org/",
        "http://dx.doi.org/",
    ):
        if lower.startswith(prefix):
            val = val[len(prefix):].strip()
            break
    if val.lower().startswith("doi:"):
        val = val[4:].strip()
    return val or None


def build_doi_url(raw_doi: str | None) -> str | None:
    cleaned = clean_doi(raw_doi)
    return f"https://doi.org/{cleaned}" if cleaned else None


def extract_alias_from_url(url: str | None) -> str | None:
    if not url:
        return None
    m = re.search(r"[?&]r=([^&#]+)", url)
    if m:
        return m.group(1).strip()
    return None


def _sanitize_filename_part(val: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]+", "_", val.strip()).strip("_")


def format_version_tag(raw_version: str | None) -> str:
    v = (raw_version or "").strip()
    if not v:
        return ""
    if v.lower().startswith("v"):
        return f"v{v[1:]}"
    return f"v{v}"


def build_eml_filename(
    resource_alias: str | None,
    version: str | None,
    fallback_id: str | None = None,
) -> str:
    res_name = _sanitize_filename_part(resource_alias or fallback_id or "recurso")
    ver_tag = _sanitize_filename_part(format_version_tag(version))
    if ver_tag:
        return f"eml-{res_name}-{ver_tag}.xml"
    return f"eml-{res_name}.xml"


def parse_endpoints(endpoints: list[dict] | None) -> dict[str, str | None]:
    alias: str | None = None
    resource_url: str | None = None
    archive_url: str | None = None
    eml_url: str | None = None
    rtf_url: str | None = None

    for ep in endpoints or []:
        url = (ep.get("url") or "").strip()
        ep_type = (ep.get("type") or "").upper()
        if not url:
            continue

        found_alias = extract_alias_from_url(url)
        if found_alias and not alias:
            alias = found_alias

        if "resource?r=" in url and not resource_url:
            resource_url = url

        if "archive.do" in url or ep_type == "DWC_ARCHIVE":
            if not archive_url:
                archive_url = url
        elif "eml.do" in url or ep_type == "EML":
            if not eml_url:
                eml_url = url
        elif "rtf.do" in url and not rtf_url:
            rtf_url = url

    if alias:
        if not resource_url:
            resource_url = f"{IPT_BASE_URL}/resource?r={alias}"
        if not archive_url:
            archive_url = f"{IPT_BASE_URL}/archive.do?r={alias}"
        if not eml_url:
            eml_url = f"{IPT_BASE_URL}/eml.do?r={alias}"
        if not rtf_url:
            rtf_url = f"{IPT_BASE_URL}/rtf.do?r={alias}"

    return {
        "alias": alias,
        "resource_url": resource_url,
        "archive_url": archive_url,
        "eml_url": eml_url,
        "rtf_url": rtf_url,
    }


def extract_publisher_from_eml(xml_bytes: bytes | None) -> str:
    if not xml_bytes:
        return ""
    try:
        root = ET.fromstring(xml_bytes)
    except ET.ParseError:
        return ""

    def _text_of(parent: ET.Element, suffix: str) -> str:
        for el in parent.iter():
            if el.tag.endswith(suffix) and el.text and el.text.strip():
                return el.text.strip()
        return ""

    for section in ("publisher", "metadataProvider", "creator", "contact"):
        for elem in root.iter():
            if elem.tag.endswith(section):
                org = _text_of(elem, "organizationName")
                if org:
                    return org
                sur = _text_of(elem, "surName")
                given = _text_of(elem, "givenName")
                full_name = " ".join(p for p in (given, sur) if p).strip()
                if full_name:
                    return full_name

    return ""


def extract_alias_from_eml(xml_bytes: bytes | None) -> str | None:
    if not xml_bytes:
        return None
    try:
        text = xml_bytes.decode("utf-8", errors="ignore")
        m = re.search(r"https?://[^\"'<\s]+/resource\?r=([A-Za-z0-9._-]+)", text)
        if m:
            return m.group(1).strip()
    except Exception:
        pass
    return None


def extract_version_from_eml(xml_bytes: bytes | None) -> str | None:
    if not xml_bytes:
        return None
    try:
        text = xml_bytes.decode("utf-8", errors="ignore")
    except Exception:
        return None

    m = re.search(r'packageId="[^"]*?[vV](\d+\.\d+)"', text)
    if m:
        return m.group(1)

    m = re.search(r"[Vv]ersi[oó]n\s+(\d+\.\d+)", text)
    if m:
        return m.group(1)

    return None


def parse_ipt_rss_versions(xml_bytes: bytes | None) -> dict[str, str]:
    result: dict[str, str] = {}
    if not xml_bytes:
        return result
    try:
        root = ET.fromstring(xml_bytes)
    except ET.ParseError:
        return result

    for item in root.iter("item"):
        title = (item.findtext("title") or "").strip()
        link = (item.findtext("link") or "").strip()
        alias = extract_alias_from_url(link)
        m = re.search(r"[Vv]ersi[oó]n\s+(\d+\.\d+)\s*$", title)
        if alias and m:
            result[alias] = m.group(1)
    return result


def extract_organization(
    dataset: dict,
    org_lookup: dict[str, str] | None = None,
    search_item: dict | None = None,
) -> str:
    sources = [dataset]
    if search_item:
        sources.append(search_item)

    for src in sources:
        for key_name in (
            "publishingOrganizationTitle",
            "organizationTitle",
            "publisher",
        ):
            val = src.get(key_name)
            if isinstance(val, str) and val.strip():
                return val.strip()
            if isinstance(val, dict):
                t = (val.get("title") or val.get("name") or "").strip()
                if t:
                    return t

    for src in sources:
        org_key = (src.get("publishingOrganizationKey") or "").strip()
        if org_key and org_lookup and org_lookup.get(org_key):
            return org_lookup[org_key]

    for src in sources:
        org_key = (src.get("publishingOrganizationKey") or "").strip()
        if org_key:
            return org_key

    return ""


def build_row(
    dataset: dict,
    now_iso: str,
    org_lookup: dict[str, str] | None = None,
    search_item: dict | None = None,
    extra_endpoints: list[dict] | None = None,
    eml_bytes: bytes | None = None,
    digital_csic: str | None = None,
    csic_fecha: str | None = None,
) -> tuple:
    merged_eps = list(dataset.get("endpoints") or [])
    if search_item:
        merged_eps.extend(search_item.get("endpoints") or [])
    if extra_endpoints:
        merged_eps.extend(extra_endpoints)

    ep_info = parse_endpoints(merged_eps)
    alias = ep_info["alias"]
    if not alias and eml_bytes:
        alias = extract_alias_from_eml(eml_bytes)
        if alias:
            ep_info = parse_endpoints(
                merged_eps + [{"url": f"{IPT_BASE_URL}/resource?r={alias}"}]
            )

    raw_records = dataset.get("recordCount")
    if raw_records is None and search_item:
        raw_records = search_item.get("recordCount")
    try:
        records = int(raw_records) if raw_records is not None else None
    except (TypeError, ValueError):
        records = None

    org = extract_organization(dataset, org_lookup, search_item)
    if not org and eml_bytes:
        org = extract_publisher_from_eml(eml_bytes)

    doi = dataset.get("doi") or (search_item.get("doi") if search_item else None)
    title = dataset.get("title") or (search_item.get("title") if search_item else None)
    version_val = dataset.get("version")
    if version_val is None and search_item:
        version_val = search_item.get("version")

    pub_date = (
        dataset.get("pubDate")
        or (search_item.get("pubDate") if search_item else "")
        or (search_item.get("publicationDate") if search_item else "")
        or ""
    )[:10]
    created_date = (
        dataset.get("created")
        or (search_item.get("created") if search_item else "")
        or ""
    )[:10]
    modified_date = (
        dataset.get("modified")
        or (search_item.get("modified") if search_item else "")
        or ""
    )[:10]
    ds_type = dataset.get("type") or (search_item.get("type") if search_item else None)
    ds_subtype = dataset.get("subtype") or (
        search_item.get("subtype") if search_item else None
    )
    license_val = dataset.get("license") or (
        search_item.get("license") if search_item else None
    )

    return (
        dataset.get("key") or (search_item.get("key") if search_item else None),
        doi,
        title,
        str(version_val) if version_val is not None else None,
        pub_date,
        created_date,
        modified_date,
        ds_type,
        ds_subtype,
        org,
        license_val,
        alias,
        ep_info["resource_url"],
        ep_info["archive_url"],
        ep_info["eml_url"],
        ep_info["rtf_url"],
        records,
        digital_csic or "",
        csic_fecha or "",
        now_iso,
    )


def _normalize_text(val: str | None) -> str:
    if not val:
        return ""
    return " ".join(val.lower().strip().split())


def match_in_digital_csic(
    csic_index: dict[str, dict],
    doi: str | None,
    nombre: str | None,
) -> dict | None:
    c_doi = clean_doi(doi)
    if c_doi and f"doi:{c_doi.lower()}" in csic_index:
        return csic_index[f"doi:{c_doi.lower()}"]

    norm_title = _normalize_text(nombre)
    if norm_title and f"tit:{norm_title}" in csic_index:
        return csic_index[f"tit:{norm_title}"]

    return None


# ------------------------------------------------------------------
# Cliente del registro GBIF, DIGITAL.CSIC y resolucion por DOI
# ------------------------------------------------------------------

class GBIFRegistryClient:
    def __init__(self, max_retries: int = 3):
        self.max_retries = max_retries
        self._local = threading.local()
        self._org_cache: dict[str, str] = {}
        self._org_lock = threading.Lock()
        self._doi_meta_cache: dict[str, dict] = {}
        self._doi_lock = threading.Lock()

    def _get_session(self):
        if not HAS_REQUESTS:
            return None
        sess = getattr(self._local, "session", None)
        if sess is None:
            sess = requests.Session()
            sess.headers.update({"User-Agent": USER_AGENT})
            self._local.session = sess
        return sess

    def _request_bytes(
        self, url: str, timeout: int = 45, allow_redirects: bool = True
    ) -> tuple[bytes, str]:
        last_exc: Exception | None = None
        for attempt in range(1, self.max_retries + 1):
            try:
                if HAS_REQUESTS:
                    resp = self._get_session().get(
                        url, timeout=timeout, allow_redirects=allow_redirects
                    )
                    if (
                        resp.status_code in (429, 500, 502, 503, 504)
                        and attempt < self.max_retries
                    ):
                        time.sleep(0.5 * attempt)
                        continue
                    resp.raise_for_status()
                    return resp.content, str(resp.url)

                req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
                with urllib.request.urlopen(req, timeout=timeout) as resp:
                    return resp.read(), resp.geturl()
            except Exception as exc:
                last_exc = exc
                if attempt < self.max_retries:
                    time.sleep(0.5 * attempt)
                else:
                    raise last_exc from exc
        raise RuntimeError("Fallo inesperado en peticion HTTP")

    def get_json(self, url: str) -> dict:
        data, _ = self._request_bytes(url, timeout=45)
        return json.loads(data.decode("utf-8"))

    def list_installation_datasets(
        self, cancel_event: threading.Event | None = None
    ) -> tuple[list[dict], dict[str, str]]:
        by_key: dict[str, dict] = {}
        org_titles: dict[str, str] = {}

        # 1) /v1/dataset/search?installationKey=...
        offset = 0
        limit = 100
        while True:
            if cancel_event and cancel_event.is_set():
                return list(by_key.values()), org_titles
            url = (
                f"{REGISTRY_API}/dataset/search"
                f"?installationKey={IPT_INSTALLATION_KEY}"
                f"&limit={limit}&offset={offset}"
            )
            page = self.get_json(url)
            results = page.get("results", [])
            for item in results:
                k = (item.get("key") or "").strip()
                if k:
                    by_key[k] = item
                org_key = (item.get("publishingOrganizationKey") or "").strip()
                org_title = (item.get("publishingOrganizationTitle") or "").strip()
                if org_key and org_title:
                    org_titles[org_key] = org_title
            if page.get("endOfRecords", True) or not results:
                break
            offset += limit

        # 2) /v1/installation/{key}/dataset para incluir recursos no indexados en search
        offset = 0
        while True:
            if cancel_event and cancel_event.is_set():
                break
            url = (
                f"{REGISTRY_API}/installation/{IPT_INSTALLATION_KEY}/dataset"
                f"?limit={limit}&offset={offset}"
            )
            try:
                page = self.get_json(url)
            except Exception:
                break
            results = page.get("results", [])
            for item in results:
                k = (item.get("key") or "").strip()
                if k and k not in by_key:
                    by_key[k] = item
            if page.get("endOfRecords", True) or not results:
                break
            offset += limit

        return list(by_key.values()), org_titles

    def get_dataset(self, key: str) -> dict:
        return self.get_json(f"{REGISTRY_API}/dataset/{key}")

    def get_dataset_endpoints(self, key: str) -> list[dict]:
        try:
            data = self.get_json(f"{REGISTRY_API}/dataset/{key}/endpoint")
            if isinstance(data, list):
                return data
            if isinstance(data, dict) and isinstance(data.get("results"), list):
                return data["results"]
        except Exception:
            pass
        return []

    def get_dataset_document_bytes(self, key: str) -> bytes | None:
        try:
            data, _ = self._request_bytes(
                f"{REGISTRY_API}/dataset/{key}/document", timeout=30
            )
            return data
        except Exception:
            return None

    def get_organization_title(self, org_key: str) -> str:
        if not org_key:
            return ""
        with self._org_lock:
            if org_key in self._org_cache:
                return self._org_cache[org_key]

        title = ""
        try:
            data = self.get_json(f"{REGISTRY_API}/organization/{org_key}")
            title = (data.get("title") or "").strip()
        except Exception:
            title = ""

        with self._org_lock:
            self._org_cache[org_key] = title
        return title

    def resolve_by_doi(
        self, raw_doi: str | None, expected_gbif_key: str | None = None
    ) -> dict:
        cleaned = clean_doi(raw_doi)
        if not cleaned:
            return {}

        cache_key = f"{cleaned}|{expected_gbif_key or ''}"
        with self._doi_lock:
            if cache_key in self._doi_meta_cache:
                return dict(self._doi_meta_cache[cache_key])

        info: dict = {
            "doi_url": f"https://doi.org/{cleaned}",
            "resolved_url": None,
            "alias": None,
            "archive_url": None,
            "eml_url": None,
            "rtf_url": None,
        }

        candidates: list[dict] = []
        if "/" in cleaned:
            prefix, suffix = cleaned.split("/", 1)
            try:
                ds_by_doi = self.get_json(
                    f"{REGISTRY_API}/dataset/doi/{quote(prefix)}/{quote(suffix)}"
                )
                if isinstance(ds_by_doi, dict) and ds_by_doi.get("key"):
                    if not expected_gbif_key or ds_by_doi.get("key") == expected_gbif_key:
                        candidates.append(ds_by_doi)
            except Exception:
                pass

        if not candidates:
            try:
                search_res = self.get_json(
                    f"{REGISTRY_API}/dataset?doi={quote(cleaned)}"
                )
                for item in search_res.get("results", []):
                    item_doi = (clean_doi(item.get("doi")) or "").lower()
                    if expected_gbif_key and item.get("key") == expected_gbif_key:
                        candidates.insert(0, item)
                    elif item_doi == cleaned.lower():
                        candidates.append(item)
            except Exception:
                pass

        for cand in candidates:
            eps = parse_endpoints(cand.get("endpoints") or [])
            if eps["alias"] and not info["alias"]:
                info["alias"] = eps["alias"]
            if eps["archive_url"] and not info["archive_url"]:
                info["archive_url"] = eps["archive_url"]
            if eps["eml_url"] and not info["eml_url"]:
                info["eml_url"] = eps["eml_url"]
            if eps["rtf_url"] and not info["rtf_url"]:
                info["rtf_url"] = eps["rtf_url"]

        try:
            _, final_url = self._request_bytes(
                info["doi_url"], timeout=30, allow_redirects=True
            )
            info["resolved_url"] = final_url
            found_alias = extract_alias_from_url(final_url)
            if found_alias and not info["alias"]:
                info["alias"] = found_alias
            if found_alias:
                base_ipt = (
                    final_url.split("/resource", 1)[0]
                    if "/resource" in final_url
                    else IPT_BASE_URL
                )
                info["archive_url"] = (
                    info["archive_url"] or f"{base_ipt}/archive.do?r={found_alias}"
                )
                info["eml_url"] = (
                    info["eml_url"] or f"{base_ipt}/eml.do?r={found_alias}"
                )
                info["rtf_url"] = (
                    info["rtf_url"] or f"{base_ipt}/rtf.do?r={found_alias}"
                )
        except Exception:
            pass

        with self._doi_lock:
            self._doi_meta_cache[cache_key] = dict(info)
        return info

    def download_bytes(self, url: str) -> tuple[bytes, str]:
        return self._request_bytes(url, timeout=60, allow_redirects=True)

    def fetch_ipt_rss_versions(self) -> dict[str, str]:
        try:
            data, _ = self._request_bytes(f"{IPT_BASE_URL}/rss.do", timeout=60)
            return parse_ipt_rss_versions(data)
        except Exception:
            return {}

    def fetch_ipt_catalog(self) -> dict[str, dict]:
        """
        Descarga la tabla HTML de recursos del IPT
        (ipt/resource?limit=1000) y devuelve un mapa
        alias -> {nombre, organizacion, tipo, subtipo,
        registros, fecha_publicacion, fecha_renovacion}.
        Cubre TODOS los recursos del IPT, incluidos los
        ~66 que el registro GBIF no indexa.
        """
        try:
            data, _ = self._request_bytes(
                f"{IPT_BASE_URL}/ipt/resource?limit=1000",
                timeout=120,
            )
            html = data.decode("utf-8", errors="ignore")
        except Exception:
            return {}

        def _cell_text(cell: str) -> str:
            txt = re.sub(r"<[^>]+>", " ", cell)
            txt = (
                txt.replace("&nbsp;", " ")
                .replace("&amp;", "&")
                .replace("&aacute;", "á")
                .replace("&eacute;", "é")
                .replace("&iacute;", "í")
                .replace("&oacute;", "ó")
                .replace("&uacute;", "ú")
                .replace("&ntilde;", "ñ")
                .replace("&Ntilde;", "Ñ")
            )
            return re.sub(r"\s+", " ", txt).strip()

        catalog: dict[str, dict] = {}

        for row_html in re.findall(
            r"<tr[^>]*>(.*?)</tr>", html, re.S | re.I
        ):
            if "resource?r=" not in row_html:
                continue

            cells = [
                _cell_text(c)
                for c in re.findall(
                    r"<td[^>]*>(.*?)</td>",
                    row_html,
                    re.S | re.I,
                )
            ]

            m = re.search(
                r"resource\?r=([A-Za-z0-9._\-]+)",
                row_html,
            )
            if not m:
                continue

            alias = m.group(1)

            def _get(i: int) -> str:
                return (
                    cells[i]
                    if len(cells) > i
                    else ""
                )

            registros_txt = _get(5).replace(
                ".", ""
            ).replace(",", "")

            try:
                registros: int | None = (
                    int(registros_txt)
                    if registros_txt.isdigit()
                    else None
                )
            except ValueError:
                registros = None

            catalog[alias] = {
                "nombre": _get(1),
                "organizacion": _get(2),
                "tipo": _get(3),
                "subtipo": _get(4),
                "registros": registros,
                "fecha_publicacion": _get(7)[:10],
                "fecha_renovacion": _get(6)[:10],
            }

        return catalog

    def fetch_digital_csic_catalog(
        self,
        oai_url: str = DIGITAL_CSIC_OAI_BASE,
        set_spec: str | None = None,
        cancel_event: threading.Event | None = None,
    ) -> dict[str, dict]:
        index: dict[str, dict] = {}
        resumption_token: str | None = None

        while True:
            if cancel_event and cancel_event.is_set():
                break

            if resumption_token:
                url = (
                    f"{oai_url}?verb=ListRecords"
                    f"&resumptionToken={quote(resumption_token)}"
                )
            else:
                url = f"{oai_url}?verb=ListRecords&metadataPrefix=oai_dc"
                if set_spec:
                    url += f"&set={quote(set_spec)}"

            raw_bytes, _ = self.download_bytes(url)
            root = ET.fromstring(raw_bytes)

            err_el = root.find(".//{http://www.openarchives.org/OAI/2.0/}error")
            if err_el is not None:
                code = (err_el.attrib.get("code") or "").strip()
                msg = (err_el.text or "").strip() or code
                if code == "noRecordsMatch" and index:
                    break
                raise RuntimeError(f"OAI DIGITAL.CSIC ({code}): {msg}")

            records = root.findall(".//{http://www.openarchives.org/OAI/2.0/}record")
            for rec in records:
                header = rec.find("{http://www.openarchives.org/OAI/2.0/}header")
                if header is not None and header.attrib.get("status") == "deleted":
                    continue

                dc = rec.find(".//{http://purl.org/dc/elements/1.1/}dc")
                if dc is None:
                    continue

                titles = [
                    (el.text or "").strip()
                    for el in dc.findall("{http://purl.org/dc/elements/1.1/}title")
                    if (el.text or "").strip()
                ]
                dates = [
                    (el.text or "").strip()[:10]
                    for el in dc.findall("{http://purl.org/dc/elements/1.1/}date")
                    if (el.text or "").strip()
                ]
                identifiers = [
                    (el.text or "").strip()
                    for el in dc.findall("{http://purl.org/dc/elements/1.1/}identifier")
                    if (el.text or "").strip()
                ]

                found_doi: str | None = None
                found_handle: str | None = None
                for ident in identifiers:
                    c_doi = clean_doi(ident)
                    if c_doi and not found_doi:
                        found_doi = c_doi.lower()
                    if "10261/" in ident and not found_handle:
                        found_handle = ident.strip()

                valid_dates = sorted(
                    d for d in dates if re.match(r"^\d{4}-\d{2}-\d{2}$", d)
                )
                item_info = {
                    "handle": found_handle or "",
                    "doi": found_doi or "",
                    "titulo": titles[0] if titles else "",
                    "fecha": valid_dates[-1] if valid_dates else "",
                }

                if found_doi:
                    index[f"doi:{found_doi}"] = item_info
                if found_handle:
                    index[f"hdl:{found_handle.lower()}"] = item_info
                for t in titles:
                    norm_t = _normalize_text(t)
                    if norm_t:
                        index[f"tit:{norm_t}"] = item_info

            token_el = root.find(
                ".//{http://www.openarchives.org/OAI/2.0/}resumptionToken"
            )
            token_text = (token_el.text or "").strip() if token_el is not None else ""
            if token_text:
                resumption_token = token_text
            else:
                break

        return index


# ------------------------------------------------------------------
# Base de datos
# ------------------------------------------------------------------

class RegistroDatabase:
    def __init__(self, db_path: Path = DB_FILE):
        self.db_path = db_path
        self._lock = threading.Lock()
        self.ensure_database()

    def _connect(self) -> sqlite3.Connection:
        return sqlite3.connect(str(self.db_path), timeout=30)

    def ensure_database(self):
        with self._lock:
            conn = self._connect()
            try:
                conn.executescript(SCHEMA)
                cols = [
                    r[1] for r in conn.execute("PRAGMA table_info(datasets)").fetchall()
                ]
                for col, ddl in DESIRED_COLUMNS.items():
                    if col not in cols:
                        conn.execute(f"ALTER TABLE datasets ADD COLUMN {col} {ddl}")
                conn.commit()
            finally:
                conn.close()

    def sync_all(self, rows: list[tuple]):
        with self._lock:
            conn = self._connect()
            try:
                conn.execute("BEGIN TRANSACTION")
                conn.executemany(
                    """
                    INSERT INTO datasets (
                        gbif_key, doi, nombre, version,
                        fecha_publicacion, fecha_primera_publicacion,
                        fecha_renovacion, tipo, subtipo, organizacion,
                        licencia, alias, resource_url, archive_url,
                        eml_url, rtf_url, registros, digital_csic,
                        csic_fecha, sincronizado
                    )
                    VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                    ON CONFLICT(gbif_key) DO UPDATE SET
                        doi = excluded.doi,
                        nombre = excluded.nombre,
                        version = excluded.version,
                        fecha_publicacion = excluded.fecha_publicacion,
                        fecha_primera_publicacion = excluded.fecha_primera_publicacion,
                        fecha_renovacion = excluded.fecha_renovacion,
                        tipo = excluded.tipo,
                        subtipo = excluded.subtipo,
                        organizacion = excluded.organizacion,
                        licencia = excluded.licencia,
                        alias = excluded.alias,
                        resource_url = excluded.resource_url,
                        archive_url = excluded.archive_url,
                        eml_url = excluded.eml_url,
                        rtf_url = excluded.rtf_url,
                        registros = excluded.registros,
                        digital_csic = CASE
                            WHEN COALESCE(excluded.digital_csic, '') <> ''
                            THEN excluded.digital_csic
                            ELSE datasets.digital_csic
                        END,
                        csic_fecha = CASE
                            WHEN COALESCE(excluded.csic_fecha, '') <> ''
                            THEN excluded.csic_fecha
                            ELSE datasets.csic_fecha
                        END,
                        sincronizado = excluded.sincronizado
                    """,
                    rows,
                )

                if rows:
                    conn.execute(
                        "CREATE TEMP TABLE IF NOT EXISTS _seen_keys (k TEXT PRIMARY KEY)"
                    )
                    conn.execute("DELETE FROM _seen_keys")
                    conn.executemany(
                        "INSERT OR IGNORE INTO _seen_keys (k) VALUES (?)",
                        [(r[0],) for r in rows if r[0]],
                    )
                    conn.execute(
                        "DELETE FROM datasets WHERE gbif_key NOT IN (SELECT k FROM _seen_keys)"
                    )
                    conn.execute("DROP TABLE _seen_keys")
                else:
                    conn.execute("DELETE FROM datasets")

                conn.commit()
            except Exception:
                conn.rollback()
                raise
            finally:
                conn.close()

    def update_digital_csic_statuses(self, updates: list[tuple[str, str, str]]):
        """
        Actualiza (gbif_key, digital_csic, csic_fecha) donde digital_csic es
        'Si', 'No' o ''.
        """
        with self._lock:
            conn = self._connect()
            try:
                conn.execute("BEGIN TRANSACTION")
                conn.executemany(
                    """
                    UPDATE datasets
                    SET digital_csic = ?, csic_fecha = ?
                    WHERE gbif_key = ?
                    """,
                    [(flag, fecha, key) for key, flag, fecha in updates],
                )
                conn.commit()
            except Exception:
                conn.rollback()
                raise
            finally:
                conn.close()

    def count_incomplete(self) -> int:
        with self._lock:
            conn = self._connect()
            try:
                rows = conn.execute(
                    """
                    SELECT gbif_key, doi, nombre, version,
                           fecha_publicacion, fecha_primera_publicacion,
                           fecha_renovacion, tipo, subtipo, organizacion,
                           licencia, alias, resource_url, archive_url,
                           eml_url, rtf_url, registros, digital_csic,
                           csic_fecha, sincronizado
                    FROM datasets
                    """
                ).fetchall()
            finally:
                conn.close()

        return sum(1 for r in rows if not row_is_complete(r))

    def update_missing(self, row: tuple):
        asignaciones = []
        params: dict = {"gbif_key": row[ROW_IDX["gbif_key"]]}

        for name, idx in ROW_IDX.items():
            if name in ("gbif_key", "sincronizado", "digital_csic", "csic_fecha"):
                continue
            val = row[idx]
            if _is_empty(val):
                continue
            asignaciones.append(
                f"{name} = CASE WHEN COALESCE({name}, '') = '' "
                f"THEN :{name} ELSE {name} END"
            )
            params[name] = str(val) if not isinstance(val, int) else val

        if not asignaciones:
            return

        sql = f"UPDATE datasets SET {', '.join(asignaciones)} WHERE gbif_key = :gbif_key"
        with self._lock:
            conn = self._connect()
            try:
                conn.execute(sql, params)
                conn.commit()
            finally:
                conn.close()

    def resolve_filters(self, filtros: dict) -> dict:
        pub_ini = resolve_start_date(filtros.get("pub_ini"))
        pub_fin = resolve_end_date(filtros.get("pub_fin"))
        act_ini = resolve_start_date(filtros.get("act_ini"))
        act_fin = resolve_end_date(filtros.get("act_fin"))

        empty_range = False
        if pub_ini and pub_fin and pub_ini > pub_fin:
            empty_range = True
        if act_ini and act_fin and act_ini > act_fin:
            empty_range = True

        return {
            "pub_ini": pub_ini,
            "pub_fin": pub_fin,
            "act_ini": act_ini,
            "act_fin": act_fin,
            "empty_range": empty_range,
            "sort_col": filtros.get("sort_col", "fecha_publicacion"),
            "sort_dir": filtros.get("sort_dir", "DESC"),
        }

    def query(self, filtros: dict) -> list[tuple]:
        res = self.resolve_filters(filtros)
        if res["empty_range"]:
            return []

        pub_ini = res["pub_ini"]
        pub_fin = res["pub_fin"]
        act_ini = res["act_ini"]
        act_fin = res["act_fin"]

        estado_expr, estado_params = _pub_estado_sql(pub_ini, pub_fin)
        params: dict = {**estado_params}
        where_clauses = ["1=1"]

        estado_filtro = (filtros.get("estado") or "").strip()
        if estado_filtro and estado_filtro != "(todos)":
            if estado_filtro in ("NUEVO", "REVISADO") and not (pub_ini or pub_fin):
                raise ValueError(
                    "NUEVO y REVISADO requieren fecha inicial o final de publicacion."
                )
            where_clauses.append(f"({estado_expr}) = :estado_filtro")
            params["estado_filtro"] = estado_filtro

        if pub_ini or pub_fin:
            params["pub_ini"] = pub_ini
            params["pub_fin"] = pub_fin
            c_prim = _in_range_sql(
                "fecha_primera_publicacion",
                "pub_ini",
                "pub_fin",
                bool(pub_ini),
                bool(pub_fin),
            )
            c_ult = _in_range_sql(
                "fecha_publicacion",
                "pub_ini",
                "pub_fin",
                bool(pub_ini),
                bool(pub_fin),
            )
            where_clauses.append(f"({c_prim} OR {c_ult})")

        if act_ini or act_fin:
            params["act_ini"] = act_ini
            params["act_fin"] = act_fin
            where_clauses.append(
                _in_range_sql(
                    "fecha_renovacion",
                    "act_ini",
                    "act_fin",
                    bool(act_ini),
                    bool(act_fin),
                )
            )

        sort_col_key = res["sort_col"]
        sort_dir = "ASC" if str(res["sort_dir"]).upper() == "ASC" else "DESC"
        order_expr = SORTABLE_COLUMNS.get(sort_col_key, "fecha_publicacion")

        sql = f"""
        SELECT
            {estado_expr} AS estado,
            COALESCE(digital_csic, '') AS digital_csic,
            gbif_key,
            alias,
            nombre,
            version,
            tipo,
            subtipo,
            organizacion,
            registros,
            fecha_primera_publicacion,
            fecha_publicacion,
            fecha_renovacion,
            doi,
            resource_url,
            archive_url,
            eml_url,
            rtf_url,
            COALESCE(csic_fecha, '') AS csic_fecha
        FROM datasets
        WHERE {' AND '.join(where_clauses)}
        ORDER BY {order_expr} {sort_dir}, nombre COLLATE NOCASE ASC
        """

        with self._lock:
            conn = self._connect()
            try:
                return conn.execute(sql, params).fetchall()
            finally:
                conn.close()

    def counts(
        self, pub_ini: str | None = None, pub_fin: str | None = None
    ) -> tuple[int, int, int]:
        res_ini = resolve_start_date(pub_ini)
        res_fin = resolve_end_date(pub_fin)

        with self._lock:
            conn = self._connect()
            try:
                total = conn.execute("SELECT COUNT(*) FROM datasets").fetchone()[0]
                if not (res_ini or res_fin) or (
                    res_ini and res_fin and res_ini > res_fin
                ):
                    return total, 0, 0

                estado_expr, estado_params = _pub_estado_sql(res_ini, res_fin)
                nuevos, revisados = conn.execute(
                    f"""
                    SELECT
                        COALESCE(SUM(CASE WHEN ({estado_expr}) = 'NUEVO' THEN 1 ELSE 0 END), 0),
                        COALESCE(SUM(CASE WHEN ({estado_expr}) = 'REVISADO' THEN 1 ELSE 0 END), 0)
                    FROM datasets
                    """,
                    estado_params,
                ).fetchone()
                return total, int(nuevos), int(revisados)
            finally:
                conn.close()


# ------------------------------------------------------------------
# Aplicacion
# ------------------------------------------------------------------

RADIO_ON = "[ ● ]"
RADIO_OFF = "[   ]"


class RegistroDelIPTApp:
    COLUMNS = (
        "seleccion",
        "estado",
        "digital_csic",
        "gbif_key",
        "alias",
        "nombre",
        "version",
        "tipo",
        "subtipo",
        "organizacion",
        "registros",
        "fecha_primera_publicacion",
        "fecha_publicacion",
        "fecha_renovacion",
        "doi",
    )

    HEADERS = (
        "Seleccion",
        "Estado",
        "Digital-CSIC",
        "Codigo dataset",
        "Nombre del recurso",
        "Dataset",
        "Version",
        "Tipo",
        "Subtipo",
        "Organizacion",
        "Registros",
        "Primera publicacion",
        "Ultima publicacion",
        "Actualizacion",
        "DOI",
    )

    WIDTHS = {
        "seleccion": 84,
        "estado": 96,
        "digital_csic": 92,
        "gbif_key": 210,
        "alias": 145,
        "nombre": 320,
        "version": 68,
        "tipo": 115,
        "subtipo": 125,
        "organizacion": 210,
        "registros": 84,
        "fecha_primera_publicacion": 122,
        "fecha_publicacion": 122,
        "fecha_renovacion": 110,
        "doi": 148,
    }

    CSIC_CSV_HEADERS = [
        "grupo",
        "digital_csic",
        "nombre_del_recurso",
        "dataset",
        "version",
        "primera_publicacion",
        "ultima_publicacion",
        "fecha_actualizacion",
        "doi",
        "archivo_eml",
    ]

    def __init__(self, root: tk.Tk):
        self.root = root
        self.root.title("Registro del IPT de GBIF.es")
        self.root.geometry("1840x820")

        self.db = RegistroDatabase()
        self.client = GBIFRegistryClient()

        self.sort_col = "fecha_publicacion"
        self.sort_dir = "DESC"
        self._cancel_event = threading.Event()
        self._busy = False
        self._incomplete_warned = False

        self.selected_keys: set[str] = set()
        self._rows_by_iid: dict[str, tuple] = {}

        self.build_ui()

        total, _, _ = self.db.counts()
        if total == 0:
            self.start_download()
        else:
            self._load_rows(clear_selection=False)

    def build_ui(self):
        base_font = tkfont.nametofont("TkDefaultFont")
        row_font = tkfont.Font(
            family=base_font.actual("family"),
            size=max(base_font.actual("size") + 1, 10),
            weight="bold",
        )

        style = ttk.Style(self.root)
        style.configure("Treeview", rowheight=28)
        style.configure("Treeview.Heading", padding=(4, 6))

        top = ttk.Frame(self.root, padding=8)
        top.pack(fill=tk.X)

        self.btn_download = ttk.Button(
            top,
            text="Sincronizar recursos del IPT",
            command=self.start_download,
        )
        self.btn_download.pack(side=tk.LEFT)

        self.btn_cancel = ttk.Button(
            top,
            text="Cancelar",
            command=self.cancel_task,
            state=tk.DISABLED,
        )
        self.btn_cancel.pack(side=tk.LEFT, padx=(6, 0))

        self.btn_complete = ttk.Button(
            top,
            text="Completar huecos",
            command=self.start_complete,
        )
        self.btn_complete.pack(side=tk.LEFT, padx=(6, 0))

        self.btn_csic_check = ttk.Button(
            top,
            text="Comprobar DIGITAL.CSIC",
            command=self.start_check_digital_csic,
        )
        self.btn_csic_check.pack(side=tk.LEFT, padx=(6, 0))

        self.btn_csic = ttk.Button(
            top,
            text="Datasets Nuevos y Actualizados",
            command=self.start_csic_report,
        )
        self.btn_csic.pack(side=tk.LEFT, padx=(6, 0))

        self.btn_csic_only = ttk.Button(
            top,
            text="Datasets CSIC",
            command=lambda: self.start_csic_report(csic_only=True),
        )
        self.btn_csic_only.pack(side=tk.LEFT, padx=(6, 0))

        self.btn_csv = ttk.Button(
            top,
            text="Exportar CSV (seleccionados)",
            command=self.export_csv,
        )
        self.btn_csv.pack(side=tk.LEFT, padx=10)

        self.btn_zip = ttk.Button(
            top,
            text="Generar ZIP (seleccionados)",
            command=self.generate_zip,
        )
        self.btn_zip.pack(side=tk.LEFT)

        self.btn_help = ttk.Button(
            top,
            text="Ayuda",
            command=self.show_help,
        )
        self.btn_help.pack(side=tk.RIGHT)

        self.btn_viz = ttk.Button(
            top,
            text="Visualización",
            command=self.show_visualization,
        )
        self.btn_viz.pack(side=tk.RIGHT, padx=(0, 6))

        self.progress = ttk.Progressbar(top, mode="determinate", length=200)
        self.progress.pack(side=tk.RIGHT, padx=(0, 10))

        self.status_var = tk.StringVar(
            value="Listo. Use 'Filtrar', marque en 'Seleccion' y haga doble clic para abrir por DOI."
        )
        ttk.Label(
            self.root,
            textvariable=self.status_var,
            relief=tk.SUNKEN,
            anchor=tk.W,
            padding=(6, 3),
        ).pack(fill=tk.X, side=tk.BOTTOM)

        filtros = ttk.LabelFrame(
            self.root,
            text="Filtros (fechas en AAAA, AAAA-MM o AAAA-MM-DD; vacio = extremo abierto)",
            padding=8,
        )
        filtros.pack(fill=tk.X, padx=8, pady=(0, 4))

        ttk.Label(filtros, text="Publicacion - Fecha inicial:").grid(
            row=0, column=0, sticky=tk.W
        )
        self.entry_pub_ini = ttk.Entry(filtros, width=14)
        self.entry_pub_ini.grid(row=0, column=1, padx=(4, 16), sticky=tk.W)

        ttk.Label(filtros, text="Publicacion - Fecha final:").grid(
            row=0, column=2, sticky=tk.W
        )
        self.entry_pub_fin = ttk.Entry(filtros, width=14)
        self.entry_pub_fin.grid(row=0, column=3, padx=(4, 24), sticky=tk.W)

        ttk.Label(filtros, text="Actualizacion - Fecha inicial:").grid(
            row=0, column=4, sticky=tk.W
        )
        self.entry_act_ini = ttk.Entry(filtros, width=14)
        self.entry_act_ini.grid(row=0, column=5, padx=(4, 16), sticky=tk.W)

        ttk.Label(filtros, text="Actualizacion - Fecha final:").grid(
            row=0, column=6, sticky=tk.W
        )
        self.entry_act_fin = ttk.Entry(filtros, width=14)
        self.entry_act_fin.grid(row=0, column=7, padx=(4, 12), sticky=tk.W)

        ttk.Label(filtros, text="Estado:").grid(row=0, column=8, sticky=tk.W)
        self.combo_estado = ttk.Combobox(
            filtros,
            values=[
                "(todos)",
                "NUEVO",
                "REVISADO",
                "SIN CAMBIO",
                "ACTUALIZADO",
                "SIN VERSION",
            ],
            state="readonly",
            width=12,
        )
        self.combo_estado.set("(todos)")
        self.combo_estado.grid(row=0, column=9, padx=(4, 0), sticky=tk.W)
        self.combo_estado.bind(
            "<<ComboboxSelected>>", lambda _e: self.execute_filter()
        )

        acciones = ttk.Frame(filtros)
        acciones.grid(row=1, column=0, columnspan=10, sticky=tk.W, pady=(8, 0))

        ttk.Button(acciones, text="Filtrar", command=self.execute_filter).pack(
            side=tk.LEFT
        )
        ttk.Button(acciones, text="Marcar visibles", command=self.select_visible).pack(
            side=tk.LEFT, padx=(18, 0)
        )
        ttk.Button(
            acciones, text="Desmarcar todos", command=self.clear_selection
        ).pack(side=tk.LEFT, padx=(6, 16))

        self.lbl_resumen = ttk.Label(acciones, text="")
        self.lbl_resumen.pack(side=tk.LEFT)

        for entry in (
            self.entry_pub_ini,
            self.entry_pub_fin,
            self.entry_act_ini,
            self.entry_act_fin,
        ):
            entry.bind("<Return>", lambda _e: self.execute_filter())

        container = ttk.Frame(self.root)
        container.pack(fill=tk.BOTH, expand=True, padx=8, pady=4)

        self.tree = ttk.Treeview(container, columns=self.COLUMNS, show="headings")
        self.tree.tag_configure("sel_on", font=row_font, foreground="#0b5394")
        self.tree.tag_configure("sel_off", font=row_font, foreground="#555555")

        for col, head in zip(self.COLUMNS, self.HEADERS):
            if col == "seleccion":
                self.tree.heading(col, text=head, command=self.toggle_select_all_visible)
                anchor = tk.CENTER
            else:
                self.tree.heading(
                    col, text=head, command=lambda c=col: self.sort_by_column(c)
                )
                anchor = tk.E if col == "registros" else tk.W
            self.tree.column(col, width=self.WIDTHS[col], anchor=anchor)

        self.tree.bind("<Button-1>", self._on_tree_click)
        self.tree.bind("<Double-1>", self._on_tree_double_click)

        scroll = ttk.Scrollbar(container, orient=tk.VERTICAL, command=self.tree.yview)
        self.tree.configure(yscrollcommand=scroll.set)
        self.tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        scroll.pack(side=tk.RIGHT, fill=tk.Y)

    def show_help(self):
        win = tk.Toplevel(self.root)
        win.title("Ayuda - Registro del IPT de GBIF.es")
        win.geometry("720x460")
        win.transient(self.root)

        frame = ttk.Frame(win, padding=12)
        frame.pack(fill=tk.BOTH, expand=True)

        txt = tk.Text(frame, wrap=tk.WORD, relief=tk.FLAT, padx=6, pady=6)
        txt.insert("1.0", HELP_TEXT)
        txt.configure(state=tk.DISABLED)
        txt.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)

        sb = ttk.Scrollbar(frame, orient=tk.VERTICAL, command=txt.yview)
        txt.configure(yscrollcommand=sb.set)
        sb.pack(side=tk.RIGHT, fill=tk.Y)

        ttk.Button(win, text="Cerrar", command=win.destroy).pack(pady=(0, 10))

    # ------------------------------------------------------------------
    # Panel de visualización (gráficos de barras)
    # ------------------------------------------------------------------

    def show_visualization(self):
        """Abre un panel con gráficos de barras de los datasets visibles.

        Incluye barras de desplazamiento horizontales y verticales para
        recorrer el contenido completo del panel.
        """
        try:
            rows = self.db.query(self.collect_filters())
        except Exception:
            rows = self.db.query({})

        win = tk.Toplevel(self.root)
        win.title("Visualización - Registro del IPT de GBIF.es")
        win.geometry("1100x680")
        win.transient(self.root)

        frame = ttk.Frame(win, padding=8)
        frame.pack(fill=tk.BOTH, expand=True)

        canvas = tk.Canvas(frame, bg="#ffffff", highlightthickness=0)
        vbar = ttk.Scrollbar(frame, orient=tk.VERTICAL, command=canvas.yview)
        hbar = ttk.Scrollbar(frame, orient=tk.HORIZONTAL, command=canvas.xview)
        canvas.configure(yscrollcommand=vbar.set, xscrollcommand=hbar.set)

        canvas.grid(row=0, column=0, sticky="nsew")
        vbar.grid(row=0, column=1, sticky="ns")
        hbar.grid(row=1, column=0, sticky="ew")
        frame.rowconfigure(0, weight=1)
        frame.columnconfigure(0, weight=1)

        # ------------------- datos -------------------
        por_anio: dict[str, int] = {}
        por_org: dict[str, int] = {}
        por_tipo: dict[str, int] = {}
        total_registros = 0
        for row in rows:
            fecha = row[10] or row[11] or ""
            anio = fecha[:4] if len(fecha) >= 4 and fecha[:4].isdigit() else "Sin fecha"
            por_anio[anio] = por_anio.get(anio, 0) + 1

            org = (row[8] or "Sin organización").strip() or "Sin organización"
            por_org[org] = por_org.get(org, 0) + 1

            tipo = (row[6] or "").strip()
            subtipo = (row[7] or "").strip()
            etiqueta = " / ".join(p for p in (tipo, subtipo) if p) or "Sin tipo"
            por_tipo[etiqueta] = por_tipo.get(etiqueta, 0) + 1

            try:
                total_registros += int(row[9] or 0)
            except (TypeError, ValueError):
                pass

        def _label(text, limit=46):
            text = text.strip()
            return text if len(text) <= limit else text[: limit - 1] + "…"

        # ------------------- gráfico vertical: datasets por año -------------------
        anios = sorted(por_anio, key=lambda a: (a == "Sin fecha", a))
        M_L, M_T = 70, 60
        CH_W = 980
        AREA_H = 340          # altura útil del área de barras
        y_base = M_T + AREA_H  # eje X: exactamente la base de las barras
        plot_w = CH_W - M_L - 20
        max_anio = max(por_anio.values(), default=1)
        n = max(len(anios), 1)
        slot = max(plot_w / n, 14)
        bw = max(min(slot * 0.6, 60), 6)

        canvas.create_text(
            M_L + plot_w / 2, M_T - 34,
            text=f"Datasets por año de publicación ({len(rows)} datasets)",
            font=("TkDefaultFont", 12, "bold"), fill="#222222",
        )
        # rejilla y marcas del eje Y
        for frac in (0.0, 0.25, 0.5, 0.75, 1.0):
            gy = y_base - frac * AREA_H
            canvas.create_line(M_L, gy, M_L + plot_w, gy, fill="#dddddd")
            val = round(max_anio * frac)
            canvas.create_text(
                M_L - 8, gy, text=str(val), anchor=tk.E,
                font=("TkDefaultFont", 8), fill="#888888",
            )
        # ejes encuadrados con el área de las barras
        canvas.create_line(M_L, M_T, M_L, y_base, fill="#444444", width=2)
        canvas.create_line(M_L, y_base, M_L + plot_w, y_base, fill="#444444", width=2)

        for i, anio in enumerate(anios):
            cnt = por_anio[anio]
            bh = (cnt / max_anio) * AREA_H
            x = M_L + i * slot + (slot - bw) / 2
            canvas.create_rectangle(
                x, y_base - bh, x + bw, y_base,
                fill="#4a90d9", outline="#2c5f8a",
            )
            canvas.create_text(
                x + bw / 2, y_base - bh - 10,
                text=str(cnt), font=("TkDefaultFont", 9), fill="#222222",
            )
            canvas.create_text(
                x + bw / 2, y_base + 14,
                text=anio, font=("TkDefaultFont", 9), fill="#444444",
            )
        y_after_1 = y_base + 44
        canvas.create_text(
            M_L + plot_w / 2, y_after_1,
            text=f"Total de registros citados: {total_registros:,}".replace(",", "."),
            font=("TkDefaultFont", 10, "italic"), fill="#666666",
        )

        # ------------------- gráfico horizontal: datasets por organización -------------------
        orgs = sorted(por_org.items(), key=lambda kv: (-kv[1], kv[0]))
        M_L2 = 400
        org_w = CH_W - M_L2 - 60
        max_org = max(por_org.values(), default=1)
        H2_TITLE = y_after_1 + 50
        canvas.create_text(
            M_L2 + org_w / 2, H2_TITLE,
            text=f"Datasets por organización ({len(orgs)})",
            font=("TkDefaultFont", 12, "bold"), fill="#222222",
        )
        H2_TOP = H2_TITLE + 24
        # eje vertical de la sección, alineado con las barras
        canvas.create_line(M_L2, H2_TOP, M_L2, H2_TOP + len(orgs) * 26 + 10,
                           fill="#444444", width=2)
        for i, (org, cnt) in enumerate(orgs):
            y = H2_TOP + 5 + i * 26
            canvas.create_text(
                M_L2 - 10, y + 10, text=_label(org), anchor=tk.E,
                font=("TkDefaultFont", 9), fill="#444444",
            )
            w = max((cnt / max_org) * org_w, 2)
            canvas.create_rectangle(
                M_L2, y, M_L2 + w, y + 18,
                fill="#5cb85c", outline="#3d8b3d",
            )
            canvas.create_text(
                M_L2 + w + 8, y + 10, text=str(cnt), anchor=tk.W,
                font=("TkDefaultFont", 9), fill="#222222",
            )
        y_after_2 = H2_TOP + len(orgs) * 26 + 10

        # ------------------- gráfico horizontal: datasets por tipo -------------------
        tipos = sorted(por_tipo.items(), key=lambda kv: (-kv[1], kv[0]))
        max_tipo = max(por_tipo.values(), default=1)
        H3_TITLE = y_after_2 + 50
        canvas.create_text(
            M_L2 + org_w / 2, H3_TITLE,
            text=f"Datasets por tipo / subtipo ({len(tipos)})",
            font=("TkDefaultFont", 12, "bold"), fill="#222222",
        )
        H3_TOP = H3_TITLE + 24
        canvas.create_line(M_L2, H3_TOP, M_L2, H3_TOP + len(tipos) * 26 + 10,
                           fill="#444444", width=2)
        for i, (tip, cnt) in enumerate(tipos):
            y = H3_TOP + 5 + i * 26
            canvas.create_text(
                M_L2 - 10, y + 10, text=_label(tip), anchor=tk.E,
                font=("TkDefaultFont", 9), fill="#444444",
            )
            w = max((cnt / max_tipo) * org_w, 2)
            canvas.create_rectangle(
                M_L2, y, M_L2 + w, y + 18,
                fill="#f0ad4e", outline="#b97a1d",
            )
            canvas.create_text(
                M_L2 + w + 8, y + 10, text=str(cnt), anchor=tk.W,
                font=("TkDefaultFont", 9), fill="#222222",
            )

        total_h = H3_TOP + len(tipos) * 26 + 60
        canvas.configure(scrollregion=(0, 0, CH_W + 30, total_h))

    # ------------------------------------------------------------------
    # Visualizacion de filas (14 columnas visibles tras Seleccion)
    # ------------------------------------------------------------------
    # query() devuelve:
    # 0: estado, 1: digital_csic, 2: gbif_key, 3: alias, 4: nombre,
    # 5: version, 6: tipo, 7: subtipo, 8: organizacion, 9: registros,
    # 10: fecha_primera_publicacion, 11: fecha_publicacion,
    # 12: fecha_renovacion, 13: doi, 14: resource_url, 15: archive_url,
    # 16: eml_url, 17: rtf_url, 18: csic_fecha

    @staticmethod
    def _row_to_visible_values(row: tuple, mark: str) -> list:
        vals = [
            mark,
            row[0] or "",   # estado
            row[1] or "",   # digital_csic
            row[2] or "",   # gbif_key
            row[3] or "",   # alias (Nombre del recurso)
            row[4] or "",   # nombre (Dataset)
            row[5] or "",   # version
            row[6] or "",   # tipo
            row[7] or "",   # subtipo
            row[8] or "",   # organizacion
            "" if row[9] is None else row[9],  # registros
            row[10] or "",  # fecha_primera_publicacion
            row[11] or "",  # fecha_publicacion
            row[12] or "",  # fecha_renovacion
            row[13] or "",  # doi
        ]
        return vals

    def _row_key(self, row: tuple) -> str:
        return str(row[2] or row[3] or row[13] or row[4] or "")

    def _update_row_radio(self, iid: str, row: tuple):
        key = self._row_key(row)
        is_sel = key in self.selected_keys
        mark = RADIO_ON if is_sel else RADIO_OFF
        self.tree.item(
            iid,
            values=self._row_to_visible_values(row, mark),
            tags=("sel_on",) if is_sel else ("sel_off",),
        )

    def _on_tree_click(self, event: tk.Event):
        if self.tree.identify_region(event.x, event.y) != "cell":
            return
        if self.tree.identify_column(event.x) != "#1":
            return
        iid = self.tree.identify_row(event.y)
        if not iid or iid not in self._rows_by_iid:
            return
        row = self._rows_by_iid[iid]
        key = self._row_key(row)
        if not key:
            return
        if key in self.selected_keys:
            self.selected_keys.remove(key)
        else:
            self.selected_keys.add(key)
        self._update_row_radio(iid, row)
        self._refresh_summary_only()

    def toggle_select_all_visible(self):
        visible_keys = [
            self._row_key(r) for r in self._rows_by_iid.values() if self._row_key(r)
        ]
        if not visible_keys:
            return
        if all(k in self.selected_keys for k in visible_keys):
            for k in visible_keys:
                self.selected_keys.discard(k)
        else:
            self.selected_keys.update(visible_keys)
        for iid, row in self._rows_by_iid.items():
            self._update_row_radio(iid, row)
        self._refresh_summary_only()

    def select_visible(self):
        for r in self._rows_by_iid.values():
            k = self._row_key(r)
            if k:
                self.selected_keys.add(k)
        for iid, row in self._rows_by_iid.items():
            self._update_row_radio(iid, row)
        self._refresh_summary_only()

    def clear_selection(self):
        self.selected_keys.clear()
        for iid, row in self._rows_by_iid.items():
            self._update_row_radio(iid, row)
        self._refresh_summary_only()

    def _open_external_url(self, url: str):
        if not url.lower().startswith(("http://", "https://")):
            messagebox.showwarning("URL no valida", f"URL no admitida: {url}")
            return
        try:
            if os.name == "nt":
                os.startfile(url)
            else:
                webbrowser.open(url)
        except OSError as exc:
            messagebox.showerror("Error al abrir", f"No se pudo abrir el enlace:\n{exc}")

    def _on_tree_double_click(self, event: tk.Event):
        iid = self.tree.identify_row(event.y) or self.tree.focus()
        if not iid or iid not in self._rows_by_iid:
            return
        row = self._rows_by_iid[iid]
        gbif_key = (row[2] or "").strip()
        nombre = row[4] or "Dataset"
        doi = (row[13] or "").strip()

        doi_url = build_doi_url(doi)
        if not doi_url:
            messagebox.showwarning(
                "Sin DOI",
                f"El registro '{nombre}' no tiene un DOI disponible para abrir.",
            )
            return

        self.status_var.set(f"Resolviendo DOI ({doi})...")

        def _worker():
            doi_info = self.client.resolve_by_doi(
                doi, expected_gbif_key=gbif_key or None
            )
            target_url = (
                doi_info.get("resolved_url")
                or doi_info.get("doi_url")
                or doi_url
            )
            self.root.after(0, lambda u=target_url: self._finish_open_doi(doi, u))

        threading.Thread(target=_worker, daemon=True).start()

    def _finish_open_doi(self, doi: str, target_url: str):
        self.status_var.set(f"Abriendo por DOI ({doi}): {target_url}")
        self.root.after(10, lambda u=target_url: self._open_external_url(u))

    # ------------------------------------------------------------------
    # Filtros y ordenacion
    # ------------------------------------------------------------------

    def _set_busy(self, busy: bool):
        self._busy = busy
        state = tk.DISABLED if busy else tk.NORMAL
        for btn in (
            self.btn_download,
            self.btn_csv,
            self.btn_zip,
            self.btn_complete,
            self.btn_csic_check,
            self.btn_csic,
        ):
            btn.config(state=state)
        self.btn_cancel.config(state=tk.NORMAL if busy else tk.DISABLED)

    def cancel_task(self):
        if self._busy:
            self._cancel_event.set()
            self.status_var.set("Cancelando operacion...")

    def collect_filters(self) -> dict:
        return {
            "estado": self.combo_estado.get() or "(todos)",
            "pub_ini": self.entry_pub_ini.get().strip() or None,
            "pub_fin": self.entry_pub_fin.get().strip() or None,
            "act_ini": self.entry_act_ini.get().strip() or None,
            "act_fin": self.entry_act_fin.get().strip() or None,
            "sort_col": self.sort_col,
            "sort_dir": self.sort_dir,
        }

    def sort_by_column(self, col: str):
        if col == "seleccion":
            return
        if self.sort_col == col:
            self.sort_dir = "ASC" if self.sort_dir == "DESC" else "DESC"
        else:
            self.sort_col = col
            self.sort_dir = (
                "ASC"
                if col
                in (
                    "gbif_key",
                    "alias",
                    "nombre",
                    "tipo",
                    "subtipo",
                    "organizacion",
                    "estado",
                    "digital_csic",
                    "doi",
                )
                else "DESC"
            )
        self._load_rows(clear_selection=False, show_error=True)

    def execute_filter(self):
        filtros = self.collect_filters()
        all_empty = (
            not any(filtros[k] for k in ("pub_ini", "pub_fin", "act_ini", "act_fin"))
            and filtros.get("estado") in (None, "", "(todos)")
        )
        if not any(filtros[k] for k in ("pub_ini", "pub_fin", "act_ini", "act_fin")):
            self.entry_pub_ini.delete(0, tk.END)
            self.entry_pub_fin.delete(0, tk.END)
            self.entry_act_ini.delete(0, tk.END)
            self.entry_act_fin.delete(0, tk.END)

        self._load_rows(clear_selection=True, show_error=True)
        if all_empty:
            self.status_var.set("Filtros limpiados y seleccion manual reiniciada.")

    def _refresh_summary_only(self):
        try:
            filtros = self.collect_filters()
            res = self.db.resolve_filters(filtros)
            total, nuevos, revisados = self.db.counts(
                filtros.get("pub_ini"), filtros.get("pub_fin")
            )
        except Exception:
            return

        rango_txt = []
        if res["pub_ini"] or res["pub_fin"]:
            rango_txt.append(
                f"Pub: [{res['pub_ini'] or '...'} .. {res['pub_fin'] or '...'}]"
            )
        if res["act_ini"] or res["act_fin"]:
            rango_txt.append(
                f"Act: [{res['act_ini'] or '...'} .. {res['act_fin'] or '...'}]"
            )
        extra = f" | {' | '.join(rango_txt)}" if rango_txt else ""

        self.lbl_resumen.config(
            text=(
                f"Mostrando {len(self._rows_by_iid)} de {total} | "
                f"Seleccionados: {len(self.selected_keys)} | "
                f"{nuevos} NUEVOS | {revisados} REVISADOS{extra}"
            )
        )

    def _load_rows(self, clear_selection: bool = False, show_error: bool = False):
        if clear_selection:
            self.selected_keys.clear()

        try:
            filtros = self.collect_filters()
            rows = self.db.query(filtros)
        except Exception as exc:
            if show_error:
                messagebox.showerror("Filtro no valido", str(exc))
            self.lbl_resumen.config(text=f"Aviso: {exc}")
            return

        self.tree.delete(*self.tree.get_children())
        self._rows_by_iid.clear()

        for idx, row in enumerate(rows):
            iid = f"row_{idx}"
            self._rows_by_iid[iid] = row
            self.tree.insert(
                "", tk.END, iid=iid, values=self._row_to_visible_values(row, RADIO_OFF)
            )
            self._update_row_radio(iid, row)

        self._refresh_summary_only()
        self._warn_incomplete()

    def _warn_incomplete(self):
        if self._incomplete_warned:
            return
        try:
            huecos = self.db.count_incomplete()
        except Exception:
            return
        if huecos <= 0:
            return
        self._incomplete_warned = True
        messagebox.showwarning(
            "Registros incompletos",
            (
                f"Hay {huecos} registros con columnas vacias.\n\n"
                f"Pulse 'Completar huecos' para reintentarlos."
            ),
        )

    def _get_selected_rows(self) -> list[tuple]:
        if not self.selected_keys:
            return []
        try:
            filtros = self.collect_filters()
            all_rows = self.db.query(
                {
                    "pub_ini": None,
                    "pub_fin": None,
                    "act_ini": None,
                    "act_fin": None,
                    "sort_col": filtros.get("sort_col", self.sort_col),
                    "sort_dir": filtros.get("sort_dir", self.sort_dir),
                }
            )
        except Exception:
            all_rows = list(self._rows_by_iid.values())

        return [r for r in all_rows if self._row_key(r) in self.selected_keys]

    # ------------------------------------------------------------------
    # Sincronizacion y completado de huecos
    # ------------------------------------------------------------------

    def start_download(self):
        if self._busy:
            return
        self._cancel_event.clear()
        self._set_busy(True)
        self.progress["value"] = 0
        self.status_var.set("Consultando recursos de la instalacion en GBIF...")
        threading.Thread(target=self.download_worker, daemon=True).start()

    def download_worker(self):
        try:
            search_items, org_lookup = self.client.list_installation_datasets(
                self._cancel_event
            )
            if self._cancel_event.is_set():
                self.root.after(0, self._task_cancelled, "Descarga cancelada.")
                return

            org_keys = {
                (it.get("publishingOrganizationKey") or "").strip()
                for it in search_items
                if (it.get("publishingOrganizationKey") or "").strip()
            }
            for ok in org_keys:
                if self._cancel_event.is_set():
                    self.root.after(0, self._task_cancelled, "Descarga cancelada.")
                    return
                if not org_lookup.get(ok):
                    title = self.client.get_organization_title(ok)
                    if title:
                        org_lookup[ok] = title

            total = len(search_items)
            self.root.after(
                0, lambda t=total: self.progress.config(maximum=max(t, 1), value=0)
            )

            now_iso = datetime.now().isoformat(timespec="seconds")
            rows: list[tuple] = []
            completed = 0

            def _fetch_one(s_item: dict) -> tuple:
                key = s_item["key"]
                fallback = build_row(
                    {}, now_iso, org_lookup=org_lookup, search_item=s_item
                )
                for attempt in range(3):
                    try:
                        ds = self.client.get_dataset(key)
                        eps = self.client.get_dataset_endpoints(key)
                        org = extract_organization(ds, org_lookup, s_item)
                        merged_eps = list(ds.get("endpoints") or []) + eps
                        has_alias = bool(parse_endpoints(merged_eps).get("alias"))
                        eml_bytes: bytes | None = None
                        if not org or not has_alias:
                            eml_bytes = self.client.get_dataset_document_bytes(key)
                        return build_row(
                            ds,
                            now_iso,
                            org_lookup=org_lookup,
                            search_item=s_item,
                            extra_endpoints=eps,
                            eml_bytes=eml_bytes,
                        )
                    except Exception:
                        if self._cancel_event.is_set():
                            return fallback
                        time.sleep(0.8 * (attempt + 1))
                return fallback

            with ThreadPoolExecutor(max_workers=8) as pool:
                futures = [pool.submit(_fetch_one, it) for it in search_items]
                for fut in as_completed(futures):
                    if self._cancel_event.is_set():
                        for f in futures:
                            f.cancel()
                        self.root.after(0, self._task_cancelled, "Descarga cancelada.")
                        return
                    rows.append(fut.result())
                    completed += 1
                    if completed % 15 == 0 or completed == total:
                        self.root.after(
                            0,
                            lambda n=completed, t=total: (
                                self.progress.config(value=n),
                                self.status_var.set(
                                    f"Completando metadatos {n}/{t}..."
                                ),
                            ),
                        )

            rss_versions = self.client.fetch_ipt_rss_versions()
            for idx, r in enumerate(rows):
                if _is_empty(r[ROW_IDX["version"]]):
                    alias_eff = r[ROW_IDX["alias"]] or ""
                    ver = rss_versions.get(alias_eff)
                    if ver:
                        rl = list(r)
                        rl[ROW_IDX["version"]] = ver
                        rows[idx] = tuple(rl)

            # Intento automatico de cruzar con DIGITAL.CSIC (si falla, queda "" sin error fatal)
            try:
                csic_index = self.client.fetch_digital_csic_catalog(
                    cancel_event=self._cancel_event
                )
                for idx, r in enumerate(rows):
                    hit = match_in_digital_csic(
                        csic_index, r[ROW_IDX["doi"]], r[ROW_IDX["nombre"]]
                    )
                    rl = list(r)
                    if hit:
                        rl[ROW_IDX["digital_csic"]] = "Si"
                        rl[ROW_IDX["csic_fecha"]] = hit.get("fecha") or ""
                    else:
                        rl[ROW_IDX["digital_csic"]] = "No"
                        rl[ROW_IDX["csic_fecha"]] = ""
                    rows[idx] = tuple(rl)
            except Exception:
                pass

            # Catalogo HTML del IPT: rellena SUBTIPO (que el
            # registro GBIF no publica) y anyade los recursos
            # del IPT no indexados en GBIF (~66, normalmente
            # metadata-only), con clave 'ipt:<alias>'.

            ipt_catalog = self.client.fetch_ipt_catalog()

            if ipt_catalog:
                presentes = {
                    r[ROW_IDX["alias"]]
                    for r in rows
                    if r[ROW_IDX["alias"]]
                }

                for idx, r in enumerate(rows):
                    alias_eff = r[ROW_IDX["alias"]] or ""
                    info = ipt_catalog.get(alias_eff)
                    if not info:
                        continue
                    rl = list(r)
                    for campo, pos in (
                        ("subtipo", "subtipo"),
                        ("tipo", "tipo"),
                        ("organizacion", "organizacion"),
                        ("registros", "registros"),
                    ):
                        if _is_empty(rl[ROW_IDX[pos]]) and info.get(campo) is not None:
                            rl[ROW_IDX[pos]] = info[campo]
                    rows[idx] = tuple(rl)

                now2 = datetime.now().isoformat(timespec="seconds")

                for alias, info in ipt_catalog.items():
                    if alias in presentes:
                        continue

                    rows.append((
                        f"ipt:{alias}",
                        None,
                        info.get("nombre") or alias,
                        None,
                        info.get("fecha_publicacion") or "",
                        "",
                        info.get("fecha_renovacion") or "",
                        info.get("tipo") or None,
                        info.get("subtipo") or None,
                        info.get("organizacion") or None,
                        None,
                        alias,
                        f"{IPT_BASE_URL}/resource?r={alias}",
                        f"{IPT_BASE_URL}/archive.do?r={alias}",
                        f"{IPT_BASE_URL}/eml.do?r={alias}",
                        f"{IPT_BASE_URL}/rtf.do?r={alias}",
                        info.get("registros"),
                        "",
                        "",
                        now2,
                    ))

            self.db.sync_all(rows)
            self.root.after(0, self.download_done, len(rows))
        except Exception as exc:
            self.root.after(0, self.download_error, str(exc))

    def download_done(self, total: int):
        self._set_busy(False)
        self.progress["value"] = 0
        self._load_rows(clear_selection=False, show_error=True)
        self.status_var.set(f"Sincronizacion completada: {total} recursos.")
        messagebox.showinfo("Sincronizacion completada", f"{total} recursos actualizados.")

    def download_error(self, msg: str):
        self._set_busy(False)
        self.progress["value"] = 0
        self.status_var.set("Error en la descarga.")
        messagebox.showerror("Error", f"No se pudo descargar el catalogo:\n{msg}")

    def start_complete(self):
        if self._busy:
            return
        self._cancel_event.clear()
        self._set_busy(True)
        self.progress["value"] = 0
        self.status_var.set("Buscando registros con huecos en la base...")
        threading.Thread(target=self.complete_worker, daemon=True).start()

    def complete_worker(self):
        try:
            rows = self.db.query({})
            pendientes = [
                row_from_query(r) for r in rows if not row_is_complete(row_from_query(r))
            ]
            if not pendientes:
                self.root.after(
                    0, self._task_cancelled, "Todos los registros estan completos."
                )
                return

            total = len(pendientes)
            rss_versions = self.client.fetch_ipt_rss_versions()
            self.root.after(
                0, lambda t=total: self.progress.config(maximum=max(t, 1), value=0)
            )
            now_iso = datetime.now().isoformat(timespec="seconds")
            done = 0

            with ThreadPoolExecutor(max_workers=6) as pool:
                futures = {
                    pool.submit(self._refill_existing, r, now_iso, rss_versions): r
                    for r in pendientes
                }
                for fut in as_completed(futures):
                    if self._cancel_event.is_set():
                        for f in futures:
                            f.cancel()
                        self.root.after(
                            0, self._task_cancelled, "Completado cancelado."
                        )
                        return
                    updated = fut.result()
                    if updated is not None:
                        self.db.update_missing(updated)
                    done += 1
                    if done % 5 == 0 or done == total:
                        self.root.after(
                            0,
                            lambda n=done, t=total: (
                                self.progress.config(value=n),
                                self.status_var.set(f"Completando huecos {n}/{t}..."),
                            ),
                        )

            self.root.after(0, self.complete_done, total)
        except Exception as exc:
            self.root.after(0, self.download_error, str(exc))

    def _refill_existing(
        self,
        row: tuple,
        now_iso: str,
        rss_versions: dict[str, str] | None = None,
    ) -> tuple | None:
        key = row[ROW_IDX["gbif_key"]]
        rss_versions = rss_versions or {}
        try:
            ds = self.client.get_dataset(key)
            eps = self.client.get_dataset_endpoints(key)
            merged_eps = list(ds.get("endpoints") or []) + eps
            org = extract_organization(ds)
            ep_info = parse_endpoints(merged_eps)
            alias = ep_info.get("alias") or row[ROW_IDX["alias"]]
            eml_bytes: bytes | None = None
            if not org or not ep_info.get("alias"):
                eml_bytes = self.client.get_dataset_document_bytes(key)
            fresh = build_row(ds, now_iso, extra_endpoints=eps, eml_bytes=eml_bytes)
            merged = merge_rows(row, fresh)

            if _is_empty(merged[ROW_IDX["version"]]):
                alias_eff = merged[ROW_IDX["alias"]] or alias
                version = rss_versions.get(alias_eff or "")
                if not version and eml_bytes:
                    version = extract_version_from_eml(eml_bytes)
                if not version and alias_eff:
                    try:
                        data, _ = self.client.download_bytes(
                            f"{IPT_BASE_URL}/eml.do?r={alias_eff}"
                        )
                        version = extract_version_from_eml(data)
                    except Exception:
                        version = None
                if version:
                    rl = list(merged)
                    rl[ROW_IDX["version"]] = version
                    merged = tuple(rl)

            return merged if merged != row else None
        except Exception:
            return None

    def complete_done(self, total: int):
        self._set_busy(False)
        self.progress["value"] = 0
        self._incomplete_warned = False
        self._load_rows(clear_selection=False, show_error=True)
        self.status_var.set(
            f"Completado de huecos finalizado: {total} registros revisados."
        )
        messagebox.showinfo(
            "Completar huecos",
            f"{total} registros con huecos revisados y actualizados.",
        )

    # ------------------------------------------------------------------
    # Comprobacion DIGITAL.CSIC e Informe CSIC
    # ------------------------------------------------------------------

    def start_check_digital_csic(self):
        if self._busy:
            return
        self._cancel_event.clear()
        self._set_busy(True)
        self.progress["value"] = 0
        self.status_var.set("Consultando DIGITAL.CSIC...")
        threading.Thread(target=self.check_digital_csic_worker, daemon=True).start()

    def check_digital_csic_worker(self):
        try:
            rows = self.db.query({})
            if not rows:
                self.root.after(
                    0, self._task_cancelled, "No hay datasets en la base local."
                )
                return

            csic_index = self.client.fetch_digital_csic_catalog(
                cancel_event=self._cancel_event
            )
            if self._cancel_event.is_set():
                self.root.after(0, self._task_cancelled, "Consulta cancelada.")
                return

            updates: list[tuple[str, str, str]] = []
            si_count = 0
            no_count = 0

            for r in rows:
                gbif_key = r[2]
                nombre = r[4]
                doi = r[13]
                hit = match_in_digital_csic(csic_index, doi, nombre)
                if hit:
                    updates.append((gbif_key, "Si", hit.get("fecha") or ""))
                    si_count += 1
                else:
                    updates.append((gbif_key, "No", ""))
                    no_count += 1

            self.db.update_digital_csic_statuses(updates)
            self.root.after(
                0, self.check_digital_csic_done, si_count, no_count
            )
        except Exception as exc:
            # Si hay problema de comunicacion, dejamos vacio ("") y avisamos
            try:
                rows = self.db.query({})
                blank_updates = [(r[2], "", "") for r in rows if r[2]]
                if blank_updates:
                    self.db.update_digital_csic_statuses(blank_updates)
            except Exception:
                pass
            self.root.after(0, self.check_digital_csic_comm_error, str(exc))

    def check_digital_csic_done(self, si_count: int, no_count: int):
        self._set_busy(False)
        self.progress["value"] = 0
        self._load_rows(clear_selection=False, show_error=True)
        self.status_var.set(
            f"DIGITAL.CSIC actualizado: {si_count} Si, {no_count} No."
        )
        messagebox.showinfo(
            "DIGITAL.CSIC",
            f"Comprobacion completada:\n- En DIGITAL.CSIC (Si): {si_count}\n- No en DIGITAL.CSIC (No): {no_count}",
        )

    def check_digital_csic_comm_error(self, err_msg: str):
        self._set_busy(False)
        self.progress["value"] = 0
        self._load_rows(clear_selection=False, show_error=False)
        self.status_var.set(
            "Problema de comunicacion con DIGITAL.CSIC: columna Digital-CSIC vacia."
        )
        messagebox.showwarning(
            "Problema de comunicacion con DIGITAL.CSIC",
            (
                "No se pudo completar la consulta con DIGITAL.CSIC.\n"
                "La columna 'Digital-CSIC' se ha dejado vacia para indicar "
                "que no pudo verificarse.\n\n"
                f"Detalle: {err_msg}"
            ),
        )

    def start_csic_report(self, csic_only: bool = False):
        if self._busy:
            return

        fecha = self._ask_csic_date()
        if not fecha:
            return

        prefijo = "csic" if csic_only else "informe_csic"

        target = filedialog.asksaveasfilename(
            defaultextension=".zip",
            filetypes=[("ZIP", "*.zip")],
            initialfile=f"{prefijo}_{fecha}.zip",
        )
        if not target:
            return

        self._cancel_event.clear()
        self._set_busy(True)
        self.progress["value"] = 0
        self.status_var.set(f"Generando informe CSIC (referencia {fecha})...")
        threading.Thread(
            target=self.csic_worker,
            args=(target, fecha, csic_only),
            daemon=True,
        ).start()

    def _ask_csic_date(self) -> str | None:
        dialog = tk.Toplevel(self.root)
        dialog.title("Informe CSIC - Fecha de referencia / respaldo")
        dialog.geometry("480x200")
        dialog.transient(self.root)
        dialog.grab_set()

        ttk.Label(
            dialog,
            text=(
                "Si la columna Digital-CSIC esta verificada ('Si'/'No'), se usa\n"
                "la presencia y fecha en DIGITAL.CSIC. Si esta vacia (fallo de\n"
                "comunicacion), se usa como respaldo la fecha indicada:"
            ),
            justify=tk.LEFT,
            padding=(14, 10),
        ).pack(anchor=tk.W)

        ttk.Label(dialog, text="Fecha de respaldo (AAAA-MM-DD):").pack(
            anchor=tk.W, padx=14
        )
        entry = ttk.Entry(dialog, width=14)
        entry.insert(0, "2023-04-26")
        entry.pack(anchor=tk.W, padx=14, pady=(4, 10))

        result: list[str | None] = [None]

        def _ok():
            result[0] = entry.get().strip()
            dialog.destroy()

        btns = ttk.Frame(dialog)
        btns.pack(fill=tk.X, side=tk.BOTTOM, pady=8)
        ttk.Button(btns, text="Cancelar", command=dialog.destroy).pack(
            side=tk.RIGHT, padx=(0, 10)
        )
        ttk.Button(btns, text="Continuar", command=_ok).pack(side=tk.RIGHT)

        entry.bind("<Return>", lambda _e: _ok())
        entry.focus_set()
        self.root.wait_window(dialog)

        if not result[0]:
            return None
        try:
            return parse_reference_date(result[0])
        except ValueError as exc:
            messagebox.showerror("Fecha no valida", str(exc))
            return None

    def csic_worker(
        self, target: str, fecha_ref: str,
        csic_only: bool = False,
    ):
        target_path = Path(target)
        tmp_path = target_path.with_suffix(target_path.suffix + ".part")
        try:
            rows = self.db.query({})

            if csic_only:
                rows = [
                    r for r in rows
                    if is_csic_organization(r[8] or "")
                ]

            nuevas: list[tuple] = []
            actualizaciones: list[tuple] = []

            for r in rows:
                flag = (r[1] or "").strip()
                csic_fecha = (r[18] or "").strip()
                fp_val = (r[10] or "").strip()
                pub_val = (r[11] or "").strip()
                act_val = (r[12] or "").strip()
                fecha_ipt = act_val or pub_val

                if flag == "No":
                    nuevas.append(r)
                elif flag == "Si":
                    if not csic_fecha or (fecha_ipt and fecha_ipt > csic_fecha):
                        actualizaciones.append(r)
                else:
                    # Respaldo cuando Digital-CSIC esta vacio (p. ej. fallo de red)
                    if fp_val and fp_val >= fecha_ref:
                        nuevas.append(r)
                    elif (
                        fp_val
                        and fp_val < fecha_ref
                        and pub_val
                        and pub_val > fecha_ref
                    ):
                        actualizaciones.append(r)

            grupos = [
                ("nuevas_incorporaciones", nuevas),
                ("actualizaciones", actualizaciones),
            ]
            total_emls = len(nuevas) + len(actualizaciones)

            self.root.after(
                0, lambda t=max(total_emls, 1): self.progress.config(maximum=t, value=0)
            )

            errores = 0
            done = 0
            resumen: list[tuple] = []

            with zipfile.ZipFile(tmp_path, "w", zipfile.ZIP_DEFLATED) as zf:
                for carpeta, group_rows in grupos:
                    entradas: dict[str, tuple] = {}
                    usados: set[str] = set()

                    with ThreadPoolExecutor(max_workers=6) as pool:
                        futures = {
                            pool.submit(self._fetch_format_for_row, r, "eml"): r
                            for r in group_rows
                        }
                        for fut in as_completed(futures):
                            if self._cancel_event.is_set():
                                for f in futures:
                                    f.cancel()
                                tmp_path.unlink(missing_ok=True)
                                self.root.after(
                                    0, self._task_cancelled, "Informe CSIC cancelado."
                                )
                                return

                            r = futures[fut]
                            filename, _alias, data, ok = fut.result()

                            if ok and data:
                                name = filename
                                if name in usados:
                                    stem, ext = name.rsplit(".", 1)
                                    name = (
                                        f"{stem}_"
                                        f"{_sanitize_filename_part((r[2] or '')[:8])}"
                                        f".{ext}"
                                    )
                                usados.add(name)
                                entradas[name] = (r, data)
                            else:
                                errores += 1

                            done += 1
                            if done % 5 == 0 or done == total_emls:
                                self.root.after(
                                    0,
                                    lambda n=done, t=max(total_emls, 1): (
                                        self.progress.config(value=n),
                                        self.status_var.set(
                                            f"EML del informe {n}/{t}..."
                                        ),
                                    ),
                                )

                    buffer = io.StringIO()
                    writer = csv.writer(buffer, delimiter=";")
                    writer.writerow(self.CSIC_CSV_HEADERS)

                    for name, (r, _data) in sorted(entradas.items()):
                        writer.writerow(
                            [
                                carpeta,
                                r[1] or "",
                                r[3] or "",
                                r[4] or "",
                                r[5] or "",
                                r[10] or "",
                                r[11] or "",
                                r[12] or "",
                                r[13] or "",
                                name,
                            ]
                        )

                    zf.writestr(
                        f"{carpeta}/informe_{carpeta}.csv",
                        buffer.getvalue().encode("utf-8-sig"),
                    )

                    for name, (_r, data) in entradas.items():
                        zf.writestr(f"{carpeta}/{name}", data)

                    resumen.append((carpeta, len(group_rows), len(entradas)))

            tmp_path.replace(target_path)
            self.root.after(
                0, self.csic_done, fecha_ref, resumen, errores, str(target_path), csic_only
            )
        except Exception as exc:
            tmp_path.unlink(missing_ok=True)
            self.root.after(0, self.zip_error, str(exc))

    def csic_done(
        self,
        fecha: str,
        resumen: list[tuple],
        errores: int,
        target: str,
        csic_only: bool = False,
    ):
        self._set_busy(False)
        self.progress["value"] = 0
        titulo = (
            "Datasets CSIC generado"
            if csic_only
            else "Datasets Nuevos y Actualizados generado"
        )
        self.status_var.set(f"{titulo}: {target}")

        ambito = (
            "solo institutos CSIC"
            if csic_only
            else "todos los recursos del IPT"
        )
        lineas = [
            f"Informe ({ambito}, fecha respaldo/ref. {fecha})",
            "",
        ]
        for carpeta, total_grupo, guardados in resumen:
            lineas.append(f"- {carpeta}: {guardados} EML de {total_grupo} datasets")
        if errores:
            lineas.append(f"\n{errores} EML no pudieron descargarse.")

        messagebox.showinfo(
            "Informe CSIC generado",
            "\n".join(lineas) + f"\n\nGuardado en:\n{target}",
        )

    # ------------------------------------------------------------------
    # ZIP y CSV
    # ------------------------------------------------------------------

    def _ask_zip_format(self) -> str | None:
        dialog = tk.Toplevel(self.root)
        dialog.title("Seleccionar archivo del IPT para el ZIP")
        dialog.geometry("500x210")
        dialog.transient(self.root)
        dialog.grab_set()

        choice = tk.StringVar(value="dwca")
        selected_key: list[str | None] = [None]

        ttk.Label(
            dialog,
            text="Elija que archivo descargar del IPT para cada registro seleccionado:",
            padding=(12, 10, 12, 6),
        ).pack(anchor=tk.W)

        for key, cfg in ZIP_FORMATS.items():
            ttk.Radiobutton(
                dialog, text=cfg["label"], variable=choice, value=key
            ).pack(anchor=tk.W, padx=24, pady=4)

        btns = ttk.Frame(dialog, padding=12)
        btns.pack(fill=tk.X, side=tk.BOTTOM)

        def _ok():
            selected_key[0] = choice.get()
            dialog.destroy()

        def _cancel():
            selected_key[0] = None
            dialog.destroy()

        ttk.Button(btns, text="Cancelar", command=_cancel).pack(side=tk.RIGHT)
        ttk.Button(btns, text="Continuar", command=_ok).pack(side=tk.RIGHT, padx=(0, 8))

        dialog.protocol("WM_DELETE_WINDOW", _cancel)
        self.root.wait_window(dialog)
        return selected_key[0]

    def generate_zip(self):
        if self._busy:
            return
        selected_rows = self._get_selected_rows()
        if not selected_rows:
            messagebox.showwarning(
                "Sin seleccion",
                "Seleccione al menos un registro en 'Seleccion' antes de generar el ZIP.",
            )
            return

        fmt_key = self._ask_zip_format()
        if not fmt_key:
            return

        target = filedialog.asksaveasfilename(
            defaultextension=".zip",
            filetypes=[("ZIP", "*.zip")],
            initialfile=f"ipt_gbifes_{fmt_key}.zip",
        )
        if not target:
            return

        self._cancel_event.clear()
        self._set_busy(True)
        self.progress["value"] = 0
        self.status_var.set(f"Generando ZIP ({ZIP_FORMATS[fmt_key]['label']})...")
        threading.Thread(
            target=self.zip_worker, args=(target, selected_rows, fmt_key), daemon=True
        ).start()

    @staticmethod
    def _is_valid_payload(fmt_key: str, content: bytes) -> bool:
        if not content:
            return False
        head = content.lstrip()[:200].lower()
        if fmt_key == "dwca":
            return content[:2] == b"PK"
        if fmt_key == "eml":
            return (head.startswith(b"<?xml") or b"<eml" in head) and b"<html" not in head
        if fmt_key == "rtf":
            return head.startswith(b"{\\rtf") or (
                b"<html" not in head and len(content) > 50
            )
        return True

    def _build_candidate_urls_for_dataset(
        self, row: tuple, fmt_key: str
    ) -> tuple[str, list[str], str | None]:
        gbif_key = (row[2] or "").strip()
        alias = (row[3] or "").strip()
        version = (row[5] or "").strip()
        doi = (row[13] or "").strip()
        archive_url = (row[15] or "").strip()
        eml_url = (row[16] or "").strip()
        rtf_url = (row[17] or "").strip()

        ds_eps: dict[str, str | None] = {}
        if gbif_key:
            try:
                ds_detail = self.client.get_dataset(gbif_key)
                extra_eps = self.client.get_dataset_endpoints(gbif_key)
                merged = list(ds_detail.get("endpoints") or []) + extra_eps
                ds_eps = parse_endpoints(merged)
                if not alias and ds_eps.get("alias"):
                    alias = ds_eps["alias"]
            except Exception:
                pass

        doi_info: dict = {}
        if doi and not alias:
            doi_info = self.client.resolve_by_doi(
                doi, expected_gbif_key=gbif_key or None
            )
            if doi_info.get("alias"):
                alias = doi_info["alias"]

        if fmt_key == "eml":
            filename = build_eml_filename(
                resource_alias=alias,
                version=version,
                fallback_id=gbif_key or clean_doi(doi),
            )
        else:
            cfg = ZIP_FORMATS[fmt_key]
            base_id = _sanitize_filename_part(
                alias or gbif_key or (clean_doi(doi) or "recurso")
            )
            ver_tag = _sanitize_filename_part(format_version_tag(version))
            suffix = "_dwca" if fmt_key == "dwca" else ""
            if ver_tag:
                filename = f"{base_id}-{ver_tag}{suffix}{cfg['ext']}"
            else:
                filename = f"{base_id}{suffix}{cfg['ext']}"

        urls: list[str] = []
        if fmt_key == "dwca":
            candidates = [
                ds_eps.get("archive_url"),
                archive_url,
                doi_info.get("archive_url"),
                f"{IPT_BASE_URL}/archive.do?r={alias}" if alias else None,
            ]
        elif fmt_key == "eml":
            candidates = [
                ds_eps.get("eml_url"),
                eml_url,
                doi_info.get("eml_url"),
                f"{IPT_BASE_URL}/eml.do?r={alias}" if alias else None,
                f"{REGISTRY_API}/dataset/{gbif_key}/document" if gbif_key else None,
            ]
        else:
            candidates = [
                ds_eps.get("rtf_url"),
                rtf_url,
                doi_info.get("rtf_url"),
                f"{IPT_BASE_URL}/rtf.do?r={alias}" if alias else None,
            ]

        resolved_url = (doi_info.get("resolved_url") or "").strip()
        if alias and resolved_url:
            endpoint_map = {"dwca": "archive.do", "eml": "eml.do", "rtf": "rtf.do"}
            derived = urljoin(
                resolved_url if resolved_url.endswith("/") else resolved_url + "/",
                f"{endpoint_map[fmt_key]}?r={alias}",
            )
            candidates.append(derived)

        for u in candidates:
            if u and u not in urls:
                urls.append(u)

        return filename, urls, alias or None

    def _fetch_format_for_row(
        self, row: tuple, fmt_key: str
    ) -> tuple[str, str | None, bytes | None, bool]:
        filename, urls, resolved_alias = self._build_candidate_urls_for_dataset(
            row, fmt_key
        )
        for url in urls:
            try:
                content, _ = self.client.download_bytes(url)
                if self._is_valid_payload(fmt_key, content):
                    return filename, resolved_alias, content, True
            except Exception:
                continue
        return filename, resolved_alias, None, False

    def zip_worker(self, target: str, rows: list[tuple], fmt_key: str):
        target_path = Path(target)
        tmp_path = target_path.with_suffix(target_path.suffix + ".part")
        cfg = ZIP_FORMATS[fmt_key]
        try:
            total = len(rows)
            self.root.after(
                0, lambda t=total: self.progress.config(maximum=max(t, 1), value=0)
            )

            results_by_key: dict[str, tuple[str, str | None, bytes | None, bool]] = {}
            done_count = 0

            with ThreadPoolExecutor(max_workers=6) as pool:
                futures = {
                    pool.submit(self._fetch_format_for_row, r, fmt_key): r
                    for r in rows
                }
                for fut in as_completed(futures):
                    if self._cancel_event.is_set():
                        for f in futures:
                            f.cancel()
                        tmp_path.unlink(missing_ok=True)
                        self.root.after(
                            0, self._task_cancelled, "Generacion de ZIP cancelada."
                        )
                        return

                    row = futures[fut]
                    r_key = self._row_key(row)
                    results_by_key[r_key] = fut.result()

                    done_count += 1
                    if done_count % 5 == 0 or done_count == total:
                        self.root.after(
                            0,
                            lambda n=done_count, t=max(total, 1): (
                                self.progress.config(value=n),
                                self.status_var.set(
                                    f"Descargando {fmt_key.upper()} {n}/{t}..."
                                ),
                            ),
                        )

            errores = 0
            guardados = 0
            used_entries: set[str] = set()
            csv_buffer = io.StringIO()
            writer = csv.writer(csv_buffer, delimiter=";")
            writer.writerow(
                [
                    "estado",
                    "digital_csic",
                    "codigo_dataset",
                    "nombre_del_recurso",
                    "dataset",
                    "version",
                    "tipo",
                    "subtipo",
                    "organizacion",
                    "registros",
                    "primera_publicacion",
                    "ultima_publicacion",
                    "fecha_actualizacion",
                    "doi",
                    "archivo_en_zip",
                ]
            )

            with zipfile.ZipFile(tmp_path, "w", zipfile.ZIP_DEFLATED) as zf:
                for r in rows:
                    r_key = self._row_key(r)
                    filename, resolved_alias, data_bytes, ok = results_by_key.get(
                        r_key, ("recurso.xml", r[3], None, False)
                    )
                    entry_name = f"{cfg['folder']}/{filename}"
                    if entry_name in used_entries:
                        gbif_short = _sanitize_filename_part((r[2] or "")[:8])
                        stem, ext = filename.rsplit(".", 1)
                        entry_name = f"{cfg['folder']}/{stem}_{gbif_short}.{ext}"
                    used_entries.add(entry_name)

                    if ok and data_bytes is not None:
                        zf.writestr(entry_name, data_bytes)
                        guardados += 1
                        saved_name = entry_name
                    else:
                        errores += 1
                        saved_name = ""

                    alias_val = r[3] or resolved_alias or ""
                    writer.writerow(
                        [
                            r[0] or "",
                            r[1] or "",
                            r[2] or "",
                            alias_val,
                            r[4] or "",
                            r[5] or "",
                            r[6] or "",
                            r[7] or "",
                            r[8] or "",
                            "" if r[9] is None else r[9],
                            r[10] or "",
                            r[11] or "",
                            r[12] or "",
                            r[13] or "",
                            saved_name,
                        ]
                    )

                zf.writestr(
                    "registro_ipt.csv", csv_buffer.getvalue().encode("utf-8-sig")
                )

            tmp_path.replace(target_path)
            self.root.after(
                0,
                self.zip_done,
                total,
                guardados,
                errores,
                cfg["label"],
                str(target_path),
            )
        except Exception as exc:
            tmp_path.unlink(missing_ok=True)
            self.root.after(0, self.zip_error, str(exc))

    def zip_done(
        self, total: int, guardados: int, errores: int, fmt_label: str, target: str
    ):
        self._set_busy(False)
        self.progress["value"] = 0
        self.status_var.set(f"ZIP generado: {target}")
        mensaje = (
            f"ZIP generado en:\n{target}\n\n"
            f"Opcion elegida: {fmt_label}\n"
            f"Registros en CSV: {total}\n"
            f"Archivos descargados: {guardados}"
        )
        if errores:
            mensaje += f"\n\n{errores} registros no pudieron descargarse."
        messagebox.showinfo("ZIP generado", mensaje)

    def zip_error(self, msg: str):
        self._set_busy(False)
        self.progress["value"] = 0
        self.status_var.set("Error generando el ZIP.")
        messagebox.showerror("Error", f"No se pudo generar el ZIP:\n{msg}")

    def _task_cancelled(self, msg: str):
        self._set_busy(False)
        self.progress["value"] = 0
        self.status_var.set(msg)

    def export_csv(self):
        selected_rows = self._get_selected_rows()
        if not selected_rows:
            messagebox.showwarning(
                "Sin seleccion",
                "Seleccione al menos un registro en 'Seleccion' antes de exportar el CSV.",
            )
            return

        target = filedialog.asksaveasfilename(
            defaultextension=".csv",
            filetypes=[("CSV", "*.csv")],
            initialfile="registro_ipt_seleccion.csv",
        )
        if not target:
            return

        try:
            with open(target, "w", newline="", encoding="utf-8-sig") as fh:
                writer = csv.writer(fh, delimiter=";")
                writer.writerow(
                    [
                        "estado",
                        "digital_csic",
                        "codigo_dataset",
                        "nombre_del_recurso",
                        "dataset",
                        "version",
                        "tipo",
                        "subtipo",
                        "organizacion",
                        "registros",
                        "primera_publicacion",
                        "ultima_publicacion",
                        "fecha_actualizacion",
                        "doi",
                    ]
                )
                for r in selected_rows:
                    writer.writerow(
                        [
                            r[0] or "",
                            r[1] or "",
                            r[2] or "",
                            r[3] or "",
                            r[4] or "",
                            r[5] or "",
                            r[6] or "",
                            r[7] or "",
                            r[8] or "",
                            "" if r[9] is None else r[9],
                            r[10] or "",
                            r[11] or "",
                            r[12] or "",
                            r[13] or "",
                        ]
                    )
        except OSError as exc:
            messagebox.showerror(
                "Error al exportar", f"No se pudo guardar el CSV:\n{exc}"
            )
            return

        messagebox.showinfo(
            "Exportacion",
            f"CSV guardado con {len(selected_rows)} registros seleccionados en:\n{target}",
        )


def main():
    root = tk.Tk()
    RegistroDelIPTApp(root)
    root.mainloop()


if __name__ == "__main__":
    main()