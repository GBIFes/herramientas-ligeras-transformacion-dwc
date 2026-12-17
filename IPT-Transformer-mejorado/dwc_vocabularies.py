"""
dwc_vocabularies.py
===================
Qué hace:
    Define y gestiona el catálogo de vocabularios controlados asociados a campos
    Darwin Core (como basisOfRecord, degreeOfEstablishment, pathway,
    establishmentMeans, lifeStage, occurrenceStatus, sex, taxonomicStatus,
    taxonRank, nomenclaturalCode, language, countryCode y measurementUnitID),
    almacena sus enlaces oficiales de referencia y descarga (TDWG, GBIF, QUDT,
    estándares ISO/IETF), descarga los recursos a una carpeta local y mantiene
    un índice JSON con fecha de descarga, estado y términos extraídos.

Quién lo llama:
    - ipt_dictionary_dialog.py, dwc_manager.py, los asistentes de mapeo y
      validación de IPT-Transformer y las ventanas de consulta de vocabularios.
"""

from datetime import datetime, timezone
import io
import json
import os
from pathlib import Path
import tempfile
import urllib.request
import xml.etree.ElementTree as ET

VOCABULARIES_DIRNAME = "dwc_vocabularies"
VOCABULARIES_INDEX_FILENAME = "dwc_vocabularies_index.json"

