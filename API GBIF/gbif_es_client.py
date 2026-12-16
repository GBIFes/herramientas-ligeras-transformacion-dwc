"""Cliente API GBIF.es corregido.

Correcciones respecto a la versión anterior:
- URLs correctas: registros-ws.gbif.es (búsqueda) y colecciones.gbif.es
  (Collectory). El host datos.gbif.es no responde con estos servicios y era
  la causa de que el recolector no pudiera reconstruir el snapshot.
- Añadidos fetch_json, get_facet_items, extract_uid y fetch_dr_stats que el
  recolector_gbif_es.py intenta usar y antes no existían.
- fetch_dr_stats ahora replica el método del snapshot válido: lee el
  «gbifRegistryKey» del Collectory, consulta las descargas del dataset en
  api.gbif.org (con series por año) y las citas en GBIF Literature.
- Formato de salida idéntico al snapshot validado por el visor:
  stats_by_uid[uid] = {
      dataset_uid, gbif_uuid, pub_year, downloads, downloaded_records,
      citations, status, annual, updates_by_year,
      downloads_by_year, downloaded_records_by_year,
      citations_by_year   (años como claves de texto, p. ej. "2023")
  }
  «pub_year» es la PRIMERA publicación (uuid nuevo) y «updates_by_year»
  recoge las actualizaciones conocidas del mismo uuid. GBIF.org no publica
  el histórico de versiones vía API: las actualizaciones se obtienen de las
  fechas de modificación (registro GBIF + Collectory). Las descargas sin
  fecha resolvable NO se acumulan al año en curso: quedan contadas aparte
  y se avisan en «status» (p. ej. "OK (GBIF.org) · 12 descargas sin fecha").
"""

from __future__ import annotations

import csv
from datetime import datetime, timezone
import json
import re
import threading
import time
from pathlib import Path
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

BASE_SEARCH_URL = "https://registros-ws.gbif.es/occurrences/search"
BASE_FIELDS_URL = "https://registros-ws.gbif.es/index/fields"
COLLECTORY_DR_URL = "https://colecciones.gbif.es/ws/dataResource/{uid}"
GBIF_GLOBAL_DATASET_URL = "https://api.gbif.org/v1/dataset/{uuid}"
GBIF_GLOBAL_DOWNLOAD_DATASET_URL = (
    "https://api.gbif.org/v1/occurrence/download/dataset/{uuid}"
)
GBIF_GLOBAL_DOWNLOAD_DETAIL_URL = (
    "https://api.gbif.org/v1/occurrence/download/{download_key}"
)
GBIF_GLOBAL_LITERATURE_URL = "https://api.gbif.org/v1/literature/search"

DEFAULT_QUERY = "kingdom:Plantae"
DEFAULT_FQS = ['country:"Spain"']
DEFAULT_SNAPSHOT_PATH = Path("gbif_es_snapshot.json")

DEFAULT_USER_AGENT = "VisorGBIF-ES/2.0"

YEAR_MIN = 1990
YEAR_MAX = min(datetime.now(tz=timezone.utc).year + 1, 2100)

RETRY_DELAY_SECONDS = 0.8


def safe_int(val: Any) -> int:
    if val is None or val == "":
        return 0
    try:
        return int(float(val))
    except (TypeError, ValueError):
        return 0


def fetch_json(
    url: str,
    params: dict[str, Any] | None = None,
    timeout: float = 25.0,
    retries: int = 1,
) -> tuple[Any, int]:
    """GET JSON; devuelve (datos, status_int). Fallos transitorios con reintento."""
    target_url = f"{url}?{urlencode(params, doseq=True)}" if params else url
    req = Request(
        target_url,
        headers={
            "Accept": "application/json",
            "User-Agent": DEFAULT_USER_AGENT,
        },
    )
    last_status = 0
    for attempt in range(retries + 1):
        try:
            with urlopen(req, timeout=timeout) as response:
                raw = response.read().decode("utf-8", errors="replace")
                status = getattr(response, "status", 200) or 200
                return (json.loads(raw) if raw else {}), int(status)
        except HTTPError as exc:
            return None, int(exc.code)
        except json.JSONDecodeError:
            return None, 200
        except (URLError, TimeoutError, TimeoutError) as exc:
            last_status = 599
            if attempt < retries:
                time.sleep(RETRY_DELAY_SECONDS)
    return None, last_status


