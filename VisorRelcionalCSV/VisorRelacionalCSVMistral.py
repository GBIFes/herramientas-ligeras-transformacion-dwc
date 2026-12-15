"""
================================================================================
PROYECTO: Visor Relacional de Archivos CSV / Excel con Normalización Automática
AUTORÍA Y REFERENCIAS DE CÓDIGO:
  - Arquitectura e integración GUI (Maestro-Detalle, Popups, Hipervínculos,
    Ordenación por Cabecera, Wrap Central, Cambio/Intercambio de Tablas,
    Exploración de archivos ZIP, Tabla Índice de Contenido ZIP, Múltiples
    Pestañas Hijas, Colores Sincronizados Pestaña-Wrap, Hojas de Excel sueltas
    y dentro de ZIP, Soporte robusto .XLS, Respaldo de Encoding integrado
    y Reinicio Completo):
    Generado por Asistente IA (2026) bajo especificaciones de usuario.
  - Detección heurística de codificación de caracteres:
    Basado en la librería Open Source 'chardet' (Licencia LGPL - Mark Pilgrim /
    Dan Blanchard, GitHub: chardet/chardet), con respaldo integrado en el módulo
    mediante BOM y pruebas de codificación estándar.
  - Normalización de tipos tabulares y esquema de claves foráneas:
    Inspirado en las especificaciones de 'Frictionless Data'
    (GitHub: frictionlessdata/frictionless-py) y 'Hugging Face Dataset Viewer'
    (GitHub: huggingface/dataset-viewer).
================================================================================
"""

import io
import os
import re
import shutil
import subprocess
import tempfile
import webbrowser
import zipfile
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
import pandas as pd

try:
    import chardet
except Exception:
    chardet = None

# Texto de ayuda compartido entre consola y ventana emergente
HELP_TEXT = """GUÍA DE USO - VISOR RELACIONAL CSV / EXCEL (UTF-8 / ISO-8601)

1. NORMALIZACIÓN AUTOMÁTICA AL CARGAR (EXCEL SUELTOS, CSV SUELTOS O ARCHIVOS ZIP):
   - Libros de Excel sueltos (.xlsx, .xls, .xlsm, .ods): Puede abrirlos
     directamente desde disco sin necesidad de ZIP. Se tratan siempre como libros
     de Excel (nunca como ZIP), y si el libro tiene varias hojas se abrirá un
     selector para elegir qué hoja cargar.
   - Archivos .xls antiguos o exportados como HTML/XML: Intenta abrir con motor
     xlrd (o openpyxl si internamente es formato OOXML); si el archivo es un HTML
     con tabla disfrazado de .xls, lo lee como tabla HTML o recurre a LibreOffice
     si está disponible.
   - Codificación: Detecta el encoding origen (BOM, chardet si está disponible o
     pruebas de UTF-8 / Windows-1252 / Latin1) en CSV/texto y lo transforma a UTF-8.
   - Si elige un .ZIP, puede abrir un archivo tabular interno (.csv, .txt, .tsv,
     .xlsx, .xls, etc. —también eligiendo hoja si es Excel—) o cargar la
     'Tabla Índice del ZIP' con columnas: archivo, extension, fecha, hora,
     directorio, subdirectorio, tipo, tamano_bytes, tamano_comprimido,
     ruta_completa, uri_zip.
   - Fechas: Convierte columnas de fecha detectadas al formato estricto AAAA-MM-DD.
   - Tiempo: Convierte horas o marcas de tiempo al formato HH:MM:SS.
   - Decimales: Reemplaza comas decimales por punto (.) en campos numéricos.

2. TABLA PRINCIPAL Y MÚLTIPLES TABLAS HIJAS (PESTAÑAS CON COLOR):
   - Pulse '1. Cargar CSV / Excel / ZIP Principal' para definir la tabla maestra
     (Panel Superior). Sus letras se muestran en negro en el panel y en el Wrap central.
   - Pulse '2. Añadir Tabla Hija (Pestaña)' tantas veces como necesite para abrir
     varias tablas vinculadas en pestañas separadas (Panel Inferior), ya sean
     CSV sueltos, hojas de Excel sueltas o archivos/hojas dentro de un ZIP.
   - Cada pestaña hija tiene un color asignado para identificar fácilmente en qué
     pestaña está trabajando, y la pestaña activa conserva el color de su letra.
   - Al seleccionar una fila en la tabla Principal, todas las pestañas hijas se
     filtrarán según su clave foránea configurada.

3. GESTIÓN DE PANELES, INTERCAMBIO Y REINICIO:
   - Cada panel dispone de un botón para cambiar la tabla cargada.
   - El botón 'Intercambiar Principal <-> Secundaria' promueve la tabla vinculada
     activa a Principal y pasa la anterior Principal a Vinculada.
   - Pulse 'Limpiar todo y reiniciar' para vaciar todas las tablas y comenzar de nuevo.

4. ORDENACIÓN, WRAP CENTRAL SINCRONIZADO E HIPERVÍNCULOS:
   - Haga clic en cualquier cabecera de columna para ordenar ascendente (▲) o
     descendente (▼).
   - La franja intermedia muestra con wrap inteligente los campos de la fila activa.
     Cuando muestra una fila de una pestaña hija, las letras del Wrap toman el
     mismo color asignado a esa pestaña.
   - Las celdas con URI (http://, https://, file://, ftp://) se resaltan en azul;
     haga DOBLE CLIC sobre ellas para abrirlas en su navegador.
"""

# Paleta de colores para diferenciar pestañas hijas y sincronizar el color del texto en el Wrap
TAB_COLOR_PALETTE = [
    {"name": "Azul Cobalto", "tab_bg": "#dbeafe", "active_bg": "#bfdbfe", "tab_fg": "#1e3a8a", "wrap_fg": "#1d4ed8"},
    {"name": "Verde Esmeralda", "tab_bg": "#dcfce7", "active_bg": "#bbf7d0", "tab_fg": "#14532d", "wrap_fg": "#15803d"},
    {"name": "Granate / Burdeos", "tab_bg": "#ffe4e6", "active_bg": "#fecdd3", "tab_fg": "#881337", "wrap_fg": "#be123c"},
    {"name": "Morado Intenso", "tab_bg": "#f3e8ff", "active_bg": "#e9d5ff", "tab_fg": "#581c87", "wrap_fg": "#7e22ce"},
    {"name": "Ámbar / Naranja", "tab_bg": "#fef3c7", "active_bg": "#fde68a", "tab_fg": "#78350f", "wrap_fg": "#b45309"},
    {"name": "Cian / Turquesa", "tab_bg": "#cffafe", "active_bg": "#a5f3fc", "tab_fg": "#164e63", "wrap_fg": "#0e7490"},
]

MAIN_WRAP_COLOR = "#111827"
MAIN_SOURCE_COLOR = "#111827"


