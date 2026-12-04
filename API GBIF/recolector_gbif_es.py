"""Recolector independiente (CLI/módulo) para construir el snapshot IN -> CO -> DR.

Revisado: en lugar de duplicar la lógica de red (que era la causa de que el
JSON llegase roto o incompleto), delega en `gbif_es_client.py` corregido y
re-exporta sus funciones para mantener compatibilidad con el visor y con
cualquier código antiguo que importe este módulo.

Uso:
    python recolector_gbif_es.py --query "kingdom:Plantae" --fq 'country:"Spain"' [--workers 6] [--force]
"""

from __future__ import annotations

import argparse
from pathlib import Path
import threading
import time
from typing import Any

import gbif_es_client as _client

# Re-exportaciones de compatibilidad (visor y código antiguo).
BASE_SEARCH_URL = _client.BASE_SEARCH_URL
DEFAULT_SNAPSHOT_PATH = _client.DEFAULT_SNAPSHOT_PATH
safe_int = _client.safe_int
fetch_json = _client.fetch_json
get_facet_items = _client.get_facet_items
extract_uid = _client.extract_uid
fetch_dr_stats = _client.fetch_dr_stats
collect_snapshot = _client.collect_snapshot
export_csv = _client.export_csv


def _make_progress_cb() -> Any:
    t0 = time.perf_counter()

    def _cb(msg: str, cur: float, tot: float) -> None:
        pct = (float(cur) / tot * 100.0) if tot else 0.0
        pct = max(0.0, min(100.0, pct))
        print(f"[{pct:5.1f}%] {msg}", flush=True)

    _cb.t0 = t0  # type: ignore[attr-defined]
    return _cb


def main() -> None:
    parser = argparse.ArgumentParser(description="Recolector previo del catálogo GBIF.es")
    parser.add_argument("--query", default=_client.DEFAULT_QUERY)
    parser.add_argument(
        "--fq", action="append", default=None, help="Filtro Solr fq (repetible, p. ej. 'country:\"Spain\"')"
    )
    parser.add_argument("--workers", type=int, default=6)
    parser.add_argument(
        "--force", action="store_true", help="Regenera el snapshot aunque exista"
    )
    parser.add_argument("--out-json", default="gbif_es_snapshot.json")
    parser.add_argument("--out-csv", default="gbif_es_catalogo.csv")
    args = parser.parse_args()

    fqs = list(args.fq) if args.fq else list(_client.DEFAULT_FQS)

    try:
        snap = collect_snapshot(
            query=args.query,
            fqs=fqs,
            max_workers=max(1, args.workers),
            force_refresh=args.force,
            snapshot_path=Path(args.out_json),
            progress_cb=_make_progress_cb(),
            cancel_event=threading.Event(),
        )
    except KeyboardInterrupt:
        print("Cancelado por el usuario.")
        return
    except Exception as exc:  # noqa: BLE001
        print(f"ERROR: {exc}")
        raise SystemExit(1)

    export_csv(snap, Path(args.out_csv))
    print(
        f"Listo en {snap.get('elapsed_seconds', '?')} s -> "
        f"{len(snap.get('institutions', []))} IN, "
        f"{len(snap.get('collections', []))} CO, "
        f"{len(snap.get('datasets', []))} DR."
    )
    print(f"Snapshot JSON: {args.out_json}\nCatálogo CSV: {args.out_csv}")


if __name__ == "__main__":
    main()