# Alias de compatibilidad con el recolector.
http_get_json = lambda url, timeout=20.0: fetch_json(url, timeout=timeout)[0]


def get_facet_items(payload: Any, field_name: str) -> list[dict[str, Any]]:
    """Devuelve items {uid, label, count, fq} de una faceta del WS."""
    if not isinstance(payload, dict):
        return []
    for facet in payload.get("facetResults", []):
        if isinstance(facet, dict) and facet.get("fieldName") == field_name:
            items = facet.get("fieldResult", [])
            if isinstance(items, list):
                out: list[dict[str, Any]] = []
                for item in items:
                    if not isinstance(item, dict):
                        continue
                    fq = str(item.get("fq") or "").strip()
                    label = str(item.get("label") or "").strip()
                    uid = (
                        fq.split(":", 1)[1].strip().strip('"').strip("'")
                        if ":" in fq
                        else (label or fq)
                    )
                    out.append(
                        {
                            "uid": uid,
                            "label": label or uid,
                            "count": safe_int(item.get("count")),
                            "fq": fq,
                        }
                    )
                return out
    return []


def extract_uid(item: Any) -> str:
    """Extrae el uid limpio (in..., co..., dr...) de un item de faceta."""
    if not isinstance(item, dict):
        return ""
    uid = str(item.get("uid") or "").strip()
    if uid:
        return uid
    fq = str(item.get("fq") or "")
    if ":" in fq:
        return fq.split(":", 1)[1].strip().strip('"').strip("'")
    return str(item.get("label") or "").strip()


def _extract_year(value: Any) -> int | None:
    def _in_range(year: int) -> int | None:
        return year if YEAR_MIN <= year <= YEAR_MAX else None

    if value is None:
        return None
    if isinstance(value, (int, float)):
        if value > 1e11:
            return _in_range(datetime.fromtimestamp(value / 1000.0, tz=timezone.utc).year)
        if value > 1e8:
            return _in_range(datetime.fromtimestamp(value, tz=timezone.utc).year)
        return _in_range(int(value))
    text = str(value).strip()
    if not text:
        return None
    if text.isdigit():
        return _extract_year(int(text))
    match = re.search(r"\b(19[9]\d|2\d{3})\b", text)
    return _in_range(int(match.group(1))) if match else None


def fetch_occurrences_page(
    query: str,
    fqs: list[str] | None = None,
    page_size: int = 1,
    start_index: int = 0,
    facets: list[str] | None = None,
    flimit: int = 500,
) -> dict[str, Any]:
    params: dict[str, Any] = {
        "q": query,
        "pageSize": page_size,
        "start": start_index,
        "flimit": flimit,
    }
    if fqs:
        params["fq"] = fqs
    if facets:
        params["facets"] = ",".join(facets)
    data, _ = fetch_json(BASE_SEARCH_URL, params=params)
    return data if isinstance(data, dict) else {}


def fetch_dataset_metadata(dataset_uid: str) -> dict[str, Any]:
    """Metadatos del DR en el Collectory de GBIF.es."""
    if not dataset_uid:
        return {}
    data, _ = fetch_json(COLLECTORY_DR_URL.format(uid=dataset_uid), timeout=15.0)
    return data if isinstance(data, dict) else {}


