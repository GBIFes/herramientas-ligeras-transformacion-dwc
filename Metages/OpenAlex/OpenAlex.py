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


DEFAULT_API_KEY = "dAbiMlkh7ociITaZPAYzxc"


class OpenAlexActorsClientApp:
    def __init__(self, root):
        self.root = root
        self.root.title("Cliente API OpenAlex - Instituciones, Personas y Publicadores")
        self.root.geometry("1280x820")
        self.root.minsize(980, 640)

        self.base_url = "https://api.openalex.org"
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
            text="Parámetros de Consulta OpenAlex (Instituciones / Personas / Publicadores)",
            padding=10
        )
        search_frame.pack(fill=tk.X, padx=10, pady=5)

        # Fila 0: Endpoint, Search y Filter
        ttk.Label(search_frame, text="Endpoint:").grid(row=0, column=0, sticky=tk.W, pady=3)
        self.combo_endpoint = ttk.Combobox(
            search_frame,
            values=["institutions", "authors", "publishers", "works"],
            state="readonly",
            width=16
        )
        self.combo_endpoint.set("institutions")
        self.combo_endpoint.grid(row=0, column=1, sticky=tk.W, padx=5, pady=3)

        ttk.Label(search_frame, text="Search (búsqueda texto):").grid(row=0, column=2, sticky=tk.W, pady=3, padx=(10, 0))
        self.entry_search = ttk.Entry(search_frame, width=28)
        self.entry_search.grid(row=0, column=3, sticky=tk.EW, padx=5, pady=3)

        ttk.Label(search_frame, text="Filter (ej. country_code:ES):").grid(row=0, column=4, sticky=tk.W, pady=3, padx=(10, 0))
        self.entry_filter = ttk.Entry(search_frame, width=28)
        self.entry_filter.grid(row=0, column=5, sticky=tk.EW, padx=5, pady=3)

        # Fila 1: ID directo, Enfoque de vista y Filtro local
        ttk.Label(search_frame, text="ID / URI directo (Opcional):").grid(row=1, column=0, sticky=tk.W, pady=3)
        self.entry_direct_id = ttk.Entry(search_frame, width=22)
        self.entry_direct_id.grid(row=1, column=1, sticky=tk.EW, padx=5, pady=3)

        ttk.Label(search_frame, text="Enfocar vista en:").grid(row=1, column=2, sticky=tk.W, pady=3, padx=(10, 0))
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
        self.combo_focus.grid(row=1, column=3, sticky=tk.EW, padx=5, pady=3)
        self.combo_focus.bind("<<ComboboxSelected>>", lambda e: self.refresh_extracted_view())

        ttk.Label(search_frame, text="Filtro texto rápido (local):").grid(row=1, column=4, sticky=tk.W, pady=3, padx=(10, 0))
        self.entry_text_filter = ttk.Entry(search_frame, width=28)
        self.entry_text_filter.grid(row=1, column=5, sticky=tk.EW, padx=5, pady=3)
        self.entry_text_filter.bind("<KeyRelease>", lambda e: self.refresh_extracted_view())

        # Fila 2: API Key y Otros argumentos (clave=valor)
        ttk.Label(search_frame, text="API Key:").grid(row=2, column=0, sticky=tk.W, pady=3)
        self.entry_api_key = ttk.Entry(search_frame, width=24)
        self.entry_api_key.insert(0, DEFAULT_API_KEY)
        self.entry_api_key.grid(row=2, column=1, sticky=tk.EW, padx=5, pady=3)

        ttk.Label(search_frame, text="Otros argumentos (clave=valor):").grid(row=2, column=2, sticky=tk.W, pady=3, padx=(10, 0))
        self.entry_extra_args = ttk.Entry(search_frame)
        self.entry_extra_args.grid(row=2, column=3, columnspan=3, sticky=tk.EW, padx=5, pady=3)

        # Fila 3: Paginación (per_page, page / cursor) y descarga automática
        options_frame = ttk.Frame(search_frame)
        options_frame.grid(row=3, column=0, columnspan=6, sticky=tk.EW, pady=(8, 0))

        ttk.Label(options_frame, text="Por página (per_page, máx. 100):").pack(side=tk.LEFT)
        self.spin_per_page = ttk.Spinbox(options_frame, from_=1, to=100, width=5)
        self.spin_per_page.set(50)
        self.spin_per_page.pack(side=tk.LEFT, padx=(5, 15))

        ttk.Label(options_frame, text="Página inicial:").pack(side=tk.LEFT)
        self.spin_page = ttk.Spinbox(options_frame, from_=1, to=10000, width=6)
        self.spin_page.set(1)
        self.spin_page.pack(side=tk.LEFT, padx=(5, 15))

        self.var_use_cursor = tk.BooleanVar(value=True)
        ttk.Checkbutton(
            options_frame,
            text="Usar cursor (recomendado para paginar)",
            variable=self.var_use_cursor
        ).pack(side=tk.LEFT, padx=(0, 15))

        self.var_fetch_all = tk.BooleanVar(value=False)
        ttk.Checkbutton(
            options_frame,
            text="Descargar TODAS las páginas automáticamente",
            variable=self.var_fetch_all
        ).pack(side=tk.LEFT)

        # Fila 4: Botones de acción
        btn_frame = ttk.Frame(search_frame)
        btn_frame.grid(row=4, column=0, columnspan=6, sticky=tk.E, pady=(10, 0))

        self.btn_help = ttk.Button(btn_frame, text="Ayuda de Búsqueda", command=self.show_search_help)
        self.btn_help.pack(side=tk.LEFT, padx=5)

        self.btn_clear = ttk.Button(btn_frame, text="Limpiar Campos", command=self.clear_fields)
        self.btn_clear.pack(side=tk.LEFT, padx=5)

        self.btn_stop = ttk.Button(btn_frame, text="Detener Descarga", command=self.stop_download, state=tk.DISABLED)
        self.btn_stop.pack(side=tk.LEFT, padx=5)

        self.btn_export = ttk.Button(btn_frame, text="Exportar JSON Completo", command=self.export_json, state=tk.DISABLED)
        self.btn_export.pack(side=tk.LEFT, padx=5)

        self.btn_search = ttk.Button(btn_frame, text="Consultar OpenAlex", command=self.start_search)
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
        self.tree.heading("nombre", text="Nombre / Organización / Persona")
        self.tree.heading("identificador", text="ID / ORCID / ROR / Métrica")
        self.tree.heading("origen", text="Endpoint / Campo")

        self.tree.column("rol", width=110)
        self.tree.column("nombre", width=230)
        self.tree.column("identificador", width=155)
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
        self.status_var = tk.StringVar(value="Listo. Configura tu consulta a OpenAlex o abre 'Ayuda de Búsqueda'.")
        status_bar = ttk.Label(self.root, textvariable=self.status_var, relief=tk.SUNKEN, anchor=tk.W, padding=(5, 2))
        status_bar.pack(fill=tk.X, side=tk.BOTTOM)

        for entry in [
            self.entry_search, self.entry_filter, self.entry_direct_id,
            self.entry_api_key, self.entry_text_filter, self.entry_extra_args
        ]:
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
        help_win.title("Ayuda: Cómo consultar la API de OpenAlex")
        help_win.geometry("800x600")
        help_win.minsize(640, 440)
        help_win.transient(self.root)

        container = ttk.Frame(help_win, padding=12)
        container.pack(fill=tk.BOTH, expand=True)

        ttk.Label(
            container,
            text="Guía de Consulta — OpenAlex REST API",
            font=("Segoe UI", 12, "bold")
        ).pack(anchor=tk.W, pady=(0, 8))

        txt_help = scrolledtext.ScrolledText(container, wrap=tk.WORD, font=("Segoe UI", 10), padx=10, pady=10)
        txt_help.pack(fill=tk.BOTH, expand=True)

        help_content = (
            "1. Endpoints principales\n"
            "   • institutions: Universidades, centros de investigación, empresas, etc.\n"
            "   • authors: Personas / investigadores con perfil desambiguado en OpenAlex.\n"
            "   • publishers: Editoriales y organizaciones publicadoras.\n"
            "   • works: Obras académicas (útil si quieres extraer autores, instituciones\n"
            "     y editoriales/fuentes asociadas a un conjunto de obras).\n\n"
            "2. Search y Filter\n"
            "   • Search: Búsqueda por relevancia en texto (ej. marine biology o CSIC).\n"
            "   • Filter: Condiciones atributo:valor separadas por coma:\n"
            "     - En institutions: country_code:ES,type:education\n"
            "     - En authors: last_known_institutions.country_code:ES,works_count:>50\n"
            "     - En publishers: country_codes:GB\n\n"
            "3. ID / URI directo\n"
            "   • Consulta un registro concreto por ID de OpenAlex o identificador externo:\n"
            "     - I27837315 o https://ror.org/0161xgx34\n"
            "     - A5023888391 o https://orcid.org/0000-0001-6187-6610\n"
            "     - P4310320990\n\n"
            "4. API Key y Otros argumentos (clave=valor)\n"
            "   • La casilla API Key envía automáticamente 'api_key' en cada petición.\n"
            "   • Añade cualquier otro parámetro separado por comas o punto y coma,\n"
            "     por ejemplo: sort=works_count:desc, select=id,display_name.\n\n"
            "5. Paginación (cursor vs page/per_page)\n"
            "   • per_page admite hasta 100 resultados por página.\n"
            "   • Con cursor=* se recorre next_cursor automáticamente en descargas largas."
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

    def build_request_url(self, page_num, per_page, cursor_val=None):
        endpoint = self.combo_endpoint.get().strip()
        direct_id = self.entry_direct_id.get().strip()
        params = self.parse_extra_args(self.entry_extra_args.get())

        api_key = self.entry_api_key.get().strip()
        if api_key and "api_key" not in params:
            params["api_key"] = api_key

        if direct_id:
            encoded_id = urllib.parse.quote(direct_id, safe="")
            qs = urllib.parse.urlencode(params)
            return f"{self.base_url}/{endpoint}/{encoded_id}" + (f"?{qs}" if qs else "")

        search_val = self.entry_search.get().strip()
        filter_val = self.entry_filter.get().strip()

        if search_val:
            params["search"] = search_val
        if filter_val:
            params["filter"] = filter_val

        params["per-page"] = str(per_page)

        if self.var_use_cursor.get():
            params["cursor"] = cursor_val if cursor_val else "*"
        else:
            params["page"] = str(page_num)

        return f"{self.base_url}/{endpoint}?{urllib.parse.urlencode(params)}"

    def fetch_url(self, url):
        headers = {
            "Accept": "application/json",
            "User-Agent": "Python-OpenAlex-Actors-Client/1.0 (mailto:researcher@example.org)"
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

    def start_search(self):
        try:
            self.parse_extra_args(self.entry_extra_args.get())
            per_page = int(self.spin_per_page.get())
            page_num = int(self.spin_page.get())
            if per_page <= 0 or per_page > 100:
                raise ValueError("per-page debe estar entre 1 y 100.")
            if page_num <= 0:
                raise ValueError("La página inicial debe ser mayor que 0.")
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

        if self.var_fetch_all.get() and not self.entry_direct_id.get().strip():
            self.is_downloading_all = True
            self.btn_stop.config(state=tk.NORMAL)

        thread = threading.Thread(target=self.execute_search, args=(page_num, per_page), daemon=True)
        thread.start()

    def execute_search(self, start_page, per_page):
        try:
            direct_id = self.entry_direct_id.get().strip()
            endpoint = self.combo_endpoint.get().strip()
            fetch_all = self.var_fetch_all.get() and not direct_id
            use_cursor = self.var_use_cursor.get() and not direct_id

            current_page = start_page
            next_cursor = "*" if use_cursor else None
            total_available = 0

            while True:
                url = self.build_request_url(current_page, per_page, cursor_val=next_cursor)
                self.update_status(f"Consultando: {url}")

                data = self.fetch_url(url)

                if direct_id:
                    self.raw_records = [data]
                    total_available = 1
                    break

                items = data.get("results", [])
                meta = data.get("meta", {})
                total_available = meta.get("count", len(items))
                next_cursor = meta.get("next_cursor")

                self.raw_records.extend(items)
                self.update_status(
                    f"Descargados {len(self.raw_records)} de {total_available} registros ({endpoint})..."
                )

                if not fetch_all or not self.is_downloading_all or not items:
                    break

                if use_cursor:
                    if not next_cursor:
                        break
                else:
                    if current_page * per_page >= 10000 or len(self.raw_records) >= total_available:
                        break
                    current_page += 1

            self.root.after(0, self.finish_download, endpoint, total_available)

        except Exception as e:
            err_str = str(e)
            if "401" in err_str and "cursor" in err_str.lower() and self.var_use_cursor.get():
                self.root.after(0, self._handle_cursor_auth_needed, err_str)
            else:
                self.root.after(0, self.handle_error, err_str)

    def _handle_cursor_auth_needed(self, err_str):
        self.btn_search.config(state=tk.NORMAL)
        self.btn_stop.config(state=tk.DISABLED)
        self.is_downloading_all = False
        self.status_var.set("OpenAlex requiere api_key válida para avanzar con cursor.")
        messagebox.showwarning(
            "API Key requerida para cursor",
            "OpenAlex exige una api_key válida para paginar más allá de la primera página con 'cursor'.\n\n"
            "Puedes:\n"
            "1) Verificar o actualizar el campo 'API Key', o\n"
            "2) Desmarcar 'Usar cursor' para paginar con 'page' (hasta 10.000 resultados)."
        )

    def extract_actors_from_record(self, record, endpoint):
        """Extrae instituciones, personas (autores) y publicadores de un registro de OpenAlex."""
        found = []
        if not isinstance(record, dict):
            return found

        rec_id = str(record.get("id") or "")
        display_name = str(record.get("display_name") or record.get("title") or rec_id)
        works_count = record.get("works_count")
        metric_str = f"works: {works_count}" if works_count is not None else ""

        if endpoint == "institutions":
            ror = (record.get("ids") or {}).get("ror") or rec_id
            found.append({
                "category": "Institución",
                "name": display_name,
                "identifier": str(ror),
                "source": "institutions",
                "detail_obj": record
            })
            return found

        if endpoint == "authors":
            orcid = (record.get("ids") or {}).get("orcid") or rec_id
            found.append({
                "category": "Persona",
                "name": display_name,
                "identifier": str(orcid),
                "source": "authors",
                "detail_obj": record
            })
            for inst in record.get("last_known_institutions") or []:
                if isinstance(inst, dict):
                    found.append({
                        "category": "Institución",
                        "name": str(inst.get("display_name") or inst.get("id") or ""),
                        "identifier": str(inst.get("ror") or inst.get("id") or ""),
                        "source": "author.last_known_institutions",
                        "detail_obj": inst
                    })
            return found

        if endpoint == "publishers":
            found.append({
                "category": "Publicador",
                "name": display_name,
                "identifier": rec_id or metric_str,
                "source": "publishers",
                "detail_obj": record
            })
            return found

        for auth in record.get("authorships") or []:
            if not isinstance(auth, dict):
                continue
            author_obj = auth.get("author") or {}
            if author_obj:
                found.append({
                    "category": "Persona",
                    "name": str(author_obj.get("display_name") or author_obj.get("id") or "Autor"),
                    "identifier": str(author_obj.get("orcid") or author_obj.get("id") or ""),
                    "source": "work.authorships.author",
                    "detail_obj": author_obj
                })
            for inst in auth.get("institutions") or []:
                if isinstance(inst, dict):
                    found.append({
                        "category": "Institución",
                        "name": str(inst.get("display_name") or inst.get("id") or "Institución"),
                        "identifier": str(inst.get("ror") or inst.get("id") or ""),
                        "source": "work.authorships.institutions",
                        "detail_obj": inst
                    })

        primary_loc = record.get("primary_location") or {}
        source_obj = primary_loc.get("source") or {}
        if isinstance(source_obj, dict):
            host_org = source_obj.get("host_organization_name")
            host_id = source_obj.get("host_organization")
            if host_org or host_id:
                found.append({
                    "category": "Publicador",
                    "name": str(host_org or host_id),
                    "identifier": str(host_id or source_obj.get("id") or ""),
                    "source": "work.primary_location.source.host_organization",
                    "detail_obj": source_obj
                })

        return found

    def finish_download(self, endpoint, total_available):
        self.btn_search.config(state=tk.NORMAL)
        self.btn_stop.config(state=tk.DISABLED)
        self.is_downloading_all = False

        all_actors = []
        for rec in self.raw_records:
            all_actors.extend(self.extract_actors_from_record(rec, endpoint))

        self.extracted_rows = all_actors
        if self.raw_records:
            self.btn_export.config(state=tk.NORMAL)

        self.refresh_extracted_view()
        self.status_var.set(
            f"Completado: {len(self.raw_records)} registros descargados (total reportado: {total_available}) "
            f"| {len(self.extracted_rows)} entidades (instituciones/personas/publicadores) listadas."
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
        self.combo_endpoint.set("institutions")
        self.entry_search.delete(0, tk.END)
        self.entry_filter.delete(0, tk.END)
        self.entry_direct_id.delete(0, tk.END)
        self.combo_focus.set("Todos (Institución + Persona + Publicador)")
        self.entry_text_filter.delete(0, tk.END)
        self.entry_api_key.delete(0, tk.END)
        self.entry_api_key.insert(0, DEFAULT_API_KEY)
        self.entry_extra_args.delete(0, tk.END)
        self.spin_per_page.set(50)
        self.spin_page.set(1)
        self.var_use_cursor.set(True)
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
            title="Guardar toda la información descargada de OpenAlex",
            initialfile="openalex_actores_completo.json"
        )

        if file_path:
            try:
                payload = {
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
        self.status_var.set("Error en la consulta a OpenAlex.")
        messagebox.showerror("Error de API OpenAlex", f"Ocurrió un error al consultar OpenAlex:\n\n{error_msg}")


if __name__ == "__main__":
    root = tk.Tk()
    app = OpenAlexActorsClientApp(root)
    root.mainloop()