class ZipMemberSelectorDialog(tk.Toplevel):
    """
    Ventana modal para explorar un ZIP: permite elegir un archivo tabular interno
    o usar la tabla índice generada con metadatos del ZIP (archivo, extensión,
    fecha, directorio, subdirectorio, etc.).
    """

    def __init__(self, parent, zip_path: str, all_infos: list, tabular_infos: list):
        super().__init__(parent)
        self.title(f"Explorar ZIP: {os.path.basename(zip_path)}")
        self.geometry("700x410")
        self.resizable(True, True)
        self.transient(parent)
        self.grab_set()

        # Resultado: ("member", nombre_miembro) | ("index_table", None) | None
        self.choice = None
        self.all_infos = all_infos
        self.tabular_infos = tabular_infos

        ttk.Label(
            self,
            text=f"Archivo ZIP: {os.path.basename(zip_path)}  ({len(all_infos)} entradas, {len(tabular_infos)} tabulares)",
            font=("Segoe UI", 10, "bold")
        ).pack(anchor=tk.W, padx=12, pady=(12, 6))

        filter_frame = ttk.Frame(self, padding=(12, 0))
        filter_frame.pack(fill=tk.X, pady=(0, 6))

        self.only_tabular_var = tk.BooleanVar(value=bool(tabular_infos))
        ttk.Checkbutton(
            filter_frame,
            text="Mostrar solo archivos tabulares (.csv, .txt, .tsv, .xlsx, .xls, etc.)",
            variable=self.only_tabular_var,
            command=self._refresh_listbox
        ).pack(side=tk.LEFT)

        list_frame = ttk.Frame(self, padding=(12, 0))
        list_frame.pack(fill=tk.BOTH, expand=True)

        self.listbox = tk.Listbox(list_frame, font=("Consolas", 9), selectmode=tk.BROWSE)
        vsb = ttk.Scrollbar(list_frame, orient="vertical", command=self.listbox.yview)
        self.listbox.configure(yscrollcommand=vsb.set)

        self.listbox.bind("<Double-1>", lambda _e: self.on_open_selected_member())
        self.listbox.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        vsb.pack(side=tk.RIGHT, fill=tk.Y)

        self._displayed_infos = []
        self._refresh_listbox()

        btn_frame = ttk.Frame(self, padding=12)
        btn_frame.pack(fill=tk.X)

        ttk.Button(
            btn_frame,
            text="Cargar Tabla Índice del ZIP (Metadatos)",
            command=self.on_use_index_table
        ).pack(side=tk.LEFT, padx=4)

        ttk.Button(btn_frame, text="Cancelar", command=self.destroy).pack(side=tk.RIGHT, padx=4)
        ttk.Button(btn_frame, text="Abrir Archivo Seleccionado", command=self.on_open_selected_member).pack(side=tk.RIGHT, padx=4)

    def _refresh_listbox(self):
        self.listbox.delete(0, tk.END)
        source = self.tabular_infos if self.only_tabular_var.get() else self.all_infos
        self._displayed_infos = source

        for info in source:
            dt_str = (
                f"{info.date_time[0]:04d}-{info.date_time[1]:02d}-{info.date_time[2]:02d} "
                f"{info.date_time[3]:02d}:{info.date_time[4]:02d}:{info.date_time[5]:02d}"
            )
            size_kb = info.file_size / 1024.0
            self.listbox.insert(tk.END, f"{info.filename}   |   {dt_str}   |   {size_kb:.1f} KB")

        if self._displayed_infos:
            self.listbox.selection_set(0)

    def on_open_selected_member(self):
        selection = self.listbox.curselection()
        if not selection:
            return
        idx = selection[0]
        if 0 <= idx < len(self._displayed_infos):
            self.choice = ("member", self._displayed_infos[idx].filename)
            self.destroy()

    def on_use_index_table(self):
        self.choice = ("index_table", None)
        self.destroy()


class ExcelSheetSelectorDialog(tk.Toplevel):
    """Ventana modal para elegir una hoja dentro de un libro de Excel."""

    def __init__(self, parent, source_label: str, sheet_names: list):
        super().__init__(parent)
        self.title(f"Seleccionar Hoja de Excel: {source_label}")
        self.geometry("460x300")
        self.resizable(True, True)
        self.transient(parent)
        self.grab_set()

        self.selected_sheet = None
        self.sheet_names = sheet_names

        ttk.Label(
            self,
            text=f"Hojas disponibles en '{source_label}' ({len(sheet_names)}):",
            font=("Segoe UI", 10, "bold")
        ).pack(anchor=tk.W, padx=12, pady=(12, 6))

        list_frame = ttk.Frame(self, padding=(12, 0))
        list_frame.pack(fill=tk.BOTH, expand=True)

        self.listbox = tk.Listbox(list_frame, font=("Segoe UI", 10), selectmode=tk.BROWSE)
        vsb = ttk.Scrollbar(list_frame, orient="vertical", command=self.listbox.yview)
        self.listbox.configure(yscrollcommand=vsb.set)

        for idx, name in enumerate(sheet_names, start=1):
            self.listbox.insert(tk.END, f"{idx}. {name}")

        if sheet_names:
            self.listbox.selection_set(0)

        self.listbox.bind("<Double-1>", lambda _e: self.on_confirm())
        self.listbox.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        vsb.pack(side=tk.RIGHT, fill=tk.Y)

        btn_frame = ttk.Frame(self, padding=12)
        btn_frame.pack(fill=tk.X)

        ttk.Button(btn_frame, text="Cancelar", command=self.destroy).pack(side=tk.RIGHT, padx=4)
        ttk.Button(btn_frame, text="Abrir Hoja", command=self.on_confirm).pack(side=tk.RIGHT, padx=4)

    def on_confirm(self):
        sel = self.listbox.curselection()
        if not sel:
            return
        idx = sel[0]
        if 0 <= idx < len(self.sheet_names):
            self.selected_sheet = self.sheet_names[idx]
            self.destroy()


