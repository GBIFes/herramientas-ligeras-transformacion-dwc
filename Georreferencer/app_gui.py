# -*- coding: utf-8 -*-
"""
Módulo 5: Interfaz gráfica Tkinter clara y modular para coordenadas
(1 col, 2 cols o DMS en varias columnas), búsqueda estratificada DwC
(de lo concreto hasta continent, incluidas marinas) y visor redimensionable.
"""

import csv
import os
import re
import threading
import queue
import time
from concurrent.futures import ThreadPoolExecutor
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from dwc_terms import (
    ALL_DWC_GEOREF_KEYS,
    DWC_OUTPUT_HEADERS,
    STRATIFIED_DESCRIPTIONS,
    STRATIFIED_SEARCH_KEYS,
    detect_dwc_columns_from_headers,
)
from gazetteer_polygon import resolve_dwc_hierarchy_and_uncertainty
from file_detector import detect_file_structure
from geo_conversion import (
    DATUM_CATALOG,
    build_circle_wkt,
    convert_record_coordinates,
)
from leaflet_map import open_leaflet_popup

GBIF_GREEN = "#289530"
GBIF_BLUE = "#1D6FA5"
GBIF_GRAY = "#333333"
NONE_OPTION = "(Ninguna / No aplica)"

COORD_MODES = [
    "1 columna (par Lat/Lon, UTM o MGRS)",
    "2 columnas (Lat/X y Lon/Y)",
    "Varias columnas DMS (Grados, Min, Seg, Hemisferio)",
]


