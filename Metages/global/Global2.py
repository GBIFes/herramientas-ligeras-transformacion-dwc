import tkinter as tk
from tkinter import ttk, messagebox, filedialog, scrolledtext
import urllib.request
import urllib.parse
import urllib.error
import webbrowser
import json
import threading

try:
    import requests
    HAS_REQUESTS = True
except ImportError:
    HAS_REQUESTS = False


DEFAULT_OPENALEX_API_KEY = "dAbiMlkh7ociITaZPAYzxc"

# Diccionario de atributos normalizados (estilo Darwin Core / extensiones de proyecto)
NORMALIZED_TERMS = {
    "institutionID": "Identificador o URI canónica de la institución",
    "institutionCode": "Código o siglas de la institución",
    "institutionName": "Nombre de la institución",
    "alternativeNames": "Nombres alternativos o alias",
    "institutionType": "Tipo de institución",
    "description": "Descripción institucional",
    "homepage": "Sitio web oficial",
    "municipality": "Localidad o municipio",
    "country": "País",
    "countryCode": "Código de país (ISO)",
    "decimalLatitude": "Latitud decimal",
    "decimalLongitude": "Longitud decimal",
    "rorID": "Identificador ROR",
    "wikidataID": "Identificador Wikidata (QID)",
    "grscicollID": "Identificador / UUID en GRSciColl / GBIF",
    "openalexID": "Identificador en OpenAlex",
    "associatedCollections": "Colecciones o conjuntos de datos asociados",
}

# Reglas de correspondencia por suministrador hacia términos normalizados
SOURCE_MAPPINGS = {
    "Wikidata": [
        {"path": "labels.<lang>.value", "target": "institutionName", "lang_mode": "key", "default_lang": "und"},
        {"path": "descriptions.<lang>.value", "target": "description", "lang_mode": "key", "default_lang": "und"},
        {"path": "aliases.<lang>[].value", "target": "alternativeNames", "lang_mode": "key", "default_lang": "und"},
        {"path": "id", "target": "wikidataID", "lang_mode": "fixed", "default_lang": "und"},
        {"path": "claims.P6782[0].mainsnak.datavalue.value", "target": "rorID", "lang_mode": "fixed", "default_lang": "und"},
        {"path": "claims.P856[0].mainsnak.datavalue.value", "target": "homepage", "lang_mode": "fixed", "default_lang": "und"},
        {"path": "claims.P625[0].mainsnak.datavalue.value.latitude", "target": "decimalLatitude", "lang_mode": "fixed", "default_lang": "und"},
        {"path": "claims.P625[0].mainsnak.datavalue.value.longitude", "target": "decimalLongitude", "lang_mode": "fixed", "default_lang": "und"},
    ],
    "ROR": [
        {"path": "names[].value", "target": "institutionName", "lang_from_item": "lang", "default_lang": "und"},
        {"path": "links[].value", "target": "homepage", "lang_mode": "fixed", "default_lang": "und"},
        {"path": "locations[0].geonames_details.name", "target": "municipality", "lang_mode": "fixed", "default_lang": "und"},
        {"path": "locations[0].geonames_details.country_name", "target": "country", "lang_mode": "fixed", "default_lang": "en"},
        {"path": "locations[0].geonames_details.country_code", "target": "countryCode", "lang_mode": "fixed", "default_lang": "und"},
        {"path": "locations[0].geonames_details.lat", "target": "decimalLatitude", "lang_mode": "fixed", "default_lang": "und"},
        {"path": "locations[0].geonames_details.lng", "target": "decimalLongitude", "lang_mode": "fixed", "default_lang": "und"},
        {"path": "id", "target": "rorID", "lang_mode": "fixed", "default_lang": "und"},
        {"path": "id", "target": "institutionID", "lang_mode": "fixed", "default_lang": "und"},
    ],
    "OpenAlex": [
        {"path": "display_name", "target": "institutionName", "lang_mode": "fixed", "default_lang": "und"},
        {"path": "acronym", "target": "institutionCode", "lang_mode": "fixed", "default_lang": "und"},
        {"path": "type", "target": "institutionType", "lang_mode": "fixed", "default_lang": "und"},
        {"path": "homepage_url", "target": "homepage", "lang_mode": "fixed", "default_lang": "und"},
        {"path": "country_code", "target": "countryCode", "lang_mode": "fixed", "default_lang": "und"},
        {"path": "geo.city", "target": "municipality", "lang_mode": "fixed", "default_lang": "und"},
        {"path": "geo.latitude", "target": "decimalLatitude", "lang_mode": "fixed", "default_lang": "und"},
        {"path": "geo.longitude", "target": "decimalLongitude", "lang_mode": "fixed", "default_lang": "und"},
        {"path": "ror", "target": "rorID", "lang_mode": "fixed", "default_lang": "und"},
        {"path": "ids.wikidata", "target": "wikidataID", "lang_mode": "fixed", "default_lang": "und"},
        {"path": "id", "target": "openalexID", "lang_mode": "fixed", "default_lang": "und"},
    ],
    "GBIF": [
        {"path": "name", "target": "institutionName", "lang_mode": "fixed", "default_lang": "und"},
        {"path": "code", "target": "institutionCode", "lang_mode": "fixed", "default_lang": "und"},
        {"path": "description", "target": "description", "lang_mode": "fixed", "default_lang": "und"},
        {"path": "homepage", "target": "homepage", "lang_mode": "fixed", "default_lang": "und"},
        {"path": "address.city", "target": "municipality", "lang_mode": "fixed", "default_lang": "und"},
        {"path": "address.country", "target": "countryCode", "lang_mode": "fixed", "default_lang": "und"},
        {"path": "key", "target": "grscicollID", "lang_mode": "fixed", "default_lang": "und"},
        {"path": "key", "target": "institutionID", "lang_mode": "fixed", "default_lang": "und"},
    ],
    "OBIS": [
        {"path": "name", "target": "institutionName", "lang_mode": "fixed", "default_lang": "und"},
        {"path": "url", "target": "homepage", "lang_mode": "fixed", "default_lang": "und"},
        {"path": "country", "target": "country", "lang_mode": "fixed", "default_lang": "en"},
        {"path": "id", "target": "institutionID", "lang_mode": "fixed", "default_lang": "und"},
    ],
}