class DataNormalizer:
    """
    Motor de ingesta y limpieza basado en pandas con detección de codificación
    integrada (BOM, chardet si está disponible o respaldo en módulo), soporte para
    CSV/texto, libros Excel sueltos o en ZIP (por hoja, con respaldo para .xls
    HTML/XML, OOXML renombrado o conversión vía LibreOffice), miembros de ZIP
    y tabla índice de ZIP.
    """

    URI_PATTERN = re.compile(r'^(https?|ftp|file)://[^\s/$.?#].[^\s]*$', re.IGNORECASE)
    DECIMAL_COMMA_PATTERN = re.compile(r'^-?\d+,\d+$')
    TIME_ONLY_PATTERN = re.compile(r'^\d{1,2}:\d{2}(:\d{2})?(\.\d+)?$')
    EXCEL_EXTENSIONS = (".xlsx", ".xls", ".xlsm", ".ods")
    TABULAR_EXTENSIONS = (".csv", ".txt", ".tsv", ".dat", ".tab") + EXCEL_EXTENSIONS

    @classmethod
    def is_excel_name(cls, name: str) -> bool:
        return str(name).lower().endswith(cls.EXCEL_EXTENSIONS)

    @staticmethod
    def _excel_engines_for_name(name: str, raw_bytes: bytes = None) -> list:
        lower = str(name).lower()
        if lower.endswith(".xls"):
            engines = ["xlrd"]
            if raw_bytes and raw_bytes.startswith(b"PK"):
                engines.append("openpyxl")
            return engines
        if lower.endswith(".ods"):
            return ["odf"]
        return ["openpyxl"]

    @staticmethod
    def _read_raw_bytes(file_path: str, zip_member: str = None) -> bytes:
        if zip_member:
            with zipfile.ZipFile(file_path, 'r') as zf:
                return zf.read(zip_member)
        with open(file_path, 'rb') as f:
            return f.read()

    @classmethod
    def _try_html_tables_from_bytes(cls, raw_bytes: bytes) -> dict:
        """Intenta extraer tablas de un archivo .xls que en realidad contiene HTML/XML."""
        head_lower = raw_bytes[:4096].decode("latin1", errors="ignore").lower()
        if "<html" not in head_lower and "<table" not in head_lower and "<?xml" not in head_lower:
            return {}
        try:
            enc = cls.detect_encoding_from_bytes(raw_bytes)
            html_str = raw_bytes.decode(enc, errors="replace")
            tables = pd.read_html(io.StringIO(html_str))
            if not tables:
                return {}
            return {f"Tabla_{i + 1}": df.fillna("").astype(str) for i, df in enumerate(tables)}
        except Exception:
            return {}

    @classmethod
    def _convert_xls_via_libreoffice(cls, raw_bytes: bytes, suffix: str = ".xls") -> dict:
        """Convierte un .xls binario problemático a .xlsx usando LibreOffice si está instalado."""
        soffice = shutil.which("soffice") or shutil.which("libreoffice")
        if not soffice:
            return {}

        with tempfile.TemporaryDirectory() as tmpdir:
            in_path = os.path.join(tmpdir, f"input_book{suffix}")
            with open(in_path, "wb") as f:
                f.write(raw_bytes)

            proc = subprocess.run(
                [soffice, "--headless", "--convert-to", "xlsx", "--outdir", tmpdir, in_path],
                capture_output=True,
                text=True,
                timeout=30
            )
            out_path = os.path.join(tmpdir, "input_book.xlsx")
            if proc.returncode != 0 or not os.path.exists(out_path):
                return {}

            with pd.ExcelFile(out_path, engine="openpyxl") as xls:
                sheets = {}
                for name in xls.sheet_names:
                    sheets[name] = pd.read_excel(
                        xls,
                        sheet_name=name,
                        dtype=str,
                        keep_default_na=False
                    )
                return sheets

    @classmethod
    def _load_excel_sheets_map(cls, file_path: str, zip_member: str = None) -> dict:
        """Devuelve un diccionario {nombre_hoja: DataFrame} soportando .xlsx, .xls, .ods y .xls HTML."""
        target_name = zip_member if zip_member else file_path
        raw_bytes = cls._read_raw_bytes(file_path, zip_member=zip_member)
        engines = cls._excel_engines_for_name(target_name, raw_bytes=raw_bytes)

        last_err = None
        for engine in engines:
            try:
                source = io.BytesIO(raw_bytes)
                with pd.ExcelFile(source, engine=engine) as xls:
                    sheets = {}
                    for name in xls.sheet_names:
                        sheets[name] = pd.read_excel(
                            xls,
                            sheet_name=name,
                            dtype=str,
                            keep_default_na=False
                        )
                    return sheets
            except Exception as err:
                last_err = err

        html_sheets = cls._try_html_tables_from_bytes(raw_bytes)
        if html_sheets:
            return html_sheets

        ext = os.path.splitext(target_name)[1].lower() or ".xls"
        lo_sheets = cls._convert_xls_via_libreoffice(raw_bytes, suffix=ext)
        if lo_sheets:
            return lo_sheets

        err_msg = str(last_err) if last_err else ""
        if ext == ".xls" and "xlrd" in err_msg.lower():
            raise RuntimeError(
                "No se pudo leer el archivo .xls. Instale 'xlrd' (pip install xlrd) "
                "o verifique que el archivo .xls no esté corrupto."
            ) from last_err
        if last_err:
            raise last_err
        raise ValueError("No se pudo abrir el libro de Excel.")

    @classmethod
    def list_excel_sheets(cls, file_path: str, zip_member: str = None) -> list:
        """Devuelve la lista de nombres de hojas de un libro Excel (en disco o dentro de un ZIP)."""
        sheets_map = cls._load_excel_sheets_map(file_path, zip_member=zip_member)
        return list(sheets_map.keys())

    @classmethod
    def load_and_normalize_excel_sheet(
        cls,
        file_path: str,
        sheet_name,
        zip_member: str = None
    ) -> pd.DataFrame:
        """Lee una hoja específica de un libro Excel y normaliza columnas, filas y valores."""
        sheets_map = cls._load_excel_sheets_map(file_path, zip_member=zip_member)
        if not sheets_map:
            raise ValueError("El libro de Excel no contiene hojas legibles.")

        if isinstance(sheet_name, int):
            keys = list(sheets_map.keys())
            if sheet_name < 0 or sheet_name >= len(keys):
                raise ValueError(f"Índice de hoja fuera de rango: {sheet_name}")
            df = sheets_map[keys[sheet_name]]
        else:
            if sheet_name not in sheets_map:
                raise ValueError(f"No se encontró la hoja '{sheet_name}' en el libro.")
            df = sheets_map[sheet_name]

        df = df.copy()
        # Eliminar filas totalmente vacías de forma vectorizada (más rápido que apply por fila)
        stripped = df.apply(lambda s: s.astype(str).str.strip())
        df = df[stripped.ne('').any(axis=1)].reset_index(drop=True)
        return cls._normalize_dataframe(df)

    @staticmethod
    def detect_encoding_from_bytes(raw_bytes: bytes) -> str:
        """Detecta la codificación original mediante BOM, chardet (si está disponible) o respaldo propio."""
        sample = raw_bytes[:100_000]
        if sample.startswith(b"\xef\xbb\xbf"):
            return "utf-8-sig"
        if sample.startswith((b"\xff\xfe", b"\xfe\xff")):
            return "utf-16"
        if sample.startswith((b"\xff\xfe\x00\x00", b"\x00\x00\xfe\xff")):
            return "utf-32"

        if chardet is not None:
            try:
                result = chardet.detect(sample)
                enc = result.get("encoding")
                if enc:
                    return enc
            except Exception:
                pass

        for enc in ("utf-8", "cp1252", "latin1"):
            try:
                sample.decode(enc, errors="strict")
                return enc
            except Exception:
                continue
        return "latin1"

    @classmethod
    def _normalize_dataframe(cls, df: pd.DataFrame) -> pd.DataFrame:
        """Limpia nombres de columna en UTF-8 y normaliza tipos en todas las columnas."""
        df.columns = [str(col).strip() for col in df.columns]
        for col in df.columns:
            df[col] = cls._normalize_series(df[col])
        return df

    @classmethod
    def build_zip_index_dataframe(cls, zip_path: str) -> pd.DataFrame:
        """
        Construye una tabla tipo CSV con los metadatos de los elementos dentro del ZIP:
        archivo, extension, fecha, hora, directorio, subdirectorio, tipo, tamano_bytes,
        tamano_comprimido, ruta_completa, uri_zip.
        """
        abs_zip = os.path.abspath(zip_path).replace("\\", "/")
        rows = []

        with zipfile.ZipFile(zip_path, 'r') as zf:
            for info in zf.infolist():
                normalized_path = info.filename.strip("/")
                parts = [p for p in normalized_path.split("/") if p]

                if info.is_dir():
                    archivo = parts[-1] if parts else ""
                    extension = ""
                    dir_parts = parts[:-1]
                else:
                    archivo = parts[-1] if parts else normalized_path
                    _, ext = os.path.splitext(archivo)
                    extension = ext.lstrip(".").lower()
                    dir_parts = parts[:-1]

                directorio = dir_parts[0] if len(dir_parts) >= 1 else ""
                subdirectorio = "/".join(dir_parts[1:]) if len(dir_parts) >= 2 else ""

                dt = info.date_time
                fecha_str = f"{dt[0]:04d}-{dt[1]:02d}-{dt[2]:02d}"
                hora_str = f"{dt[3]:02d}:{dt[4]:02d}:{dt[5]:02d}"

                rows.append({
                    "archivo": archivo,
                    "extension": extension,
                    "fecha": fecha_str,
                    "hora": hora_str,
                    "directorio": directorio,
                    "subdirectorio": subdirectorio,
                    "tipo": "directorio" if info.is_dir() else "archivo",
                    "tamano_bytes": str(info.file_size),
                    "tamano_comprimido": str(info.compress_size),
                    "ruta_completa": info.filename,
                    "uri_zip": f"file:///{abs_zip}"
                })

        df = pd.DataFrame(rows)
        if df.empty:
            df = pd.DataFrame(columns=[
                "archivo", "extension", "fecha", "hora", "directorio",
                "subdirectorio", "tipo", "tamano_bytes", "tamano_comprimido",
                "ruta_completa", "uri_zip"
            ])
        return cls._normalize_dataframe(df)

    @classmethod
    def load_and_normalize_bytes(cls, raw_bytes: bytes) -> pd.DataFrame:
        """Convierte bytes de un archivo tabular a UTF-8 en memoria y normaliza tipos."""
        detected_enc = cls.detect_encoding_from_bytes(raw_bytes)

        for enc in (detected_enc, 'utf-8', 'cp1252', 'latin1'):
            try:
                text_stream = io.StringIO(raw_bytes.decode(enc, errors='strict'))
                df = pd.read_csv(
                    text_stream,
                    sep=None,
                    engine='python',
                    dtype=str,
                    keep_default_na=False
                )
                return cls._normalize_dataframe(df)
            except Exception:
                continue

        text_stream = io.StringIO(raw_bytes.decode('latin1', errors='replace'))
        df = pd.read_csv(
            text_stream,
            sep=None,
            engine='python',
            dtype=str,
            keep_default_na=False
        )
        return cls._normalize_dataframe(df)

    @classmethod
    def load_and_normalize_csv(
        cls,
        file_path: str,
        zip_member: str = None,
        zip_index: bool = False,
        excel_sheet=None
    ) -> pd.DataFrame:
        """Lee un CSV, una hoja de Excel (suelta o en ZIP), un miembro de ZIP o la tabla índice."""
        if zip_index:
            return cls.build_zip_index_dataframe(file_path)

        target_name = zip_member if zip_member else file_path
        if cls.is_excel_name(target_name):
            sheet_to_use = excel_sheet if excel_sheet is not None else 0
            return cls.load_and_normalize_excel_sheet(
                file_path,
                sheet_name=sheet_to_use,
                zip_member=zip_member
            )

        raw_bytes = cls._read_raw_bytes(file_path, zip_member=zip_member)
        return cls.load_and_normalize_bytes(raw_bytes)

    @staticmethod
    def _parse_datetime_mixed(values):
        """
        Convierte fechas/timestamps tolerando formatos mezclados y zonas horarias
        mixtas (p. ej. '2026-01-05T10:00:00+02:00' junto a valores sin zona).
        pandas lanza 'Mixed timezones detected' con to_datetime vectorizado, así que
        se reintentan los valores conflictivos uno a uno con utc=True y se devuelve
        una serie naive (sin zona) para poder formatearla de forma uniforme.
        """
        try:
            return pd.to_datetime(values, errors='coerce', format='mixed')
        except Exception:
            def _parse_one(v):
                if not isinstance(v, str) or not v.strip():
                    return pd.NaT
                try:
                    ts = pd.to_datetime(v.strip(), errors='coerce', format='mixed', utc=True)
                except Exception:
                    ts = pd.to_datetime(v.strip(), errors='coerce')
                    if pd.isna(ts):
                        return ts
                    return ts.tz_localize(None) if ts.tzinfo is not None else ts
                if pd.isna(ts):
                    return ts
                # utc=True devuelve Timestamps en UTC: quitar la zona conservando la hora UTC
                return ts.tz_convert('UTC').tz_localize(None)

            return pd.Series([_parse_one(v) for v in values], index=values.index)

    _uri_cache: dict = {}

    @classmethod
    def _is_uri_cached(cls, value: str) -> bool:
        """Comprueba URI con caché: en tablas grandes hay muchos valores repetidos."""
        cached = cls._uri_cache.get(value)
        if cached is None:
            cached = bool(cls.URI_PATTERN.match(value))
            cls._uri_cache[value] = cached
        return cached

    @classmethod
    def _normalize_series(cls, series: pd.Series) -> pd.Series:
        """Aplica reglas de formato: Decimales con '.', Fechas AAAA-MM-DD, Tiempo HH:MM:SS."""
        non_empty = series[series.str.strip() != '']
        if non_empty.empty:
            return series

        sample = non_empty.head(50)

        # 1. No alterar si son URIs
        if sample.apply(lambda x: bool(cls.URI_PATTERN.match(x.strip()))).mean() > 0.7:
            return series.str.strip()

        # 2. Detectar números decimales con coma (ej. "1234,56" -> "1234.56")
        if sample.apply(lambda x: bool(cls.DECIMAL_COMMA_PATTERN.match(x.strip()))).mean() > 0.7:
            return series.apply(
                lambda x: x.strip().replace(',', '.') if cls.DECIMAL_COMMA_PATTERN.match(x.strip()) else x.strip()
            )

        # 3. Detectar columnas de solo Tiempo (ej. "9:5:2" -> "09:05:02")
        if sample.apply(lambda x: bool(cls.TIME_ONLY_PATTERN.match(x.strip()))).mean() > 0.7:
            def format_time(val):
                val = val.strip()
                if not val:
                    return val
                parsed = pd.to_datetime(val, errors='coerce')
                return parsed.strftime('%H:%M:%S') if pd.notnull(parsed) else val
            return series.apply(format_time)

        # 4. Detectar Fechas (evitando convertir números puros en timestamps)
        try:
            is_pure_number = sample.apply(lambda x: x.replace('.', '', 1).replace('-', '', 1).isdigit()).mean() > 0.5
        except Exception:
            is_pure_number = False
        if not is_pure_number:
            parsed_dates = cls._parse_datetime_mixed(sample)
            if parsed_dates.notnull().mean() > 0.75:
                full_parsed = cls._parse_datetime_mixed(series)
                has_time = (full_parsed.dropna().dt.hour != 0).any() or (full_parsed.dropna().dt.minute != 0).any()
                fmt = '%Y-%m-%d %H:%M:%S' if has_time else '%Y-%m-%d'
                return full_parsed.apply(lambda x: x.strftime(fmt) if pd.notnull(x) else '')

        return series.str.strip()