def _resolve_download_year(
    entry: dict[str, Any],
    dl_year_cache: dict[str, int | None],
) -> int | None:
    dl_obj = entry.get("download") if isinstance(entry.get("download"), dict) else {}
    for candidate in (entry.get("created"), dl_obj.get("created")):
        yr = _extract_year(candidate)
        if yr is not None:
            return yr

    dl_key = str(
        entry.get("downloadKey") or dl_obj.get("key") or entry.get("key") or ""
    ).strip()
    if not dl_key:
        return None
    if dl_key in dl_year_cache:
        return dl_year_cache[dl_key]

    # FIX: el downloadKey de GBIF incrusta la fecha de creación
    # («0002296-261214114630708» → 2026-12-14), así que el año se resuelve
    # sin llamadas adicionales a la API.
    key_part = dl_key.split("-", 1)[1] if "-" in dl_key else ""
    if len(key_part) >= 6 and key_part[:6].isdigit():
        key_year = 2000 + int(key_part[:2])
        if YEAR_MIN <= key_year <= YEAR_MAX:
            dl_year_cache[dl_key] = key_year
            return key_year

    detail, status = fetch_json(
        GBIF_GLOBAL_DOWNLOAD_DETAIL_URL.format(download_key=dl_key), timeout=12.0
    )
    resolved = (
        _extract_year(detail.get("created"))
        if status == 200 and isinstance(detail, dict)
        else None
    )
    dl_year_cache[dl_key] = resolved
    return resolved


