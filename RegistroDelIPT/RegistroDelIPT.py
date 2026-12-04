"""
RegistroDelIPT
==============
Descarga los recursos de la instalacion "GBIF Spain IPT" desde el Registro de
GBIF, completa metadatos mediante endpoints del Registro y GBIF, guarda el
codigo del dataset (gbif_key) y el nombre del recurso (alias en el IPT),
permite filtrar por rangos de fechas de publicacion y actualizacion, abrir por
DOI con doble clic y generar un ZIP con CSV + DwC-A / EML / RTF nombrados
segun la convencion del IPT (p. ej. eml-cbr-icm-v1.31.xml).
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
USER_AGENT = "RegistroDelIPT/1.9"

SORTABLE_COLUMNS = {
    "estado": "estado",
    "gbif_key": "gbif_key",
    "alias": "alias COLLATE NOCASE",
    "nombre": "nombre COLLATE NOCASE",
    "version": "version",
    "tipo": "tipo",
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
    organizacion TEXT,
    licencia TEXT,
    alias TEXT,
    resource_url TEXT,
    archive_url TEXT,
    eml_url TEXT,
    rtf_url TEXT,
    registros INTEGER,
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
    "organizacion": "TEXT",
    "licencia": "TEXT",
    "alias": "TEXT",
    "resource_url": "TEXT",
    "archive_url": "TEXT",
    "eml_url": "TEXT",
    "rtf_url": "TEXT",
    "registros": "INTEGER",
    "sincronizado": "TEXT",
}

DATE_RE = re.compile(r"^(\d{4})(?:-(\d{1,2})(?:-(\d{1,2}))?)?$")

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

HELP_TEXT = """GUIA RAPIDA - REGISTRO DEL IPT DE GBIF.ES

1. FILTROS DE FECHAS (BOTON "FILTRAR")
   - Solo se aplican al pulsar el boton "Filtrar" (o Enter en un campo de fecha).
   - Formatos admitidos: AAAA, AAAA-MM o AAAA-MM-DD.
   - Extremos abiertos: dejar vacia la fecha inicial deja el limite inferior
     abierto; dejar vacia la fecha final deja el limite superior abierto.
   - Fechas parciales:
       * Fecha inicial sin dia (AAAA-MM): primer dia del mes siguiente.
       * Fecha inicial sin mes ni dia (AAAA): primer dia del anio siguiente.
       * Fecha final sin dia (AAAA-MM): ultimo dia del mes anterior.
       * Fecha final sin mes ni dia (AAAA): ultimo dia del anio anterior.
   - Si todos los campos de fecha estan vacios al pulsar "Filtrar", equivale a
     limpiar los filtros y muestra todo el catalogo.
   - Al ejecutar "Filtrar" se reinicia la seleccion manual previa.

2. COLUMNAS Y NOMBRADO DE ARCHIVOS EML
   - "Nombre del recurso": muestra el identificador corto (alias) del recurso
     en el IPT (por ejemplo: cbr-icm).
   - Al descargar metadatos EML en el ZIP, cada archivo se nombra siguiendo
     el patron: eml-<nombre_del_recurso>-v<version>.xml
     (por ejemplo: eml-cbr-icm-v1.31.xml).

3. SELECCION MANUAL Y EXPORTACION (CSV / ZIP)
   - Haz clic en la columna "Seleccion" ([ ● ] / [   ]) para marcar o desmarcar
     registros individualmente, o usa los botones de seleccion rapida.
   - "Exportar CSV" y "Generar ZIP" incluyen unicamente los registros marcados.

4. DOBLE CLIC SOBRE UN REGISTRO
   - Abre el recurso utilizando su DOI (https://doi.org/<doi> o endpoint
     resuelto a partir del DOI).