class ConversorGBIFApp:
    def __init__(self, root):
        self.root = root
        root.title("Conversor GBIF.ES — Georreferenciación Estratificada")
        root.geometry("1280x900")
        root.configure(bg="white")

        self.filepath = tk.StringVar()
        self.output_path = tk.StringVar()
        self.encoding = tk.StringVar(value="utf-8-sig")
        self.delimiter = tk.StringVar(value=";")
        self.file_structure = tk.StringVar(value="Estructura del archivo: pendiente de detectar")
        self.has_header = tk.BooleanVar(value=True)
        self.swap_xy = tk.BooleanVar(value=False)
        self.keep_original_cols = tk.BooleanVar(value=True)
        self.generate_wkt = tk.BooleanVar(value=False)
        self.geonames_username = tk.StringVar(value=os.environ.get("GEONAMES_USERNAME", ""))
        self.geocoder_user_agent = tk.StringVar(value=os.environ.get("GBIF_GEOCODER_USER_AGENT", "ConversorGBIF-DWC/4.0 (contacto: email)"))
        self._preview_busy = False
        self._cancel_event = threading.Event()
        self.max_workers = tk.IntVar(value=4)

        self.coord_mode = tk.StringVar(value=COORD_MODES[1])
        self.col_id_sel = tk.StringVar(value="0")
        self.col_x_sel = tk.StringVar(value="1")
        self.col_y_sel = tk.StringVar(value=NONE_OPTION)
        self.col_zone_sel = tk.StringVar(value=NONE_OPTION)
        self.col_precision_sel = tk.StringVar(value=NONE_OPTION)
        self.col_datum_sel = tk.StringVar(value=NONE_OPTION)

        self.dms_lat_deg = tk.StringVar(value=NONE_OPTION)
        self.dms_lat_min = tk.StringVar(value=NONE_OPTION)
        self.dms_lat_sec = tk.StringVar(value=NONE_OPTION)
        self.dms_lat_hem = tk.StringVar(value=NONE_OPTION)
        self.dms_lon_deg = tk.StringVar(value=NONE_OPTION)
        self.dms_lon_min = tk.StringVar(value=NONE_OPTION)
        self.dms_lon_sec = tk.StringVar(value=NONE_OPTION)
        self.dms_lon_hem = tk.StringVar(value=NONE_OPTION)

        self.dwc_col_vars = {k: tk.StringVar(value=NONE_OPTION) for k in ALL_DWC_GEOREF_KEYS}
        self.strat_selected_term = tk.StringVar(value=STRATIFIED_SEARCH_KEYS[1])
        self.strat_assigned_col = tk.StringVar(value=NONE_OPTION)

        self.datum_sel = tk.StringVar(value="WGS84 (EPSG:4326) - Geográficas Lat/Lon")

        self.headers = []
        self.column_choices = ["0: Columna 0", "1: Columna 1"]
        self.combos = []
        self.converted_records = []
        self.tree_item_to_record = {}
        self.column_widths = {}
        self.showing_converted = False

        self.build_main()

    def build_main(self):
        for w in self.root.winfo_children():
            w.destroy()

        self.combos = []
        root_pad = tk.Frame(self.root, bg="white")
        root_pad.pack(expand=True, fill="both", padx=12, pady=8)

        io_box = tk.LabelFrame(
            root_pad, text="1. Archivo de entrada, salida TSV y formato",
            bg="white", fg=GBIF_GRAY, font=("Segoe UI", 10, "bold"), padx=8, pady=6
        )
        io_box.pack(fill="x", pady=(0, 6))

        tk.Label(io_box, text="Archivo entrada:", bg="white").grid(row=0, column=0, sticky="w")
        tk.Entry(io_box, textvariable=self.filepath, width=64).grid(row=0, column=1, padx=4, sticky="we")
        tk.Button(io_box, text="Seleccionar archivo...", bg=GBIF_GREEN, fg="white", command=self.select_file).grid(row=0, column=2, padx=4)
        tk.Button(io_box, text="Autodetectar columnas", bg=GBIF_GRAY, fg="white", command=self.run_autodetect).grid(row=0, column=3, padx=4)

        tk.Label(io_box, text="Salida TSV:", bg="white").grid(row=1, column=0, sticky="w", pady=3)
        tk.Entry(io_box, textvariable=self.output_path, width=64).grid(row=1, column=1, padx=4, sticky="we")
        tk.Button(io_box, text="Guardar como...", bg=GBIF_GREEN, fg="white", command=self.select_output_file).grid(row=1, column=2, padx=4)

        opts = tk.Frame(io_box, bg="white")
        opts.grid(row=2, column=0, columnspan=4, sticky="w", pady=(2, 0))
        tk.Label(opts, text="Encoding:", bg="white").pack(side="left")
        ttk.Combobox(opts, textvariable=self.encoding, values=["utf-8", "utf-8-sig", "cp1252", "iso-8859-1", "latin-1"], width=10, state="readonly").pack(side="left", padx=4)
        tk.Label(opts, text="Separador:", bg="white").pack(side="left")
        ttk.Combobox(opts, textvariable=self.delimiter, values=[",", ";", "\t", "|"], width=4, state="readonly").pack(side="left", padx=4)
        tk.Checkbutton(opts, text="Tiene cabecera", variable=self.has_header, bg="white").pack(side="left", padx=6)
        tk.Label(io_box, textvariable=self.file_structure, bg="#F6F9F6", fg=GBIF_BLUE, anchor="w").grid(row=3, column=0, columnspan=4, sticky="we", pady=(4, 0))

        geo_cfg = tk.LabelFrame(io_box, text="Servicios geográficos (opcional)", bg="white", fg=GBIF_GRAY, padx=6, pady=4)
        geo_cfg.grid(row=4, column=0, columnspan=4, sticky="we", pady=(5, 0))
        tk.Label(geo_cfg, text="Usuario GeoNames:", bg="white").grid(row=0, column=0, sticky="w")
        tk.Entry(geo_cfg, textvariable=self.geonames_username, width=22).grid(row=0, column=1, padx=4, sticky="w")
        tk.Label(geo_cfg, text="User-Agent/contacto:", bg="white").grid(row=0, column=2, sticky="w", padx=(8, 0))
        tk.Entry(geo_cfg, textvariable=self.geocoder_user_agent, width=40).grid(row=0, column=3, padx=4, sticky="we")
        tk.Button(geo_cfg, text="Aplicar", command=self.save_geocoder_settings).grid(row=0, column=4, padx=3)
        tk.Label(geo_cfg, text="Hilos:", bg="white").grid(row=0, column=5, padx=(8, 2))
        ttk.Spinbox(geo_cfg, from_=1, to=8, textvariable=self.max_workers, width=3).grid(row=0, column=6)
        tk.Button(geo_cfg, text="Ayuda", bg=GBIF_BLUE, fg="white", command=self.show_help).grid(row=0, column=7, padx=3)
        geo_cfg.columnconfigure(3, weight=1)
        tk.Checkbutton(opts, text="Invertir X,Y (Lat/Lon)", variable=self.swap_xy, bg="white").pack(side="left", padx=6)
        tk.Checkbutton(opts, text="Conservar columnas originales", variable=self.keep_original_cols, bg="white").pack(side="left", padx=6)
        tk.Checkbutton(opts, text="Generar footprintWKT", variable=self.generate_wkt, bg="white").pack(side="left", padx=6)

        mid = tk.Frame(root_pad, bg="white")
        mid.pack(fill="both", expand=False, pady=(0, 6))

        left_col = tk.Frame(mid, bg="white")
        left_col.pack(side="left", fill="both", expand=True, padx=(0, 6))

        coord_box = tk.LabelFrame(
            left_col, text="2. Columnas de coordenadas (1 col, 2 cols o DMS en varias columnas)",
            bg="white", fg=GBIF_GRAY, font=("Segoe UI", 10, "bold"), padx=8, pady=6
        )
        coord_box.pack(fill="x", pady=(0, 6))

        tk.Label(coord_box, text="Formato de entrada:", bg="white", font=("Segoe UI", 9, "bold")).grid(row=0, column=0, sticky="w")
        cb_mode = ttk.Combobox(coord_box, textvariable=self.coord_mode, values=COORD_MODES, width=42, state="readonly")
        cb_mode.grid(row=0, column=1, columnspan=3, sticky="w", padx=4, pady=(0, 4))
        cb_mode.bind("<<ComboboxSelected>>", self._on_coord_mode_change)

        self.coord_dynamic_frame = tk.Frame(coord_box, bg="white")
        self.coord_dynamic_frame.grid(row=1, column=0, columnspan=4, sticky="we")
        self._build_coord_fields()

        meta_row = tk.Frame(coord_box, bg="white")
        meta_row.grid(row=2, column=0, columnspan=4, sticky="we", pady=(4, 0))
        for idx, (lbl, var) in enumerate([
            ("ID:", self.col_id_sel),
            ("Huso UTM:", self.col_zone_sel),
            ("Precisión (m):", self.col_precision_sel),
            ("Datum fila:", self.col_datum_sel),
        ]):
            r, c = divmod(idx, 2)
            tk.Label(meta_row, text=lbl, bg="white").grid(row=r, column=c * 2, sticky="w", pady=1)
            cb = ttk.Combobox(meta_row, textvariable=var, width=22, state="readonly")
            cb.grid(row=r, column=c * 2 + 1, sticky="w", padx=(2, 10), pady=1)
            self.combos.append((cb, lbl != "ID:"))

        datum_box = tk.LabelFrame(
            left_col, text="3. Datum / SRS de origen (normalización a WGS84)",
            bg="white", fg=GBIF_GRAY, font=("Segoe UI", 10, "bold"), padx=8, pady=6
        )
        datum_box.pack(fill="x")
        dcb = ttk.Combobox(datum_box, textvariable=self.datum_sel, values=list(DATUM_CATALOG.keys()), width=48, state="readonly")
        dcb.pack(anchor="w", pady=(0, 4))
        dcb.bind("<<ComboboxSelected>>", self._update_datum_lbl)
        self.datum_lbl = tk.Label(
            datum_box, text="", bg="#F6F9F6", fg=GBIF_GRAY,
            font=("Segoe UI", 9), justify="left", wraplength=520, padx=6, pady=5
        )
        self.datum_lbl.pack(fill="x")
        self._update_datum_lbl()

        strat_box = tk.LabelFrame(
            mid, text="4. Búsqueda estratificada Darwin Core (de lo concreto a continent, incl. marinas)",
            bg="white", fg=GBIF_GRAY, font=("Segoe UI", 10, "bold"), padx=8, pady=6
        )
        strat_box.pack(side="left", fill="both", expand=True)

        assign_bar = tk.Frame(strat_box, bg="white")
        assign_bar.pack(fill="x", pady=(0, 4))
        tk.Label(assign_bar, text="Estrato DwC:", bg="white", fg=GBIF_BLUE, font=("Segoe UI", 9, "bold")).pack(side="left")
        cb_strat = ttk.Combobox(assign_bar, textvariable=self.strat_selected_term, values=STRATIFIED_SEARCH_KEYS, width=23, state="readonly")
        cb_strat.pack(side="left", padx=4)
        cb_strat.bind("<<ComboboxSelected>>", self._on_select_strat_term)

        tk.Label(assign_bar, text="Columna:", bg="white").pack(side="left")
        cb_scol = ttk.Combobox(assign_bar, textvariable=self.strat_assigned_col, width=22, state="readonly")
        cb_scol.pack(side="left", padx=4)
        cb_scol.bind("<<ComboboxSelected>>", self._on_assign_strat_col)
        self.combos.append((cb_scol, True))
        tk.Button(assign_bar, text="Quitar", bg="#666666", fg="white", command=self._clear_strat_term).pack(side="left", padx=4)

        strat_table_wrap = tk.Frame(strat_box, bg="white")
        strat_table_wrap.pack(fill="both", expand=True)
        self.strat_tree = ttk.Treeview(
            strat_table_wrap, columns=("orden", "termino", "columna"),
            show="headings", height=8, selectmode="browse"
        )
        self.strat_tree.heading("orden", text="Orden y criterio estratificado")
        self.strat_tree.heading("termino", text="Término DwC")
        self.strat_tree.heading("columna", text="Columna asignada")
        self.strat_tree.column("orden", width=310, stretch=False)
        self.strat_tree.column("termino", width=155, stretch=False)
        self.strat_tree.column("columna", width=165, stretch=False)

        s_vsb = ttk.Scrollbar(strat_table_wrap, orient="vertical", command=self.strat_tree.yview)
        s_hsb = ttk.Scrollbar(strat_table_wrap, orient="horizontal", command=self.strat_tree.xview)
        self.strat_tree.configure(yscrollcommand=s_vsb.set, xscrollcommand=s_hsb.set)
        self.strat_tree.grid(row=0, column=0, sticky="nsew")
        s_vsb.grid(row=0, column=1, sticky="ns")
        s_hsb.grid(row=1, column=0, sticky="ew")
        strat_table_wrap.rowconfigure(0, weight=1)
        strat_table_wrap.columnconfigure(0, weight=1)
        self.strat_tree.bind("<<TreeviewSelect>>", self._on_strat_tree_select)
        self._refresh_strat_tree()

        btns = tk.Frame(root_pad, bg="white")
        btns.pack(fill="x", pady=(2, 6))
        tk.Button(btns, text="Vista previa entrada", bg=GBIF_GRAY, fg="white", command=self.validate_and_preview).pack(side="left", padx=3)
        tk.Button(btns, text="Procesar y exportar TSV", bg=GBIF_GREEN, fg="white", font=("Segoe UI", 10, "bold"), command=self.process).pack(side="left", padx=3)
        self.btn_all = tk.Button(btns, text="Mapa Leaflet (Todos)", bg=GBIF_BLUE, fg="white", state="disabled", command=self.show_all_on_map)
        self.btn_all.pack(side="left", padx=(12, 3))
        self.btn_one = tk.Button(btns, text="Mapa Leaflet (Seleccionado)", bg="#2B7A78", fg="white", state="disabled", command=self.show_selected_on_map)
        self.btn_one.pack(side="left", padx=3)
        tk.Button(btns, text="Ajustar anchos de columna", bg="#555555", fg="white", command=self.auto_fit_tree_columns).pack(side="right", padx=3)

        view_box = tk.LabelFrame(
            root_pad, text="5. Visualización de datos (arrastra bordes de cabecera para redimensionar una columna sin alterar las demás)",
            bg="white", fg=GBIF_GRAY, font=("Segoe UI", 10, "bold"), padx=6, pady=6
        )
        view_box.pack(fill="both", expand=True)

        self.tree = ttk.Treeview(view_box, show="headings", selectmode="browse")
        self.vsb = ttk.Scrollbar(view_box, orient="vertical", command=self.tree.yview)
        self.hsb = ttk.Scrollbar(view_box, orient="horizontal", command=self.tree.xview)
        self.tree.configure(yscrollcommand=self.vsb.set, xscrollcommand=self.hsb.set)

        self.tree.grid(row=0, column=0, sticky="nsew")
        self.vsb.grid(row=0, column=1, sticky="ns")
        self.hsb.grid(row=1, column=0, sticky="ew")
        view_box.rowconfigure(0, weight=1)
        view_box.columnconfigure(0, weight=1)

        self.tree.bind("<Double-1>", lambda _e: self.show_selected_on_map())
        self.tree.bind("<ButtonRelease-1>", self._on_tree_button_release)

        self._refresh_combos()
        self._on_select_strat_term()

    def _build_coord_fields(self):
        for w in self.coord_dynamic_frame.winfo_children():
            w.destroy()
        self.combos = [(cb, allow) for (cb, allow) in self.combos if cb.winfo_exists()]

        mode = self.coord_mode.get()
        if mode == COORD_MODES[0]:
            tk.Label(self.coord_dynamic_frame, text="Columna única (Lat/Lon, UTM o MGRS):", bg="white").grid(row=0, column=0, sticky="w", pady=1)
            cb_x = ttk.Combobox(self.coord_dynamic_frame, textvariable=self.col_x_sel, width=32, state="readonly")
            cb_x.grid(row=0, column=1, sticky="w", padx=4, pady=1)
            self.combos.append((cb_x, False))
        elif mode == COORD_MODES[1]:
            tk.Label(self.coord_dynamic_frame, text="Columna Latitud / X / Este:", bg="white").grid(row=0, column=0, sticky="w", pady=1)
            cb_x = ttk.Combobox(self.coord_dynamic_frame, textvariable=self.col_x_sel, width=28, state="readonly")
            cb_x.grid(row=0, column=1, sticky="w", padx=4, pady=1)
            self.combos.append((cb_x, False))

            tk.Label(self.coord_dynamic_frame, text="Columna Longitud / Y / Norte:", bg="white").grid(row=1, column=0, sticky="w", pady=1)
            cb_y = ttk.Combobox(self.coord_dynamic_frame, textvariable=self.col_y_sel, width=28, state="readonly")
            cb_y.grid(row=1, column=1, sticky="w", padx=4, pady=1)
            self.combos.append((cb_y, True))
        else:
            dms_specs = [
                ("Lat Grados:", self.dms_lat_deg, 0, 0),
                ("Lat Minutos:", self.dms_lat_min, 0, 2),
                ("Lat Segundos:", self.dms_lat_sec, 1, 0),
                ("Lat Hemisferio:", self.dms_lat_hem, 1, 2),
                ("Lon Grados:", self.dms_lon_deg, 2, 0),
                ("Lon Minutos:", self.dms_lon_min, 2, 2),
                ("Lon Segundos:", self.dms_lon_sec, 3, 0),
                ("Lon Hemisferio:", self.dms_lon_hem, 3, 2),
            ]
            for lbl, var, r, c in dms_specs:
                tk.Label(self.coord_dynamic_frame, text=lbl, bg="white").grid(row=r, column=c, sticky="w", pady=1)
                cb = ttk.Combobox(self.coord_dynamic_frame, textvariable=var, width=18, state="readonly")
                cb.grid(row=r, column=c + 1, sticky="w", padx=(2, 8), pady=1)
                self.combos.append((cb, True))

        self._refresh_combos()

    def _on_coord_mode_change(self, _e=None):
        self._build_coord_fields()

    def _update_datum_lbl(self, _e=None):
        info = DATUM_CATALOG.get(self.datum_sel.get())
        if info and hasattr(self, "datum_lbl"):
            self.datum_lbl.config(text=info["explanation"])

    def _refresh_combos(self):
        alive = []
        for cb, allow_none in self.combos:
            if not cb.winfo_exists():
                continue
            alive.append((cb, allow_none))
            vals = ([NONE_OPTION] if allow_none else []) + self.column_choices
            cb["values"] = vals
            if cb.get() not in vals and vals:
                cb.set(vals[0])
        self.combos = alive

    def _refresh_strat_tree(self):
        if not hasattr(self, "strat_tree"):
            return
        for it in self.strat_tree.get_children():
            self.strat_tree.delete(it)
        for term in STRATIFIED_SEARCH_KEYS:
            desc = STRATIFIED_DESCRIPTIONS.get(term, term)
            col_val = self.dwc_col_vars[term].get()
            self.strat_tree.insert("", "end", iid=term, values=(desc, term, col_val))

    def _on_select_strat_term(self, _e=None):
        term = self.strat_selected_term.get()
        if term in self.dwc_col_vars:
            self.strat_assigned_col.set(self.dwc_col_vars[term].get())
            if hasattr(self, "strat_tree") and self.strat_tree.exists(term):
                self.strat_tree.selection_set(term)
                self.strat_tree.see(term)

    def _on_strat_tree_select(self, _e=None):
        sel = self.strat_tree.selection()
        if sel:
            term = sel[0]
            self.strat_selected_term.set(term)
            self.strat_assigned_col.set(self.dwc_col_vars[term].get())

    def _on_assign_strat_col(self, _e=None):
        term = self.strat_selected_term.get()
        if term in self.dwc_col_vars:
            self.dwc_col_vars[term].set(self.strat_assigned_col.get())
            self._refresh_strat_tree()

    def _clear_strat_term(self):
        term = self.strat_selected_term.get()
        if term in self.dwc_col_vars:
            self.dwc_col_vars[term].set(NONE_OPTION)
            self.strat_assigned_col.set(NONE_OPTION)
            self._refresh_strat_tree()

    def _extract_idx(self, sel_str, allow_none=False):
        s = (sel_str or "").strip()
        if allow_none and (not s or s == NONE_OPTION):
            return None
        m = re.match(r"^(\d+)", s)
        if not m:
            raise ValueError(f"Columna inválida: {s}")
        return int(m.group(1))

    def _set_combo_idx(self, var, idx_str, allow_none=False):
        if idx_str == "" and allow_none:
            var.set(NONE_OPTION)
            return
        for ch in self.column_choices:
            if ch.startswith(f"{idx_str}:"):
                var.set(ch)
                return

    def save_geocoder_settings(self):
        username = self.geonames_username.get().strip()
        agent = self.geocoder_user_agent.get().strip()
        if username:
            os.environ["GEONAMES_USERNAME"] = username
        else:
            os.environ.pop("GEONAMES_USERNAME", None)
        if agent:
            os.environ["GBIF_GEOCODER_USER_AGENT"] = agent
        else:
            os.environ.pop("GBIF_GEOCODER_USER_AGENT", None)
        messagebox.showinfo("Configuración", "Configuración aplicada durante esta ejecución. GeoNames utiliza nombre de usuario; la API de búsqueda no requiere contraseña.")

    def show_help(self):
        win = tk.Toplevel(self.root)
        win.title("Ayuda — Conversor Darwin Core / GBIF")
        win.geometry("900x720")
        frame = tk.Frame(win, padx=12, pady=10)
        frame.pack(fill="both", expand=True)
        text = tk.Text(frame, wrap="word", font=("Segoe UI", 10), padx=10, pady=8)
        scroll = ttk.Scrollbar(frame, orient="vertical", command=text.yview)
        text.configure(yscrollcommand=scroll.set)
        text.pack(side="left", fill="both", expand=True)
        scroll.pack(side="right", fill="y")
        help_text = """AYUDA DEL CONVERSOR DARWIN CORE / GBIF

1. QUÉ HACE Y CÓMO FUNCIONA
Lee una tabla de observaciones, convierte coordenadas a latitud/longitud WGS84 y genera un TSV con términos Darwin Core. También intenta georreferenciar registros a partir de topónimos y contexto administrativo. Detecta codificación y separador; interpreta coordenadas; transforma el datum cuando procede; y busca desde la localidad concreta hacia municipio, condado/comarca, provincia/estado, isla, masa de agua y geografía superior. Observaciones, altitud y profundidad no se usan como contexto administrativo.

2. FUENTES GEOGRÁFICAS Y CREDENCIALES
Puede consultar un CSV local normalizado, GeoNames (coordenadas puntuales), Getty TGN opcional (autoridad/punto) y Nominatim/OpenStreetMap (puntos y polígonos cuando están disponibles). La cobertura y disponibilidad dependen del proveedor y de la conexión. GeoNames necesita un nombre de usuario válido: introdúzcalo en el campo Usuario GeoNames y pulse Aplicar. La API de búsqueda de GeoNames utiliza usuario, no contraseña. Nominatim requiere un User-Agent identificable y contacto; respete su política de uso y evite geocodificación masiva indiscriminada.

3. CONDICIONES DEL DOCUMENTO DE ENTRADA
Se admiten archivos de texto tabulares CSV/TSV/TXT, una observación por fila. Separadores admitidos: coma, punto y coma, tabulador y barra vertical. Codificaciones detectables: UTF-8, UTF-8 BOM, Windows-1252 e ISO-8859-1. Puede indicar si existe cabecera. Mantenga un separador constante, filas con estructura regular y encabezados únicos. Revise la codificación detectada si aparecen caracteres incorrectos. Asigne correctamente las columnas de coordenadas, identificador y términos geográficos; los valores de coordenadas deben mantener un formato coherente por columna.

4. SIGNIFICADO DE LAS OPCIONES
Formato de coordenadas: una columna con par de coordenadas; dos columnas Latitud/Longitud; o varias columnas DMS (grados, minutos, segundos y hemisferio). ID: identificador estable del registro; se exporta en la columna occurrenceID_or_ID. Huso UTM: zona UTM si procede. Precisión (m): incertidumbre original expresada en metros. Datum fila: sistema de referencia por registro si está disponible. Datum/SRS de origen: sistema de referencia general del archivo cuando no se especifica por fila. Invertir X,Y: intercambia el orden de ejes; actívelo solo si el archivo lo requiere. Conservar columnas originales: incluye las columnas de entrada junto a las generadas. Generar footprintWKT: genera una geometría WKT circular a partir de coordenada e incertidumbre, o conserva el polígono geográfico obtenido. Estratos Darwin Core: asocie cada término a la columna que contiene ese dato; el orden de búsqueda va de lo local a lo amplio.

5. CONDICIONES Y SIGNIFICADO DEL DOCUMENTO DE SALIDA
El resultado es un TSV UTF-8 separado por tabuladores. Incluye los términos Darwin Core de georreferenciación y columnas auxiliares. Las coordenadas originales se conservan si existían; si faltan, se puede escribir el punto candidato o centroide disponible. centroidLatitude/centroidLongitude: centroide del polígono. georeferenceCandidateLatitude/Longitude: punto devuelto por el nomenclátor. georeferenceRadiusInMeters: distancia máxima aproximada del centroide a los vértices disponibles; describe extensión geométrica, no precisión de observación. gazetteerPolygonWKT: polígono candidato. gazetteerPolygonAreaM2: área aproximada. georeferenceMatchLevel/georeferenceMatchName: nivel y nombre coincidentes. coordinateUncertaintyInMeters: incertidumbre posicional asignada a las coordenadas de salida. Si se usa un centroide para un registro sin coordenadas originales, el radio del polígono puede emplearse como estimación de extensión; no equivale a una incertidumbre medida en campo.

6. VISTA PREVIA, PROCESAMIENTO Y LIMITACIONES
La vista previa presenta una muestra inicial, no todo el fichero. El procesamiento completo depende del número de registros, conectividad y límites de los servicios. Los topónimos pueden repetirse; si el contexto no desambigua, el programa evita seleccionar arbitrariamente. Un polígono puede representar un municipio o espacio geográfico más amplio que el lugar de observación. El nomenclátor IGN/CNIG debe normalizarse al esquema CSV indicado en README; esta versión no importa directamente MDB/GML. Revise resultados, incertidumbres y mapas antes de publicar en GBIF y conserve siempre el original.
"""
        text.insert("1.0", help_text)
        text.configure(state="disabled")

    def select_file(self):
        f = filedialog.askopenfilename(filetypes=[("CSV/TSV", "*.csv *.tsv *.txt"), ("Todos", "*.*")])
        if f:
            self.filepath.set(f)
            base, _ = os.path.splitext(f)
            self.output_path.set(f"{base}_DecimalCoord.tsv")
            self.run_autodetect()

    def select_output_file(self):
        f = filedialog.asksaveasfilename(defaultextension=".tsv", filetypes=[("TSV", "*.tsv")])
        if f:
            self.output_path.set(f)

    def run_autodetect(self):
        path = self.filepath.get().strip()
        if not path or not os.path.isfile(path):
            return
        try:
            info = detect_file_structure(path)
            self.encoding.set(info["encoding"])
            self.delimiter.set(info["delimiter"])
            self.has_header.set(info["has_header"])
            delim_label = "TAB" if info["delimiter"] == "\t" else repr(info["delimiter"])
            self.file_structure.set(
                f"Detectado: {info['encoding']} | separador {delim_label} | "
                f"{info['columns']} columnas | cabecera={'sí' if info['has_header'] else 'no'} | "
                f"filas consistentes={info['consistent_rows']:.0%}"
            )
        except Exception as exc:
            messagebox.showerror("Detección de archivo", str(exc))
            return
        with open(path, encoding=self.encoding.get(), newline="") as fh:
            rows = [r for _, r in zip(range(40), csv.reader(fh, delimiter=self.delimiter.get())) if any(c.strip() for c in r)]
        if not rows:
            return
        if self.has_header.get():
            self.headers = rows[0]
            self.column_choices = [f"{i}: {h.strip() or f'Col_{i}'}" for i, h in enumerate(self.headers)]
        else:
            self.headers = []
            self.column_choices = [f"{i}: Columna {i}" for i in range(len(rows[0]))]
        self._refresh_combos()

        norm_headers = [(i, re.sub(r"[^a-z0-9]", "", (h or "").lower())) for i, h in enumerate(self.headers)]
        dms_map = {
            "lat_deg": self.dms_lat_deg,
            "lat_min": self.dms_lat_min,
            "lat_sec": self.dms_lat_sec,
            "lat_hem": self.dms_lat_hem,
            "lon_deg": self.dms_lon_deg,
            "lon_min": self.dms_lon_min,
            "lon_sec": self.dms_lon_sec,
            "lon_hem": self.dms_lon_hem,
        }
        patterns = {
            "lat_deg": [r"lat.*deg", r"lat.*grad", r"^latdeg$"],
            "lat_min": [r"lat.*min"],
            "lat_sec": [r"lat.*sec", r"lat.*seg"],
            "lat_hem": [r"lat.*hem", r"lat.*ns", r"ns"],
            "lon_deg": [r"lon.*deg", r"lon.*grad", r"lng.*deg"],
            "lon_min": [r"lon.*min", r"lng.*min"],
            "lon_sec": [r"lon.*sec", r"lon.*seg", r"lng.*sec"],
            "lon_hem": [r"lon.*hem", r"lon.*ew", r"lng.*hem", r"ew"],
        }
        matched_dms = 0
        for key, var in dms_map.items():
            for idx, nh in norm_headers:
                if any(re.search(p, nh) for p in patterns[key]):
                    self._set_combo_idx(var, str(idx), allow_none=True)
                    matched_dms += 1
                    break
        if matched_dms >= 4:
            self.coord_mode.set(COORD_MODES[2])
            self._build_coord_fields()

        dwc_det = detect_dwc_columns_from_headers(self.headers)
        for term, idx_s in dwc_det.items():
            if term in self.dwc_col_vars:
                self._set_combo_idx(self.dwc_col_vars[term], idx_s, allow_none=True)
        if "decimalLatitude" in dwc_det and "decimalLongitude" in dwc_det:
            self._set_combo_idx(self.col_x_sel, dwc_det["decimalLatitude"], allow_none=False)
            self._set_combo_idx(self.col_y_sel, dwc_det["decimalLongitude"], allow_none=True)
        if "coordinateUncertaintyInMeters" in dwc_det:
            self._set_combo_idx(self.col_precision_sel, dwc_det["coordinateUncertaintyInMeters"], allow_none=True)
        if "geodeticDatum" in dwc_det:
            self._set_combo_idx(self.col_datum_sel, dwc_det["geodeticDatum"], allow_none=True)

        self._refresh_strat_tree()
        self._on_select_strat_term()
        self.validate_and_preview()

    def _populate_main_tree(self, headers_list, data_rows, records_map=None):
        self.tree_item_to_record.clear()
        ncols = len(headers_list)
        col_ids = [f"c{i}" for i in range(ncols)]
        self.tree["columns"] = col_ids

        for i, h in enumerate(headers_list):
            cid = f"c{i}"
            saved_w = self.column_widths.get(h, 165)
            self.tree.heading(cid, text=str(h))
            self.tree.column(cid, width=saved_w, minwidth=65, stretch=False)

        for it in self.tree.get_children():
            self.tree.delete(it)

        for r in data_rows:
            padded = list(r) + [""] * (ncols - len(r))
            item_id = self.tree.insert("", "end", values=padded)
            if records_map and item_id in records_map:
                self.tree_item_to_record[item_id] = records_map[item_id]

    def _on_tree_button_release(self, _e=None):
        cols = list(self.tree["columns"])
        for cid in cols:
            heading_txt = self.tree.heading(cid, "text")
            if heading_txt:
                self.column_widths[heading_txt] = self.tree.column(cid, "width")

    def auto_fit_tree_columns(self):
        cols = list(self.tree["columns"])
        for cid in cols:
            h_txt = self.tree.heading(cid, "text")
            max_chars = len(str(h_txt))
            for it in self.tree.get_children():
                vals = self.tree.item(it, "values")
                idx = int(cid[1:])
                if idx < len(vals):
                    max_chars = max(max_chars, len(str(vals[idx] or "")))
            w = max(80, min(460, max_chars * 8 + 24))
            self.tree.column(cid, width=w, stretch=False)
            if h_txt:
                self.column_widths[h_txt] = w

    def validate_and_preview(self):
        if self._preview_busy:
            return
        path = self.filepath.get().strip()
        if not path or not os.path.isfile(path):
            return
        encoding, delimiter, has_header = self.encoding.get(), self.delimiter.get(), self.has_header.get()
        self._preview_busy = True
        self._show_progress("Preparando vista previa…", "Leyendo una muestra de hasta 30 filas; normalmente tarda unos segundos.")
        result_queue = queue.Queue()

        def reader():
            try:
                with open(path, encoding=encoding, newline="") as fh:
                    rows = []
                    for _, row in zip(range(31), csv.reader(fh, delimiter=delimiter)):
                        if self._cancel_event.is_set():
                            result_queue.put((False, "Operación cancelada."))
                            return
                        rows.append(row)
                result_queue.put((True, rows))
            except Exception as exc:
                result_queue.put((False, str(exc)))

        threading.Thread(target=reader, daemon=True).start()
        def poll():
            try:
                ok, result = result_queue.get_nowait()
            except queue.Empty:
                self.root.after(100, poll)
                return
            self._close_progress()
            self._preview_busy = False
            if not ok:
                if result != "Operación cancelada.":
                    messagebox.showerror("Vista previa", result)
                return
            rows = result
            if not rows:
                messagebox.showwarning("Vista previa", "El archivo no contiene filas legibles.")
                return
            self.showing_converted = False
            ncols = max(len(r) for r in rows)
            hdrs = [f"{i}: {self.headers[i]}" if (has_header and i < len(self.headers)) else f"Col {i}" for i in range(ncols)]
            start = 1 if (has_header and len(rows) > 1) else 0
            self._populate_main_tree(hdrs, rows[start:])
        self.root.after(100, poll)

    def _show_progress(self, title, status="Calculando tiempo restante…"):
        self._close_progress()
        self.progress_win = tk.Toplevel(self.root)
        self.progress_win.title("Procesando")
        self.progress_win.transient(self.root)
        self.progress_win.resizable(False, False)
        self._cancel_event.clear()
        self.progress_win.protocol("WM_DELETE_WINDOW", self._request_cancel)
        tk.Label(self.progress_win, text=title, padx=18, pady=10).pack()
        self.progress_bar = ttk.Progressbar(self.progress_win, mode="indeterminate", length=360)
        self.progress_bar.pack(padx=18, pady=(0, 6))
        self.progress_status = tk.StringVar(value=status)
        tk.Label(self.progress_win, textvariable=self.progress_status, padx=12, pady=5).pack()
        tk.Button(self.progress_win, text="Cancelar", command=self._request_cancel).pack(pady=(0, 8))
        self.progress_bar.start(12)
        self.progress_win.update_idletasks()
        x = self.root.winfo_rootx() + (self.root.winfo_width() - self.progress_win.winfo_width()) // 2
        y = self.root.winfo_rooty() + (self.root.winfo_height() - self.progress_win.winfo_height()) // 2
        self.progress_win.geometry(f"+{x}+{y}")

    def _request_cancel(self):
        self._cancel_event.set()
        if getattr(self, "progress_status", None):
            self.progress_status.set("Cancelando…")

    def _close_progress(self):
        if getattr(self, "progress_win", None) and self.progress_win.winfo_exists():
            try:
                self.progress_bar.stop()
                self.progress_win.destroy()
            except tk.TclError:
                pass
        self.progress_win = None

    def process(self):
        path, out_path = self.filepath.get().strip(), self.output_path.get().strip()
        if not path or not out_path or not os.path.isfile(path):
            messagebox.showerror("Error", "Indica un archivo de entrada existente y una ruta de salida TSV.")
            return
        try: workers = max(1, min(8, int(self.max_workers.get())))
        except Exception: workers = 4
        cfg = {
            "encoding": self.encoding.get(), "delimiter": self.delimiter.get(), "header": self.has_header.get(),
            "keep": self.keep_original_cols.get(), "wkt": self.generate_wkt.get(), "swap": self.swap_xy.get(),
            "datum": self.datum_sel.get(), "mode": self.coord_mode.get(),
            "id": self._extract_idx(self.col_id_sel.get(), False),
            "x": self._extract_idx(self.col_x_sel.get(), False) if self.coord_mode.get()!=COORD_MODES[2] else None,
            "y": self._extract_idx(self.col_y_sel.get(), True) if self.coord_mode.get()==COORD_MODES[1] else None,
            "zone": self._extract_idx(self.col_zone_sel.get(), True),
            "prec": self._extract_idx(self.col_precision_sel.get(), True),
            "datum_idx": self._extract_idx(self.col_datum_sel.get(), True),
            "dwc": {k:self._extract_idx(v.get(), True) for k,v in self.dwc_col_vars.items()},
        }
        if cfg["mode"] == COORD_MODES[2]:
            cfg["dms"] = {"lat_deg":self._extract_idx(self.dms_lat_deg.get(),True),"lat_min":self._extract_idx(self.dms_lat_min.get(),True),"lat_sec":self._extract_idx(self.dms_lat_sec.get(),True),"lat_hem":self._extract_idx(self.dms_lat_hem.get(),True),"lon_deg":self._extract_idx(self.dms_lon_deg.get(),True),"lon_min":self._extract_idx(self.dms_lon_min.get(),True),"lon_sec":self._extract_idx(self.dms_lon_sec.get(),True),"lon_hem":self._extract_idx(self.dms_lon_hem.get(),True)}
        else: cfg["dms"] = None
        def cell(row, idx): return row[idx].strip() if idx is not None and idx < len(row) else ""

        self._show_progress("Georreferenciando registros en paralelo…", f"{workers} trabajadores · consultas Nominatim limitadas para respetar su política de uso")
        self.progress_bar.stop(); self.progress_bar.configure(mode="determinate", maximum=1, value=0)
        q=queue.Queue(); cancel=self._cancel_event
        def background():
            try:
                with open(path,encoding=cfg["encoding"],newline="") as fh:
                    rd=csv.reader(fh,delimiter=cfg["delimiter"]); raw_header=next(rd,None) if cfg["header"] else None; rows=list(rd)
                total=len(rows); q.put(("total",total))
                extra=DWC_OUTPUT_HEADERS+["centroidLatitude","centroidLongitude","georeferenceCandidateLatitude","georeferenceCandidateLongitude","georeferenceRadiusInMeters","gazetteerPolygonWKT","gazetteerPolygonAreaM2","georeferenceMatchLevel","georeferenceMatchName"]
                original_headers = list(raw_header) if raw_header else [f"columna_{i+1}" for i in range(max((len(r) for r in rows), default=0))]
                headers=(original_headers+extra) if cfg["keep"] else extra
                def one(pair):
                    i,row=pair
                    if cancel.is_set(): return None
                    di=cfg["dms"]
                    dms={"lat":(cell(row,di["lat_deg"]),cell(row,di["lat_min"]),cell(row,di["lat_sec"]),cell(row,di["lat_hem"])),"lon":(cell(row,di["lon_deg"]),cell(row,di["lon_min"]),cell(row,di["lon_sec"]),cell(row,di["lon_hem"]))} if di else None
                    conv=convert_record_coordinates(coord_x_val=cell(row,cfg["x"]),coord_y_val=cell(row,cfg["y"]),zone_val=cell(row,cfg["zone"]),precision_val=cell(row,cfg["prec"]),row_datum_val=cell(row,cfg["datum_idx"]),selected_datum_label=cfg["datum"],swap_xy=cfg["swap"],generate_wkt=cfg["wkt"],dms_split=dms)
                    dwc={k:cell(row,idx) for k,idx in cfg["dwc"].items()}
                    hier=resolve_dwc_hierarchy_and_uncertainty(dwc_fields=dwc,base_lat=conv["lat"],base_lon=conv["lon"],base_uncertainty=conv["uncertainty_m"],swap_xy=cfg["swap"])
                    olat,olon=conv["lat"],conv["lon"]; poly=hier.get("polygon") or []
                    clat=hier.get("lat") if poly else None; clon=hier.get("lon") if poly else None
                    nlat=hier.get("lat") if hier.get("sources") else None; nlon=hier.get("lon") if hier.get("sources") else None
                    unc_new=hier.get("uncertainty_m") if poly else None
                    outlat=olat if olat is not None else nlat; outlon=olon if olon is not None else nlon
                    outunc=conv["uncertainty_m"] if conv["uncertainty_m"] is not None else (unc_new if olat is None and olon is None else None)
                    if cfg["wkt"]:
                        if olat is not None and olon is not None and conv["uncertainty_m"]: conv["wkt"]=build_circle_wkt(olat,olon,conv["uncertainty_m"])
                        elif poly: conv["wkt"]=hier.get("polygon_wkt","")
                    dw=[cell(row,cfg["id"]),conv["verbatim"],f"{outlat:.6f}" if outlat is not None else "",f"{outlon:.6f}" if outlon is not None else "",conv["datum"],f"{outunc:g}" if outunc is not None else "",conv["wkt"],"1" if poly else "",hier.get("protocol",""),hier.get("sources",""),hier.get("remarks",""),conv.get("status",""),f"{clat:.6f}" if clat is not None else "",f"{clon:.6f}" if clon is not None else "",f"{nlat:.6f}" if nlat is not None else "",f"{nlon:.6f}" if nlon is not None else "",f"{unc_new:.2f}" if unc_new is not None else "",hier.get("polygon_wkt",""),hier.get("polygon_area_m2",""),hier.get("match_level",""),hier.get("match_name","" )]
                    outrow=(row+dw) if cfg["keep"] else dw
                    attrs={}
                    attrs={str(raw_header[j]) if raw_header and j<len(raw_header) else f"columna_{j+1}":v for j,v in enumerate(row)}
                    rec={"id":cell(row,cfg["id"]),"original_lat":olat,"original_lon":olon,"original_uncertainty_m":conv["uncertainty_m"],"new_lat":nlat,"new_lon":nlon,"new_uncertainty_m":unc_new,"lat":olat if olat is not None else nlat,"lon":olon if olon is not None else nlon,"uncertainty_m":outunc,"polygon":poly,"label_point":hier.get("label_point"),"protocol":hier.get("protocol",""),"sources":hier.get("sources",""),"match_level":hier.get("match_level",""),"match_name":hier.get("match_name",""),"attributes":attrs,"display_row":outrow}
                    return i,outrow,rec
                results=[None]*total; done=0; t0=time.monotonic()
                with ThreadPoolExecutor(max_workers=workers,thread_name_prefix="gbif-georef") as pool:
                    futures=[pool.submit(one,(i,r)) for i,r in enumerate(rows)]
                    for f in futures:
                        if cancel.is_set():
                            for pending in futures: pending.cancel()
                            break
                        item=f.result()
                        if item:
                            idx,orow,rec=item; results[idx]=(orow,rec)
                        done+=1
                        if done==1 or done%2==0 or done==total:
                            elapsed=max(time.monotonic()-t0,.001); rem=max(0,total-done)*elapsed/max(done,1)
                            q.put(("progress",done,total,rem))
                if cancel.is_set(): q.put(("cancelled",)); return
                pairs=[x for x in results if x is not None]; outrows=[x[0] for x in pairs]; records=[x[1] for x in pairs]
                with open(out_path,"w",encoding="utf-8",newline="") as fh:
                    wr=csv.writer(fh,delimiter="\t"); wr.writerow(headers); wr.writerows(outrows)
                q.put(("done",headers,outrows,records,out_path))
            except Exception as exc: q.put(("error",str(exc)))
        threading.Thread(target=background,daemon=True).start()
        def poll():
            try:
                while True:
                    msg=q.get_nowait(); typ=msg[0]
                    if typ=="total": self.progress_bar.configure(maximum=max(1,msg[1]),value=0); self.progress_status.set(f"0 / {msg[1]} registros · {workers} hilos")
                    elif typ=="progress":
                        _,done,total,rem=msg; self.progress_bar.configure(value=done); self.progress_status.set(f"{done} / {total} registros · tiempo restante aprox. {rem:.0f} s · {workers} hilos")
                    elif typ=="cancelled": self._close_progress(); messagebox.showinfo("Cancelado","Operación cancelada; no se ha exportado el resultado."); return
                    elif typ=="error": self._close_progress(); messagebox.showerror("Procesamiento",msg[1]); return
                    elif typ=="done":
                        _,heads,outrows,recs,saved=msg; self._close_progress(); self.converted_records=recs; self.showing_converted=True; self._populate_main_tree(heads,outrows)
                        for iid,rec in zip(self.tree.get_children(),recs): self.tree_item_to_record[iid]=rec
                        has=any(any(r.get(k) is not None for k in ("original_lat","new_lat")) for r in recs)
                        self.btn_all.config(state="normal" if has else "disabled"); self.btn_one.config(state="normal" if has else "disabled")
                        messagebox.showinfo("Listo",f"Exportado en:\n{saved}"); return
            except queue.Empty: pass
            if self.progress_win and self.progress_win.winfo_exists(): self.root.after(150,poll)
        self.root.after(150,poll)

    def show_selected_on_map(self):
        sel=self.tree.selection()
        if not sel: return
        rec=self.tree_item_to_record.get(sel[0])
        if rec and any(rec.get(k) is not None for k in ("original_lat","new_lat")):
            open_leaflet_popup([rec],title=f"Comparación de coordenadas · {rec.get('id') or 'sin ID'}")
        else:
            messagebox.showwarning("Sin coordenadas","Este registro no tiene coordenadas originales ni nuevas.")

    def show_all_on_map(self):
        valid=[r for r in self.converted_records if any(r.get(k) is not None for k in ("original_lat","new_lat"))]
        open_leaflet_popup(valid,title=f"Comparación de coordenadas · {len(valid)} registros")