def fetch_dr_stats(
    uid: str,
    session: Any = None,
    cancel_event: threading.Event | None = None,
    max_retries: int = 8,
    force_refresh: bool = False,
) -> dict[str, Any]:
    """Estadísticas completas de un DR cruzando Collectory y GBIF.org.

    Formato compatible con el snapshot validado por el visor:
    downloads_by_year / downloaded_records_by_year / citations_by_year
    con años como claves de texto.
    """
    def _empty(status: str) -> dict[str, Any]:
        return {
            "dataset_uid": uid,
            "gbif_uuid": "",
            "pub_year": None,
            "records": 0,
            "downloads": 0,
            "downloaded_records": 0,
            "citations": 0,
            "status": status,
            "annual": {},
            "updates_by_year": {},
            "downloads_by_year": {},
            "downloaded_records_by_year": {},
            "citations_by_year": {},
        }

    dr_meta = fetch_dataset_metadata(uid)
    if not dr_meta:
        return _empty(f"Collectory sin respuesta para {uid}")

    pub_year = (
        _extract_year(dr_meta.get("pubDate"))
        or _extract_year(dr_meta.get("dateCreated"))
        or _extract_year(dr_meta.get("created"))
    )
    gbif_uuid = str(dr_meta.get("gbifRegistryKey") or "").strip()
    if not gbif_uuid:
        stats = _empty("Sin gbifRegistryKey")
        stats["pub_year"] = pub_year
        return stats

    ds_global: dict[str, Any] = {}
    if gbif_uuid:
        ds_data, _ = fetch_json(
            GBIF_GLOBAL_DATASET_URL.format(uuid=gbif_uuid), timeout=12.0
        )
        if isinstance(ds_data, dict):
            ds_global = ds_data
            pub_year = (
                pub_year
                or _extract_year(ds_global.get("pubDate"))
                or _extract_year(ds_global.get("created"))
            )

    # Actualizaciones del mismo dataset (mismo uuid). AVISO: la API pública de
    # GBIF.org no expone el histórico de versiones de un dataset; solo se
    # conocen la fecha de creación (primera publicación) y la de última
    # modificación, tanto en GBIF.org como en el Collectory de GBIF.es. La
    # serie «updates_by_year» refleja esas actualizaciones conocidas; el
    # histórico completo solo es accesible desde el IPT de origen de cada recurso.
    updates_by_year: dict[int, int] = {}
    for update_raw in (
        ds_global.get("modified"),
        dr_meta.get("lastUpdated"),
        dr_meta.get("dateModified"),
        dr_meta.get("modified"),
    ):
        yr = _extract_year(update_raw)
        if yr is not None:
            updates_by_year[yr] = updates_by_year.get(yr, 0) + 1

    total_downloads = 0
    total_records_downloaded = 0
    downloads_without_date = 0
    total_records_downloaded = 0
    downloads_by_year: dict[int, int] = {}
    records_by_year: dict[int, int] = {}
    dl_year_cache: dict[str, int | None] = {}
    offset = 0
    limit = 300

    while True:
        dl_payload, dl_status = fetch_json(
            GBIF_GLOBAL_DOWNLOAD_DATASET_URL.format(uuid=gbif_uuid),
            params={"limit": limit, "offset": offset},
            timeout=20.0,
        )
        if not isinstance(dl_payload, dict):
            if offset == 0:
                stats = _empty(f"GBIF.org {dl_status}")
                stats.update(
                    {"gbif_uuid": gbif_uuid, "pub_year": pub_year}
                )
                return stats
            break

        if offset == 0:
            total_downloads = safe_int(dl_payload.get("count"))

        results = dl_payload.get("results") or []
        if not isinstance(results, list) or not results:
            break

        for entry in results:
            if not isinstance(entry, dict):
                continue
            dl_obj = entry.get("download") if isinstance(entry.get("download"), dict) else {}
            rec_in_dl = entry.get("numberRecords")
            if rec_in_dl is None:
                rec_in_dl = dl_obj.get("totalRecords", 0)
            rec_count = safe_int(rec_in_dl)
            total_records_downloaded += rec_count

            ev_year = _resolve_download_year(entry, dl_year_cache)
            if ev_year is not None:
                downloads_by_year[ev_year] = downloads_by_year.get(ev_year, 0) + 1
                records_by_year[ev_year] = records_by_year.get(ev_year, 0) + rec_count
            else:
                # Sin fecha resolvable: no se acumula al año actual para no
                # falsear la serie; se contabiliza aparte.
                downloads_without_date += 1

        # FIX: GBIF limita la página a 100 resultados; comparar con el límite
        # solicitado cortaba tras la primera página (solo eventos recientes).
        if dl_payload.get("endOfRecords", True) or not results:
            break
        offset += len(results)

    total_citations = 0
    citations_by_year: dict[int, int] = {}
    lit_payload, _ = fetch_json(
        GBIF_GLOBAL_LITERATURE_URL,
        params={
            "gbifDatasetKey": gbif_uuid,
            "facet": "year",
            "facetLimit": 200,
            "limit": 0,
        },
        timeout=15.0,
    )
    if isinstance(lit_payload, dict):
        total_citations = safe_int(lit_payload.get("count"))
        for facet_block in lit_payload.get("facets", []):
            if (
                isinstance(facet_block, dict)
                and str(facet_block.get("field", "")).upper() == "YEAR"
            ):
                for count_item in facet_block.get("counts", []):
                    if not isinstance(count_item, dict):
                        continue
                    yr = _extract_year(count_item.get("name"))
                    cnt = safe_int(count_item.get("count"))
                    if yr is not None and cnt > 0:
                        citations_by_year[yr] = citations_by_year.get(yr, 0) + cnt

    all_years = (
        set(downloads_by_year) | set(records_by_year) | set(citations_by_year)
    ) | ({pub_year} if pub_year is not None else set())
    annual: dict[str, dict[str, int]] = {}
    for yr in sorted(all_years):
        annual[str(yr)] = {
            "published_datasets": 1 if yr == pub_year else 0,
            "citations": citations_by_year.get(yr, 0),
            "downloads": downloads_by_year.get(yr, 0),
            "downloaded_records": records_by_year.get(yr, 0),
        }

    status_dr = "OK (GBIF.org)"
    if downloads_without_date:
        status_dr += f" · {downloads_without_date} descargas sin fecha"

    return {
        "dataset_uid": uid,
        "gbif_uuid": gbif_uuid,
        "pub_year": pub_year,
        "records": safe_int(
            dr_meta.get("recordsCount")
            or dr_meta.get("recordCount")
            or dr_meta.get("occurrenceCount")
        ),
        "downloads": total_downloads,
        "downloaded_records": total_records_downloaded,
        "citations": total_citations,
        "status": status_dr,
        "annual": annual,
        "updates_by_year": {
            str(y): c for y, c in sorted(updates_by_year.items())
        },
        "downloads_by_year": {str(y): c for y, c in sorted(downloads_by_year.items())},
        "downloaded_records_by_year": {
            str(y): c for y, c in sorted(records_by_year.items())
        },
        "citations_by_year": {
            str(y): c for y, c in sorted(citations_by_year.items())
        },
    }