"""


# ------------------------------------------------------------------
# Resolucion y generalizacion de fechas (AAAA, AAAA-MM, AAAA-MM-DD)
# ------------------------------------------------------------------

def _prev_month(year: int, month: int) -> tuple[int, int]:
    if month == 1:
        return year - 1, 12
    return year, month - 1


def _next_month(year: int, month: int) -> tuple[int, int]:
    if month == 12:
        return year + 1, 1
    return year, month + 1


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
        return "'CATALOGO'", {}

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
    """
    Construye el nombre de archivo EML:
    eml-<nombre_del_recurso>-v<version>.xml (ej: eml-cbr-icm-v1.31.xml)
    """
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
        org,
        license_val,
        alias,
        ep_info["resource_url"],
        ep_info["archive_url"],
        ep_info["eml_url"],
        ep_info["rtf_url"],
        records,
        now_iso,
    )


# ------------------------------------------------------------------
# Cliente del registro GBIF y resolucion por DOI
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
        items: list[dict] = []
        org_titles: dict[str, str] = {}
        offset = 0
        limit = 100

        while True:
            if cancel_event and cancel_event.is_set():
                break
            url = (
                f"{REGISTRY_API}/dataset/search"
                f"?installationKey={IPT_INSTALLATION_KEY}"
                f"&limit={limit}&offset={offset}"
            )
            page = self.get_json(url)
            for item in page.get("results", []):
                if item.get("key"):
                    items.append(item)
                org_key = (item.get("publishingOrganizationKey") or "").strip()
                org_title = (item.get("publishingOrganizationTitle") or "").strip()
                if org_key and org_title:
                    org_titles[org_key] = org_title
            if page.get("endOfRecords", True) or not page.get("results"):
                break
            offset += limit

        return items, org_titles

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
                        fecha_renovacion, tipo, organizacion,
                        licencia, alias, resource_url, archive_url,
                        eml_url, rtf_url, registros, sincronizado
                    )
                    VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                    ON CONFLICT(gbif_key) DO UPDATE SET
                        doi = excluded.doi,
                        nombre = excluded.nombre,
                        version = excluded.version,
                        fecha_publicacion = excluded.fecha_publicacion,
                        fecha_primera_publicacion = excluded.fecha_primera_publicacion,
                        fecha_renovacion = excluded.fecha_renovacion,
                        tipo = excluded.tipo,
                        organizacion = excluded.organizacion,
                        licencia = excluded.licencia,
                        alias = excluded.alias,
                        resource_url = excluded.resource_url,
                        archive_url = excluded.archive_url,
                        eml_url = excluded.eml_url,
                        rtf_url = excluded.rtf_url,
                        registros = excluded.registros,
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
        sort_dir = (
            "ASC" if str(res["sort_dir"]).upper() == "ASC" else "DESC"
        )
        order_expr = SORTABLE_COLUMNS.get(sort_col_key, "fecha_publicacion")

        sql = f"""
        SELECT
            {estado_expr} AS estado,
            gbif_key,
            alias,
            nombre,
            version,
            tipo,
            organizacion,
            registros,
            fecha_primera_publicacion,
            fecha_publicacion,
            fecha_renovacion,
            doi,
            resource_url,
            archive_url,
            eml_url,
            rtf_url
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
        "gbif_key",
        "alias",
        "nombre",
        "version",
        "tipo",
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
        "Codigo dataset",
        "Nombre del recurso",
        "Dataset",
        "Version",
        "Tipo",
        "Organizacion",
        "Registros",
        "Primera publicacion",
        "Ultima publicacion",
        "Actualizacion",
        "DOI",
    )

    WIDTHS = {
        "seleccion": 88,
        "estado": 96,
        "gbif_key": 215,
        "alias": 145,
        "nombre": 335,
        "version": 68,
        "tipo": 115,
        "organizacion": 215,
        "registros": 86,
        "fecha_primera_publicacion": 125,
        "fecha_publicacion": 125,
        "fecha_renovacion": 112,
        "doi": 150,
    }

    def __init__(self, root: tk.Tk):
        self.root = root
        self.root.title("Registro del IPT de GBIF.es")
        self.root.geometry("1760x820")

        self.db = RegistroDatabase()
        self.client = GBIFRegistryClient()

        self.sort_col = "fecha_publicacion"
        self.sort_dir = "DESC"
        self._cancel_event = threading.Event()
        self._busy = False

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

        self.progress = ttk.Progressbar(top, mode="determinate", length=220)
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
            text="Filtros de fechas (AAAA, AAAA-MM o AAAA-MM-DD; vacio = extremo abierto)",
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

        acciones = ttk.Frame(filtros)
        acciones.grid(row=1, column=0, columnspan=8, sticky=tk.W, pady=(8, 0))

        ttk.Button(
            acciones,
            text="Filtrar",
            command=self.execute_filter,
        ).pack(side=tk.LEFT)

        ttk.Button(
            acciones,
            text="Marcar visibles",
            command=self.select_visible,
        ).pack(side=tk.LEFT, padx=(18, 0))

        ttk.Button(
            acciones,
            text="Desmarcar todos",
            command=self.clear_selection,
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
        win.geometry("700x480")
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
    # Seleccion y doble clic por DOI (seguro ante GIL de Windows)
    # ------------------------------------------------------------------

    def _row_key(self, row: tuple) -> str:
        return str(row[1] or row[2] or row[11] or row[3] or "")

    def _update_row_radio(self, iid: str, row: tuple):
        key = self._row_key(row)
        is_sel = key in self.selected_keys
        mark = RADIO_ON if is_sel else RADIO_OFF
        display = [mark] + list(row[:12])
        if display[8] is None:
            display[8] = ""
        self.tree.item(
            iid,
            values=display,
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
        gbif_key = (row[1] or "").strip()
        nombre = row[3] or "Dataset"
        doi = (row[11] or "").strip()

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
        self.btn_download.config(state=state)
        self.btn_csv.config(state=state)
        self.btn_zip.config(state=state)
        self.btn_cancel.config(state=tk.NORMAL if busy else tk.DISABLED)

    def cancel_task(self):
        if self._busy:
            self._cancel_event.set()
            self.status_var.set("Cancelando operacion...")

    def collect_filters(self) -> dict:
        return {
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
                in ("gbif_key", "alias", "nombre", "tipo", "organizacion", "estado", "doi")
                else "DESC"
            )
        self._load_rows(clear_selection=False, show_error=True)

    def execute_filter(self):
        filtros = self.collect_filters()
        all_empty = not any(
            filtros[k] for k in ("pub_ini", "pub_fin", "act_ini", "act_fin")
        )
        if all_empty:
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
                messagebox.showerror("Filtro de fecha no valido", str(exc))
            self.lbl_resumen.config(text=f"Aviso: {exc}")
            return

        self.tree.delete(*self.tree.get_children())
        self._rows_by_iid.clear()

        for idx, row in enumerate(rows):
            iid = f"row_{idx}"
            self._rows_by_iid[iid] = row
            display = [RADIO_OFF] + list(row[:12])
            if display[8] is None:
                display[8] = ""
            self.tree.insert("", tk.END, iid=iid, values=display)
            self._update_row_radio(iid, row)

        self._refresh_summary_only()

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
    # Sincronizacion usando multiples endpoints del Registro GBIF
    # ------------------------------------------------------------------

    def start_download(self):
        if self._busy:
            return
        self._cancel_event.clear()
        self._set_busy(True)
        self.progress["value"] = 0
        self.status_var.set("Consultando /v1/dataset/search...")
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

    # ------------------------------------------------------------------
    # ZIP y CSV (vinculados al dataset y solo seleccionados)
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
                dialog,
                text=cfg["label"],
                variable=choice,
                value=key,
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
        gbif_key = (row[1] or "").strip()
        alias = (row[2] or "").strip()
        version = (row[4] or "").strip()
        doi = (row[11] or "").strip()
        archive_url = (row[13] or "").strip()
        eml_url = (row[14] or "").strip()
        rtf_url = (row[15] or "").strip()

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
                    "codigo_dataset",
                    "nombre_del_recurso",
                    "dataset",
                    "version",
                    "tipo",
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
                        r_key, ("recurso.xml", r[2], None, False)
                    )
                    entry_name = f"{cfg['folder']}/{filename}"
                    if entry_name in used_entries:
                        gbif_short = _sanitize_filename_part((r[1] or "")[:8])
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

                    row_list = list(r[:12])
                    if resolved_alias and not row_list[2]:
                        row_list[2] = resolved_alias
                    writer.writerow(row_list + [saved_name])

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
                        "codigo_dataset",
                        "nombre_del_recurso",
                        "dataset",
                        "version",
                        "tipo",
                        "organizacion",
                        "registros",
                        "primera_publicacion",
                        "ultima_publicacion",
                        "fecha_actualizacion",
                        "doi",
                    ]
                )
                writer.writerows(r[:12] for r in selected_rows)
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