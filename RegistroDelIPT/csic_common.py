"""csic_common.py
Logica compartida entre RegistroDelIPT.py e import-json.py.

Centraliza lo que antes estaba duplicado en ambos scripts: normalizacion de
DOI, resolucion de fechas, deteccion de institutos CSIC, cliente HTTP con
reintentos, deteccion anti-bot y parseo OAI-PMH de DIGITAL.CSIC.

Uso:
    from csic_common import load_config, HttpClient, clean_doi, ...
"""

from __future__ import annotations

from calendar import monthrange
from dataclasses import dataclass
from datetime import date
import json
import logging
from pathlib import Path
import re
import threading
import time
import unicodedata
from urllib.parse import quote
import xml.etree.ElementTree as ET

try:
    import requests
    HAS_REQUESTS = True
except ImportError:  # pragma: no cover
    HAS_REQUESTS = False
    import urllib.request

log = logging.getLogger(__name__)

APP_DIR = Path(__file__).resolve().parent
CONFIG_FILE = APP_DIR / "config.json"
DEFAULT_CONFIG_FILE = APP_DIR / "config.default.json"

ANTIBOT_MARKERS = (
    "just a moment", "cf-challenge", "cf_chl", "attention required",
    "access denied", "captcha", "ddos protection", "request unsuccessful",
)

DOI_MARKERS = ("10.",)
_DATE_RE = re.compile(r"^(\d{4})(?:-(\d{1,2})(?:-(\d{1,2}))?)?$")
_VALID_DOI_RE = re.compile(r"^10\.\d{4,9}/\S+$")


# --------------------------------------------------------------------------- #
# Configuracion
# --------------------------------------------------------------------------- #
def load_config(path: Path | str | None = None) -> dict:
    """Carga config.json; si no existe, crea uno por defecto con valores base."""
    cfg_path = Path(path) if path else CONFIG_FILE
    if not cfg_path.exists():
        seed = cfg_path.with_name("config.default.json")
        if seed.exists():
            cfg_path.write_text(seed.read_text(encoding="utf-8"), encoding="utf-8")
        else:
            raise FileNotFoundError(
                f"No se encontro {cfg_path.name}. Copia config.default.json junto al programa."
            )
    with cfg_path.open(encoding="utf-8") as fh:
        return json.load(fh)


# --------------------------------------------------------------------------- #
# Normalizacion de texto y DOI
# --------------------------------------------------------------------------- #
def strip_accents(text: str) -> str:
    nfkd = unicodedata.normalize("NFKD", text)
    return "".join(ch for ch in nfkd if not unicodedata.combining(ch))


def normalize_text(val: str | None) -> str:
    if not val:
        return ""
    return " ".join(val.lower().strip().split())


def clean_doi(raw_doi: str | None) -> str | None:
    """Quita prefijos de URL/'doi:' y valida la forma del DOI. Devuelve None si no es valido."""
    if not raw_doi:
        return None
    val = raw_doi.strip()
    lower = val.lower()
    for prefix in ("https://doi.org/", "http://doi.org/", "https://dx.doi.org/", "http://dx.doi.org/"):
        if lower.startswith(prefix):
            val = val[len(prefix):].strip()
            break
    if val.lower().startswith("doi:"):
        val = val[4:].strip()
    return val if _VALID_DOI_RE.match(val) else None


def build_doi_url(raw_doi: str | None) -> str | None:
    cleaned = clean_doi(raw_doi)
    return f"https://doi.org/{cleaned}" if cleaned else None


def extract_alias_from_url(url: str | None) -> str | None:
    if not url:
        return None
    m = re.search(r"[?&]r=([^&#]+)", url)
    return m.group(1).strip() if m else None


def sanitize_filename_part(val: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]+", "_", val.strip()).strip("_")