# Alias para el recolector (busca fetch_dr_stats, no fetch_dataset_stats).
fetch_dataset_stats = fetch_dr_stats


def collect_snapshot(
    query: str = DEFAULT_QUERY,
    fqs: list[str] | None = None,
    max_workers: int = 6,
    force_refresh: bool = False,
    snapshot_path: Path = DEFAULT_SNAPSHOT_PATH,
    progress_cb: Any = None,
    cancel_event: threading.Event | None = None,
) -> dict[str, Any]:
    """Reconstruye el snapshot con el mismo esquema que validó el visor."""
    import time as _time

    t0 = _time.perf_counter()
    fqs_clean = [f.strip() for f in (fqs or []) if f.strip()]
    if not fqs_clean:
        fqs_clean = list(DEFAULT_FQS)

    if progress_cb:
        progress_cb("Consultando totales globales e instituciones...", 1, 4)

    root_params: dict[str, Any] = {
        "q": query,
        "pageSize": 0,
        "facets": "institution_uid,collection_uid,data_resource_uid",
        "flimit": 5000,
    }
    if fqs_clean:
        root_params["fq"] = fqs_clean

    root_payload, status = fetch_json(BASE_SEARCH_URL, params=root_params, timeout=30.0)
    if not isinstance(root_payload, dict):
        raise RuntimeError(f"Error consultando {BASE_SEARCH_URL} (HTTP {status})")

    total_records = safe_int(root_payload.get("totalRecords"))
    institutions = [
        {
            "uid": item["uid"],
            "label": item["label"],
            "records": item["count"],
        }
        for item in get_facet_items(root_payload, "institution_uid")
        if item["uid"]
    ]
    institutions.sort(key=lambda r: r["records"], reverse=True)

    collections: list[dict[str, Any]] = []
    datasets: list[dict[str, Any]] = []
    dr_uids: set[str] = set()

    if progress_cb:
        progress_cb(
            f"Resolviendo jerarquía CO y DR para {len(institutions)} instituciones...",
            2,
            4,
        )

    for inst in institutions:
        if cancel_event is not None and cancel_event.is_set():
            break
        inst_fqs = [*fqs_clean, f'institution_uid:"{inst["uid"]}"']
        inst_payload, _ = fetch_json(
            BASE_SEARCH_URL,
            params={
                "q": query,
                "pageSize": 0,
                "facets": "collection_uid,data_resource_uid",
                "flimit": 5000,
                "fq": inst_fqs,
            },
            timeout=25.0,
        )
        assigned: set[str] = set()

        for co_item in get_facet_items(inst_payload, "collection_uid"):
            if cancel_event is not None and cancel_event.is_set():
                break
            co_uid = co_item["uid"]
            if not co_uid:
                continue
            collections.append(
                {
                    "uid": co_uid,
                    "institution_uid": inst["uid"],
                    "label": co_item["label"],
                    "records": co_item["count"],
                }
            )
            co_payload, _ = fetch_json(
                BASE_SEARCH_URL,
                params={
                    "q": query,
                    "pageSize": 0,
                    "facets": "data_resource_uid",
                    "flimit": 5000,
                    "fq": [
                        *inst_fqs,
                        f'collection_uid:"{co_uid}"',
                    ],
                },
                timeout=25.0,
            )
            for ds_item in get_facet_items(co_payload, "data_resource_uid"):
                dr_uid = ds_item["uid"]
                if dr_uid:
                    assigned.add(dr_uid)
                    dr_uids.add(dr_uid)
                    datasets.append(
                        {
                            "uid": dr_uid,
                            "institution_uid": inst["uid"],
                            "collection_uid": co_uid,
                            "label": ds_item["label"],
                            "records": ds_item["count"],
                        }
                    )

        for ds_item in get_facet_items(inst_payload, "data_resource_uid"):
            dr_uid = ds_item["uid"]
            if dr_uid and dr_uid not in assigned:
                dr_uids.add(dr_uid)
                datasets.append(
                    {
                        "uid": dr_uid,
                        "institution_uid": inst["uid"],
                        "collection_uid": None,
                        "label": ds_item["label"],
                        "records": ds_item["count"],
                    }
                )

    ordered_drs = sorted(dr_uids)
    stats_by_uid: dict[str, dict[str, Any]] = {}
    if progress_cb:
        progress_cb(f"Consultando métricas de {len(ordered_drs)} recursos DR...", 3, 4)

    from concurrent.futures import ThreadPoolExecutor, as_completed

    with ThreadPoolExecutor(max_workers=max(1, max_workers)) as pool:
        futures = {
            pool.submit(
                fetch_dr_stats, uid, None, cancel_event, 8, force_refresh
            ): uid
            for uid in ordered_drs
        }
        done = 0
        total_dr = max(len(ordered_drs), 1)
        for fut in as_completed(futures):
            done += 1
            uid = futures[fut]
            try:
                stats_by_uid[uid] = fut.result()
            except Exception as exc:  # noqa: BLE001
                stats_by_uid[uid] = {
                    "dataset_uid": uid,
                    "gbif_uuid": "",
                    "pub_year": None,
                    "downloads": 0,
                    "downloaded_records": 0,
                    "citations": 0,
                    "status": f"ERROR: {exc}",
                    "downloads_by_year": {},
                    "downloaded_records_by_year": {},
                    "citations_by_year": {},
                }
            if progress_cb and (done % 5 == 0 or done == total_dr):
                progress_cb(f"Métricas DR: {done}/{len(ordered_drs)}", 3 + (done / total_dr) * 0.9, 4)

    snapshot = {
        "generated_at_utc": datetime.now(tz=timezone.utc).isoformat(),
        "elapsed_seconds": round(_time.perf_counter() - t0, 2),
        "query": query,
        "fqs": fqs_clean,
        "total_records": total_records,
        "institutions": institutions,
        "collections": collections,
        "datasets": datasets,
        "stats_by_uid": stats_by_uid,
    }
    try:
        snapshot_path.write_text(
            json.dumps(snapshot, ensure_ascii=False, indent=2), encoding="utf-8"
        )
    except OSError:
        pass
    if progress_cb:
        progress_cb("Snapshot guardado.", 4, 4)
    return snapshot


