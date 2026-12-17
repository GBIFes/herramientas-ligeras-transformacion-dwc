"""
ipt_loader.py
=============
Qué hace:
    Carga y explora archivos de datos de entrada para IPT-Transformer en los
    formatos soportados (.xlsx, .xls, .mdb, .accdb, .csv, .txt y .zip),
    detectando delimitadores y codificaciones en archivos de texto, listando
    hojas o tablas disponibles y permitiendo extraer subelementos desde
    archivos comprimidos ZIP.

Quién lo llama:
    - ipt_main_viewer.py y los asistentes de importación de IPT-Transformer.
"""

import csv
import io
import os
from pathlib import Path
import shutil
import tempfile
import zipfile

SUPPORTED_TABULAR_EXTENSIONS = (".xlsx", ".xls", ".mdb", ".accdb", ".csv", ".txt")
SUPPORTED_ALL_EXTENSIONS = SUPPORTED_TABULAR_EXTENSIONS + (".zip",)


def is_zip_file(path):
    return str(path).strip().lower().endswith(".zip")


def _detect_encoding_and_delimiter(sample_bytes):
    encoding = "utf-8-sig"
    text = None
    for enc in ("utf-8-sig", "utf-8", "cp1252", "latin-1"):
        try:
            text = sample_bytes.decode(enc)
            encoding = enc
            break
        except UnicodeDecodeError:
            continue
    if text is None:
        text = sample_bytes.decode("latin-1", errors="replace")
        encoding = "latin-1"

    lines = [ln for ln in text.splitlines() if ln.strip()][:25]
    sample_block = "\n".join(lines) if lines else text[:2048]
    delimiter = ","
    if sample_block.strip():
        try:
            dialect = csv.Sniffer().sniff(sample_block, delimiters=[",", "\t", ";", "|"])
            delimiter = dialect.delimiter
        except csv.Error:
            counts = {d: sample_block.count(d) for d in ("\t", ";", ",", "|")}
            best_delim, best_count = max(counts.items(), key=lambda item: item[1])
            if best_count > 0:
                delimiter = best_delim
    return encoding, delimiter


def _read_csv_or_txt_bytes(raw_bytes):
    encoding, delimiter = _detect_encoding_and_delimiter(raw_bytes[:65536])
    text = raw_bytes.decode(encoding, errors="replace")
    reader = csv.reader(io.StringIO(text), delimiter=delimiter)
    rows_raw = [row for row in reader if any(str(cell).strip() for cell in row)]
    if not rows_raw:
        return [], []
    headers = [str(h).strip() if str(h).strip() else f"col_{i+1}" for i, h in enumerate(rows_raw[0])]
    width = len(headers)
    normalized_rows = []
    for r in rows_raw[1:]:
        cells = [str(c) for c in r[:width]]
        if len(cells) < width:
            cells.extend([""] * (width - len(cells)))
        normalized_rows.append(cells)
    return headers, normalized_rows


def _list_excel_sheets(path):
    ext = Path(path).suffix.lower()
    if ext == ".xlsx":
        try:
            import openpyxl
            wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
            names = list(wb.sheetnames)
            wb.close()
            if names:
                return names
        except Exception:
            pass
    try:
        import pandas as pd
        xl = pd.ExcelFile(path)
        return list(xl.sheet_names)
    except Exception as exc:
        raise RuntimeError(
            f"No se pueden leer las hojas de '{Path(path).name}'. "
            f"Instale 'openpyxl' o 'pandas' para soporte Excel. Detalle: {exc}"
        ) from exc


def _rows_from_matrix(matrix):
    non_empty_rows = [
        list(r)
        for r in matrix
        if r is not None and any(v is not None and str(v).strip() != "" for v in r)
    ]
    if not non_empty_rows:
        return [], []
    header_row = non_empty_rows[0]
    max_len = max(len(r) for r in non_empty_rows)
    headers = [
        str(header_row[i]).strip() if i < len(header_row) and header_row[i] is not None and str(header_row[i]).strip()
        else f"col_{i+1}"
        for i in range(max_len)
    ]
    data = []
    for r in non_empty_rows[1:]:
        vals = ["" if (i >= len(r) or r[i] is None) else str(r[i]) for i in range(max_len)]
        data.append(vals)
    return headers, data


def _read_excel_sheet(path, sheet_name=None):
    ext = Path(path).suffix.lower()
    last_exc = None

    if ext == ".xlsx":
        for read_only in (True, False):
            try:
                import openpyxl
                wb = openpyxl.load_workbook(path, read_only=read_only, data_only=True)
                target = sheet_name if sheet_name in wb.sheetnames else wb.sheetnames[0]
                ws = wb[target]
                matrix = list(ws.iter_rows(values_only=True))
                wb.close()
                headers, data = _rows_from_matrix(matrix)
                if headers:
                    return headers, data
            except ImportError:
                break
            except Exception as exc:
                last_exc = exc

    try:
        import pandas as pd
        df = pd.read_excel(path, sheet_name=sheet_name if sheet_name else 0, dtype=str).fillna("")
        headers = [str(c) for c in df.columns]
        data = [[str(v) for v in row] for row in df.values.tolist()]
        if headers:
            return headers, data
    except Exception as exc:
        last_exc = exc

    if last_exc:
        raise RuntimeError(
            f"No se pudo leer el archivo Excel '{Path(path).name}': {last_exc}"
        ) from last_exc
    return [], []