class ForeignKeyDialog(tk.Toplevel):
    """Ventana modal para seleccionar el mapeo Padre -> Hijo entre dos tablas."""

    def __init__(self, parent, parent_cols, child_cols, child_name, default_parent=None, default_child=None):
        super().__init__(parent)
        self.title(f"Vincular Tabla: {child_name}")
        self.geometry("440x225")
        self.resizable(False, False)
        self.transient(parent)
        self.grab_set()

        self.result = None

        ttk.Label(
            self,
            text=f"Configurar relación Padre -> Hijo para '{child_name}'",
            font=("Segoe UI", 10, "bold")
        ).pack(pady=(15, 10))

        frame = ttk.Frame(self, padding=10)
        frame.pack(fill=tk.X)

        ttk.Label(frame, text="Campo Clave en Tabla Principal (Padre):").grid(row=0, column=0, sticky=tk.W, pady=5)
        self.parent_cb = ttk.Combobox(frame, values=parent_cols, state="readonly", width=26)
        self.parent_cb.grid(row=0, column=1, padx=5, pady=5)
        if parent_cols:
            if default_parent in parent_cols:
                self.parent_cb.set(default_parent)
            else:
                self.parent_cb.current(0)

        ttk.Label(frame, text="Campo Clave Foránea en Tabla Hija:").grid(row=1, column=0, sticky=tk.W, pady=5)
        self.child_cb = ttk.Combobox(frame, values=child_cols, state="readonly", width=26)
        self.child_cb.grid(row=1, column=1, padx=5, pady=5)
        if child_cols:
            if default_child in child_cols:
                self.child_cb.set(default_child)
            else:
                self.child_cb.current(0)

        btn_frame = ttk.Frame(self)
        btn_frame.pack(pady=15)
        ttk.Button(btn_frame, text="Vincular Tabla", command=self.on_confirm).pack(side=tk.LEFT, padx=5)
        ttk.Button(btn_frame, text="Cancelar", command=self.destroy).pack(side=tk.LEFT, padx=5)

    def on_confirm(self):
        p_col = self.parent_cb.get()
        c_col = self.child_cb.get()
        if p_col and c_col:
            self.result = (p_col, c_col)
            self.destroy()


