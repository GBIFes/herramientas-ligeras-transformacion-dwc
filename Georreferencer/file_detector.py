# -*- coding: utf-8 -*-
"""Detección conservadora de codificación y delimitador para CSV/TSV."""
import csv

ENCODINGS = ("utf-8-sig", "utf-8", "cp1252", "iso-8859-1")
DELIMITERS = (";", ",", "\t", "|")


def detect_file_structure(path, sample_size=256 * 1024):
    with open(path, "rb") as fh:
        raw = fh.read(sample_size)
    if not raw:
        raise ValueError("El archivo está vacío.")

    encoding = None
    candidates = ("utf-8-sig", "cp1252", "iso-8859-1") if raw.startswith(b"\xef\xbb\xbf") else ("utf-8", "cp1252", "iso-8859-1")
    for candidate in candidates:
        try:
            raw.decode(candidate, errors="strict")
            encoding = candidate
            break
        except UnicodeDecodeError:
            continue
    if encoding is None:
        try:
            from charset_normalizer import from_bytes
            best = from_bytes(raw).best()
            encoding = best.encoding if best else "cp1252"
        except Exception:
            encoding = "cp1252"

    text = raw.decode(encoding, errors="replace")
    try:
        dialect = csv.Sniffer().sniff(text[:65536], delimiters=";,\t|")
        delimiter = dialect.delimiter
    except csv.Error:
        counts = {d: sum(line.count(d) for line in text.splitlines()[:30]) for d in DELIMITERS}
        delimiter = max(counts, key=counts.get)
        if counts[delimiter] == 0:
            delimiter = ","

    rows = []
    try:
        rows = [r for _, r in zip(range(50), csv.reader(text.splitlines(), delimiter=delimiter)) if r]
    except csv.Error:
        pass
    widths = [len(r) for r in rows]
    width = max(widths, default=0)
    consistent = sum(1 for n in widths if n == width) / max(len(widths), 1)
    has_header = False
    if rows:
        first = rows[0]
        # Darwin Core names and predominantly textual first rows are strong header signals.
        known = {"occurrenceid", "decimallatitude", "decimallongitude", "locality", "municipality", "scientificname"}
        normalized = {"".join(c.lower().split()) for c in first}
        has_header = bool(normalized & known) or sum(any(ch.isalpha() for ch in c) for c in first) >= max(1, len(first) // 2)
    return {
        "encoding": encoding,
        "delimiter": delimiter,
        "columns": width,
        "consistent_rows": round(consistent, 3),
        "has_header": has_header,
        "sample_rows": len(rows),
        "bom": raw.startswith(b"\xef\xbb\xbf"),
    }