# --------------------------------------------------------------------------- #
# Fechas
# --------------------------------------------------------------------------- #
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
    m = _DATE_RE.match(val)
    if not m:
        raise ValueError(f"Fecha inicial no valida ('{val}'). Use AAAA, AAAA-MM o AAAA-MM-DD.")
    year = int(m.group(1)); month_str = m.group(2); day_str = m.group(3)
    if day_str is not None:
        try:
            return date(year, int(month_str), int(day_str)).isoformat()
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
    m = _DATE_RE.match(val)
    if not m:
        raise ValueError(f"Fecha final no valida ('{val}'). Use AAAA, AAAA-MM o AAAA-MM-DD.")
    year = int(m.group(1)); month_str = m.group(2); day_str = m.group(3)
    if day_str is not None:
        try:
            return date(year, int(month_str), int(day_str)).isoformat()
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
    m = _DATE_RE.match(val)
    if not m:
        raise ValueError(f"Fecha de referencia no valida ('{val}'). Use AAAA-MM-DD.")
    year = int(m.group(1))
    month = int(m.group(2)) if m.group(2) else 1
    day = int(m.group(3)) if m.group(3) else 1
    if not 1 <= month <= 12:
        raise ValueError(f"Mes no valido en la fecha ('{val}').")
    try:
        return date(year, month, day).isoformat()
    except ValueError as exc:
        raise ValueError(f"Fecha inexistente ('{val}').") from exc


# --------------------------------------------------------------------------- #
# Institutos CSIC
# --------------------------------------------------------------------------- #
class CsicClassifier:
    """Determina si un dataset pertenece a un instituto del CSIC."""

    def __init__(self, org_keys: list[str], institutes: list[str], acronyms: list[str]):
        self.org_keys = {k.strip().lower().replace("_", "-") for k in org_keys}
        self.acronyms = set(acronyms)
        self.normalized = {n for inst in institutes if (n := self._normalize(inst))}

    def _normalize(self, raw: str | None) -> str:
        if not raw:
            return ""
        s = strip_accents(str(raw)).lower()
        s = re.sub(r"\([^)]*\)", " ", s)
        s = re.sub(r"[._\-–—,/]+", " ", s)
        tokens = [t for t in re.findall(r"[a-z0-9]+", s) if t not in self.acronyms]
        return " ".join(tokens)

    def is_csic(self, org_name: str | None, org_key: str | None = None) -> bool:
        if org_key and org_key.strip().lower().replace("_", "-") in self.org_keys:
            return True
        norm = self._normalize(org_name)
        return bool(norm) and norm in self.normalized


# --------------------------------------------------------------------------- #
# HTTP con reintentos
# --------------------------------------------------------------------------- #
class HttpClient:
    """Cliente HTTP thread-safe con sesion por hilo y backoff exponencial."""

    def __init__(self, user_agent: str, timeout: int = 45,
                 max_retries: int = 3, backoff_base: float = 1.5):
        self.timeout = timeout
        self.max_retries = max_retries
        self.backoff_base = backoff_base
        self._local = threading.local()
        self._ua = user_agent

    def _session(self):
        if not HAS_REQUESTS:
            return None
        sess = getattr(self._local, "session", None)
        if sess is None:
            sess = requests.Session()
            sess.headers.update({"User-Agent": self._ua})
            self._local.session = sess
        return sess

    def get_bytes(self, url: str, timeout: int | None = None,
                  allow_redirects: bool = True,
                  headers: dict | None = None) -> tuple[bytes, str]:
        last_exc: Exception | None = None
        for attempt in range(1, self.max_retries + 1):
            try:
                if HAS_REQUESTS:
                    resp = self._session().get(
                        url, timeout=timeout or self.timeout,
                        allow_redirects=allow_redirects, headers=headers,
                    )
                    if resp.status_code == 429 and attempt < self.max_retries:
                        wait = float(resp.headers.get("Retry-After", self.backoff_base * attempt))
                        time.sleep(min(wait, 30))
                        continue
                    if resp.status_code in (403, 500, 502, 503, 504) and attempt < self.max_retries:
                        time.sleep(self.backoff_base * attempt)
                        continue
                    resp.raise_for_status()
                    return resp.content, str(resp.url)
                req_headers = {"User-Agent": self._ua}
                if headers:
                    req_headers.update(headers)
                req = urllib.request.Request(url, headers=req_headers)
                with urllib.request.urlopen(req, timeout=timeout or self.timeout) as r:
                    return r.read(), r.geturl()
            except Exception as exc:
                last_exc = exc
                if attempt < self.max_retries:
                    time.sleep(self.backoff_base * attempt)
        raise RuntimeError(f"Fallo de red tras {self.max_retries} intentos: {last_exc}") from last_exc

    def get_json(self, url: str, timeout: int | None = None) -> dict:
        data, _ = self.get_bytes(url, timeout=timeout)
        return json.loads(data.decode("utf-8"))