class RelationalCSVViewer(tk.Tk):
    """Interfaz Gráfica Maestro-Detalle con Pestañas Coloreadas, Wrap Sincronizado, Excel y ZIP."""

    def __init__(self):
        super().__init__()
        self.title("Visor Relacional CSV / Excel (Excel | ZIP / Índice ZIP | UTF-8 | AAAA-MM-DD | HH:MM:SS | URI)")
        self.geometry("1240x800")

        self.main_df = None
        self.main_table_name = ""
        self.main_sort_state = {"col": None, "reverse": False}
        self.child_tables = []
        self._color_counter = 0

        self._init_styles()
        self._build_ui()

    def _init_styles(self):
        self.style = ttk.Style(self)
        self.style.configure("Main.Treeview", foreground=MAIN_WRAP_COLOR, font=("Segoe UI", 9))
        self.style.configure("Main.Treeview.Heading", font=("Segoe UI", 9, "bold"))

        self.style.configure("Child.TNotebook", tabposition="n")
        self.style.configure(
            "Child.TNotebook.Tab",
            padding=[10, 5],
            font=("Segoe UI", 9),
            background="#e5e7eb",
            foreground="#111827"
        )
        self.style.map(
            "Child.TNotebook.Tab",
            background=[("selected", "#dbeafe"), ("active", "#f3f4f6")],
            foreground=[("selected", "#1d4ed8"), ("active", "#111827")],
            font=[("selected", ("Segoe UI", 9, "bold"))]
        )

    def _apply_palette_to_notebook_style(self, palette: dict):
        """Resalta la pestaña activa manteniendo el color de letra asignado a la pestaña."""
        fg_color = palette["wrap_fg"]
        self.style.map(
            "Child.TNotebook.Tab",
            background=[("selected", palette["active_bg"]), ("active", palette["tab_bg"])],
            foreground=[("selected", fg_color), ("active", palette["tab_fg"])],
            font=[("selected", ("Segoe UI", 9, "bold"))]
        )

    def _next_palette(self) -> dict:
        palette = TAB_COLOR_PALETTE[self._color_counter % len(TAB_COLOR_PALETTE)]
        self._color_counter += 1
        return palette

    def _build_ui(self):
        toolbar = ttk.Frame(self, padding=8)
        toolbar.pack(side=tk.TOP, fill=tk.X)

        ttk.Button(
            toolbar, text="1. Cargar CSV / Excel / ZIP Principal", command=self.load_main_csv
        ).pack(side=tk.LEFT, padx=4)

        self.btn_add_child = ttk.Button(
            toolbar, text="2. Añadir Tabla Hija (Pestaña)", command=self.load_child_csv, state=tk.DISABLED
        )
        self.btn_add_child.pack(side=tk.LEFT, padx=4)

        self.btn_swap = ttk.Button(
            toolbar,
            text="Intercambiar Principal <-> Secundaria",
            command=self.swap_primary_and_secondary,
            state=tk.DISABLED
        )
        self.btn_swap.pack(side=tk.LEFT, padx=4)

        ttk.Button(
            toolbar, text="Exportar Principal UTF-8", command=self.export_main_utf8
        ).pack(side=tk.LEFT, padx=4)

        self.btn_reset_all = ttk.Button(
            toolbar, text="Limpiar todo y reiniciar", command=self.reset_all_tables
        )
        self.btn_reset_all.pack(side=tk.LEFT, padx=4)

        ttk.Button(
            toolbar, text="Help / Ayuda", command=self.show_help_popup
        ).pack(side=tk.RIGHT, padx=4)

        self.status_var = tk.StringVar(value="Listo. Cargue un archivo CSV, Excel o ZIP principal para comenzar.")
        ttk.Label(toolbar, textvariable=self.status_var, foreground="#555").pack(side=tk.RIGHT, padx=12)

        paned = ttk.PanedWindow(self, orient=tk.VERTICAL)
        paned.pack(fill=tk.BOTH, expand=True, padx=8, pady=5)

        # --- ZONA SUPERIOR: TABLA PRINCIPAL ---
        top_frame = ttk.LabelFrame(paned, text=" Tabla Principal (Padre) ", padding=5)
        paned.add(top_frame, weight=3)

        top_bar = ttk.Frame(top_frame)
        top_bar.pack(side=tk.TOP, fill=tk.X, pady=(0, 4))

        self.btn_change_main = ttk.Button(
            top_bar, text="Cambiar Tabla Principal", command=self.change_main_csv, state=tk.DISABLED
        )
        self.btn_change_main.pack(side=tk.LEFT)

        self.main_label_var = tk.StringVar(value="Sin tabla principal cargada")
        ttk.Label(top_bar, textvariable=self.main_label_var, foreground="#111827").pack(side=tk.LEFT, padx=10)

        top_grid_holder = ttk.Frame(top_frame)
        top_grid_holder.pack(fill=tk.BOTH, expand=True)

        self.main_tree = self._create_treeview(
            top_grid_holder,
            sort_callback=self.sort_main_by_column,
            tree_style="Main.Treeview"
        )
        self.main_tree.bind("<<TreeviewSelect>>", self.on_main_row_selected)

        # --- ZONA INTERMEDIA: VISTA CON WRAP COMPARTIDA ---
        mid_frame = ttk.LabelFrame(paned, text=" Vista con Wrap Inteligente (Fila Activa) ", padding=4)
        paned.add(mid_frame, weight=1)

        self.wrap_source_var = tk.StringVar(value="Origen: Ninguna fila seleccionada")
        self.wrap_source_label = tk.Label(
            mid_frame,
            textvariable=self.wrap_source_var,
            foreground=MAIN_SOURCE_COLOR,
            bg="#f0f0f0",
            font=("Segoe UI", 9, "bold"),
            anchor=tk.W
        )
        self.wrap_source_label.pack(fill=tk.X, pady=(0, 2))

        wrap_inner = ttk.Frame(mid_frame)
        wrap_inner.pack(fill=tk.BOTH, expand=True)

        self.shared_wrap_text = tk.Text(
            wrap_inner,
            wrap=tk.WORD,
            height=4,
            font=("Segoe UI", 9),
            fg=MAIN_WRAP_COLOR,
            bg="#fcfcfc",
            relief=tk.FLAT
        )
        wrap_vsb = ttk.Scrollbar(wrap_inner, orient="vertical", command=self.shared_wrap_text.yview)
        self.shared_wrap_text.configure(yscrollcommand=wrap_vsb.set, state=tk.DISABLED)

        self.shared_wrap_text.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        wrap_vsb.pack(side=tk.RIGHT, fill=tk.Y)

        # --- ZONA INFERIOR: TABLAS VINCULADAS EN PESTAÑAS ---
        bottom_frame = ttk.LabelFrame(paned, text=" Tablas Vinculadas (Secundarias - Pestañas) ", padding=5)
        paned.add(bottom_frame, weight=3)

        bottom_bar = ttk.Frame(bottom_frame)
        bottom_bar.pack(side=tk.TOP, fill=tk.X, pady=(0, 4))

        self.btn_add_child_bottom = ttk.Button(
            bottom_bar, text="+ Nueva Pestaña Hija", command=self.load_child_csv, state=tk.DISABLED
        )
        self.btn_add_child_bottom.pack(side=tk.LEFT, padx=(0, 6))

        self.btn_change_child = ttk.Button(
            bottom_bar, text="Cambiar Tabla Activa", command=self.change_active_child_csv, state=tk.DISABLED
        )
        self.btn_change_child.pack(side=tk.LEFT)

        self.child_label_var = tk.StringVar(value="Sin tablas vinculadas cargadas")
        self.child_active_badge = tk.Label(
            bottom_bar,
            textvariable=self.child_label_var,
            foreground="#111827",
            bg="#f0f0f0",
            font=("Segoe UI", 9, "bold"),
            padx=6,
            pady=1
        )
        self.child_active_badge.pack(side=tk.LEFT, padx=10)

        self.notebook = ttk.Notebook(bottom_frame, style="Child.TNotebook")
        self.notebook.pack(fill=tk.BOTH, expand=True)
        self.notebook.bind("<<NotebookTabChanged>>", self.on_child_tab_changed)

    def reset_all_tables(self):
        """Limpia la tabla principal, todas las pestañas de tablas hijas y el panel de wrap."""
        DataNormalizer._uri_cache.clear()
        self.main_df = None
        self.main_table_name = ""
        self.main_sort_state = {"col": None, "reverse": False}
        self._color_counter = 0

        self.main_tree.delete(*self.main_tree.get_children())
        self.main_tree["columns"] = []

        self._clear_child_tabs()
        self._update_shared_wrap(
            "Origen: Ninguna fila seleccionada",
            [],
            [],
            text_color=MAIN_WRAP_COLOR,
            badge_color=MAIN_SOURCE_COLOR
        )
        self._refresh_action_buttons_state()
        self.status_var.set("Todas las tablas han sido limpiadas. Listo para cargar de nuevo.")

    def _pick_excel_sheet_if_needed(self, file_path: str, zip_member: str = None, display_base: str = ""):
        target_name = zip_member if zip_member else file_path
        if not DataNormalizer.is_excel_name(target_name):
            return None, display_base

        sheet_names = DataNormalizer.list_excel_sheets(file_path, zip_member=zip_member)
        if not sheet_names:
            raise ValueError("El libro de Excel no contiene hojas.")

        if len(sheet_names) == 1:
            chosen_sheet = sheet_names[0]
        else:
            selector = ExcelSheetSelectorDialog(self, display_base or os.path.basename(target_name), sheet_names)
            self.wait_window(selector)
            if selector.selected_sheet is None:
                return None, None
            chosen_sheet = selector.selected_sheet

        return chosen_sheet, f"{display_base} [{chosen_sheet}]"

    def _pick_source_from_path_or_zip(self, dialog_title: str):
        path = filedialog.askopenfilename(
            title=dialog_title,
            filetypes=[
                ("CSV, Excel y ZIP", "*.csv *.xlsx *.xls *.xlsm *.ods *.zip *.txt *.tsv"),
                ("Libros de Excel", "*.xlsx *.xls *.xlsm *.ods"),
                ("Archivos ZIP", "*.zip"),
                ("Archivos CSV / Texto tabular", "*.csv *.txt *.tsv"),
                ("Todos los archivos", "*.*")
            ]
        )
        if not path:
            return None

        # Si tiene extensión de Excel (.xlsx, .xls, .xlsm, .ods), tratarlo siempre como Excel
        # y nunca como ZIP (incluso si internamente es un paquete OOXML/ZIP renombrado).
        if DataNormalizer.is_excel_name(path):
            base_name = os.path.basename(path)
            sheet, final_name = self._pick_excel_sheet_if_needed(path, zip_member=None, display_base=base_name)
            if final_name is None:
                return None

            return {
                "path": path,
                "zip_member": None,
                "zip_index": False,
                "excel_sheet": sheet,
                "display_name": final_name
            }

        if path.lower().endswith(".zip") or zipfile.is_zipfile(path):
            with zipfile.ZipFile(path, 'r') as zf:
                all_infos = [info for info in zf.infolist() if not info.is_dir()]
                tabular_infos = [
                    info for info in all_infos
                    if info.filename.lower().endswith(DataNormalizer.TABULAR_EXTENSIONS)
                ]

            if not all_infos:
                messagebox.showwarning("ZIP vacío", "El archivo ZIP no contiene archivos.")
                return None

            selector = ZipMemberSelectorDialog(self, path, all_infos, tabular_infos)
            self.wait_window(selector)
            if not selector.choice:
                return None

            mode, member = selector.choice
            zip_base = os.path.basename(path)
            if mode == "index_table":
                return {
                    "path": path,
                    "zip_member": None,
                    "zip_index": True,
                    "excel_sheet": None,
                    "display_name": f"{zip_base} [Índice ZIP]"
                }

            base_name = f"{zip_base} :: {os.path.basename(member)}"
            sheet, final_name = self._pick_excel_sheet_if_needed(path, zip_member=member, display_base=base_name)
            if final_name is None:
                return None

            return {
                "path": path,
                "zip_member": member,
                "zip_index": False,
                "excel_sheet": sheet,
                "display_name": final_name
            }

        return {
            "path": path,
            "zip_member": None,
            "zip_index": False,
            "excel_sheet": None,
            "display_name": os.path.basename(path)
        }

    def _create_treeview(self, parent_container, sort_callback, tree_style: str = "Treeview") -> ttk.Treeview:
        container = ttk.Frame(parent_container)
        container.pack(fill=tk.BOTH, expand=True)

        tree = ttk.Treeview(container, show="headings", selectmode="browse", style=tree_style)
        vsb = ttk.Scrollbar(container, orient="vertical", command=tree.yview)
        hsb = ttk.Scrollbar(container, orient="horizontal", command=tree.xview)
        tree.configure(yscrollcommand=vsb.set, xscrollcommand=hsb.set)

        tree.grid(row=0, column=0, sticky="nsew")
        vsb.grid(row=0, column=1, sticky="ns")
        hsb.grid(row=1, column=0, sticky="ew")

        container.grid_rowconfigure(0, weight=1)
        container.grid_columnconfigure(0, weight=1)

        tree.tag_configure("has_uri", foreground="#0056b3")
        tree.bind("<Double-1>", lambda e, t=tree: self.on_cell_double_click(e, t))
        tree._sort_callback = sort_callback
        return tree

    def _update_shared_wrap(
        self,
        source_label: str,
        cols: list,
        values: list,
        text_color: str = MAIN_WRAP_COLOR,
        badge_color: str = MAIN_SOURCE_COLOR
    ):
        self.wrap_source_var.set(source_label)
        self.wrap_source_label.config(foreground=badge_color)
        self.shared_wrap_text.config(state=tk.NORMAL, foreground=text_color)
        self.shared_wrap_text.delete("1.0", tk.END)

        if cols and values:
            formatted = [f"{col}: {val}" for col, val in zip(cols, values)]
            self.shared_wrap_text.insert("1.0", "   |   ".join(formatted))
        self.shared_wrap_text.config(state=tk.DISABLED)

    @staticmethod
    def _smart_sort_key(val: str):
        s = str(val).strip()
        if s == "":
            return (2, 0.0, "")
        try:
            return (0, float(s), s.lower())
        except ValueError:
            return (1, 0.0, s.lower())

    @staticmethod
    def _values_match_key(child_val: str, parent_val: str) -> bool:
        c_str = str(child_val).strip()
        p_str = str(parent_val).strip()
        if c_str == p_str:
            return True
        try:
            return float(c_str) == float(p_str)
        except ValueError:
            return False

    def _filter_child_df(self, df_child: pd.DataFrame, c_key: str, target_val: str) -> pd.DataFrame:
        if c_key not in df_child.columns:
            return df_child.iloc[0:0]
        mask = df_child[c_key].apply(lambda v: self._values_match_key(v, target_val))
        return df_child[mask]

    def _apply_headers_and_rows(
        self,
        tree: ttk.Treeview,
        cols: list,
        rows_values: list,
        sort_state: dict,
        sort_handler
    ):
        tree.delete(*tree.get_children())
        tree["columns"] = cols

        active_col = sort_state.get("col")
        reverse = sort_state.get("reverse", False)

        for col in cols:
            indicator = ""
            if col == active_col:
                indicator = " ▼" if reverse else " ▲"
            tree.heading(
                col,
                text=f"{col}{indicator}",
                command=lambda c=col, fn=sort_handler: fn(c)
            )
            sample_lens = [len(str(col))]
            for r in rows_values[:100]:
                idx = cols.index(col)
                if idx < len(r):
                    sample_lens.append(min(len(str(r[idx])), 45))
            smart_width = max(95, min(320, max(sample_lens) * 8 + 20))
            tree.column(col, width=smart_width, anchor=tk.W, stretch=False)

        for values in rows_values:
            str_values = [str(v) for v in values]
            has_uri = any(DataNormalizer._is_uri_cached(v) for v in str_values)
            tags = ("has_uri",) if has_uri else ()
            tree.insert("", tk.END, values=str_values, tags=tags)

    def _populate_treeview_from_df(
        self,
        tree: ttk.Treeview,
        df: pd.DataFrame,
        sort_state: dict,
        sort_handler
    ):
        cols = list(df.columns)
        # itertuples es considerablemente más rápido que iterrows
        rows_values = list(df.itertuples(index=False, name=None))

        active_col = sort_state.get("col")
        if active_col in cols:
            col_idx = cols.index(active_col)
            rows_values.sort(
                key=lambda r: self._smart_sort_key(r[col_idx] if col_idx < len(r) else ""),
                reverse=sort_state.get("reverse", False)
            )

        self._apply_headers_and_rows(tree, cols, rows_values, sort_state, sort_handler)

    def _refresh_action_buttons_state(self):
        has_main = self.main_df is not None
        has_children = len(self.child_tables) > 0
        self.btn_add_child.config(state=tk.NORMAL if has_main else tk.DISABLED)
        self.btn_add_child_bottom.config(state=tk.NORMAL if has_main else tk.DISABLED)
        self.btn_change_main.config(state=tk.NORMAL if has_main else tk.DISABLED)
        self.btn_change_child.config(state=tk.NORMAL if has_children else tk.DISABLED)
        self.btn_swap.config(state=tk.NORMAL if (has_main and has_children) else tk.DISABLED)

        if has_main:
            self.main_label_var.set(f"Archivo: {self.main_table_name} ({len(self.main_df)} filas)")
        else:
            self.main_label_var.set("Sin tabla principal cargada")

        active_child = self._get_active_child_entry()
        if active_child:
            pal = active_child["palette"]
            self._apply_palette_to_notebook_style(pal)
            self.child_label_var.set(
                f"Pestañas ({len(self.child_tables)}) | Activa [{pal['name']}]: {active_child['name']} "
                f"[{active_child['parent_key']} -> {active_child['child_key']}]"
            )
            self.child_active_badge.config(background=pal["tab_bg"], foreground=pal["wrap_fg"])
        else:
            self.child_label_var.set("Sin tablas vinculadas cargadas")
            self.child_active_badge.config(background="#f0f0f0", foreground="#111827")

    def _get_active_child_entry(self):
        if not self.child_tables or not self.notebook.tabs():
            return None
        current_tab_id = self.notebook.select()
        for entry in self.child_tables:
            if str(entry["tab_frame"]) == current_tab_id:
                return entry
        return self.child_tables[0]

    def _clear_child_tabs(self):
        for tab in self.notebook.tabs():
            self.notebook.forget(tab)
        self.child_tables.clear()

    def _add_child_tab_entry(
        self,
        child_name: str,
        child_df: pd.DataFrame,
        parent_key: str,
        child_key: str,
        palette: dict = None
    ):
        chosen_palette = palette if palette is not None else self._next_palette()

        tab_frame = ttk.Frame(self.notebook)
        tab_title = f"#{len(self.child_tables) + 1} [{chosen_palette['name']}] {child_name}"
        self.notebook.add(tab_frame, text=tab_title)

        entry = {
            "name": child_name,
            "df": child_df,
            "parent_key": parent_key,
            "child_key": child_key,
            "matched_count": len(child_df),
            "palette": chosen_palette,
            "tree": None,
            "tab_frame": tab_frame,
            "sort": {"col": None, "reverse": False}
        }

        child_tree = self._create_treeview(
            tab_frame,
            sort_callback=lambda col, e=entry: self.sort_child_by_column(e, col),
            tree_style="Treeview"
        )
        entry["tree"] = child_tree
        child_tree.bind("<<TreeviewSelect>>", lambda _evt, e=entry: self.on_child_row_selected(e))

        self.child_tables.append(entry)
        self._relabel_child_tabs()
        self.notebook.select(tab_frame)
        self._apply_palette_to_notebook_style(chosen_palette)
        return entry

    def _relabel_child_tabs(self):
        for idx, entry in enumerate(self.child_tables, start=1):
            count = entry.get("matched_count", len(entry["df"]))
            pal_name = entry["palette"]["name"]
            title = f"#{idx} [{pal_name}] {entry['name']} [{entry['parent_key']} -> {entry['child_key']}] ({count})"
            self.notebook.tab(entry["tab_frame"], text=title)

    def sort_main_by_column(self, col_name: str):
        if self.main_df is None or col_name not in self.main_df.columns:
            return
        if self.main_sort_state["col"] == col_name:
            self.main_sort_state["reverse"] = not self.main_sort_state["reverse"]
        else:
            self.main_sort_state["col"] = col_name
            self.main_sort_state["reverse"] = False

        self._populate_treeview_from_df(
            self.main_tree,
            self.main_df,
            self.main_sort_state,
            self.sort_main_by_column
        )

    def sort_child_by_column(self, child_entry: dict, col_name: str):
        sort_state = child_entry["sort"]
        if sort_state["col"] == col_name:
            sort_state["reverse"] = not sort_state["reverse"]
        else:
            sort_state["col"] = col_name
            sort_state["reverse"] = False

        self.on_main_row_selected(None)

    def load_main_csv(self):
        picked = self._pick_source_from_path_or_zip("Seleccionar CSV, Excel o ZIP Principal")
        if not picked:
            return

        try:
            self.main_df = DataNormalizer.load_and_normalize_csv(
                picked["path"],
                zip_member=picked["zip_member"],
                zip_index=picked["zip_index"],
                excel_sheet=picked["excel_sheet"]
            )
            self.main_table_name = picked["display_name"]
            self.main_sort_state = {"col": None, "reverse": False}

            self._populate_treeview_from_df(
                self.main_tree,
                self.main_df,
                self.main_sort_state,
                self.sort_main_by_column
            )
            self._clear_child_tabs()
            self._update_shared_wrap(
                "Origen: Ninguna fila seleccionada",
                [],
                [],
                text_color=MAIN_WRAP_COLOR,
                badge_color=MAIN_SOURCE_COLOR
            )
            self._refresh_action_buttons_state()

            self.status_var.set(
                f"Principal: {self.main_table_name} ({len(self.main_df)} filas) | Normalizado a UTF-8"
            )
        except Exception as e:
            messagebox.showerror("Error de Lectura", f"No se pudo procesar el archivo:\n{e}")

    def change_main_csv(self):
        if self.main_df is None:
            return

        picked = self._pick_source_from_path_or_zip("Cambiar CSV, Excel o ZIP Principal")
        if not picked:
            return

        try:
            new_main_df = DataNormalizer.load_and_normalize_csv(
                picked["path"],
                zip_member=picked["zip_member"],
                zip_index=picked["zip_index"],
                excel_sheet=picked["excel_sheet"]
            )
            new_main_name = picked["display_name"]
            new_main_cols = list(new_main_df.columns)

            rebuilt_children = []
            for old_child in self.child_tables:
                p_key = old_child["parent_key"]
                c_key = old_child["child_key"]
                c_df = old_child["df"]
                c_name = old_child["name"]
                c_pal = old_child["palette"]

                if p_key not in new_main_cols:
                    dialog = ForeignKeyDialog(
                        self,
                        parent_cols=new_main_cols,
                        child_cols=list(c_df.columns),
                        child_name=c_name,
                        default_child=c_key
                    )
                    self.wait_window(dialog)
                    if not dialog.result:
                        messagebox.showinfo("Cambio cancelado", "No se modificó la tabla principal.")
                        return
                    p_key, c_key = dialog.result

                rebuilt_children.append((c_name, c_df, p_key, c_key, c_pal))

            self.main_df = new_main_df
            self.main_table_name = new_main_name
            self.main_sort_state = {"col": None, "reverse": False}

            self._populate_treeview_from_df(
                self.main_tree,
                self.main_df,
                self.main_sort_state,
                self.sort_main_by_column
            )

            self._clear_child_tabs()
            for c_name, c_df, p_key, c_key, c_pal in rebuilt_children:
                entry = self._add_child_tab_entry(c_name, c_df, p_key, c_key, palette=c_pal)
                self._populate_treeview_from_df(
                    entry["tree"],
                    c_df,
                    entry["sort"],
                    lambda col, e=entry: self.sort_child_by_column(e, col)
                )

            self._update_shared_wrap(
                "Origen: Ninguna fila seleccionada",
                [],
                [],
                text_color=MAIN_WRAP_COLOR,
                badge_color=MAIN_SOURCE_COLOR
            )
            self._refresh_action_buttons_state()
            self.status_var.set(f"Principal actualizada: {self.main_table_name}")

        except Exception as e:
            messagebox.showerror("Error al Cambiar Principal", f"No se pudo cambiar la tabla principal:\n{e}")

    def load_child_csv(self):
        if self.main_df is None:
            return

        picked = self._pick_source_from_path_or_zip("Seleccionar CSV, Excel o ZIP Vinculado")
        if not picked:
            return

        try:
            child_df = DataNormalizer.load_and_normalize_csv(
                picked["path"],
                zip_member=picked["zip_member"],
                zip_index=picked["zip_index"],
                excel_sheet=picked["excel_sheet"]
            )
            child_name = picked["display_name"]

            dialog = ForeignKeyDialog(
                self,
                parent_cols=list(self.main_df.columns),
                child_cols=list(child_df.columns),
                child_name=child_name
            )
            self.wait_window(dialog)

            if not dialog.result:
                return

            parent_key, child_key = dialog.result
            self._add_child_tab_entry(child_name, child_df, parent_key, child_key)

            if not self.main_tree.selection():
                children_ids = self.main_tree.get_children()
                if children_ids:
                    self.main_tree.selection_set(children_ids[0])
                    self.main_tree.focus(children_ids[0])

            self.on_main_row_selected(None)
            self._refresh_action_buttons_state()

        except Exception as e:
            messagebox.showerror("Error al Vincular", f"No se pudo cargar la tabla vinculada:\n{e}")

    def change_active_child_csv(self):
        active_child = self._get_active_child_entry()
        if active_child is None or self.main_df is None:
            return

        picked = self._pick_source_from_path_or_zip("Cambiar CSV, Excel o ZIP Vinculado Activo")
        if not picked:
            return

        try:
            new_child_df = DataNormalizer.load_and_normalize_csv(
                picked["path"],
                zip_member=picked["zip_member"],
                zip_index=picked["zip_index"],
                excel_sheet=picked["excel_sheet"]
            )
            new_child_name = picked["display_name"]

            p_key = active_child["parent_key"]
            c_key = active_child["child_key"]

            if p_key not in self.main_df.columns or c_key not in new_child_df.columns:
                dialog = ForeignKeyDialog(
                    self,
                    parent_cols=list(self.main_df.columns),
                    child_cols=list(new_child_df.columns),
                    child_name=new_child_name,
                    default_parent=p_key,
                    default_child=c_key
                )
                self.wait_window(dialog)
                if not dialog.result:
                    return
                p_key, c_key = dialog.result

            active_child["name"] = new_child_name
            active_child["df"] = new_child_df
            active_child["parent_key"] = p_key
            active_child["child_key"] = c_key
            active_child["sort"] = {"col": None, "reverse": False}

            self._relabel_child_tabs()
            self.on_main_row_selected(None)
            self._refresh_action_buttons_state()
            self.status_var.set(f"Secundaria actualizada: {new_child_name}")

        except Exception as e:
            messagebox.showerror("Error al Cambiar Secundaria", f"No se pudo cambiar la tabla vinculada:\n{e}")

    def swap_primary_and_secondary(self):
        if self.main_df is None or not self.child_tables:
            return

        active_child = self._get_active_child_entry()
        if active_child is None:
            return

        old_main_df = self.main_df
        old_main_name = self.main_table_name

        new_main_df = active_child["df"]
        new_main_name = active_child["name"]
        new_parent_key = active_child["child_key"]
        new_child_key = active_child["parent_key"]

        if new_parent_key not in new_main_df.columns or new_child_key not in old_main_df.columns:
            dialog = ForeignKeyDialog(
                self,
                parent_cols=list(new_main_df.columns),
                child_cols=list(old_main_df.columns),
                child_name=old_main_name
            )
            self.wait_window(dialog)
            if not dialog.result:
                return
            new_parent_key, new_child_key = dialog.result

        other_children = []
        for entry in self.child_tables:
            if entry is active_child:
                continue
            if entry["parent_key"] in new_main_df.columns and entry["child_key"] in entry["df"].columns:
                other_children.append((entry["name"], entry["df"], entry["parent_key"], entry["child_key"], entry["palette"]))

        self.main_df = new_main_df
        self.main_table_name = new_main_name
        self.main_sort_state = {"col": None, "reverse": False}

        self._populate_treeview_from_df(
            self.main_tree,
            self.main_df,
            self.main_sort_state,
            self.sort_main_by_column
        )

        self._clear_child_tabs()
        demoted_entry = self._add_child_tab_entry(old_main_name, old_main_df, new_parent_key, new_child_key)
        self._populate_treeview_from_df(
            demoted_entry["tree"],
            old_main_df,
            demoted_entry["sort"],
            lambda col, e=demoted_entry: self.sort_child_by_column(e, col)
        )

        for c_name, c_df, p_k, c_k, c_pal in other_children:
            e = self._add_child_tab_entry(c_name, c_df, p_k, c_k, palette=c_pal)
            self._populate_treeview_from_df(
                e["tree"],
                c_df,
                e["sort"],
                lambda col, entry=e: self.sort_child_by_column(entry, col)
            )

        self._update_shared_wrap(
            "Origen: Ninguna fila seleccionada",
            [],
            [],
            text_color=MAIN_WRAP_COLOR,
            badge_color=MAIN_SOURCE_COLOR
        )
        self._refresh_action_buttons_state()
        self.status_var.set(
            f"Intercambio completado -> Principal: {self.main_table_name} | Secundaria: {old_main_name}"
        )

    def on_main_row_selected(self, _event):
        selected = self.main_tree.selection()
        if not selected or self.main_df is None:
            return

        item_values = list(self.main_tree.item(selected[0], "values"))
        main_cols = list(self.main_df.columns)
        row_dict = dict(zip(main_cols, item_values))

        self._update_shared_wrap(
            f"Origen: Tabla Principal ({self.main_table_name})",
            main_cols,
            item_values,
            text_color=MAIN_WRAP_COLOR,
            badge_color=MAIN_SOURCE_COLOR
        )

        for child in self.child_tables:
            p_key = child["parent_key"]
            c_key = child["child_key"]
            df_child = child["df"]

            target_val = str(row_dict.get(p_key, "")).strip()
            filtered_df = self._filter_child_df(df_child, c_key, target_val)
            child["matched_count"] = len(filtered_df)
            self._populate_treeview_from_df(
                child["tree"],
                filtered_df,
                child["sort"],
                lambda col, entry=child: self.sort_child_by_column(entry, col)
            )

        self._relabel_child_tabs()
        self._refresh_action_buttons_state()

    def on_child_row_selected(self, child_entry: dict):
        tree = child_entry["tree"]
        selected = tree.selection()
        if not selected:
            return
        values = list(tree.item(selected[0], "values"))
        cols = list(child_entry["df"].columns)
        pal = child_entry["palette"]
        self._update_shared_wrap(
            f"Origen: Pestaña [{pal['name']}] - {child_entry['name']}",
            cols,
            values,
            text_color=pal["wrap_fg"],
            badge_color=pal["wrap_fg"]
        )

    def on_child_tab_changed(self, _event):
        self._refresh_action_buttons_state()
        active_child = self._get_active_child_entry()
        if active_child and active_child["tree"].selection():
            self.on_child_row_selected(active_child)

    def on_cell_double_click(self, event, tree: ttk.Treeview):
        region = tree.identify("region", event.x, event.y)
        if region != "cell":
            return

        row_id = tree.identify_row(event.y)
        col_id = tree.identify_column(event.x)
        if not row_id or not col_id:
            return

        col_index = int(col_id.replace("#", "")) - 1
        values = tree.item(row_id, "values")
        if 0 <= col_index < len(values):
            cell_val = str(values[col_index]).strip()
            if DataNormalizer.URI_PATTERN.match(cell_val):
                webbrowser.open(cell_val)

    def export_main_utf8(self):
        if self.main_df is None:
            messagebox.showwarning("Sin datos", "Cargue primero una tabla principal.")
            return
        safe_base = re.sub(r'[\\/:*?"<>|]+', '_', self.main_table_name)
        save_path = filedialog.asksaveasfilename(
            defaultextension=".csv",
            filetypes=[("CSV UTF-8", "*.csv")],
            initialfile=f"utf8_{safe_base}.csv" if not safe_base.lower().endswith(".csv") else f"utf8_{safe_base}"
        )
        if save_path:
            self.main_df.to_csv(save_path, index=False, encoding="utf-8")
            messagebox.showinfo("Exportado", "Archivo guardado correctamente en UTF-8.")

    def show_help_popup(self):
        popup = tk.Toplevel(self)
        popup.title("Ayuda - Visor Relacional CSV / Excel")
        popup.geometry("680x540")
        popup.transient(self)

        txt = tk.Text(popup, wrap=tk.WORD, padx=15, pady=15, font=("Segoe UI", 10), bg="#f9f9f9")
        txt.insert("1.0", HELP_TEXT)
        txt.config(state=tk.DISABLED)
        txt.pack(fill=tk.BOTH, expand=True)

        ttk.Button(popup, text="Cerrar", command=popup.destroy).pack(pady=10)


if __name__ == "__main__":
    print("=" * 70)
    print(HELP_TEXT)
    print("=" * 70)

    app = RelationalCSVViewer()
    app.mainloop()