def _list_access_tables(path):
    try:
        import pyodbc
        conn_str = (
            r"DRIVER={Microsoft Access Driver (*.mdb, *.accdb)};"
            f"DBQ={os.path.abspath(path)};"
        )
        with pyodbc.connect(conn_str) as conn:
            cursor = conn.cursor()
            tables = [
                row.table_name
                for row in cursor.tables(tableType="TABLE")
                if not str(row.table_name).startswith("MSys")
            ]
            if tables:
                return tables
    except Exception:
        pass

    mdb_tables_bin = shutil.which("mdb-tables")
    if mdb_tables_bin:
        import subprocess
        proc = subprocess.run([mdb_tables_bin, "-1", str(path)], capture_output=True, text=True, check=False)
        if proc.returncode == 0 and proc.stdout.strip():
            return [line.strip() for line in proc.stdout.splitlines() if line.strip()]

    raise RuntimeError(
        f"No se pudieron listar las tablas de Access en '{Path(path).name}'. "
        "Verifique que esté disponible un controlador ODBC de Access o 'mdb-tools'."
    )


def _read_access_table(path, table_name=None):
    tables = _list_access_tables(path)
    target = table_name if table_name in tables else (tables[0] if tables else None)
    if not target:
        return [], []

    try:
        import pyodbc
        conn_str = (
            r"DRIVER={Microsoft Access Driver (*.mdb, *.accdb)};"
            f"DBQ={os.path.abspath(path)};"
        )
        with pyodbc.connect(conn_str) as conn:
            cursor = conn.cursor()
            cursor.execute(f"SELECT * FROM [{target}]")
            headers = [str(col[0]) for col in cursor.description]
            rows = [
                ["" if val is None else str(val) for val in row]
                for row in cursor.fetchall()
            ]
            return headers, rows
    except Exception:
        pass

    mdb_export_bin = shutil.which("mdb-export")
    if mdb_export_bin:
        import subprocess
        proc = subprocess.run([mdb_export_bin, str(path), target], capture_output=True, text=True, check=False)
        if proc.returncode == 0 and proc.stdout:
            return _read_csv_or_txt_bytes(proc.stdout.encode("utf-8"))

    raise RuntimeError(f"No se pudo leer la tabla '{target}' desde '{Path(path).name}'.")


def _extract_zip_member_to_temp(zip_path, zip_member):
    with zipfile.ZipFile(zip_path, "r") as zf:
        names = [n for n in zf.namelist() if not n.endswith("/")]
        target = zip_member or next(
            (n for n in names if Path(n).suffix.lower() in SUPPORTED_TABULAR_EXTENSIONS),
            names[0] if names else None,
        )
        if not target or target not in names:
            raise ValueError(f"No se encontró el archivo '{zip_member}' dentro del ZIP.")
        raw = zf.read(target)
        suffix = Path(target).suffix.lower() or ".csv"
        tmp = tempfile.NamedTemporaryFile(prefix="iptt_zip_", suffix=suffix, delete=False)
        try:
            tmp.write(raw)
            tmp.flush()
            return tmp.name, target
        finally:
            tmp.close()


def list_subitems(file_path, zip_member=None):
    """Lista miembros compatibles de un ZIP, hojas de Excel o tablas de Access."""
    path = Path(file_path)
    if not path.is_file():
        raise FileNotFoundError(f"No existe el archivo '{file_path}'.")

    ext = path.suffix.lower()
    if ext == ".zip":
        with zipfile.ZipFile(path, "r") as zf:
            return [
                name
                for name in zf.namelist()
                if not name.endswith("/") and Path(name).suffix.lower() in SUPPORTED_TABULAR_EXTENSIONS
            ]

    if ext in (".xlsx", ".xls"):
        return _list_excel_sheets(path)

    if ext in (".mdb", ".accdb"):
        return _list_access_tables(path)

    return []


def inspect_file_headers(file_path, subitem=None, zip_member=None):
    """Devuelve únicamente las cabeceras detectadas de un archivo o subelemento."""
    headers, _ = load_file_data(file_path, subitem=subitem, zip_member=zip_member)
    return headers


def load_file_data(file_path, subitem=None, zip_member=None):
    """Carga (headers, rows) desde .xlsx, .xls, .mdb, .accdb, .csv, .txt o .zip."""
    path = Path(file_path)
    if not path.is_file():
        raise FileNotFoundError(f"No existe el archivo '{file_path}'.")

    ext = path.suffix.lower()
    if ext not in SUPPORTED_ALL_EXTENSIONS:
        raise ValueError(
            f"Formato '{ext}' no soportado. Formatos admitidos: {', '.join(SUPPORTED_ALL_EXTENSIONS)}."
        )

    temp_extracted = None
    try:
        target_path = path
        target_ext = ext
        if ext == ".zip":
            temp_extracted, _ = _extract_zip_member_to_temp(path, zip_member)
            target_path = Path(temp_extracted)
            target_ext = target_path.suffix.lower()

        if target_ext in (".csv", ".txt"):
            raw = target_path.read_bytes()
            return _read_csv_or_txt_bytes(raw)
        if target_ext in (".xlsx", ".xls"):
            return _read_excel_sheet(target_path, sheet_name=subitem)
        if target_ext in (".mdb", ".accdb"):
            return _read_access_table(target_path, table_name=subitem)

        raise ValueError(f"No se pudo determinar el lector para '{target_path.name}'.")
    finally:
        if temp_extracted and os.path.exists(temp_extracted):
            try:
                os.unlink(temp_extracted)
            except OSError:
                pass