# Catálogo de términos DwC que emplean vocabularios controlados y sus enlaces
# oficiales de referencia y descarga.
CONTROLLED_VOCABULARIES = {
    "basisOfRecord": {
        "title": "Darwin Core basisOfRecord Vocabulary",
        "description": "Naturaleza o tipo de evidencia del registro (PreservedSpecimen, HumanObservation, MachineObservation, etc.).",
        "reference_url": "https://dwc.tdwg.org/list/#dwc_basisOfRecord",
        "download_urls": [
            "http://rs.gbif.org/vocabulary/gbif/basis_of_record.xml",
            "https://raw.githubusercontent.com/tdwg/rs.tdwg.org/master/vocabulary/basis_of_record.csv",
        ],
        "standard": "TDWG / GBIF",
        "fallback_terms": [
            ("PreservedSpecimen", "Espécimen preservado en colección o museo.", "http://rs.tdwg.org/dwc/terms/PreservedSpecimen"),
            ("FossilSpecimen", "Espécimen fósil.", "http://rs.tdwg.org/dwc/terms/FossilSpecimen"),
            ("LivingSpecimen", "Organismo vivo mantenido bajo control/cultivo o colección viva.", "http://rs.tdwg.org/dwc/terms/LivingSpecimen"),
            ("MaterialSample", "Muestra física o material biológico.", "http://rs.tdwg.org/dwc/terms/MaterialSample"),
            ("Event", "Registro basado en un evento de muestreo.", "http://rs.tdwg.org/dwc/terms/Event"),
            ("HumanObservation", "Observación realizada por una persona.", "http://rs.tdwg.org/dwc/terms/HumanObservation"),
            ("MachineObservation", "Observación generada por un dispositivo o sensor automático.", "http://rs.tdwg.org/dwc/terms/MachineObservation"),
            ("Occurrence", "Registro de ocurrencia.", "http://rs.tdwg.org/dwc/terms/Occurrence"),
            ("Taxon", "Registro taxonómico.", "http://rs.tdwg.org/dwc/terms/Taxon"),
        ],
    },
    "degreeOfEstablishment": {
        "title": "TDWG Degree of Establishment Vocabulary",
        "description": "Grado de establecimiento de una población de organismos en un área dada.",
        "reference_url": "https://dwc.tdwg.org/doe/",
        "download_urls": [
            "http://rs.tdwg.org/dwcdoe/values/",
            "https://raw.githubusercontent.com/tdwg/dwc-doe/master/terms.csv",
        ],
        "standard": "TDWG DoE",
        "fallback_terms": [
            ("native", "Nativo en el área.", "http://rs.tdwg.org/dwcdoe/terms/native"),
            ("captive", "En cautividad o cultivo.", "http://rs.tdwg.org/dwcdoe/terms/captive"),
            ("cultivated", "Cultivado.", "http://rs.tdwg.org/dwcdoe/terms/cultivated"),
            ("released", "Liberado intencionadamente.", "http://rs.tdwg.org/dwcdoe/terms/released"),
            ("failing", "Establecimiento fallido o no persistente.", "http://rs.tdwg.org/dwcdoe/terms/failing"),
            ("unestablished", "No establecido.", "http://rs.tdwg.org/dwcdoe/terms/unestablished"),
            ("reproducing", "Reproduciéndose en el medio.", "http://rs.tdwg.org/dwcdoe/terms/reproducing"),
            ("established", "Establecido en el medio.", "http://rs.tdwg.org/dwcdoe/terms/established"),
            ("invasive", "Invasor.", "http://rs.tdwg.org/dwcdoe/terms/invasive"),
            ("widespreadInvasive", "Invasor ampliamente distribuido.", "http://rs.tdwg.org/dwcdoe/terms/widespreadInvasive"),
        ],
    },
    "pathway": {
        "title": "TDWG Pathway Vocabulary (Introduction Pathways)",
        "description": "Vía o mecanismo por el cual un organismo se introduce o dispersa.",
        "reference_url": "https://dwc.tdwg.org/pw/",
        "download_urls": [
            "http://rs.tdwg.org/dwcpw/values/",
            "https://raw.githubusercontent.com/tdwg/dwc-pw/master/terms.csv",
        ],
        "standard": "TDWG PW / CBD",
        "fallback_terms": [
            ("corridor", "Corredor (p. ej. canales, túneles o infraestructuras).", "http://rs.tdwg.org/dwcpw/terms/corridor"),
            ("unaided", "Sin ayuda humana directa (dispersión natural/secundaria).", "http://rs.tdwg.org/dwcpw/terms/unaided"),
            ("releaseInNature", "Liberación en la naturaleza.", "http://rs.tdwg.org/dwcpw/terms/releaseInNature"),
            ("escapeFromConfinement", "Escape desde confinamiento.", "http://rs.tdwg.org/dwcpw/terms/escapeFromConfinement"),
            ("transportContaminant", "Contaminante de mercancías o transporte.", "http://rs.tdwg.org/dwcpw/terms/transportContaminant"),
            ("transportStowaway", "Polizón / transporte adherido o en vehículo.", "http://rs.tdwg.org/dwcpw/terms/transportStowaway"),
        ],
    },
    "establishmentMeans": {
        "title": "Darwin Core Establishment Means",
        "description": "Medios o estatus de establecimiento de un organismo en una localidad.",
        "reference_url": "https://dwc.tdwg.org/list/#dwc_establishmentMeans",
        "download_urls": [
            "http://rs.gbif.org/vocabulary/gbif/establishment_means.xml",
            "https://raw.githubusercontent.com/tdwg/rs.tdwg.org/master/vocabulary/establishment_means.csv",
        ],
        "standard": "TDWG / GBIF",
        "fallback_terms": [
            ("native", "Nativo.", "http://rs.tdwg.org/dwc/terms/native"),
            ("introduced", "Introducido.", "http://rs.tdwg.org/dwc/terms/introduced"),
            ("naturalised", "Naturalizado.", "http://rs.tdwg.org/dwc/terms/naturalised"),
            ("invasive", "Invasor.", "http://rs.tdwg.org/dwc/terms/invasive"),
            ("managed", "Gestionado.", "http://rs.tdwg.org/dwc/terms/managed"),
            ("uncertain", "Incierto.", "http://rs.tdwg.org/dwc/terms/uncertain"),
        ],
    },
    "lifeStage": {
        "title": "Darwin Core Life Stage",
        "description": "Estadio de vida o madurez del organismo registrado.",
        "reference_url": "https://dwc.tdwg.org/list/#dwc_lifeStage",
        "download_urls": [
            "http://rs.gbif.org/vocabulary/gbif/life_stage.xml",
        ],
        "standard": "TDWG / GBIF",
        "fallback_terms": [
            ("adult", "Adulto.", ""),
            ("juvenile", "Juvenil.", ""),
            ("larva", "Larva.", ""),
            ("embryo", "Embrión.", ""),
            ("egg", "Huevo.", ""),
            ("seed", "Semilla.", ""),
            ("spore", "Espora.", ""),
        ],
    },
    "occurrenceStatus": {
        "title": "Darwin Core Occurrence Status",
        "description": "Indica si el taxón estuvo presente o ausente en la localidad/fecha.",
        "reference_url": "https://dwc.tdwg.org/list/#dwc_occurrenceStatus",
        "download_urls": [
            "https://raw.githubusercontent.com/tdwg/rs.tdwg.org/master/vocabulary/occurrence_status.csv",
        ],
        "standard": "TDWG",
        "fallback_terms": [
            ("present", "Presente.", "http://rs.tdwg.org/dwc/terms/present"),
            ("absent", "Ausente.", "http://rs.tdwg.org/dwc/terms/absent"),
        ],
    },
    "sex": {
        "title": "Darwin Core Sex",
        "description": "Sexo biológico del organismo o muestra.",
        "reference_url": "https://dwc.tdwg.org/list/#dwc_sex",
        "download_urls": [],
        "standard": "TDWG",
        "fallback_terms": [
            ("female", "Hembra.", ""),
            ("male", "Macho.", ""),
            ("hermaphrodite", "Hermafrodita.", ""),
            ("indeterminate", "Indeterminado.", ""),
        ],
    },
    "taxonomicStatus": {
        "title": "GBIF Taxonomic Status Vocabulary",
        "description": "Estatus nomenclatural o taxonómico del nombre (accepted, synonym, etc.).",
        "reference_url": "https://rs.gbif.org/vocabulary/gbif/taxonomic_status.xml",
        "download_urls": [
            "http://rs.gbif.org/vocabulary/gbif/taxonomic_status.xml",
        ],
        "standard": "GBIF",
        "fallback_terms": [
            ("accepted", "Nombre aceptado.", ""),
            ("synonym", "Sinónimo.", ""),
            ("doubtful", "Dudoso / no resuelto.", ""),
        ],
    },
    "taxonRank": {
        "title": "GBIF Taxon Rank Vocabulary",
        "description": "Rango jerárquico en la clasificación taxonómica.",
        "reference_url": "https://rs.gbif.org/vocabulary/gbif/rank.xml",
        "download_urls": [
            "http://rs.gbif.org/vocabulary/gbif/rank.xml",
        ],
        "standard": "GBIF / TDWG",
        "fallback_terms": [
            ("kingdom", "Reino.", ""),
            ("phylum", "Filo / División.", ""),
            ("class", "Clase.", ""),
            ("order", "Orden.", ""),
            ("family", "Familia.", ""),
            ("genus", "Género.", ""),
            ("species", "Especie.", ""),
            ("subspecies", "Subespecie.", ""),
            ("variety", "Variedad.", ""),
            ("forma", "Forma.", ""),
        ],
    },
    "nomenclaturalCode": {
        "title": "GBIF Nomenclatural Code Vocabulary",
        "description": "Código de nomenclatura aplicable al nombre científico.",
        "reference_url": "https://rs.gbif.org/vocabulary/gbif/nomenclatural_code.xml",
        "download_urls": [
            "http://rs.gbif.org/vocabulary/gbif/nomenclatural_code.xml",
        ],
        "standard": "GBIF",
        "fallback_terms": [
            ("ICZN", "Código Internacional de Nomenclatura Zoológica.", ""),
            ("ICN", "Código Internacional de Nomenclatura para algas, hongos y plantas.", ""),
            ("ICNP", "Código Internacional de Nomenclatura de Procariotas.", ""),
            ("ICTV", "Código Internacional de Clasificación y Nomenclatura de Virus.", ""),
        ],
    },
    "language": {
        "title": "IETF BCP 47 / ISO 639 Language Codes",
        "description": "Código de idioma del recurso o nombre vernáculo.",
        "reference_url": "https://www.iana.org/assignments/language-subtag-registry/language-subtag-registry",
        "download_urls": [],
        "standard": "IETF BCP 47 / ISO 639",
        "fallback_terms": [
            ("es", "Español.", ""),
            ("en", "Inglés.", ""),
            ("ca", "Catalán.", ""),
            ("gl", "Gallego.", ""),
            ("eu", "Euskera.", ""),
            ("fr", "Francés.", ""),
            ("pt", "Portugués.", ""),
        ],
    },
    "countryCode": {
        "title": "ISO 3166-1 alpha-2 Country Codes",
        "description": "Código de país de dos letras según ISO 3166-1 alpha-2.",
        "reference_url": "https://www.iso.org/iso-3166-country-codes.html",
        "download_urls": [],
        "standard": "ISO 3166-1 alpha-2",
        "fallback_terms": [
            ("ES", "España.", ""),
            ("MX", "México.", ""),
            ("CO", "Colombia.", ""),
            ("AR", "Argentina.", ""),
            ("PE", "Perú.", ""),
            ("CL", "Chile.", ""),
            ("US", "Estados Unidos.", ""),
        ],
    },
    "measurementUnitID": {
        "title": "QUDT Units Vocabulary",
        "description": "Identificador URI de unidad de medida estandarizada (QUDT / UCUM).",
        "reference_url": "https://qudt.org/vocab/unit/",
        "download_urls": [],
        "standard": "QUDT",
        "fallback_terms": [
            ("http://qudt.org/vocab/unit/M", "Metro (m).", "http://qudt.org/vocab/unit/M"),
            ("http://qudt.org/vocab/unit/CentiM", "Centímetro (cm).", "http://qudt.org/vocab/unit/CentiM"),
            ("http://qudt.org/vocab/unit/MilliM", "Milímetro (mm).", "http://qudt.org/vocab/unit/MilliM"),
            ("http://qudt.org/vocab/unit/KiloM", "Kilómetro (km).", "http://qudt.org/vocab/unit/KiloM"),
            ("http://qudt.org/vocab/unit/KiloGM", "Kilogramo (kg).", "http://qudt.org/vocab/unit/KiloGM"),
            ("http://qudt.org/vocab/unit/DEG_C", "Grado Celsius (°C).", "http://qudt.org/vocab/unit/DEG_C"),
        ],
    },
}


