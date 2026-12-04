import tkinter as tk
from tkinter import ttk, messagebox, filedialog, scrolledtext
import urllib.request
import urllib.parse
import json
import threading

try:
    import requests
    HAS_REQUESTS = True
except ImportError:
    HAS_REQUESTS = False


class LifeWatchActorsClientApp:
    def __init__(self, root):
        self.root = root
        self.root.title("Cliente API LifeWatch - Instituciones, Personas y Publicadores")
        self.root.geometry("1280x810")
        self.root.minsize(980, 640)

        self.raw_records = []
        self.extracted_rows = []
        self.is_downloading_all = False

        self.setup_ui()

    def setup_ui(self):
        style = ttk.Style()
        style.theme_use("clam")

        # --- PANEL SUPERIOR: PARÁMETROS DE CONSULTA ---
        search_frame = ttk.LabelFrame(
            self.root,
            text="Parámetros de Consulta LifeWatch (Instituciones / Personas / Publicadores)",
            padding=10
        )
        search_frame.pack(fill=tk.X, padx=10, pady=5)

        # Fila 0: URL Base, Endpoint/Ruta y Enfoque de vista
        ttk.Label(search_frame, text="URL Base API:").grid(row=0, column=0, sticky=tk.W, pady=3)
        self.combo_base_url = ttk.Combobox(
            search_frame,
            values=[
                "https://trainingcatalogue.lifewatch.eu/api",
                "https://ecoportal.lifewatch.eu/ontologies",
                "http://metadator.her.hcmr.gr/DataServices-middleware"
            ],
            width=36
        )
        self.combo_base_url.set("https://trainingcatalogue.lifewatch.eu/api")
        self.combo_base_url.grid(row=0, column=1, sticky=tk.EW, padx=5, pady=3)

        ttk.Label(search_frame, text="Endpoint / Ruta:").grid(row=0, column=2, sticky=tk.W, pady=3, padx=(10, 0))
        self.combo_endpoint = ttk.Combobox(
            search_frame,
            values=[
                "full-list",
                "list",
                "resource",
                "lom-structure"
            ],
            width=20
        )
        self.combo_endpoint.set("full-list")
        self.combo_endpoint.grid(row=0, column=3, sticky=tk.EW, padx=5, pady=3)

        ttk.Label(search_frame, text="Enfocar vista en:").grid(row=0, column=4, sticky=tk.W, pady=3, padx=(10, 0))
        self.combo_focus = ttk.Combobox(
            search_frame,
            values=[
                "Todos (Institución + Persona + Publicador)",
                "Solo Instituciones",
                "Solo Personas",
                "Solo Publicadores"
            ],
            state="readonly",
            width=34
        )
        self.combo_focus.set("Todos (Institución + Persona + Publicador)")
        self.combo_focus.grid(row=0, column=5, sticky=tk.EW, padx=5, pady=3)
        self.combo_focus.bind("<<ComboboxSelected>>", lambda e: self.refresh_extracted_view())

        # Fila 1: Filtro de texto local y Argumentos API libres
        ttk.Label(search_frame, text="Filtro texto rápido (local):").grid(row=1, column=0, sticky=tk.W, pady=3)
        self.entry_text_filter = ttk.Entry(search_frame, width=36)
        self.entry_text_filter.grid(row=1, column=1, sticky=tk.EW, padx=5, pady=3)
        self.entry_text_filter.bind("<KeyRelease>", lambda e: self.refresh_extracted_view())

        ttk.Label(search_frame, text="Argumentos API (clave=valor):").grid(row=1, column=2, sticky=tk.W, pady=3, padx=(10, 0))
        self.entry_extra_args = ttk.Entry(search_frame)
        self.entry_extra_args.insert(0, "format=json")
        self.entry_extra_args.grid(row=1, column=3, columnspan=3, sticky=tk.EW, padx=5, pady=3)

        # Fila 2: Opciones de paginación (si el endpoint usa page / limit / offset)
        options_frame = ttk.Frame(search_frame)
        options_frame.grid(row=2, column=0, columnspan=6, sticky=tk.EW, pady=(8, 0))

        self.var_include_paging = tk.BooleanVar(value=False)
        ttk.Checkbutton(
            options_frame,
            text="Añadir parámetros de paginación (page / limit)",
            variable=self.var_include_paging
        ).pack(side=tk.LEFT, padx=(0, 15))

        ttk.Label(options_frame, text="Página inicial:").pack(side=tk.LEFT)
        self.spin_page = ttk.Spinbox(options_frame, from_=1, to=10000, width=6)
        self.spin_page.set(1)
        self.spin_page.pack(side=tk.LEFT, padx=(5, 15))

        ttk.Label(options_frame, text="Tamaño página:").pack(side=tk.LEFT)
        self.spin_size = ttk.Spinbox(options_frame, from_=1, to=5000, width=6)
        self.spin_size.set(100)
        self.spin_size.pack(side=tk.LEFT, padx=(5, 15))

        self.var_fetch_all = tk.BooleanVar(value=False)
        ttk.Checkbutton(
            options_frame,
            text="Iterar páginas automáticamente (si aplica)",
            variable=self.var_fetch_all
        ).pack(side=tk.LEFT)

        # Fila 3: Botones de acción
        btn_frame = ttk.Frame(search_frame)
        btn_frame.grid(row=3, column=0, columnspan=6, sticky=tk.E, pady=(10, 0))

        self.btn_help = ttk.Button(btn_frame, text="Ayuda de Búsqueda", command=self.show_search_help)
        self.btn_help.pack(side=tk.LEFT, padx=5)

        self.btn_clear = ttk.Button(btn_frame, text="Limpiar Campos", command=self.clear_fields)
        self.btn_clear.pack(side=tk.LEFT, padx=5)

        self.btn_stop = ttk.Button(btn_frame, text="Detener Descarga", command=self.stop_download, state=tk.DISABLED)
        self.btn_stop.pack(side=tk.LEFT, padx=5)

        self.btn_export = ttk.Button(btn_frame, text="Exportar JSON Completo", command=self.export_json, state=tk.DISABLED)
        self.btn_export.pack(side=tk.LEFT, padx=5)

        self.btn_search = ttk.Button(btn_frame, text="Consultar LifeWatch", command=self.start_search)
        self.btn_search.pack(side=tk.LEFT, padx=5)

        search_frame.columnconfigure(1, weight=1)
        search_frame.columnconfigure(3, weight=1)
        search_frame.columnconfigure(5, weight=1)

        # --- PANEL CENTRAL: ENTIDADES DETECTADAS + VISOR CON PESTAÑAS ---
        paned = ttk.PanedWindow(self.root, orient=tk.HORIZONTAL)
        paned.pack(fill=tk.BOTH, expand=True, padx=10, pady=5)

        left_frame = ttk.LabelFrame(paned, text="Instituciones, Personas y Publicadores Detectados", padding=5)
        paned.add(left_frame, weight=1)

        columns = ("rol", "nombre", "identificador", "origen")
        self.tree = ttk.Treeview(left_frame, columns=columns, show="headings", selectmode="browse")
        self.tree.heading("rol", text="Categoría")
        self.tree.heading("nombre", text="Nombre / Organización / Persona")
        self.tree.heading("identificador", text="ID / Rol / Referencia")
        self.tree.heading("origen", text="Campo / Origen")

        self.tree.column("rol", width=110)
        self.tree.column("nombre", width=230)
        self.tree.column("identificador", width=150)
        self.tree.column("origen", width=145)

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
        self.status_var = tk.StringVar(value="Listo. Configura la consulta a LifeWatch o abre 'Ayuda de Búsqueda'.")
        status_bar = ttk.Label(self.root, textvariable=self.status_var, relief=tk.SUNKEN, anchor=tk.W, padding=(5, 2))
        status_bar.pack(fill=tk.X, side=tk.BOTTOM)

        for entry in [self.entry_text_filter, self.entry_extra_args]:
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
        help_win.title("Ayuda: Cómo consultar servicios de LifeWatch")
        help_win.geometry("800x600")
        help_win.minsize(640, 440)
        help_win.transient(self.root)

        container = ttk.Frame(help_win, padding=12)
        container.pack(fill=tk.BOTH, expand=True)

        ttk.Label(
            container,
            text="Guía de Consulta — Servicios y Catálogos LifeWatch",
            font=("Segoe UI", 12, "bold")
        ).pack(anchor=tk.W, pady=(0, 8))

        txt_help = scrolledtext.ScrolledText(container, wrap=tk.WORD, font=("Segoe UI", 10), padx=10, pady=10)
        txt_help.pack(fill=tk.BOTH, expand=True)

        help_content = (
            "1. URL Base API y Endpoint / Ruta\n"
            "   • LifeWatch expone distintos servicios según el catálogo o nodo.\n"
            "   • Ejemplo incluido por defecto: URL base 'https://trainingcatalogue.lifewatch.eu/api'\n"
            "     con endpoint 'full-list' o 'list' (y parámetro 'format=json').\n"
            "   • También puedes escribir cualquier URL base y ruta/endpoint de LifeWatch\n"
            "     que devuelva JSON.\n\n"
            "2. Argumentos API (clave=valor)\n"
            "   • Escribe cualquier parámetro separado por comas o punto y coma.\n"
            "   • Ejemplos:\n"
            "     - format=json\n"
            "     - extid=lHgamLj0C5 (en endpoint 'resource')\n"
            "     - apikey=TU_CLAVE (si el servicio o recurso lo requiere)\n\n"
            "3. Paginación opcional\n"
            "   • Marca 'Añadir parámetros de paginación' solo si el endpoint soporta 'page' y 'limit'.\n"
            "   • Si el endpoint devuelve toda la lista en una sola respuesta (como 'full-list'),\n"
            "     déjalo desmarcado para no añadir parámetros extra.\n\n"
            "4. Extracción de Instituciones, Personas y Publicadores\n"
            "   • El programa recorre los registros descargados buscando campos y objetos asociados\n"
            "     a instituciones/organizaciones, personas (autores, creadores, contactos, curadores)\n"
            "     y publicadores/proveedores (publisher, provider, institution, author, creator, etc.)."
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

    def build_request_url(self, page_num, page_size):
        base = self.combo_base_url.get().strip().rstrip("/")
        endpoint = self.combo_endpoint.get().strip().strip("/")
        params = self.parse_extra_args(self.entry_extra_args.get())

        if self.var_include_paging.get():
            params["page"] = str(page_num)
            params["limit"] = str(page_size)

        url = f"{base}/{endpoint}" if endpoint else base
        if params:
            url = f"{url}?{urllib.parse.urlencode(params)}"
        return url

    def fetch_url(self, url):
        headers = {"Accept": "application/json", "User-Agent": "Python-LifeWatch-Actors-Client/1.0"}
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

    def start_search(self):
        try:
            self.parse_extra_args(self.entry_extra_args.get())
            page_num = int(self.spin_page.get())
            page_size = int(self.spin_size.get())
            if page_num <= 0 or page_size <= 0:
                raise ValueError("La página inicial y el tamaño de página deben ser mayores que 0.")
        except Exception as e:
            messagebox.showerror("Parámetros inválidos", str(e))
            return

        self.btn_search.config(state=tk.DISABLED)
        self.btn_export.config(state=tk.DISABLED)
        self.tree.delete(*self.tree.get_children())
        self.db_tree.delete(*self.db_tree.get_children())
        self.lbl_record_header.config(text="Cargando...")
        self.txt_json.delete("1.0", tk.END)
        self.raw_records = []
        self.extracted_rows = []

        if self.var_fetch_all.get() and self.var_include_paging.get():
            self.is_downloading_all = True
            self.btn_stop.config(state=tk.NORMAL)

        thread = threading.Thread(target=self.execute_search, args=(page_num, page_size), daemon=True)
        thread.start()

    def _normalize_response_items(self, data):
        if isinstance(data, list):
            return data
        if isinstance(data, dict):
            for key in ("results", "items", "data", "records", "resources"):
                if isinstance(data.get(key), list):
                    return data[key]
            return [data]
        return [data]

    def execute_search(self, start_page, page_size):
        try:
            current_page = start_page
            fetch_all = self.var_fetch_all.get() and self.var_include_paging.get()
            seen_fingerprints = set()

            while True:
                url = self.build_request_url(current_page, page_size)
                self.update_status(f"Consultando: {url}")

                data = self.fetch_url(url)
                items = self._normalize_response_items(data)

                # Evitar bucles infinitos si el servidor ignora 'page' y devuelve siempre lo mismo
                fp = json.dumps(items[:3], sort_keys=True, ensure_ascii=False)
                if fp in seen_fingerprints and len(self.raw_records) > 0:
                    break
                seen_fingerprints.add(fp)

                self.raw_records.extend(items)
                self.update_status(
                    f"Descargados {len(self.raw_records)} registros (página {current_page})..."
                )

                if not fetch_all or not self.is_downloading_all or not items:
                    break
                if len(items) < page_size:
                    break

                current_page += 1

            self.root.after(0, self.finish_download)

        except Exception as e:
            self.root.after(0, self.handle_error, str(e))

    def _classify_key(self, key_lower):
        pub_tokens = ("publisher", "provider", "hosting", "repository", "catalogue", "source")
        inst_tokens = ("institution", "organisation", "organization", "institute", "affiliation", "university", "centre", "center")
        person_tokens = ("author", "creator", "contributor", "contact", "curator", "person", "editor", "owner", "maintainer", "scientist")

        if any(t in key_lower for t in pub_tokens):
            return "Publicador"
        if any(t in key_lower for t in inst_tokens):
            return "Institución"
        if any(t in key_lower for t in person_tokens):
            return "Persona"
        return None

    def extract_actors_from_record(self, record):
        """Busca recursivamente instituciones, personas y publicadores dentro de un registro."""
        found = []
        if not isinstance(record, dict):
            return found

        def walk(obj, path):
            if isinstance(obj, dict):
                for k, v in obj.items():
                    k_str = str(k)
                    k_low = k_str.lower()
                    new_path = f"{path}.{k_str}" if path else k_str
                    cat = self._classify_key(k_low)

                    if cat and isinstance(v, (str, int, float)) and str(v).strip():
                        found.append({
                            "category": cat,
                            "name": str(v).strip(),
                            "identifier": str(record.get("id") or record.get("external_id") or record.get("code") or ""),
                            "source": new_path,
                            "detail_obj": record
                        })
                    elif cat and isinstance(v, dict):
                        label = v.get("name") or v.get("title") or v.get("full_name") or v.get("value") or json.dumps(v, ensure_ascii=False)
                        ident = str(v.get("id") or v.get("orcid") or v.get("ror") or v.get("email") or "")
                        found.append({
                            "category": cat,
                            "name": str(label),
                            "identifier": ident,
                            "source": new_path,
                            "detail_obj": v
                        })
                    elif cat and isinstance(v, list):
                        for idx_item, elem in enumerate(v, start=1):
                            if isinstance(elem, dict):
                                label = elem.get("name") or elem.get("title") or elem.get("full_name") or elem.get("value") or json.dumps(elem, ensure_ascii=False)
                                ident = str(elem.get("id") or elem.get("orcid") or elem.get("ror") or elem.get("email") or "")
                                found.append({
                                    "category": cat,
                                    "name": str(label),
                                    "identifier": ident,
                                    "source": f"{new_path}[{idx_item}]",
                                    "detail_obj": elem
                                })
                            elif isinstance(elem, (str, int, float)) and str(elem).strip():
                                found.append({
                                    "category": cat,
                                    "name": str(elem).strip(),
                                    "identifier": str(record.get("id") or record.get("external_id") or ""),
                                    "source": f"{new_path}[{idx_item}]",
                                    "detail_obj": record
                                })

                    if isinstance(v, (dict, list)):
                        walk(v, new_path)

            elif isinstance(obj, list):
                for idx_e, elem in enumerate(obj, start=1):
                    if isinstance(elem, (dict, list)):
                        walk(elem, f"{path}[{idx_e}]")

        walk(record, "")
        return found

    def finish_download(self):
        self.btn_search.config(state=tk.NORMAL)
        self.btn_stop.config(state=tk.DISABLED)
        self.is_downloading_all = False

        all_actors = []
        for rec in self.raw_records:
            all_actors.extend(self.extract_actors_from_record(rec))

        self.extracted_rows = all_actors
        if self.raw_records:
            self.btn_export.config(state=tk.NORMAL)

        self.refresh_extracted_view()
        self.status_var.set(
            f"Completado: {len(self.raw_records)} registros descargados | "
            f"{len(self.extracted_rows)} entidades (instituciones/personas/publicadores) detectadas."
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
            self.lbl_record_header.config(text="Sin coincidencias para el filtro actual")

    def populate_db_record(self, obj):
        self.db_tree.delete(*self.db_tree.get_children())

        if not isinstance(obj, dict):
            self.db_tree.insert("", tk.END, values=("registro", "valor", str(obj), type(obj).__name__))
            return

        for key, val in obj.items():
            if isinstance(val, dict):
                for sub_k, sub_v in val.items():
                    self.db_tree.insert(
                        "",
                        tk.END,
                        values=(
                            key,
                            str(sub_k),
                            json.dumps(sub_v, ensure_ascii=False) if isinstance(sub_v, (dict, list)) else str(sub_v),
                            "objeto"
                        )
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

        self.lbl_record_header.config(text=f"{row['category']}: {row['name']}  ({row['source']})")
        self.populate_db_record(detail_obj)

        formatted_json = json.dumps(detail_obj, indent=4, ensure_ascii=False)
        self.txt_json.delete("1.0", tk.END)
        self.txt_json.insert("1.0", formatted_json)

    def clear_fields(self):
        self.combo_base_url.set("https://trainingcatalogue.lifewatch.eu/api")
        self.combo_endpoint.set("full-list")
        self.combo_focus.set("Todos (Institución + Persona + Publicador)")
        self.entry_text_filter.delete(0, tk.END)
        self.entry_extra_args.delete(0, tk.END)
        self.entry_extra_args.insert(0, "format=json")
        self.var_include_paging.set(False)
        self.spin_page.set(1)
        self.spin_size.set(100)
        self.var_fetch_all.set(False)

        self.tree.delete(*self.tree.get_children())
        self.db_tree.delete(*self.db_tree.get_children())
        self.lbl_record_header.config(text="Sin selección")
        self.txt_json.delete("1.0", tk.END)
        self.raw_records = []
        self.extracted_rows = []
        self.btn_export.config(state=tk.DISABLED)
        self.status_var.set("Campos limpiados.")

    def stop_download(self):
        self.is_downloading_all = False
        self.status_var.set("Deteniendo descarga tras completar la página actual...")

    def export_json(self):
        if not self.raw_records:
            return

        file_path = filedialog.asksaveasfilename(
            defaultextension=".json",
            filetypes=[("Archivos JSON", "*.json"), ("Todos los archivos", "*.*")],
            title="Guardar toda la información descargada de LifeWatch",
            initialfile="lifewatch_actores_completo.json"
        )

        if file_path:
            try:
                payload = {
                    "base_url": self.combo_base_url.get(),
                    "endpoint": self.combo_endpoint.get(),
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
        self.root.after(0, lambda: self.status_var.set(text))

    def handle_error(self, error_msg):
        self.btn_search.config(state=tk.NORMAL)
        self.btn_stop.config(state=tk.DISABLED)
        self.is_downloading_all = False
        self.status_var.set("Error en la consulta a LifeWatch.")
        messagebox.showerror("Error de API LifeWatch", f"Ocurrió un error al consultar LifeWatch:\n\n{error_msg}")


if __name__ == "__main__":
    root = tk.Tk()
    app = LifeWatchActorsClientApp(root)
    root.mainloop()