def looks_like_antibot(raw: bytes) -> bool:
    head = raw[:2000].lstrip().lower()
    if head.startswith(b"<!doctype html") or head.startswith(b"<html"):
        return True
    text = raw[:4000].decode("utf-8", errors="ignore").lower()
    return any(m in text for m in ANTIBOT_MARKERS)


# --------------------------------------------------------------------------- #
# OAI-PMH de DIGITAL.CSIC
# --------------------------------------------------------------------------- #
OAI_NS = "{http://www.openarchives.org/OAI/2.0/}"
DC_NS = "{http://purl.org/dc/elements/1.1/}"
_ISO_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def _parse_oai_record(rec: ET.Element) -> dict | None:
    header = rec.find(f"{OAI_NS}header")
    if header is not None and header.get("status") == "deleted":
        return None
    sets = [(s.text or "").strip() for s in header.findall(f"{OAI_NS}setSpec")] if header is not None else []
    dc = rec.find(f".//{DC_NS}dc")
    if dc is None:
        return None
    titles = [(e.text or "").strip() for e in dc.findall(f"{DC_NS}title") if (e.text or "").strip()]
    dates = [(e.text or "").strip()[:10] for e in dc.findall(f"{DC_NS}date") if (e.text or "").strip()]
    ids = [(e.text or "").strip() for e in dc.findall(f"{DC_NS}identifier") if (e.text or "").strip()]
    rels = [(e.text or "").strip() for e in dc.findall(f"{DC_NS}relation") if (e.text or "").strip()]
    doi = ""
    handle = ""
    for ident in ids + rels:
        if not doi:
            doi = clean_doi(ident) or ""
        if not handle and "10261/" in ident:
            handle = ident.strip()
    valid_dates = sorted(d for d in dates if _ISO_DATE_RE.match(d))
    return {
        "handle": handle,
        "doi": doi,
        "titulo": titles[0] if titles else "",
        "titulos": titles,
        "fecha": valid_dates[-1] if valid_dates else "",
        "sets": sets,
    }


def download_oai_catalog(client: HttpClient, oai_url: str,
                         set_spec: str | None = None,
                         headers: dict | None = None,
                         cancel_event: threading.Event | None = None,
                         pause: float = 1.0) -> list[dict]:
    """Descarga TODO el catalogo OAI-PMH paginando con resumptionToken.

    Falla de forma visible ante anti-bot o error OAI; no inventa datos.
    """
    items: list[dict] = []
    token: str | None = None
    while True:
        if cancel_event and cancel_event.is_set():
            break
        if token:
            url = f"{oai_url}?verb=ListRecords&resumptionToken={quote(token)}"
        else:
            url = f"{oai_url}?verb=ListRecords&metadataPrefix=oai_dc"
            if set_spec:
                url += f"&set={quote(set_spec)}"

        raw, _ = client.get_bytes(url, headers=headers)
        if looks_like_antibot(raw):
            raise RuntimeError(
                "DIGITAL.CSIC devolvio una pagina anti-bot. Reintenta mas tarde, "
                "desde fuera de la red del CSIC, o usa 'Importar HTML'."
            )
        root = ET.fromstring(raw)
        err = root.find(f".//{OAI_NS}error")
        if err is not None:
            code = (err.get("code") or "").strip()
            if code == "noRecordsMatch" and items:
                break
            raise RuntimeError(f"OAI DIGITAL.CSIC ({code}): {(err.text or '').strip()}")

        for rec in root.iter(f"{OAI_NS}record"):
            parsed = _parse_oai_record(rec)
            if parsed:
                items.append(parsed)

        token_el = root.find(f".//{OAI_NS}resumptionToken")
        token = (token_el.text or "").strip() if token_el is not None else ""
        if not token:
            break
        if pause:
            time.sleep(pause)
    return items