def get_vocabularies_dir(base_dir=None):
    root = Path(base_dir) if base_dir else Path(__file__).resolve().parent
    return root / VOCABULARIES_DIRNAME


def get_vocabularies_index_path(base_dir=None):
    return get_vocabularies_dir(base_dir) / VOCABULARIES_INDEX_FILENAME


def get_controlled_vocabulary_fields():
    """Devuelve la lista ordenada de nombres de campos DwC con vocabulario controlado."""
    return list(CONTROLLED_VOCABULARIES.keys())


def has_controlled_vocabulary(term_name):
    return str(term_name).strip() in CONTROLLED_VOCABULARIES


def get_vocabulary_spec(term_name):
    return CONTROLLED_VOCABULARIES.get(str(term_name).strip())


def _parse_xml_vocabulary(raw_bytes):
    """Extrae entradas (value, definition, uri) de un XML de vocabulario GBIF/thesaurus."""
    entries = []
    root = ET.fromstring(raw_bytes)
    for elem in root.iter():
        tag = elem.tag.split("}")[-1].lower()
        if tag in ("concept", "term", "item", "entry"):
            val = (
                elem.attrib.get("dc:identifier")
                or elem.attrib.get("id")
                or elem.attrib.get("name")
                or elem.attrib.get("token")
                or ""
            ).strip()
            uri = (elem.attrib.get("uri") or elem.attrib.get("rdf:about") or "").strip()
            desc = (
                elem.attrib.get("dc:description")
                or elem.attrib.get("description")
                or elem.text
                or ""
            ).strip()
            for child in elem:
                ctag = child.tag.split("}")[-1].lower()
                ctxt = (child.text or "").strip()
                if not val and ctag in ("identifier", "name", "token", "value", "label"):
                    val = ctxt
                if not uri and ctag in ("uri", "identifier"):
                    uri = ctxt
                if not desc and ctag in ("description", "definition", "comment"):
                    desc = ctxt
            if val:
                entries.append((val, desc, uri))
    return entries