def export_csv(snapshot: dict[str, Any], csv_path: Path = Path("gbif_es_catalogo.csv")) -> None:
    inst_map = {row["uid"]: row for row in snapshot.get("institutions", [])}
    co_map = {row["uid"]: row for row in snapshot.get("collections", [])}
    stats_map = snapshot.get("stats_by_uid", {})
    fq_str = " AND ".join(snapshot.get("fqs") or [])

    csv_path.parent.mkdir(parents=True, exist_ok=True)
    with csv_path.open("w", newline="", encoding="utf-8-sig") as handle:
        writer = csv.writer(handle, delimiter=";")
        writer.writerow(
            [
                "query", "active_filters_fq",
                "institution_uid", "institution_label", "institution_records",
                "collection_uid", "collection_label", "collection_records",
                "dataset_uid", "dataset_label", "dataset_records",
                "publication_year", "gbif_uuid",
                "downloads", "downloaded_records", "citations", "status",
            ]
        )
        for ds in snapshot.get("datasets", []):
            inst = inst_map.get(ds["institution_uid"], {})
            co = co_map.get(ds.get("collection_uid") or "", {})
            st = stats_map.get(ds["uid"], {})
            writer.writerow(
                [
                    snapshot.get("query", ""), fq_str,
                    ds["institution_uid"], inst.get("label", ""), inst.get("records", 0),
                    ds.get("collection_uid") or "", co.get("label", ""), co.get("records", 0),
                    ds["uid"], ds.get("label", ds["uid"]), ds.get("records", 0),
                    st.get("pub_year") or "", st.get("gbif_uuid", ""),
                    st.get("downloads", 0), st.get("downloaded_records", 0),
                    st.get("citations", 0), st.get("status", "SIN_DATO"),
                ]
            )