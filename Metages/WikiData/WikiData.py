import tkinter as tk
from tkinter import ttk, messagebox, filedialog, scrolledtext
import urllib.request
import urllib.parse
import urllib.error
import json
import threading

try:
    import requests
    HAS_REQUESTS = True
except ImportError:
    HAS_REQUESTS = False


class WikidataActorsClientApp:
    def __init__(self, root):
        self.root = root
        self.root.title("Cliente API Wikidata - Instituciones, Personas y Publicadores")
        self.root.geometry("1300x830")
        self.root.minsize(1000, 650)

        self.api_url = "https://www.wikidata.org/w/api.php"
        self.sparql_url = "https://query.wikidata.org/sparql"
        self.raw_records = []
        self.extracted_rows = []
        self.is_downloading_all = False
        self.cancel_requested = False

        self.setup_ui()

    def setup_ui(self):
        style = ttk.Style()
        style.theme_use("clam")

        # --- PANEL SUPERIOR: PARÁMETROS DE CONSULTA ---
        search_frame = ttk.LabelFrame(
            self.root,
            text="Parámetros de Consulta Wikidata (Instituciones / Personas / Publicadores)",
            padding=10
        )
        search_frame.pack(fill=tk.X, padx=10, pady=5)

        # Fila 0: Modo/Acción, Búsqueda (search) e Idioma (language)
        ttk.Label(search_frame, text="Modo consulta:").grid(row=0, column=0, sticky=tk.W, pady=3)
        self.combo_mode = ttk.Combobox(
            search_frame,
            values=["wbsearchentities", "wbgetentities", "sparql"],
            state="readonly",
            width=18
        )
        self.combo_mode.set("wbsearchentities")
        self.combo_mode.grid(row=0, column=1, sticky=tk.EW, padx=5, pady=3)

        ttk.Label(search_frame, text="Texto / QIDs (search o ids):").grid(
            row=0, column=2, sticky=tk.W, pady=3, padx=(10, 0)
        )
        self.entry_query = ttk.Entry(search_frame, width=28)
        self.entry_query.grid(row=0, column=3, sticky=tk.EW, padx=5, pady=3)

        ttk.Label(search_frame, text="Idioma (language):").grid(
            row=0, column=4, sticky=tk.W, pady=3, padx=(10, 0)
        )
        self.combo_lang = ttk.Combobox(
            search_frame,
            values=["es", "en", "fr", "de", "pt", "it"],
            width=10
        )
        self.combo_lang.set("es")
        self.combo_lang.grid(row=0, column=5, sticky=tk.EW, padx=5, pady=3)

        # Fila 1: Enfoque de vista y Filtro rápido local
        ttk.Label(search_frame, text="Enfocar vista en:").grid(row=1, column=0, sticky=tk.W, pady=3)
        self.combo_focus = ttk.Combobox(
            search_frame,
            values=[
                "Todos (Institución + Persona + Publicador)",
                "Solo Instituciones",
                "Solo Personas",
                "Solo Publicadores"
            ],
            state="readonly",
            width=32
        )
        self.combo_focus.set("Todos (Institución + Persona + Publicador)")
        self.combo_focus.grid(row=1, column=1, sticky=tk.EW, padx=5, pady=3)
        self.combo_focus.bind("<<ComboboxSelected>>", lambda e: self.refresh_extracted_view())

        ttk.Label(search_frame, text="Filtro texto rápido (local):").grid(
            row=1, column=2, sticky=tk.W, pady=3, padx=(10, 0)
        )
        self.entry_text_filter = ttk.Entry(search_frame, width=28)
        self.entry_text_filter.grid(row=1, column=3, columnspan=3, sticky=tk.EW, padx=5, pady=3)
        self.entry_text_filter.bind("<KeyRelease>", lambda e: self.refresh_extracted_view())

        # Fila 2: Cualquier argumento adicional (clave=valor)
        ttk.Label(search_frame, text="Otros argumentos (clave=valor):").grid(
            row=2, column=0, sticky=tk.W, pady=3
        )
        self.entry_extra_args = ttk.Entry(search_frame)
        self.entry_extra_args.grid(row=2, column=1, columnspan=5, sticky=tk.EW, padx=5, pady=3)

        # Fila 3: Límite por lote, Enriquecimiento y Descarga automática
        options_frame = ttk.Frame(search_frame)
        options_frame.grid(row=3, column=0, columnspan=6, sticky=tk.EW, pady=(8, 0))

        ttk.Label(options_frame, text="Límite por lote (limit, máx. 50):").pack(side=tk.LEFT)
        self.spin_limit = ttk.Spinbox(options_frame, from_=1, to=50, width=5)
        self.spin_limit.set(20)
        self.spin_limit.pack(side=tk.LEFT, padx=(5, 15))

        self.var_resolve_labels = tk.BooleanVar(value=True)
        ttk.Checkbutton(
            options_frame,
            text="Resolver etiquetas de propiedades/QIDs en wbgetentities",
            variable=self.var_resolve_labels
        ).pack(side=tk.LEFT, padx=(0, 15))

        self.var_fetch_all = tk.BooleanVar(value=False)
        ttk.Checkbutton(
            options_frame,
            text="Descargar TODAS las páginas automáticamente (search-continue)",
            variable=self.var_fetch_all
        ).pack(side=tk.LEFT)

        # Fila 4: Botones de acción
        btn_frame = ttk.Frame(search_frame)
        btn_frame.grid(row=4, column=0, columnspan=6, sticky=tk.E, pady=(10, 0))

        self.btn_help = ttk.Button(btn_frame, text="Ayuda de Búsqueda", command=self.show_search_help)
        self.btn_help.pack(side=tk.LEFT, padx=5)

        self.btn_clear = ttk.Button(btn_frame, text="Limpiar Campos", command=self.clear_fields)
        self.btn_clear.pack(side=tk.LEFT, padx=5)

        self.btn_stop = ttk.Button(btn_frame, text="Detener Consulta", command=self.stop_download, state=tk.DISABLED)
        self.btn_stop.pack(side=tk.LEFT, padx=5)

        self.btn_full_entity = ttk.Button(
            btn_frame,
            text="Cargar Ficha Completa (QID)",
            command=self.load_selected_full_entity,
            state=tk.DISABLED
        )
        self.btn_full_entity.pack(side=tk.LEFT, padx=5)

        self.btn_export = ttk.Button(btn_frame, text="Exportar JSON Completo", command=self.export_json, state=tk.DISABLED)
        self.btn_export.pack(side=tk.LEFT, padx=5)

        self.btn_search = ttk.Button(btn_frame, text="Consultar Wikidata", command=self.start_search)
        self.btn_search.pack(side=tk.LEFT, padx=5)

        search_frame.columnconfigure(1, weight=1)
        search_frame.columnconfigure(3, weight=1)
        search_frame.columnconfigure(5, weight=1)

        # --- PANEL CENTRAL: ENTIDADES DETECTADAS + VISOR CON PESTAÑAS ---
        paned = ttk.PanedWindow(self.root, orient=tk.HORIZONTAL)
        paned.pack(fill=tk.BOTH, expand=True, padx=10, pady=5)

        left_frame = ttk.LabelFrame(paned, text="Instituciones, Personas y Publicadores", padding=5)
        paned.add(left_frame, weight=1)

        columns = ("rol", "nombre", "identificador", "origen")
        self.tree = ttk.Treeview(left_frame, columns=columns, show="headings", selectmode="browse")
        self.tree.heading("rol", text="Categoría")
        self.tree.heading("nombre", text="Nombre / Entidad")
        self.tree.heading("identificador", text="QID / Descripción")
        self.tree.heading("origen", text="Modo / Campo")

        self.tree.column("rol", width=110)
        self.tree.column("nombre", width=230)
        self.tree.column("identificador", width=165)
        self.tree.column("origen", width=135)

        scroll_tree_y = ttk.Scrollbar(left_frame, orient=tk.VERTICAL, command=self.tree.yview)
        self.tree.configure(yscroll=scroll_tree_y.set)

        self.tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        scroll_tree_y.pack(side=tk.RIGHT, fill=tk.Y)

        self.tree.bind("<<TreeviewSelect>>", self.on_select_item)

        right_frame = ttk.LabelFrame(paned, text="Detalle del Registro Seleccionado", padding=5)
        paned.add(right_frame, weight=2)

        self.notebook = ttk.Notebook(right_frame)
        self.notebook.pack(fill=tk.BOTH, expand=True)

        self.tab_db = ttk.Frame(self.notebook, padding=5)
        self.notebook.add(self.tab_db, text="Registro (Vista Base de Datos)")
        self.setup_db_record_tab(self.tab_db)

        self.tab_json = ttk.Frame(self.notebook, padding=5)
        self.notebook.add(self.tab_json, text="JSON Completo (Raw)")
        self.setup_json_tab(self.tab_json)

        # --- BARRA DE ESTADO ---
        self.status_var = tk.StringVar(value="Listo. Configura tu consulta a Wikidata o abre 'Ayuda de Búsqueda'.")
        status_bar = ttk.Label(self.root, textvariable=self.status_var, relief=tk.SUNKEN, anchor=tk.W, padding=(5, 2))
        status_bar.pack(fill=tk.X, side=tk.BOTTOM)

        for entry in [self.entry_query, self.entry_text_filter, self.entry_extra_args]:
            entry.bind("<Return>", lambda event: self.start_search())

    def setup_db_record_tab(self, parent):
        top_bar = ttk.Frame(parent)
        top_bar.pack(fill=tk.X, pady=(0, 5))

        self.lbl_record_header = ttk.Label(
            top_bar,
            text="Sin selección",
            font=("Segoe UI", 10, "bold")
        )
        self.lbl_record_header.pack(side=tk.LEFT)

        self.btn_copy_field = ttk.Button(top_bar, text="Copiar Valor Seleccionado", command=self.copy_selected_db_value)
        self.btn_copy_field.pack(side=tk.RIGHT)

        grid_container = ttk.Frame(parent)
        grid_container.pack(fill=tk.BOTH, expand=True)
        grid_container.rowconfigure(0, weight=1)
        grid_container.columnconfigure(0, weight=1)

        db_cols = ("section", "field", "value", "extra")
        self.db_tree = ttk.Treeview(grid_container, columns=db_cols, show="headings", selectmode="browse")
        self.db_tree.heading("section", text="Entidad / Sección")
        self.db_tree.heading("field", text="Campo / Atributo")
        self.db_tree.heading("value", text="Valor")
        self.db_tree.heading("extra", text="Metadatos / Tipo")

        self.db_tree.column("section", width=155, anchor=tk.W)
        self.db_tree.column("field", width=190, anchor=tk.W)
        self.db_tree.column("value", width=300, anchor=tk.W)
        self.db_tree.column("extra", width=170, anchor=tk.W)

        gy = ttk.Scrollbar(grid_container, orient=tk.VERTICAL, command=self.db_tree.yview)
        gx = ttk.Scrollbar(grid_container, orient=tk.HORIZONTAL, command=self.db_tree.xview)
        self.db_tree.configure(yscroll=gy.set, xscrollcommand=gx.set)

        self.db_tree.grid(row=0, column=0, sticky=tk.NSEW)
        gy.grid(row=0, column=1, sticky=tk.NS)
        gx.grid(row=1, column=0, sticky=tk.EW)

    def setup_json_tab(self, parent):
        self.txt_json = scrolledtext.ScrolledText(parent, wrap=tk.NONE, font=("Consolas", 10))
        self.txt_json.pack(fill=tk.BOTH, expand=True)

        scrollbar_x = ttk.Scrollbar(parent, orient=tk.HORIZONTAL, command=self.txt_json.xview)
        self.txt_json.configure(xscrollcommand=scrollbar_x.set)
        scrollbar_x.pack(fill=tk.X)

    def show_search_help(self):
        help_win = tk.Toplevel(self.root)
        help_win.title("Ayuda: Cómo consultar Wikidata")
        help_win.geometry("860x660")
        help_win.minsize(680, 480)
        help_win.transient(self.root)

        container = ttk.Frame(help_win, padding=12)
        container.pack(fill=tk.BOTH, expand=True)

        ttk.Label(
            container,
            text="Guía de Consulta — Wikidata API y SPARQL",
            font=("Segoe UI", 12, "bold")
        ).pack(anchor=tk.W, pady=(0, 8))

        txt_help = scrolledtext.ScrolledText(container, wrap=tk.WORD, font=("Segoe UI", 10), padx=10, pady=10)
        txt_help.pack(fill=tk.BOTH, expand=True)

        help_content = (
            "1. CÓMO SE CONSULTA WIKIDATA\n"
            "   • Paso 1 — Elige el 'Modo consulta':\n"
            "     - wbsearchentities: Busca entidades por nombre o texto para localizar su QID.\n"
            "       Devuelve un resumen rápido; luego puedes pulsar 'Cargar Ficha Completa (QID)'\n"
            "       para traer labels, descriptions, aliases, claims y sitelinks.\n"
            "     - wbgetentities: Recupera directamente la ficha completa de uno o varios QIDs\n"
            "       (ej. Q1794858 o Q597460|Q156314).\n"
            "     - sparql: Ejecuta una consulta SPARQL para filtrar por tipo, país, etc.\n"
            "   • Paso 2 — Escribe en 'Texto / QIDs' el nombre, QID(s) o consulta SPARQL.\n"
            "   • Paso 3 — Ajusta 'Idioma' y, si hace falta, 'Otros argumentos (clave=valor)'.\n"
            "   • Paso 4 — Pulsa 'Consultar Wikidata' (o 'Detener Consulta' para cancelar).\n\n"
            "2. CÓMO SE ESCRIBEN LOS ARGUMENTOS (clave=valor)\n"
            "   • Escribe pares clave=valor separados por coma (,) o punto y coma (;).\n"
            "   • Evita espacios alrededor del '=': usa clave=valor.\n"
            "   • Ejemplo: type=item, uselang=es, props=labels|descriptions|claims|sitelinks\n\n"
            "3. CLAVES POSIBLES Y EJEMPLOS POR MODO\n"
            "   [En wbsearchentities]\n"
            "   • search=...        -> search=Real Jardín Botánico\n"
            "   • language=...      -> language=es\n"
            "   • uselang=...       -> uselang=es\n"
            "   • type=...          -> type=item   (item o property)\n"
            "   • limit=...         -> limit=25    (máximo 50)\n"
            "   • strictlanguage=.. -> strictlanguage=false\n\n"
            "   [En wbgetentities]\n"
            "   • ids=...           -> ids=Q1794858|Q597460\n"
            "   • languages=...     -> languages=es|en\n"
            "   • props=...         -> props=labels|descriptions|aliases|claims|sitelinks\n\n"
            "   [En sparql]\n"
            "   • query=...         -> query=SELECT ?item ?itemLabel WHERE { ?item wdt:P31 wd:Q31855 . SERVICE wikibase:label { bd:serviceParam wikibase:language \"es,en\". } } LIMIT 20\n"
            "   • format=...        -> format=json"
        )

        txt_help.insert("1.0", help_content)
        txt_help.configure(state=tk.DISABLED)

        ttk.Button(container, text="Cerrar", command=help_win.destroy).pack(anchor=tk.E, pady=(10, 0))

    def copy_selected_db_value(self):
        selected = self.db_tree.selection()
        if not selected:
            return
        values = self.db_tree.item(selected[0], "values")
        if len(values) >= 3:
            val_to_copy = str(values[2])
            self.root.clipboard_clear()
            self.root.clipboard_append(val_to_copy)
            self.status_var.set(f"Copiado al portapapeles: {val_to_copy[:90]}")

    def parse_extra_args(self, raw_extra):
        extra_params = {}
        raw = raw_extra.strip()
        if not raw:
            return extra_params

        tokens = [t.strip() for t in raw.replace(";", ",").split(",") if t.strip()]
        for token in tokens:
            if "=" in token:
                key, val = token.split("=", 1)
                key = key.strip()
                val = val.strip()
                if key:
                    extra_params[key] = val
            else:
                raise ValueError(f"Argumento inválido '{token}'. Usa el formato clave=valor.")
        return extra_params

    def build_request_url(self, mode, limit_val, cont_val=None):
        query_text = self.entry_query.get().strip()
        lang = self.combo_lang.get().strip() or "es"
        params = self.parse_extra_args(self.entry_extra_args.get())

        if mode == "sparql":
            sparql_query = params.pop("query", query_text)
            if not sparql_query:
                raise ValueError("Introduce una consulta SPARQL en 'Texto / QIDs' o como query=...")
            params["query"] = sparql_query
            params["format"] = "json"
            return f"{self.sparql_url}?{urllib.parse.urlencode(params)}"

        params["action"] = mode
        params["format"] = "json"

        if mode == "wbsearchentities":
            if not query_text and "search" not in params:
                raise ValueError("Introduce un texto de búsqueda en 'Texto / QIDs' para wbsearchentities.")
            if query_text:
                params["search"] = query_text
            params.setdefault("language", lang)
            params.setdefault("uselang", lang)
            params["limit"] = str(limit_val)
            if cont_val is not None:
                params["continue"] = str(cont_val)
        elif mode == "wbgetentities":
            raw_ids = query_text or params.get("ids", "")
            if not raw_ids:
                raise ValueError("Introduce uno o más QIDs (ej. Q1794858|Q597460) en 'Texto / QIDs'.")
            params["ids"] = raw_ids.replace(",", "|").replace(" ", "")
            params.setdefault("languages", f"{lang}|en")

        return f"{self.api_url}?{urllib.parse.urlencode(params)}"

    def fetch_url(self, url):
        headers = {
            "Accept": "application/json",
            "User-Agent": "Python-Wikidata-Actors-Client/1.1 (https://www.wikidata.org/)"
        }
        if HAS_REQUESTS:
            response = requests.get(url, headers=headers, timeout=30)
            if not response.ok:
                detail = response.text[:500].strip()
                raise RuntimeError(f"HTTP {response.status_code} en {url}\nDetalle servidor: {detail}")
            return response.json()
        else:
            req = urllib.request.Request(url, headers=headers)
            try:
                with urllib.request.urlopen(req, timeout=30) as resp:
                    return json.loads(resp.read().decode("utf-8"))
            except urllib.error.HTTPError as e:
                detail = e.read().decode("utf-8", errors="replace")[:500].strip()
                raise RuntimeError(f"HTTP {e.code} en {url}\nDetalle servidor: {detail}") from e

    def reset_controls_ui(self, status_text=None):
        def _apply():
            self.btn_search.config(state=tk.NORMAL)
            self.btn_stop.config(text="Detener Consulta", state=tk.DISABLED)
            if self.raw_records:
                self.btn_export.config(state=tk.NORMAL)
            self.is_downloading_all = False
            self.cancel_requested = False
            if status_text:
                self.status_var.set(status_text)
            self.root.update_idletasks()
        self.root.after(0, _apply)

    def start_search(self):
        mode = self.combo_mode.get().strip()
        try:
            self.parse_extra_args(self.entry_extra_args.get())
            limit_val = int(self.spin_limit.get())
            if limit_val <= 0 or limit_val > 50:
                raise ValueError("El límite debe estar entre 1 y 50.")
            self.build_request_url(mode, limit_val, None)
        except Exception as e:
            messagebox.showerror("Parámetros inválidos", str(e))
            return

        self.cancel_requested = False
        self.is_downloading_all = bool(self.var_fetch_all.get() and mode == "wbsearchentities")

        self.btn_search.config(state=tk.DISABLED)
        self.btn_stop.config(text="Detener Consulta", state=tk.NORMAL)
        self.btn_full_entity.config(state=tk.DISABLED)
        self.btn_export.config(state=tk.DISABLED)
        self.tree.delete(*self.tree.get_children())
        self.db_tree.delete(*self.db_tree.get_children())
        self.lbl_record_header.config(text="Cargando...")
        self.txt_json.delete("1.0", tk.END)
        self.raw_records = []
        self.extracted_rows = []
        self.status_var.set("Iniciando consulta a Wikidata...")
        self.root.update_idletasks()

        thread = threading.Thread(target=self.execute_search, args=(mode, limit_val), daemon=True)
        thread.start()

    def enrich_wikidata_entity(self, entity_obj, lang="es"):
        """Añade '_resolved_labels' con nombres legibles para propiedades P... y entidades Q..."""
        if not isinstance(entity_obj, dict):
            return entity_obj

        claims = entity_obj.get("claims")
        if not isinstance(claims, dict) or not claims:
            return entity_obj

        ids_to_lookup = set(claims.keys())
        for prop_list in claims.values():
            if not isinstance(prop_list, list):
                continue
            for stmt in prop_list:
                mainsnak = stmt.get("mainsnak") if isinstance(stmt, dict) else {}
                datavalue = mainsnak.get("datavalue") if isinstance(mainsnak, dict) else {}
                val = datavalue.get("value") if isinstance(datavalue, dict) else None
                if isinstance(val, dict) and val.get("id"):
                    ids_to_lookup.add(str(val["id"]))

        resolved_map = {}
        id_list = sorted(ids_to_lookup)
        for i in range(0, len(id_list), 50):
            if self.cancel_requested:
                break
            chunk = "|".join(id_list[i:i + 50])
            params = {
                "action": "wbgetentities",
                "ids": chunk,
                "props": "labels",
                "languages": f"{lang}|en",
                "format": "json"
            }
            url = f"{self.api_url}?{urllib.parse.urlencode(params)}"
            self.update_status(f"Resolviendo etiquetas de propiedades/QIDs ({min(i + 50, len(id_list))}/{len(id_list)})...")
            data = self.fetch_url(url)
            entities = data.get("entities") if isinstance(data, dict) else {}
            if isinstance(entities, dict):
                for eid, edata in entities.items():
                    labels = edata.get("labels") if isinstance(edata, dict) else {}
                    lbl_entry = (labels or {}).get(lang) or (labels or {}).get("en")
                    if isinstance(lbl_entry, dict) and lbl_entry.get("value"):
                        resolved_map[eid] = lbl_entry["value"]

        enriched = dict(entity_obj)
        enriched["_resolved_labels"] = resolved_map
        return enriched

    def execute_search(self, mode, limit_val):
        try:
            cont_val = None
            fetch_all = self.var_fetch_all.get() and mode == "wbsearchentities"
            lang = self.combo_lang.get().strip() or "es"

            while not self.cancel_requested:
                url = self.build_request_url(mode, limit_val, cont_val=cont_val)
                self.update_status(f"Consultando: {url}")

                payload = self.fetch_url(url)
                if self.cancel_requested:
                    self.reset_controls_ui("Consulta detenida por el usuario.")
                    return

                if isinstance(payload, dict) and "error" in payload:
                    err_info = payload["error"]
                    msg = err_info.get("info") if isinstance(err_info, dict) else str(err_info)
                    raise RuntimeError(f"Error devuelto por Wikidata: {msg}")

                if mode == "wbsearchentities":
                    items = payload.get("search", []) if isinstance(payload, dict) else []
                    self.raw_records.extend(items)
                    self.update_status(f"Descargadas {len(self.raw_records)} entidades de Wikidata...")

                    next_cont = payload.get("search-continue") if isinstance(payload, dict) else None
                    if not fetch_all or self.cancel_requested or next_cont is None or not items:
                        break
                    cont_val = next_cont

                elif mode == "wbgetentities":
                    entities = payload.get("entities", {}) if isinstance(payload, dict) else {}
                    items = list(entities.values()) if isinstance(entities, dict) else []
                    if self.var_resolve_labels.get():
                        enriched_items = []
                        for ent in items:
                            if self.cancel_requested:
                                break
                            enriched_items.append(self.enrich_wikidata_entity(ent, lang=lang))
                        items = enriched_items
                    self.raw_records.extend(items)
                    self.update_status(f"Descargadas {len(self.raw_records)} fichas completas...")
                    break

                elif mode == "sparql":
                    bindings = (
                        ((payload.get("results") or {}).get("bindings") or [])
                        if isinstance(payload, dict) else []
                    )
                    self.raw_records.extend(bindings)
                    self.update_status(f"Descargadas {len(self.raw_records)} filas SPARQL...")
                    break

            if self.cancel_requested:
                self.reset_controls_ui("Consulta detenida por el usuario.")
                return

            self.root.after(0, self.finish_download, mode)

        except Exception as e:
            self.root.after(0, self.handle_error, str(e))

    def load_selected_full_entity(self):
        selected = self.tree.selection()
        if not selected:
            return
        idx = int(selected[0])
        row = self.extracted_rows[idx]
        detail_obj = row.get("detail_obj") or {}
        qid = detail_obj.get("id") or detail_obj.get("title") or ""
        if not qid or not str(qid).startswith("Q"):
            messagebox.showinfo("QID no disponible", "El registro seleccionado no tiene un QID válido.")
            return

        self.combo_mode.set("wbgetentities")
        self.entry_query.delete(0, tk.END)
        self.entry_query.insert(0, str(qid))
        self.start_search()

    def _classify_entity(self, label, description):
        text = f"{label} {description}".lower()
        pub_keywords = (
            "publisher", "editorial", "publishing", "press", "publicador",
            "journal", "revista", "imprint", "repository", "repositorio"
        )
        inst_keywords = (
            "university", "universidad", "institute", "instituto", "museum", "museo",
            "herbarium", "herbario", "garden", "jardín botánico", "botanical garden",
            "research centre", "research center", "centro de investigación", "foundation",
            "fundación", "academy", "academia", "library", "biblioteca", "organization",
            "organisation", "organización", "agency", "agencia", "college", "faculty"
        )
        person_keywords = (
            "botanist", "botánico", "botánica", "biologist", "biólogo", "bióloga",
            "zoologist", "zoólogo", "zoóloga", "scientist", "científico", "científica",
            "researcher", "investigador", "investigadora", "professor", "profesor",
            "profesora", "curator", "curador", "curadora", "author", "autor", "autora",
            "naturalist", "naturalista", "taxon", "mycologist", "micólogo", "micóloga",
            "human being", "ser humano", "person", "persona", "politician", "writer"
        )

        if any(k in text for k in pub_keywords):
            return "Publicador"
        if any(k in text for k in inst_keywords):
            return "Institución"
        if any(k in text for k in person_keywords):
            return "Persona"
        return "Institución"

    def extract_actors_from_record(self, record, mode):
        found = []
        if not isinstance(record, dict):
            return found

        if mode == "wbsearchentities":
            qid = str(record.get("id") or record.get("title") or "")
            label = str(record.get("label") or record.get("title") or qid)
            desc = str(record.get("description") or "")
            cat = self._classify_entity(label, desc)
            found.append({
                "category": cat,
                "name": label,
                "identifier": f"{qid} | {desc}" if desc else qid,
                "source": "wbsearchentities",
                "detail_obj": record
            })

        elif mode == "wbgetentities":
            qid = str(record.get("id") or "")
            labels = record.get("labels") if isinstance(record.get("labels"), dict) else {}
            descs = record.get("descriptions") if isinstance(record.get("descriptions"), dict) else {}
            preferred_lang = self.combo_lang.get().strip() or "es"

            label_obj = labels.get(preferred_lang) or labels.get("en") or next(iter(labels.values()), {})
            desc_obj = descs.get(preferred_lang) or descs.get("en") or next(iter(descs.values()), {})

            label = str((label_obj or {}).get("value") or qid)
            desc = str((desc_obj or {}).get("value") or "")
            cat = self._classify_entity(label, desc)
            found.append({
                "category": cat,
                "name": label,
                "identifier": f"{qid} | {desc}" if desc else qid,
                "source": "wbgetentities (completo)",
                "detail_obj": record
            })

        elif mode == "sparql":
            parts = []
            for k, v in record.items():
                if isinstance(v, dict) and "value" in v:
                    parts.append(f"{k}={v['value']}")
            summary = " ; ".join(parts) if parts else json.dumps(record, ensure_ascii=False)
            cat = self._classify_entity(summary, "")
            found.append({
                "category": cat,
                "name": summary[:120],
                "identifier": "SPARQL binding",
                "source": "sparql",
                "detail_obj": record
            })

        return found

    def finish_download(self, mode):
        all_actors = []
        for rec in self.raw_records:
            all_actors.extend(self.extract_actors_from_record(rec, mode))

        self.extracted_rows = all_actors
        self.refresh_extracted_view()
        self.reset_controls_ui(
            f"Completado: {len(self.raw_records)} registros descargados | "
            f"{len(self.extracted_rows)} entidades listadas."
        )

    def refresh_extracted_view(self):
        self.tree.delete(*self.tree.get_children())
        focus = self.combo_focus.get()
        text_filter = self.entry_text_filter.get().strip().lower()

        filtered_indices = []
        for idx, row in enumerate(self.extracted_rows):
            cat = row["category"]
            if focus == "Solo Instituciones" and cat != "Institución":
                continue
            if focus == "Solo Personas" and cat != "Persona":
                continue
            if focus == "Solo Publicadores" and cat != "Publicador":
                continue

            haystack = f"{row['category']} {row['name']} {row['identifier']} {row['source']}".lower()
            if text_filter and text_filter not in haystack:
                continue

            filtered_indices.append(idx)
            self.tree.insert(
                "",
                tk.END,
                iid=str(idx),
                values=(row["category"], row["name"], row["identifier"], row["source"])
            )

        if filtered_indices:
            first_iid = str(filtered_indices[0])
            self.tree.selection_set(first_iid)
            self.on_select_item(None)
        else:
            self.db_tree.delete(*self.db_tree.get_children())
            self.txt_json.delete("1.0", tk.END)
            self.btn_full_entity.config(state=tk.DISABLED)
            self.lbl_record_header.config(text="Sin coincidencias para el filtro actual")

    def _format_claim_statement(self, prop_id, stmt, resolved_labels):
        mainsnak = stmt.get("mainsnak") if isinstance(stmt, dict) else {}
        snaktype = mainsnak.get("snaktype", "value")
        if snaktype != "value":
            return f"[{snaktype}]"

        datavalue = mainsnak.get("datavalue") if isinstance(mainsnak, dict) else {}
        val = datavalue.get("value")
        vtype = datavalue.get("type", "")

        if isinstance(val, dict):
            if "id" in val:
                qid = str(val["id"])
                lbl = resolved_labels.get(qid)
                return f"{lbl} ({qid})" if lbl else qid
            if "text" in val:
                lang = val.get("language", "")
                return f"{val['text']} ({lang})" if lang else str(val["text"])
            if "time" in val:
                return str(val["time"]).lstrip("+")
            if "amount" in val:
                unit = str(val.get("unit") or "").split("/")[-1]
                ulbl = resolved_labels.get(unit)
                unit_str = f" {ulbl or unit}" if unit and unit != "1" else ""
                return f"{str(val['amount']).lstrip('+')}{unit_str}"
            if "latitude" in val and "longitude" in val:
                return f"{val['latitude']}, {val['longitude']}"
            return json.dumps(val, ensure_ascii=False)

        return f"{val} ({vtype})" if vtype else str(val)

    def populate_db_record(self, obj):
        self.db_tree.delete(*self.db_tree.get_children())

        if not isinstance(obj, dict):
            self.db_tree.insert("", tk.END, values=("registro", "valor", str(obj), type(obj).__name__))
            return

        resolved_labels = obj.get("_resolved_labels") if isinstance(obj.get("_resolved_labels"), dict) else {}

        # Si es una ficha completa con 'claims', mostrar primero las declaraciones legibles
        claims = obj.get("claims")
        if isinstance(claims, dict):
            for prop_id, stmt_list in claims.items():
                prop_name = resolved_labels.get(prop_id)
                field_label = f"{prop_name} [{prop_id}]" if prop_name else prop_id
                if isinstance(stmt_list, list):
                    for i, stmt in enumerate(stmt_list, start=1):
                        formatted_val = self._format_claim_statement(prop_id, stmt, resolved_labels)
                        rank = stmt.get("rank", "normal") if isinstance(stmt, dict) else ""
                        self.db_tree.insert(
                            "",
                            tk.END,
                            values=("claims", f"{field_label} #{i}", formatted_val, f"rank: {rank}")
                        )

        for key, val in obj.items():
            if key in ("claims", "_resolved_labels"):
                continue
            if isinstance(val, dict):
                for sub_k, sub_v in val.items():
                    if isinstance(sub_v, dict) and "value" in sub_v:
                        disp_v = str(sub_v["value"])
                    else:
                        disp_v = json.dumps(sub_v, ensure_ascii=False) if isinstance(sub_v, (dict, list)) else str(sub_v)
                    self.db_tree.insert(
                        "",
                        tk.END,
                        values=(key, str(sub_k), disp_v, "objeto")
                    )
            elif isinstance(val, list):
                for i, elem in enumerate(val, start=1):
                    self.db_tree.insert(
                        "",
                        tk.END,
                        values=(
                            key,
                            f"{key}[{i}]",
                            json.dumps(elem, ensure_ascii=False) if isinstance(elem, (dict, list)) else str(elem),
                            "lista"
                        )
                    )
            else:
                self.db_tree.insert(
                    "",
                    tk.END,
                    values=("registro", str(key), "" if val is None else str(val), type(val).__name__)
                )

    def on_select_item(self, event):
        selected = self.tree.selection()
        if not selected:
            return
        idx = int(selected[0])
        row = self.extracted_rows[idx]
        detail_obj = row["detail_obj"]

        qid = detail_obj.get("id") or detail_obj.get("title") or ""
        if isinstance(qid, str) and qid.startswith("Q") and row["source"] != "wbgetentities (completo)":
            self.btn_full_entity.config(state=tk.NORMAL)
        else:
            self.btn_full_entity.config(state=tk.DISABLED)

        self.lbl_record_header.config(text=f"{row['category']}: {row['name']}  ({row['source']})")
        self.populate_db_record(detail_obj)

        formatted_json = json.dumps(detail_obj, indent=4, ensure_ascii=False)
        self.txt_json.delete("1.0", tk.END)
        self.txt_json.insert("1.0", formatted_json)

    def clear_fields(self):
        self.combo_mode.set("wbsearchentities")
        self.entry_query.delete(0, tk.END)
        self.combo_lang.set("es")
        self.combo_focus.set("Todos (Institución + Persona + Publicador)")
        self.entry_text_filter.delete(0, tk.END)
        self.entry_extra_args.delete(0, tk.END)
        self.spin_limit.set(20)
        self.var_resolve_labels.set(True)
        self.var_fetch_all.set(False)

        self.tree.delete(*self.tree.get_children())
        self.db_tree.delete(*self.db_tree.get_children())
        self.lbl_record_header.config(text="Sin selección")
        self.txt_json.delete("1.0", tk.END)
        self.raw_records = []
        self.extracted_rows = []
        self.btn_export.config(state=tk.DISABLED)
        self.btn_full_entity.config(state=tk.DISABLED)
        self.status_var.set("Campos limpiados.")

    def stop_download(self):
        self.cancel_requested = True
        self.is_downloading_all = False
        self.btn_stop.config(state=tk.DISABLED)
        self.btn_search.config(state=tk.NORMAL)
        self.status_var.set("Deteniendo consulta...")
        self.root.update_idletasks()

    def export_json(self):
        if not self.raw_records:
            return

        file_path = filedialog.asksaveasfilename(
            defaultextension=".json",
            filetypes=[("Archivos JSON", "*.json"), ("Todos los archivos", "*.*")],
            title="Guardar toda la información descargada de Wikidata",
            initialfile="wikidata_actores_completo.json"
        )

        if file_path:
            try:
                payload = {
                    "modo": self.combo_mode.get(),
                    "idioma": self.combo_lang.get(),
                    "total_registros_brutos": len(self.raw_records),
                    "total_entidades_extraidas": len(self.extracted_rows),
                    "entidades_extraidas": self.extracted_rows,
                    "registros_brutos": self.raw_records
                }
                with open(file_path, "w", encoding="utf-8") as f:
                    json.dump(payload, f, indent=4, ensure_ascii=False)
                messagebox.showinfo("Exportación Exitosa", f"Archivo guardado en:\n{file_path}")
            except Exception as e:
                messagebox.showerror("Error al guardar", f"No se pudo guardar el archivo:\n{e}")

    def update_status(self, text):
        def _set():
            self.status_var.set(text)
            self.root.update_idletasks()
        self.root.after(0, _set)

    def handle_error(self, error_msg):
        self.reset_controls_ui("Error en la consulta a Wikidata.")
        messagebox.showerror("Error de API Wikidata", f"Ocurrió un error al consultar Wikidata:\n\n{error_msg}")


if __name__ == "__main__":
    root = tk.Tk()
    app = WikidataActorsClientApp(root)
    root.mainloop()