def _parse_csv_vocabulary(raw_text):
    """Extrae entradas (value, definition, uri) de un CSV de vocabulario TDWG."""
    import csv
    entries = []
    reader = csv.DictReader(io.StringIO(raw_text))
    for row in reader:
        val = (
            row.get("term_localName")
            or row.get("localName")
            or row.get("value")
            or row.get("label")
            or ""
        ).strip()
        if not val:
            continue
        desc = (
            row.get("rdfs_comment")
            or row.get("definition")
            or row.get("description")
            or row.get("label")
            or ""
        ).strip()
        uri = (row.get("term_iri") or row.get("iri") or row.get("uri") or "").strip()
        entries.append((val, desc, uri))
    return entries


def _download_bytes(url, timeout=25):
    req = urllib.request.Request(
        url,
        headers={"User-Agent": "IPT-Transformer/1.0 (+https://github.com/tdwg)"},
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read()


def load_vocabularies_index(base_dir=None):
    """Carga el índice local de vocabularios o construye uno inicial desde el catálogo."""
    idx_path = get_vocabularies_index_path(base_dir)
    if idx_path.is_file():
        with idx_path.open("r", encoding="utf-8") as handle:
            data = json.load(handle)
        if isinstance(data, dict) and isinstance(data.get("vocabularies"), dict):
            return data

    vocab_entries = {}
    for field_name, spec in CONTROLLED_VOCABULARIES.items():
        terms = [
            {"value": v, "definition": d, "uri": u}
            for v, d, u in spec.get("fallback_terms", [])
        ]
        vocab_entries[field_name] = {
            "field": field_name,
            "title": spec["title"],
            "description": spec["description"],
            "standard": spec.get("standard", ""),
            "reference_url": spec["reference_url"],
            "download_urls": list(spec.get("download_urls", [])),
            "downloaded_files": [],
            "last_updated": None,
            "source_mode": "catalogo_base",
            "terms": terms,
        }
    return {
        "updated_at": None,
        "vocabularies": vocab_entries,
    }


def save_vocabularies_index(index_data, base_dir=None):
    vocab_dir = get_vocabularies_dir(base_dir)
    vocab_dir.mkdir(parents=True, exist_ok=True)
    idx_path = get_vocabularies_index_path(base_dir)
    tmp_path = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=str(vocab_dir),
            suffix=".tmp",
            delete=False,
        ) as handle:
            tmp_path = handle.name
            json.dump(index_data, handle, indent=2, ensure_ascii=False)
        os.replace(tmp_path, str(idx_path))
    finally:
        if tmp_path and os.path.exists(tmp_path):
            os.unlink(tmp_path)


