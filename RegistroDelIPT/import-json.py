"""import-json.py (version mejorada)
Descarga el catalogo OAI-PMH de DIGITAL.CSIC (coleccion GBIF) y lo exporta
a JSON. Reutiliza la logica compartida de csic_common.py.

- NO genera datos falsos: si falla la red, conserva el JSON anterior.
- Reintentos con backoff y respeto a Retry-After (via csic_common.HttpClient).
- Escritura atomica y deduplicado por handle.
"""

from __future__ import annotations

import json
import logging
from pathlib import Path
import sys

from csic_common import (
    HttpClient,
    download_oai_catalog,
    load_config,
    clean_doi,
)

logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
log = logging.getLogger("import-json")

OUTPUT_FILE = Path(__file__).resolve().parent / "digital_csic_gbif.json"


def main() -> int:
    cfg = load_config()
    http_cfg = cfg.get("http", {})
    client = HttpClient(
        user_agent=cfg.get("user_agent", "RegistroDelIPT"),
        timeout=http_cfg.get("timeout", 45),
        max_retries=http_cfg.get("max_retries", 3),
        backoff_base=http_cfg.get("backoff_base", 1.5),
    )

    try:
        records = download_oai_catalog(
            client,
            oai_url=cfg.get("digital_csic_oai_base", "https://digital.csic.es/oai/request"),
        )
    except Exception as exc:
        log.error("No se pudo descargar el catalogo: %s", exc)
        if OUTPUT_FILE.exists():
            log.warning("Se conserva el JSON anterior: %s", OUTPUT_FILE.name)
        return 1

    # Normaliza el DOI y construye el formato final esperado por el programa.
    out = []
    seen: set[str] = set()
    for r in records:
        key = r["handle"] or r["doi"] or r["titulo"]
        if key in seen:
            continue
        seen.add(key)
        out.append({
            "handle": r["handle"],
            "doi": clean_doi(r["doi"]) or "",
            "titulos": r["titulos"],
            "fecha": r["fecha"],
            "sets": r["sets"],
            "es_coleccion_254521": any("254521" in s for s in r["sets"]),
        })

    out.sort(key=lambda x: (x["handle"] or "", x["doi"]))
    tmp = OUTPUT_FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(OUTPUT_FILE)
    log.info("%d registros guardados en %s", len(out), OUTPUT_FILE.name)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
