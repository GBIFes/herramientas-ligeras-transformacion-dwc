"""
ipt_export.py
=============
Qué hace:
    Exporta de forma fiel y trazable las tablas Core y Extensiones normalizadas:
    - Genera archivos delimitados por tabuladores (.tsv) en codificación UTF-8.
    - Utiliza el punto ('.') como indicador decimal en valores numéricos y
      entrecomilla ('"') todos los campos de texto (csv.QUOTE_NONNUMERIC).
    - Nombra la carpeta y los archivos de salida siguiendo la plantilla
      '<nombre_base>IPTT' (por ejemplo '<base>IPTT_Core_<tipo>.tsv' y
      '<base>IPTT_Extension_<n>_<tipo>.tsv'), copiando además los ficheros
      originales en 'Old/' y generando el manifiesto 'project.json'.
    - Permite exportación opcional adicional a libro Excel (.xlsx) si se solicita.

Quién lo llama:
    - La ventana principal y el asistente de exportación de IPT-Transformer
      (ipt_transformer.py y el visor principal de tablas).
"""

import csv
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

from ipt_model import mapped_dataset, validate_dataset


def open_directory(path):
    if sys.platform == "win32":
        os.startfile(str(path))
    else:
        subprocess.Popen(["open" if sys.platform == "darwin" else "xdg-open", str(path)])


def _safe_name(value):
    return re.sub(r"[^A-Za-z0-9_-]", "_", str(value))[:60] or "tabla"


def build_iptt_base_name(base_name=None, original_path=None):
    """Construye el nombre base garantizando el sufijo 'IPTT'."""
    raw = (base_name or "").strip()
    if not raw and original_path:
        raw = Path(original_path).stem
    safe = _safe_name(raw) if raw else "dataset"
    if safe == "tabla" and not raw:
        safe = "dataset"
    return safe if safe.endswith("IPTT") else f"{safe}IPTT"


# Patrón estricto para valores numéricos reales (sin ceros a la izquierda tipo '00123')
_NUMERIC_RE = re.compile(r"^[+-]?(?:0|[1-9]\d*)(?:[.,]\d+)?(?:[eE][+-]?\d+)?$")
_DECIMAL_ONLY_RE = re.compile(r"^[+-]?\d*[.,]\d+(?:[eE][+-]?\d+)?$")


def _format_cell_for_tsv(value):
    """Prepara cada celda para csv.QUOTE_NONNUMERIC:
    - Valores numéricos reales -> float/int (sin comillas y con '.' como decimal).
    - Textos y vacíos -> str (entrecomillados con '\"').
    """
    if value is None:
        return ""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        if value != value or value in (float("inf"), float("-inf")):
            return ""
        return int(value) if value.is_integer() else value

    text = str(value)
    stripped = text.strip()
    if not stripped:
        return ""

    if _NUMERIC_RE.match(stripped) or _DECIMAL_ONLY_RE.match(stripped):
        normalized = stripped.replace(",", ".")
        try:
            num = float(normalized)
            if num == num and num not in (float("inf"), float("-inf")):
                # Si no tenía separador decimal y es entero exacto, conservar int
                if "." not in normalized and "e" not in normalized.lower():
                    return int(normalized)
                return num
        except ValueError:
            pass

    return text


def _write_iptt_tsv(file_path, fields, rows):
    """Escribe un archivo TSV en UTF-8 con '.' decimal y comillas para texto."""
    with Path(file_path).open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(
            handle,
            delimiter="\t",
            quotechar='"',
            quoting=csv.QUOTE_NONNUMERIC,
            lineterminator="\n",
        )
        writer.writerow([str(f) for f in fields])
        for row in rows:
            writer.writerow([_format_cell_for_tsv(cell) for cell in row])


def _excel_export(path, datasets):
    from openpyxl import Workbook
    from openpyxl.cell import WriteOnlyCell
    from openpyxl.styles import Font

    workbook = Workbook(write_only=True)
    for index, cfg in enumerate(datasets):
        sheet = workbook.create_sheet(f"{index}_{_safe_name(cfg['tipo'])}"[:31])
        sheet.freeze_panes = "A2"
        for row_index, row in enumerate([cfg["fields"]] + cfg["rows"]):
            cells = []
            for value in row:
                cell = WriteOnlyCell(sheet, value="" if value is None else str(value))
                # Los textos que empiezan por '=' son datos, no fórmulas.
                cell.data_type = "s"
                if row_index == 0:
                    cell.font = Font(bold=True)
                cells.append(cell)
            sheet.append(cells)
    workbook.save(path)


def export_project(output_dir, original_path, core, extensions, excel=False, base_name=None):
    if not output_dir or not str(output_dir).strip():
        raise ValueError("Debe especificar un directorio de salida obligatorio.")

    errors = [f"Core: {error}" for error in validate_dataset(core, is_core=True)]
    core_ids = set()
    if core.get("id_col") in core.get("fields", []):
        idx = core["fields"].index(core["id_col"])
        core_ids = {str(row[idx]) for row in core["rows"] if len(row) > idx}
    for index, ext in enumerate(extensions, 1):
        errors.extend(f"Extensión {index}: {e}" for e in validate_dataset(ext, core_ids=core_ids))
    if errors:
        raise ValueError("\n".join(errors))

    destination = Path(output_dir)
    destination.mkdir(parents=True, exist_ok=True)

    iptt_base = build_iptt_base_name(base_name=base_name, original_path=original_path)
    # Carpeta nueva por ejecución usando la plantilla <nombre_base>IPTT: no sobrescribe exportaciones previas.
    folder = Path(tempfile.mkdtemp(prefix=f"{iptt_base}_", dir=destination))
    try:
        originals = folder / "Old"
        originals.mkdir()
        if original_path and Path(original_path).is_file():
            shutil.copy2(original_path, originals / Path(original_path).name)

        manifest = {
            "format": "IPT-Transformer tabular project",
            "version": 1,
            "dwca": False,
            "base_name": iptt_base,
            "encoding": "utf-8",
            "delimiter": "\\t",
            "decimal_separator": ".",
            "text_quote": '"',
            "note": "Tablas preparatorias: no incluye meta.xml ni eml.xml.",
            "datasets": [],
        }

        configs = [core] + list(extensions)
        mapped = [mapped_dataset(cfg) for cfg in configs]
        for index, (source, data) in enumerate(zip(configs, mapped)):
            role = "Core" if index == 0 else f"Extension_{index}"
            name = f"{iptt_base}_{role}_{_safe_name(data['tipo'])}.tsv"
            _write_iptt_tsv(folder / name, data["fields"], data["rows"])

            source_path = source.get("source_path")
            if index and source_path and Path(source_path).is_file():
                shutil.copy2(source_path, originals / f"{index}_{Path(source_path).name}")

            manifest["datasets"].append({
                "file": name,
                "type": source["tipo"],
                "rows": len(source["rows"]),
                "source_fields": source["fields"],
                "output_fields": data["fields"],
                "mapping": source.get("mapping", {}),
                "id_col": source.get("id_col"),
                "fk_col": source.get("fk_col"),
                "self_id_col": source.get("self_id_col"),
                "self_parent_col": source.get("self_parent_col"),
            })

        if excel:
            _excel_export(folder / f"{iptt_base}_normalizado.xlsx", mapped)

        with (folder / f"{iptt_base}_project.json").open("w", encoding="utf-8") as handle:
            json.dump(manifest, handle, indent=2, ensure_ascii=False)

        return folder
    except Exception:
        # El directorio pertenece únicamente a esta exportación fallida.
        shutil.rmtree(folder)
        raise