def download_and_index_vocabularies(field_names=None, base_dir=None, progress_callback=None):
    """Descarga los vocabularios disponibles en internet, guarda los ficheros en
    `dwc_vocabularies/` y actualiza el índice local con fecha y términos.
    """
    vocab_dir = get_vocabularies_dir(base_dir)
    vocab_dir.mkdir(parents=True, exist_ok=True)
    index_data = load_vocabularies_index(base_dir)
    targets = field_names if field_names is not None else list(CONTROLLED_VOCABULARIES.keys())

    now_iso = datetime.now(timezone.utc).isoformat(timespec="seconds")
    summary = {"downloaded": [], "fallback_only": [], "errors": []}

    for idx, field_name in enumerate(targets, start=1):
        spec = CONTROLLED_VOCABULARIES.get(field_name)
        if not spec:
            continue
        if callable(progress_callback):
            progress_callback(field_name, idx, len(targets))

        entry = index_data["vocabularies"].setdefault(
            field_name,
            {
                "field": field_name,
                "title": spec["title"],
                "description": spec["description"],
                "standard": spec.get("standard", ""),
                "reference_url": spec["reference_url"],
                "download_urls": list(spec.get("download_urls", [])),
                "downloaded_files": [],
                "last_updated": None,
                "source_mode": "catalogo_base",
                "terms": [],
            },
        )
        entry["title"] = spec["title"]
        entry["description"] = spec["description"]
        entry["standard"] = spec.get("standard", "")
        entry["reference_url"] = spec["reference_url"]
        entry["download_urls"] = list(spec.get("download_urls", []))

        parsed_terms = []
        downloaded_files = list(entry.get("downloaded_files", []))
        any_download_ok = False

        for url in spec.get("download_urls", []):
            try:
                raw = _download_bytes(url)
            except Exception as exc:
                summary["errors"].append((field_name, url, str(exc)))
                continue

            any_download_ok = True
            clean_tail = url.rstrip("/").rsplit("/", 1)[-1] or "vocabulary"
            if "." not in clean_tail:
                clean_tail = f"{clean_tail}.txt"
            local_name = f"{field_name}_{clean_tail}"
            local_file = vocab_dir / local_name
            with local_file.open("wb") as out:
                out.write(raw)
            if local_name not in downloaded_files:
                downloaded_files.append(local_name)

            try:
                if clean_tail.lower().endswith(".xml") or raw.lstrip().startswith(b"<"):
                    parsed_terms.extend(_parse_xml_vocabulary(raw))
                elif clean_tail.lower().endswith(".csv"):
                    parsed_terms.extend(_parse_csv_vocabulary(raw.decode("utf-8", errors="replace")))
            except Exception as exc:
                summary["errors"].append((field_name, url, f"Error al parsear: {exc}"))

        entry["downloaded_files"] = downloaded_files
        entry["last_updated"] = now_iso

        if parsed_terms:
            dedup = {}
            for val, desc, uri in parsed_terms:
                if val not in dedup:
                    dedup[val] = {"value": val, "definition": desc, "uri": uri}
            entry["terms"] = list(dedup.values())
            entry["source_mode"] = "descargado_remoto"
            summary["downloaded"].append(field_name)
        else:
            if not entry.get("terms") and spec.get("fallback_terms"):
                entry["terms"] = [
                    {"value": v, "definition": d, "uri": u}
                    for v, d, u in spec["fallback_terms"]
                ]
            entry["source_mode"] = "descargado_sin_parseo" if any_download_ok else "catalogo_base"
            summary["fallback_only"].append(field_name)

    index_data["updated_at"] = now_iso
    save_vocabularies_index(index_data, base_dir)
    return index_data, summary


def get_vocabulary_terms(field_name, base_dir=None):
    """Devuelve la lista de términos [{value, definition, uri}] para un campo DwC."""
    index_data = load_vocabularies_index(base_dir)
    entry = index_data.get("vocabularies", {}).get(field_name)
    if entry and entry.get("terms"):
        return list(entry["terms"])
    spec = CONTROLLED_VOCABULARIES.get(field_name)
    if not spec:
        return []
    return [
        {"value": v, "definition": d, "uri": u}
        for v, d, u in spec.get("fallback_terms", [])
    ]