class WikimediaSeedAggregatorApp:
    def __init__(self, root):
        self.root = root
        self.root.title("Compilador Multi-Fuente desde Wikidata (Semilla Institucional)")
        self.root.geometry("1360x850")
        self.root.minsize(1040, 660)

        self.wikidata_api = "https://www.wikidata.org/w/api.php"
        self.ror_api = "https://api.ror.org/v2/organizations"
        self.openalex_api = "https://api.openalex.org/institutions"
        self.gbif_api = "https://api.gbif.org/v1/grscicoll/institution"
        self.obis_api = "https://api.obis.org/v3/institute"

        self.cancel_requested = False
        self.raw_by_source = {}
        self.normalized_rows = []
        self.visible_rows = []

        self.setup_ui()

    def setup_ui(self):
        style = ttk.Style()
        style.theme_use("clam")

        # --- PANEL SUPERIOR: SEMILLA WIKIDATA Y FUENTES ---
        top_frame = ttk.LabelFrame(
            self.root,
            text="1. Búsqueda Inicial en Wikidata (Semilla) y Fuentes a Compilar",
            padding=10
        )
        top_frame.pack(fill=tk.X, padx=10, pady=5)

        ttk.Label(top_frame, text="Institución o QID en Wikidata:").grid(row=0, column=0, sticky=tk.W, pady=3)
        self.entry_seed = ttk.Entry(top_frame, width=36)
        self.entry_seed.insert(0, "Q1794858")
        self.entry_seed.grid(row=0, column=1, sticky=tk.EW, padx=5, pady=3)

        ttk.Label(top_frame, text="Idioma etiquetas:").grid(row=0, column=2, sticky=tk.W, pady=3, padx=(10, 0))
        self.combo_lang = ttk.Combobox(top_frame, values=["es", "en", "fr", "de", "pt"], width=8)
        self.combo_lang.set("es")
        self.combo_lang.grid(row=0, column=3, sticky=tk.W, padx=5, pady=3)

        ttk.Label(top_frame, text="OpenAlex API Key:").grid(row=0, column=4, sticky=tk.W, pady=3, padx=(10, 0))
        self.entry_oa_key = ttk.Entry(top_frame, width=26)
        self.entry_oa_key.insert(0, DEFAULT_OPENALEX_API_KEY)
        self.entry_oa_key.grid(row=0, column=5, sticky=tk.EW, padx=5, pady=3)

        # Selección de suministradores
        sources_frame = ttk.Frame(top_frame)
        sources_frame.grid(row=1, column=0, columnspan=6, sticky=tk.EW, pady=(8, 0))
        ttk.Label(sources_frame, text="Suministradores:").pack(side=tk.LEFT, padx=(0, 10))

        self.source_vars = {}
        for src in ["Wikidata", "ROR", "OpenAlex", "GBIF", "OBIS", "LifeWatch", "DiSSCo"]:
            var = tk.BooleanVar(value=True)
            self.source_vars[src] = var
            ttk.Checkbutton(sources_frame, text=src, variable=var).pack(side=tk.LEFT, padx=(0, 12))

        # Filtros sobre la tabla normalizada
        filter_frame = ttk.Frame(top_frame)
        filter_frame.grid(row=2, column=0, columnspan=6, sticky=tk.EW, pady=(8, 0))

        ttk.Label(filter_frame, text="Filtrar suministrador:").pack(side=tk.LEFT)
        self.combo_filter_src = ttk.Combobox(
            filter_frame,
            values=["Todos", "Wikidata", "ROR", "OpenAlex", "GBIF", "OBIS", "LifeWatch", "DiSSCo"],
            state="readonly",
            width=14
        )
        self.combo_filter_src.set("Todos")
        self.combo_filter_src.pack(side=tk.LEFT, padx=(5, 15))
        self.combo_filter_src.bind("<<ComboboxSelected>>", lambda e: self.refresh_normalized_table())

        ttk.Label(filter_frame, text="Atributo normalizado:").pack(side=tk.LEFT)
        self.combo_filter_attr = ttk.Combobox(
            filter_frame,
            values=["Todos"] + list(NORMALIZED_TERMS.keys()),
            state="readonly",
            width=22
        )
        self.combo_filter_attr.set("Todos")
        self.combo_filter_attr.pack(side=tk.LEFT, padx=(5, 15))
        self.combo_filter_attr.bind("<<ComboboxSelected>>", lambda e: self.refresh_normalized_table())

        ttk.Label(filter_frame, text="Texto rápido:").pack(side=tk.LEFT)
        self.entry_quick_filter = ttk.Entry(filter_frame, width=26)
        self.entry_quick_filter.pack(side=tk.LEFT, padx=5)
        self.entry_quick_filter.bind("<KeyRelease>", lambda e: self.refresh_normalized_table())

        # Botones de acción
        btn_frame = ttk.Frame(top_frame)
        btn_frame.grid(row=3, column=0, columnspan=6, sticky=tk.E, pady=(10, 0))

        self.btn_mapping_info = ttk.Button(
            btn_frame,
            text="Ver Diccionario Normalizado",
            command=self.show_mapping_dialog
        )
        self.btn_mapping_info.pack(side=tk.LEFT, padx=5)

        self.btn_open_uri = ttk.Button(
            btn_frame,
            text="Abrir URI en Navegador",
            command=self.open_selected_uri,
            state=tk.DISABLED
        )
        self.btn_open_uri.pack(side=tk.LEFT, padx=5)

        self.btn_stop = ttk.Button(
            btn_frame,
            text="Detener Consulta",
            command=self.stop_compilation,
            state=tk.DISABLED
        )
        self.btn_stop.pack(side=tk.LEFT, padx=5)

        self.btn_export = ttk.Button(
            btn_frame,
            text="Exportar Compilación JSON",
            command=self.export_json,
            state=tk.DISABLED
        )
        self.btn_export.pack(side=tk.LEFT, padx=5)

        self.btn_run = ttk.Button(
            btn_frame,
            text="Compilar desde Wikidata",
            command=self.start_compilation
        )
        self.btn_run.pack(side=tk.LEFT, padx=5)

        top_frame.columnconfigure(1, weight=1)
        top_frame.columnconfigure(5, weight=1)

        # --- PANEL CENTRAL: TABLA NORMALIZADA + DETALLE / RAW ---
        paned = ttk.PanedWindow(self.root, orient=tk.VERTICAL)
        paned.pack(fill=tk.BOTH, expand=True, padx=10, pady=5)

        table_frame = ttk.LabelFrame(
            paned,
            text="2. Tabla Normalizada de Atributos (Doble clic en URI para abrir en navegador)",
            padding=5
        )
        paned.add(table_frame, weight=3)

        cols = (
            "suministrador",
            "atributo_origen",
            "atributo_normalizado",
            "literal",
            "lengua",
            "uri_dato"
        )
        self.tree = ttk.Treeview(table_frame, columns=cols, show="headings", selectmode="browse")
        self.tree.heading("suministrador", text="Suministrador")
        self.tree.heading("atributo_origen", text="Atributo en origen")
        self.tree.heading("atributo_normalizado", text="Atributo normalizado")
        self.tree.heading("literal", text="Literal / Contenido")
        self.tree.heading("lengua", text="Lengua")
        self.tree.heading("uri_dato", text="URI del dato (enlace)")

        self.tree.column("suministrador", width=110)
        self.tree.column("atributo_origen", width=220)
        self.tree.column("atributo_normalizado", width=180)
        self.tree.column("literal", width=330)
        self.tree.column("lengua", width=75)
        self.tree.column("uri_dato", width=360)

        self.tree.tag_configure("navigable_uri", foreground="#1a5fb4")

        sy = ttk.Scrollbar(table_frame, orient=tk.VERTICAL, command=self.tree.yview)
        sx = ttk.Scrollbar(table_frame, orient=tk.HORIZONTAL, command=self.tree.xview)
        self.tree.configure(yscroll=sy.set, xscrollcommand=sx.set)

        self.tree.grid(row=0, column=0, sticky=tk.NSEW)
        sy.grid(row=0, column=1, sticky=tk.NS)
        sx.grid(row=1, column=0, sticky=tk.EW)
        table_frame.rowconfigure(0, weight=1)
        table_frame.columnconfigure(0, weight=1)

        self.tree.bind("<<TreeviewSelect>>", self.on_select_row)
        self.tree.bind("<Double-1>", self.on_double_click_row)
        self.tree.bind("<Motion>", self.on_tree_motion)

        bottom_frame = ttk.LabelFrame(paned, text="3. JSON Crudo del Suministrador Seleccionado", padding=5)
        paned.add(bottom_frame, weight=2)

        self.txt_raw = scrolledtext.ScrolledText(bottom_frame, wrap=tk.NONE, font=("Consolas", 10))
        self.txt_raw.pack(fill=tk.BOTH, expand=True)

        # --- BARRA DE ESTADO ---
        self.status_var = tk.StringVar(
            value="Listo. Introduce un QID (ej. Q1794858) o nombre de institución en Wikidata y pulsa Compilar."
        )
        status_bar = ttk.Label(self.root, textvariable=self.status_var, relief=tk.SUNKEN, anchor=tk.W, padding=(5, 2))
        status_bar.pack(fill=tk.X, side=tk.BOTTOM)

        self.entry_seed.bind("<Return>", lambda e: self.start_compilation())
        self.entry_quick_filter.bind("<Return>", lambda e: self.refresh_normalized_table())

    def _is_http_uri(self, uri):
        return isinstance(uri, str) and uri.strip().startswith(("http://", "https://"))

    def on_tree_motion(self, event):
        col = self.tree.identify_column(event.x)
        row_id = self.tree.identify_row(event.y)
        # Columna #6 corresponde a 'uri_dato'
        if col == "#6" and row_id:
            values = self.tree.item(row_id, "values")
            uri = values[5] if len(values) > 5 else ""
            if self._is_http_uri(uri):
                self.tree.configure(cursor="hand2")
                return
        self.tree.configure(cursor="")

    def on_double_click_row(self, event):
        row_id = self.tree.identify_row(event.y)
        if not row_id:
            return
        values = self.tree.item(row_id, "values")
        uri = values[5] if len(values) > 5 else ""
        if self._is_http_uri(uri):
            webbrowser.open(uri.strip())
            self.status_var.set(f"Abriendo en navegador: {uri.strip()}")

    def show_mapping_dialog(self):
        win = tk.Toplevel(self.root)
        win.title("Diccionario de Atributos Normalizados y Correspondencias")
        win.geometry("820x580")
        win.transient(self.root)

        frame = ttk.Frame(win, padding=12)
        frame.pack(fill=tk.BOTH, expand=True)

        txt = scrolledtext.ScrolledText(frame, wrap=tk.WORD, font=("Consolas", 9))
        txt.pack(fill=tk.BOTH, expand=True)

        lines = ["=== ATRIBUTOS NORMALIZADOS ===\n"]
        for k, desc in NORMALIZED_TERMS.items():
            lines.append(f"  {k:<22} -> {desc}\n")

        lines.append("\n=== CORRESPONDENCIAS POR SUMINISTRADOR ===\n")
        lines.append(json.dumps(SOURCE_MAPPINGS, indent=2, ensure_ascii=False))

        txt.insert("1.0", "".join(lines))
        txt.configure(state=tk.DISABLED)

        ttk.Button(frame, text="Cerrar", command=win.destroy).pack(anchor=tk.E, pady=(8, 0))

    def open_selected_uri(self):
        selected = self.tree.selection()
        if not selected:
            return
        idx = int(selected[0])
        row = self.visible_rows[idx]
        uri = str(row.get("uri_dato") or "").strip()
        if self._is_http_uri(uri):
            webbrowser.open(uri)
            self.status_var.set(f"Abriendo en navegador: {uri}")
        else:
            messagebox.showinfo("URI no navegable", f"Valor de URI: {uri or '(vacío)'}")

    def fetch_json(self, url):
        headers = {
            "Accept": "application/json",
            "User-Agent": "Wikimedia-Seed-Aggregator/1.1 (https://gbif.es/)"
        }
        if HAS_REQUESTS:
            resp = requests.get(url, headers=headers, timeout=25)
            if not resp.ok:
                raise RuntimeError(f"HTTP {resp.status_code} en {url}: {resp.text[:300]}")
            return resp.json()
        req = urllib.request.Request(url, headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=25) as resp:
                return json.loads(resp.read().decode("utf-8", errors="replace"))
        except urllib.error.HTTPError as e:
            detail = e.read().decode("utf-8", errors="replace")[:300]
            raise RuntimeError(f"HTTP {e.code} en {url}: {detail}") from e

    def reset_ui(self, status_text=None):
        def _apply():
            self.btn_run.config(state=tk.NORMAL)
            self.btn_stop.config(state=tk.DISABLED)
            if self.normalized_rows:
                self.btn_export.config(state=tk.NORMAL)
            self.cancel_requested = False
            if status_text:
                self.status_var.set(status_text)
            self.root.update_idletasks()
        self.root.after(0, _apply)

    def update_status(self, text):
        def _set():
            self.status_var.set(text)
            self.root.update_idletasks()
        self.root.after(0, _set)

    def stop_compilation(self):
        self.cancel_requested = True
        self.btn_stop.config(state=tk.DISABLED)
        self.btn_run.config(state=tk.NORMAL)
        self.update_status("Deteniendo compilación...")

    def start_compilation(self):
        seed = self.entry_seed.get().strip()
        if not seed:
            messagebox.showerror("Dato requerido", "Introduce un QID (ej. Q1794858) o nombre en Wikidata.")
            return

        self.cancel_requested = False
        self.raw_by_source = {}
        self.normalized_rows = []
        self.visible_rows = []

        self.btn_run.config(state=tk.DISABLED)
        self.btn_stop.config(state=tk.NORMAL)
        self.btn_export.config(state=tk.DISABLED)
        self.btn_open_uri.config(state=tk.DISABLED)
        self.tree.delete(*self.tree.get_children())
        self.txt_raw.delete("1.0", tk.END)
        self.status_var.set("Iniciando búsqueda semilla en Wikidata...")
        self.root.update_idletasks()

        threading.Thread(target=self.execute_compilation, args=(seed,), daemon=True).start()

    def _resolve_wikidata_seed(self, seed_input, lang):
        """Resuelve un QID directo o busca en Wikidata y devuelve (qid, entity_dict, uri)."""
        candidate_qid = seed_input.strip().upper()
        if candidate_qid.startswith("Q") and candidate_qid[1:].isdigit():
            qid = candidate_qid
        else:
            params = {
                "action": "wbsearchentities",
                "search": seed_input,
                "language": lang,
                "uselang": lang,
                "limit": "1",
                "format": "json"
            }
            search_url = f"{self.wikidata_api}?{urllib.parse.urlencode(params)}"
            sdata = self.fetch_json(search_url)
            hits = sdata.get("search") or []
            if not hits:
                raise RuntimeError(f"No se encontraron entidades en Wikidata para '{seed_input}'.")
            qid = hits[0]["id"]

        entity_url = f"https://www.wikidata.org/wiki/Special:EntityData/{qid}.json"
        edata = self.fetch_json(entity_url)
        entities = (edata or {}).get("entities") or {}
        entity_obj = entities.get(qid)
        if not isinstance(entity_obj, dict):
            raise RuntimeError(f"No se pudo cargar la entidad completa {qid} desde Wikidata.")
        return qid, entity_obj, entity_url

    def _extract_claim_string_values(self, entity_obj, prop_id):
        claims = entity_obj.get("claims") if isinstance(entity_obj, dict) else {}
        if not isinstance(claims, dict):
            return []
        out = []
        for stmt in claims.get(prop_id) or []:
            mainsnak = stmt.get("mainsnak") if isinstance(stmt, dict) else {}
            dv = mainsnak.get("datavalue") if isinstance(mainsnak, dict) else {}
            val = dv.get("value") if isinstance(dv, dict) else None
            if val is not None and not isinstance(val, dict):
                out.append(str(val))
        return out

    def _add_row(self, suministrador, attr_origen, attr_norm, literal, lengua, uri_dato):
        if literal is None:
            return
        lit_str = str(literal).strip()
        if not lit_str:
            return
        self.normalized_rows.append({
            "suministrador": suministrador,
            "atributo_origen": attr_origen,
            "atributo_normalizado": attr_norm,
            "literal": lit_str,
            "lengua": (lengua or "und").strip() or "und",
            "uri_dato": uri_dato or ""
        })

    def _map_wikidata_entity(self, qid, entity_obj, uri_dato, preferred_lang):
        langs_to_check = list(dict.fromkeys([x for x in [preferred_lang, "en"] if x]))

        labels = entity_obj.get("labels") if isinstance(entity_obj.get("labels"), dict) else {}
        for lcode in langs_to_check:
            lobj = labels.get(lcode)
            if isinstance(lobj, dict) and lobj.get("value"):
                self._add_row("Wikidata", f"labels.{lcode}.value", "institutionName", lobj["value"], lcode, uri_dato)

        descs = entity_obj.get("descriptions") if isinstance(entity_obj.get("descriptions"), dict) else {}
        for lcode in langs_to_check:
            dobj = descs.get(lcode)
            if isinstance(dobj, dict) and dobj.get("value"):
                self._add_row("Wikidata", f"descriptions.{lcode}.value", "description", dobj["value"], lcode, uri_dato)

        aliases = entity_obj.get("aliases") if isinstance(entity_obj.get("aliases"), dict) else {}
        for lcode in langs_to_check:
            alist = aliases.get(lcode)
            if isinstance(alist, list):
                for idx, aobj in enumerate(alist):
                    if isinstance(aobj, dict) and aobj.get("value"):
                        self._add_row(
                            "Wikidata",
                            f"aliases.{lcode}[{idx}].value",
                            "alternativeNames",
                            aobj["value"],
                            lcode,
                            uri_dato
                        )

        self._add_row("Wikidata", "id", "wikidataID", qid, "und", uri_dato)

        for ror_code in self._extract_claim_string_values(entity_obj, "P6782"):
            ror_uri = ror_code if ror_code.startswith("http") else f"https://ror.org/{ror_code}"
            self._add_row("Wikidata", "claims.P6782.value", "rorID", ror_uri, "und", uri_dato)

        for web_url in self._extract_claim_string_values(entity_obj, "P856"):
            self._add_row("Wikidata", "claims.P856.value", "homepage", web_url, "und", uri_dato)

        claims = entity_obj.get("claims") if isinstance(entity_obj.get("claims"), dict) else {}
        for idx, stmt in enumerate(claims.get("P625") or []):
            mainsnak = stmt.get("mainsnak") if isinstance(stmt, dict) else {}
            dv = mainsnak.get("datavalue") if isinstance(mainsnak, dict) else {}
            gval = dv.get("value") if isinstance(dv, dict) else None
            if isinstance(gval, dict):
                if "latitude" in gval:
                    self._add_row(
                        "Wikidata",
                        f"claims.P625[{idx}].latitude",
                        "decimalLatitude",
                        gval["latitude"],
                        "und",
                        uri_dato
                    )
                if "longitude" in gval:
                    self._add_row(
                        "Wikidata",
                        f"claims.P625[{idx}].longitude",
                        "decimalLongitude",
                        gval["longitude"],
                        "und",
                        uri_dato
                    )

    def _map_ror_record(self, ror_obj, uri_dato):
        if not isinstance(ror_obj, dict):
            return
        for idx, nitem in enumerate(ror_obj.get("names") or []):
            if isinstance(nitem, dict) and nitem.get("value"):
                lang = nitem.get("lang") or "und"
                self._add_row("ROR", f"names[{idx}].value", "institutionName", nitem["value"], lang, uri_dato)

        for idx, litem in enumerate(ror_obj.get("links") or []):
            if isinstance(litem, dict) and litem.get("value"):
                self._add_row("ROR", f"links[{idx}].value", "homepage", litem["value"], "und", uri_dato)

        locs = ror_obj.get("locations") or []
        if locs and isinstance(locs[0], dict):
            gdetails = locs[0].get("geonames_details") or {}
            if isinstance(gdetails, dict):
                if gdetails.get("name"):
                    self._add_row("ROR", "locations[0].geonames_details.name", "municipality", gdetails["name"], "und", uri_dato)
                if gdetails.get("country_name"):
                    self._add_row("ROR", "locations[0].geonames_details.country_name", "country", gdetails["country_name"], "en", uri_dato)
                if gdetails.get("country_code"):
                    self._add_row("ROR", "locations[0].geonames_details.country_code", "countryCode", gdetails["country_code"], "und", uri_dato)
                if gdetails.get("lat") is not None:
                    self._add_row("ROR", "locations[0].geonames_details.lat", "decimalLatitude", gdetails["lat"], "und", uri_dato)
                if gdetails.get("lng") is not None:
                    self._add_row("ROR", "locations[0].geonames_details.lng", "decimalLongitude", gdetails["lng"], "und", uri_dato)

        if ror_obj.get("id"):
            self._add_row("ROR", "id", "rorID", ror_obj["id"], "und", uri_dato)
            self._add_row("ROR", "id", "institutionID", ror_obj["id"], "und", uri_dato)

    def _map_openalex_record(self, oa_obj, uri_dato):
        if not isinstance(oa_obj, dict):
            return
        if oa_obj.get("display_name"):
            self._add_row("OpenAlex", "display_name", "institutionName", oa_obj["display_name"], "und", uri_dato)
        if oa_obj.get("acronym"):
            self._add_row("OpenAlex", "acronym", "institutionCode", oa_obj["acronym"], "und", uri_dato)
        if oa_obj.get("type"):
            self._add_row("OpenAlex", "type", "institutionType", oa_obj["type"], "und", uri_dato)
        if oa_obj.get("homepage_url"):
            self._add_row("OpenAlex", "homepage_url", "homepage", oa_obj["homepage_url"], "und", uri_dato)
        if oa_obj.get("country_code"):
            self._add_row("OpenAlex", "country_code", "countryCode", oa_obj["country_code"], "und", uri_dato)
        if oa_obj.get("ror"):
            self._add_row("OpenAlex", "ror", "rorID", oa_obj["ror"], "und", uri_dato)
        ids = oa_obj.get("ids") if isinstance(oa_obj.get("ids"), dict) else {}
        if ids.get("wikidata"):
            self._add_row("OpenAlex", "ids.wikidata", "wikidataID", ids["wikidata"], "und", uri_dato)
        if oa_obj.get("id"):
            self._add_row("OpenAlex", "id", "openalexID", oa_obj["id"], "und", uri_dato)

        geo = oa_obj.get("geo") if isinstance(oa_obj.get("geo"), dict) else {}
        if geo.get("city"):
            self._add_row("OpenAlex", "geo.city", "municipality", geo["city"], "und", uri_dato)
        if geo.get("latitude") is not None:
            self._add_row("OpenAlex", "geo.latitude", "decimalLatitude", geo["latitude"], "und", uri_dato)
        if geo.get("longitude") is not None:
            self._add_row("OpenAlex", "geo.longitude", "decimalLongitude", geo["longitude"], "und", uri_dato)

    def _map_gbif_record(self, gbif_obj, uri_dato):
        if not isinstance(gbif_obj, dict):
            return
        if gbif_obj.get("name"):
            self._add_row("GBIF", "name", "institutionName", gbif_obj["name"], "und", uri_dato)
        if gbif_obj.get("code"):
            self._add_row("GBIF", "code", "institutionCode", gbif_obj["code"], "und", uri_dato)
        if gbif_obj.get("description"):
            self._add_row("GBIF", "description", "description", gbif_obj["description"], "und", uri_dato)
        if gbif_obj.get("homepage"):
            self._add_row("GBIF", "homepage", "homepage", gbif_obj["homepage"], "und", uri_dato)
        if gbif_obj.get("key"):
            self._add_row("GBIF", "key", "grscicollID", gbif_obj["key"], "und", uri_dato)
            self._add_row("GBIF", "key", "institutionID", gbif_obj["key"], "und", uri_dato)

        addr = gbif_obj.get("address") if isinstance(gbif_obj.get("address"), dict) else {}
        if addr.get("city"):
            self._add_row("GBIF", "address.city", "municipality", addr["city"], "und", uri_dato)
        if addr.get("country"):
            self._add_row("GBIF", "address.country", "countryCode", addr["country"], "und", uri_dato)

    def _map_obis_record(self, obis_obj, uri_dato):
        if not isinstance(obis_obj, dict):
            return
        if obis_obj.get("name"):
            self._add_row("OBIS", "name", "institutionName", obis_obj["name"], "und", uri_dato)
        if obis_obj.get("url"):
            self._add_row("OBIS", "url", "homepage", obis_obj["url"], "und", uri_dato)
        if obis_obj.get("country"):
            self._add_row("OBIS", "country", "country", obis_obj["country"], "en", uri_dato)
        if obis_obj.get("id") is not None:
            self._add_row("OBIS", "id", "institutionID", obis_obj["id"], "und", uri_dato)

    def execute_compilation(self, seed_input):
        lang = self.combo_lang.get().strip() or "es"
        oa_key = self.entry_oa_key.get().strip()

        try:
            self.update_status("1/6 Consultando entidad semilla en Wikidata...")
            qid, wd_entity, wd_uri = self._resolve_wikidata_seed(seed_input, lang)
            if self.cancel_requested:
                self.reset_ui("Compilación detenida.")
                return

            self.raw_by_source["Wikidata"] = wd_entity
            if self.source_vars["Wikidata"].get():
                self._map_wikidata_entity(qid, wd_entity, wd_uri, lang)

            ror_codes = self._extract_claim_string_values(wd_entity, "P6782")
            ror_id_clean = ror_codes[0].split("/")[-1] if ror_codes else ""
            ror_uri_pivot = f"https://ror.org/{ror_id_clean}" if ror_id_clean else ""

            labels = wd_entity.get("labels") if isinstance(wd_entity.get("labels"), dict) else {}
            seed_name = (
                ((labels.get(lang) or {}).get("value"))
                or ((labels.get("en") or {}).get("value"))
                or seed_input
            )

            # 2. ROR
            if not self.cancel_requested and self.source_vars["ROR"].get():
                self.update_status("2/6 Consultando ROR...")
                try:
                    if ror_id_clean:
                        ror_url = f"{self.ror_api}/{urllib.parse.quote(ror_id_clean)}"
                        ror_data = self.fetch_json(ror_url)
                    else:
                        ror_url = f"{self.ror_api}?query={urllib.parse.quote(seed_name)}"
                        resp = self.fetch_json(ror_url)
                        items = resp.get("items") or []
                        ror_data = items[0] if items else None
                    if ror_data:
                        self.raw_by_source["ROR"] = ror_data
                        self._map_ror_record(ror_data, ror_url)
                except Exception as e:
                    self.raw_by_source["ROR"] = {"error": str(e)}

            # 3. OpenAlex
            if not self.cancel_requested and self.source_vars["OpenAlex"].get():
                self.update_status("3/6 Consultando OpenAlex...")
                try:
                    oa_params = {}
                    if oa_key:
                        oa_params["api_key"] = oa_key
                    if ror_uri_pivot:
                        oa_params["filter"] = f"ror:{ror_uri_pivot}"
                    else:
                        oa_params["search"] = seed_name
                    oa_url = f"{self.openalex_api}?{urllib.parse.urlencode(oa_params)}"
                    oa_resp = self.fetch_json(oa_url)
                    results = oa_resp.get("results") or []
                    if results:
                        oa_item = results[0]
                        self.raw_by_source["OpenAlex"] = oa_item
                        self._map_openalex_record(oa_item, oa_item.get("id") or oa_url)
                except Exception as e:
                    self.raw_by_source["OpenAlex"] = {"error": str(e)}

            # 4. GBIF / GRSciColl
            if not self.cancel_requested and self.source_vars["GBIF"].get():
                self.update_status("4/6 Consultando GBIF / GRSciColl...")
                try:
                    gbif_q = ror_uri_pivot or seed_name
                    gbif_url = f"{self.gbif_api}?q={urllib.parse.quote(gbif_q)}&limit=5"
                    gbif_resp = self.fetch_json(gbif_url)
                    results = gbif_resp.get("results") or []
                    if results:
                        gbif_item = results[0]
                        self.raw_by_source["GBIF"] = gbif_item
                        item_uri = f"{self.gbif_api}/{gbif_item.get('key')}" if gbif_item.get("key") else gbif_url
                        self._map_gbif_record(gbif_item, item_uri)
                except Exception as e:
                    self.raw_by_source["GBIF"] = {"error": str(e)}

            # 5. OBIS
            if not self.cancel_requested and self.source_vars["OBIS"].get():
                self.update_status("5/6 Consultando OBIS...")
                try:
                    obis_url = f"{self.obis_api}?q={urllib.parse.quote(seed_name)}"
                    obis_resp = self.fetch_json(obis_url)
                    results = obis_resp.get("results") if isinstance(obis_resp, dict) else (obis_resp or [])
                    if isinstance(results, list) and results:
                        obis_item = results[0]
                        self.raw_by_source["OBIS"] = obis_item
                        self._map_obis_record(obis_item, obis_url)
                except Exception as e:
                    self.raw_by_source["OBIS"] = {"error": str(e)}

            # 6. LifeWatch y DiSSCo
            for extra_src in ("LifeWatch", "DiSSCo"):
                if not self.cancel_requested and self.source_vars[extra_src].get():
                    self.update_status(f"6/6 Verificando fuente {extra_src}...")
                    self.raw_by_source[extra_src] = {
                        "seed_qid": qid,
                        "seed_name": seed_name,
                        "note": f"Conector {extra_src} pendiente de endpoint institucional específico en este despliegue."
                    }

            if self.cancel_requested:
                self.reset_ui("Compilación detenida por el usuario.")
                return

            self.root.after(0, self._finish_ui, qid, seed_name)

        except Exception as e:
            self.root.after(0, self._handle_error, str(e))

    def _finish_ui(self, qid, seed_name):
        self.refresh_normalized_table()
        self.reset_ui(
            f"Compilado desde Wikidata ({qid} — {seed_name}): "
            f"{len(self.normalized_rows)} filas normalizadas en {len(self.raw_by_source)} fuentes."
        )

    def _handle_error(self, msg):
        self.reset_ui("Error durante la compilación.")
        messagebox.showerror("Error de compilación", msg)

    def refresh_normalized_table(self):
        self.tree.delete(*self.tree.get_children())
        self.visible_rows = []

        f_src = self.combo_filter_src.get()
        f_attr = self.combo_filter_attr.get()
        q_text = self.entry_quick_filter.get().strip().lower()

        for row in self.normalized_rows:
            if f_src != "Todos" and row["suministrador"] != f_src:
                continue
            if f_attr != "Todos" and row["atributo_normalizado"] != f_attr:
                continue
            haystack = " ".join(str(row.get(k, "")) for k in row).lower()
            if q_text and q_text not in haystack:
                continue

            iid = str(len(self.visible_rows))
            self.visible_rows.append(row)
            uri_val = row["uri_dato"]
            tags = ("navigable_uri",) if self._is_http_uri(uri_val) else ()
            self.tree.insert(
                "",
                tk.END,
                iid=iid,
                values=(
                    row["suministrador"],
                    row["atributo_origen"],
                    row["atributo_normalizado"],
                    row["literal"],
                    row["lengua"],
                    uri_val
                ),
                tags=tags
            )

        if self.visible_rows:
            self.tree.selection_set("0")
            self.on_select_row(None)
        else:
            self.txt_raw.delete("1.0", tk.END)
            self.btn_open_uri.config(state=tk.DISABLED)

    def on_select_row(self, event):
        selected = self.tree.selection()
        if not selected:
            return
        idx = int(selected[0])
        row = self.visible_rows[idx]
        src = row["suministrador"]
        raw_obj = self.raw_by_source.get(src, {})

        self.txt_raw.delete("1.0", tk.END)
        self.txt_raw.insert("1.0", json.dumps(raw_obj, indent=4, ensure_ascii=False))

        uri = str(row.get("uri_dato") or "").strip()
        self.btn_open_uri.config(state=tk.NORMAL if self._is_http_uri(uri) else tk.DISABLED)

    def export_json(self):
        if not self.normalized_rows and not self.raw_by_source:
            return
        path = filedialog.asksaveasfilename(
            defaultextension=".json",
            filetypes=[("Archivos JSON", "*.json"), ("Todos los archivos", "*.*")],
            initialfile="compilacion_institucion_wikidata.json"
        )
        if path:
            payload = {
                "seed_input": self.entry_seed.get().strip(),
                "total_filas_normalizadas": len(self.normalized_rows),
                "tabla_normalizada": self.normalized_rows,
                "json_por_suministrador": self.raw_by_source
            }
            with open(path, "w", encoding="utf-8") as f:
                json.dump(payload, f, indent=4, ensure_ascii=False)
            messagebox.showinfo("Exportación completada", f"Guardado en:\n{path}")


if __name__ == "__main__":
    root = tk.Tk()
    app = WikimediaSeedAggregatorApp(root)
    root.mainloop()