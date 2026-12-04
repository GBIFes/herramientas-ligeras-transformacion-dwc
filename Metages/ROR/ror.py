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


class RORClientApp:
    def __init__(self, root):
        self.root = root
        self.root.title("Cliente API ROR (v2) - Extractor Completo")
        self.root.geometry("1220x780")
        self.root.minsize(950, 620)

        self.base_url = "https://api.ror.org/v2/organizations"
        self.current_results = []
        self.last_raw_response = {}
        self.is_downloading_all = False

        self.setup_ui()

    def setup_ui(self):
        style = ttk.Style()
        style.theme_use("clam")

        # --- PANEL SUPERIOR: PARÁMETROS DE BÚSQUEDA ---
        search_frame = ttk.LabelFrame(self.root, text="Parámetros de Consulta (API ROR v2)", padding=10)
        search_frame.pack(fill=tk.X, padx=10, pady=5)

        ttk.Label(search_frame, text="Query (Búsqueda general):").grid(row=0, column=0, sticky=tk.W, pady=3)
        self.entry_query = ttk.Entry(search_frame, width=35)
        self.entry_query.grid(row=0, column=1, sticky=tk.EW, padx=5, pady=3)

        ttk.Label(search_frame, text="Query.advanced (Ej. names.value:Oxford):").grid(row=0, column=2, sticky=tk.W, pady=3, padx=(10, 0))
        self.entry_adv_query = ttk.Entry(search_frame, width=35)
        self.entry_adv_query.grid(row=0, column=3, sticky=tk.EW, padx=5, pady=3)

        ttk.Label(search_frame, text="Affiliation (Cadena de afiliación):").grid(row=1, column=0, sticky=tk.W, pady=3)
        self.entry_affiliation = ttk.Entry(search_frame, width=35)
        self.entry_affiliation.grid(row=1, column=1, sticky=tk.EW, padx=5, pady=3)

        ttk.Label(search_frame, text="Filter (Ej. country.country_code:ES,types:education):").grid(row=1, column=2, sticky=tk.W, pady=3, padx=(10, 0))
        self.entry_filter = ttk.Entry(search_frame, width=35)
        self.entry_filter.grid(row=1, column=3, sticky=tk.EW, padx=5, pady=3)

        options_frame = ttk.Frame(search_frame)
        options_frame.grid(row=2, column=0, columnspan=4, sticky=tk.EW, pady=(8, 0))

        ttk.Label(options_frame, text="ROR ID Directo (Opcional):").pack(side=tk.LEFT)
        self.entry_ror_id = ttk.Entry(options_frame, width=18)
        self.entry_ror_id.pack(side=tk.LEFT, padx=(5, 15))

        ttk.Label(options_frame, text="Página:").pack(side=tk.LEFT)
        self.spin_page = ttk.Spinbox(options_frame, from_=1, to=1000, width=5)
        self.spin_page.set(1)
        self.spin_page.pack(side=tk.LEFT, padx=(5, 15))

        self.var_all_status = tk.BooleanVar()
        ttk.Checkbutton(
            options_frame,
            text="Incluir inactivas/retiradas (all_results=true)",
            variable=self.var_all_status
        ).pack(side=tk.LEFT, padx=(0, 15))

        self.var_fetch_all_pages = tk.BooleanVar(value=False)
        ttk.Checkbutton(
            options_frame,
            text="Descargar TODAS las páginas automáticamente",
            variable=self.var_fetch_all_pages
        ).pack(side=tk.LEFT)

        btn_frame = ttk.Frame(search_frame)
        btn_frame.grid(row=3, column=0, columnspan=4, sticky=tk.E, pady=(10, 0))

        self.btn_help = ttk.Button(btn_frame, text="Ayuda de Búsqueda", command=self.show_search_help)
        self.btn_help.pack(side=tk.LEFT, padx=5)

        self.btn_clear = ttk.Button(btn_frame, text="Limpiar Campos", command=self.clear_fields)
        self.btn_clear.pack(side=tk.LEFT, padx=5)

        self.btn_stop = ttk.Button(btn_frame, text="Detener Descarga", command=self.stop_download, state=tk.DISABLED)
        self.btn_stop.pack(side=tk.LEFT, padx=5)

        self.btn_export = ttk.Button(btn_frame, text="Exportar JSON Completo", command=self.export_json, state=tk.DISABLED)
        self.btn_export.pack(side=tk.LEFT, padx=5)

        self.btn_search = ttk.Button(btn_frame, text="Buscar en ROR", command=self.start_search)
        self.btn_search.pack(side=tk.LEFT, padx=5)

        search_frame.columnconfigure(1, weight=1)
        search_frame.columnconfigure(3, weight=1)

        # --- PANEL CENTRAL: DIVIDIDO EN LISTA Y VISOR CON PESTAÑAS ---
        paned = ttk.PanedWindow(self.root, orient=tk.HORIZONTAL)
        paned.pack(fill=tk.BOTH, expand=True, padx=10, pady=5)

        # Panel Izquierdo: Tabla de resultados
        left_frame = ttk.LabelFrame(paned, text="Organizaciones Encontradas", padding=5)
        paned.add(left_frame, weight=1)

        columns = ("id", "name", "country", "types", "status")
        self.tree = ttk.Treeview(left_frame, columns=columns, show="headings", selectmode="browse")
        self.tree.heading("id", text="ROR ID")
        self.tree.heading("name", text="Nombre Principal")
        self.tree.heading("country", text="País")
        self.tree.heading("types", text="Tipo")
        self.tree.heading("status", text="Estado")

        self.tree.column("id", width=105)
        self.tree.column("name", width=220)
        self.tree.column("country", width=90)
        self.tree.column("types", width=90)
        self.tree.column("status", width=70)

        scrollbar_tree = ttk.Scrollbar(left_frame, orient=tk.VERTICAL, command=self.tree.yview)
        self.tree.configure(yscroll=scrollbar_tree.set)

        self.tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        scrollbar_tree.pack(side=tk.RIGHT, fill=tk.Y)

        self.tree.bind("<<TreeviewSelect>>", self.on_select_organization)

        # Panel Derecho: Notebook con Pestañas
        right_frame = ttk.LabelFrame(paned, text="Detalle del Registro Seleccionado", padding=5)
        paned.add(right_frame, weight=2)

        self.notebook = ttk.Notebook(right_frame)
        self.notebook.pack(fill=tk.BOTH, expand=True)

        # Pestaña 1: Vista tipo Base de Datos (Registros y Tablas)
        self.tab_db = ttk.Frame(self.notebook, padding=5)
        self.notebook.add(self.tab_db, text="Registro (Vista Base de Datos)")
        self.setup_db_record_tab(self.tab_db)

        # Pestaña 2: JSON Completo (Raw)
        self.tab_json = ttk.Frame(self.notebook, padding=5)
        self.notebook.add(self.tab_json, text="JSON Completo (Raw)")
        self.setup_json_tab(self.tab_json)

        # --- BARRA DE ESTADO ---
        self.status_var = tk.StringVar(value="Listo. Introduce los argumentos de búsqueda.")
        status_bar = ttk.Label(self.root, textvariable=self.status_var, relief=tk.SUNKEN, anchor=tk.W, padding=(5, 2))
        status_bar.pack(fill=tk.X, side=tk.BOTTOM)

        for entry in [self.entry_query, self.entry_adv_query, self.entry_affiliation, self.entry_filter, self.entry_ror_id]:
            entry.bind("<Return>", lambda event: self.start_search())

    def setup_db_record_tab(self, parent):
        top_bar = ttk.Frame(parent)
        top_bar.pack(fill=tk.X, pady=(0, 5))

        self.lbl_record_header = ttk.Label(
            top_bar,
            text="Sin registro seleccionado",
            font=("Segoe UI", 10, "bold")
        )
        self.lbl_record_header.pack(side=tk.LEFT)

        self.btn_copy_field = ttk.Button(top_bar, text="Copiar Valor Seleccionado", command=self.copy_selected_db_value)
        self.btn_copy_field.pack(side=tk.RIGHT)

        # Contenedor exclusivo para el grid de la tabla y sus scrollbars
        grid_container = ttk.Frame(parent)
        grid_container.pack(fill=tk.BOTH, expand=True)
        grid_container.rowconfigure(0, weight=1)
        grid_container.columnconfigure(0, weight=1)

        db_cols = ("table_name", "field_name", "value", "extra")
        self.db_tree = ttk.Treeview(grid_container, columns=db_cols, show="headings", selectmode="browse")
        self.db_tree.heading("table_name", text="Entidad / Sección")
        self.db_tree.heading("field_name", text="Campo / Atributo")
        self.db_tree.heading("value", text="Valor")
        self.db_tree.heading("extra", text="Metadatos / Extra")

        self.db_tree.column("table_name", width=155, anchor=tk.W)
        self.db_tree.column("field_name", width=185, anchor=tk.W)
        self.db_tree.column("value", width=280, anchor=tk.W)
        self.db_tree.column("extra", width=180, anchor=tk.W)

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

    def copy_selected_db_value(self):
        selected = self.db_tree.selection()
        if not selected:
            return
        values = self.db_tree.item(selected[0], "values")
        if len(values) >= 3:
            val_to_copy = str(values[2])
            self.root.clipboard_clear()
            self.root.clipboard_append(val_to_copy)
            self.status_var.set(f"Copiado al portapapeles: {val_to_copy[:80]}")

    def populate_db_record(self, org_data):
        self.db_tree.delete(*self.db_tree.get_children())

        ror_id = org_data.get("id", "")
        status = org_data.get("status", "")
        types = ", ".join(org_data.get("types", []))
        established = org_data.get("established", "")

        display_name = ""
        for name_obj in org_data.get("names", []):
            if "ror_display" in name_obj.get("types", []):
                display_name = name_obj.get("value", "")
                break

        self.lbl_record_header.config(
            text=f"Registro ROR: {ror_id}  |  {display_name}  |  Estado: {status}"
        )

        # 1. Fila principal del registro
        main_rows = [
            ("organization", "id", ror_id, "Identificador principal"),
            ("organization", "status", status, "Estado del registro"),
            ("organization", "types", types, "Tipos de organización"),
            ("organization", "established", str(established) if established is not None else "", "Año de fundación"),
        ]

        # Campos adicionales de primer nivel que no son listas/dicts ya desglosados
        known_keys = {"id", "status", "types", "established", "names", "locations", "external_ids", "links", "relationships", "domains", "admin"}
        for k, v in org_data.items():
            if k not in known_keys:
                if isinstance(v, (dict, list)):
                    main_rows.append(("organization", k, json.dumps(v, ensure_ascii=False), "Estructura anidada"))
                else:
                    main_rows.append(("organization", k, str(v), "Atributo adicional"))

        for row in main_rows:
            self.db_tree.insert("", tk.END, values=row)

        # 2. Nombres (names)
        for idx, n in enumerate(org_data.get("names", []), start=1):
            n_types = ", ".join(n.get("types", []))
            lang = n.get("lang_code") or ""
            self.db_tree.insert(
                "",
                tk.END,
                values=("names", f"name[{idx}]", n.get("value", ""), f"types: {n_types} | lang: {lang}")
            )

        # 3. Dominios (domains)
        for idx, d in enumerate(org_data.get("domains", []), start=1):
            self.db_tree.insert("", tk.END, values=("domains", f"domain[{idx}]", str(d), "Dominio web"))

        # 4. Enlaces (links)
        for idx, l in enumerate(org_data.get("links", []), start=1):
            if isinstance(l, dict):
                self.db_tree.insert(
                    "",
                    tk.END,
                    values=("links", l.get("type", f"link[{idx}]"), l.get("value", ""), "Enlace oficial")
                )
            else:
                self.db_tree.insert("", tk.END, values=("links", f"link[{idx}]", str(l), ""))

        # 5. Identificadores externos (external_ids)
        for idx, ext in enumerate(org_data.get("external_ids", []), start=1):
            ext_type = ext.get("type", f"ext_id[{idx}]")
            preferred = ext.get("preferred") or ""
            all_ids = ", ".join(ext.get("all", []))
            self.db_tree.insert(
                "",
                tk.END,
                values=("external_ids", ext_type, str(preferred or all_ids), f"all: {all_ids}")
            )

        # 6. Ubicaciones (locations)
        for idx, loc in enumerate(org_data.get("locations", []), start=1):
            geo = loc.get("geonames_details", {})
            city = geo.get("name", "")
            region = geo.get("country_subdivision_name", "")
            country = geo.get("country_name", "")
            code = geo.get("country_code", "")
            geonames_id = geo.get("id", "")
            lat = geo.get("lat", "")
            lng = geo.get("lng", "")
            summary = ", ".join([p for p in [city, region, country] if p])
            meta = f"code: {code} | geonames: {geonames_id} | ({lat}, {lng})"
            self.db_tree.insert(
                "",
                tk.END,
                values=("locations", f"location[{idx}]", summary, meta)
            )

        # 7. Relaciones (relationships)
        for idx, rel in enumerate(org_data.get("relationships", []), start=1):
            rel_type = rel.get("type", "related")
            rel_label = rel.get("label", "")
            rel_id = rel.get("id", "")
            self.db_tree.insert(
                "",
                tk.END,
                values=("relationships", f"{rel_type}[{idx}]", rel_label or rel_id, f"id: {rel_id}")
            )

        # 8. Metadatos administrativos (admin) si existen
        admin_data = org_data.get("admin")
        if isinstance(admin_data, dict):
            for ak, av in admin_data.items():
                if isinstance(av, dict):
                    created = av.get("created", "")
                    last_mod = av.get("last_modified", "")
                    schema = av.get("schema_version", "")
                    self.db_tree.insert(
                        "",
                        tk.END,
                        values=("admin", ak, f"modificado: {last_mod}", f"creado: {created} | schema: {schema}")
                    )
                else:
                    self.db_tree.insert("", tk.END, values=("admin", ak, str(av), "Metadato admin"))

    def clear_fields(self):
        self.entry_query.delete(0, tk.END)
        self.entry_adv_query.delete(0, tk.END)
        self.entry_affiliation.delete(0, tk.END)
        self.entry_filter.delete(0, tk.END)
        self.entry_ror_id.delete(0, tk.END)
        self.spin_page.set(1)
        self.var_all_status.set(False)
        self.var_fetch_all_pages.set(False)
        self.tree.delete(*self.tree.get_children())
        self.db_tree.delete(*self.db_tree.get_children())
        self.lbl_record_header.config(text="Sin registro seleccionado")
        self.txt_json.delete("1.0", tk.END)
        self.current_results = []
        self.btn_export.config(state=tk.DISABLED)
        self.status_var.set("Campos limpiados.")

    def stop_download(self):
        self.is_downloading_all = False
        self.status_var.set("Deteniendo descarga masiva tras completar la página actual...")

    def build_request_url(self, page_num):
        ror_id = self.entry_ror_id.get().strip()
        if ror_id:
            clean_id = ror_id.replace("https://ror.org/", "").replace("http://ror.org/", "")
            return f"{self.base_url}/{urllib.parse.quote(clean_id)}"

        params = {}
        if self.entry_query.get().strip():
            params["query"] = self.entry_query.get().strip()
        if self.entry_adv_query.get().strip():
            params["query.advanced"] = self.entry_adv_query.get().strip()
        if self.entry_affiliation.get().strip():
            params["affiliation"] = self.entry_affiliation.get().strip()
        if self.entry_filter.get().strip():
            params["filter"] = self.entry_filter.get().strip()
        if self.var_all_status.get():
            params["all_results"] = "true"

        params["page"] = str(page_num)
        query_string = urllib.parse.urlencode(params)
        return f"{self.base_url}?{query_string}"

    def fetch_url(self, url):
        headers = {"Accept": "application/json", "User-Agent": "Python-ROR-Tkinter-Client/1.1"}
        if HAS_REQUESTS:
            response = requests.get(url, headers=headers, timeout=20)
            response.raise_for_status()
            return response.json()
        else:
            req = urllib.request.Request(url, headers=headers)
            with urllib.request.urlopen(req, timeout=20) as resp:
                return json.loads(resp.read().decode("utf-8"))

    def start_search(self):
        self.btn_search.config(state=tk.DISABLED)
        self.btn_export.config(state=tk.DISABLED)
        self.tree.delete(*self.tree.get_children())
        self.db_tree.delete(*self.db_tree.get_children())
        self.lbl_record_header.config(text="Cargando...")
        self.txt_json.delete("1.0", tk.END)
        self.current_results = []

        fetch_all = self.var_fetch_all_pages.get()
        if fetch_all:
            self.is_downloading_all = True
            self.btn_stop.config(state=tk.NORMAL)

        thread = threading.Thread(target=self.execute_search, daemon=True)
        thread.start()

    def execute_search(self):
        try:
            ror_id = self.entry_ror_id.get().strip()
            start_page = int(self.spin_page.get())
            fetch_all = self.var_fetch_all_pages.get() and not ror_id

            current_page = start_page
            total_available = 0

            while True:
                url = self.build_request_url(current_page)
                self.update_status(f"Consultando: {url}")

                data = self.fetch_url(url)

                if ror_id:
                    self.current_results = [data]
                    self.last_raw_response = data
                    total_available = 1
                    break

                items = data.get("items", [])
                total_available = data.get("number_of_results", 0)
                self.current_results.extend(items)
                self.last_raw_response = data

                self.update_status(
                    f"Descargados {len(self.current_results)} de {total_available} registros (Página {current_page})..."
                )

                if not fetch_all or not self.is_downloading_all:
                    break
                if len(self.current_results) >= total_available or len(items) == 0:
                    break

                current_page += 1

            self.root.after(0, self.populate_results, total_available)

        except Exception as e:
            self.root.after(0, self.handle_error, str(e))

    def populate_results(self, total_available):
        for idx, item in enumerate(self.current_results):
            ror_id = item.get("id", "").replace("https://ror.org/", "")

            display_name = "Sin nombre"
            for name_obj in item.get("names", []):
                if "ror_display" in name_obj.get("types", []):
                    display_name = name_obj.get("value", "Sin nombre")
                    break
            if display_name == "Sin nombre" and item.get("names"):
                display_name = item["names"][0].get("value", "Sin nombre")

            country = ""
            locations = item.get("locations", [])
            if locations:
                country = locations[0].get("geonames_details", {}).get("country_name", "")

            types = ", ".join(item.get("types", []))
            status = item.get("status", "")

            self.tree.insert("", tk.END, iid=str(idx), values=(ror_id, display_name, country, types, status))

        self.btn_search.config(state=tk.NORMAL)
        self.btn_stop.config(state=tk.DISABLED)
        self.is_downloading_all = False

        if self.current_results:
            self.btn_export.config(state=tk.NORMAL)
            self.tree.selection_set("0")
            self.on_select_organization(None)
            self.status_var.set(
                f"Completado: Mostrando {len(self.current_results)} registros de un total de {total_available} encontrados."
            )
        else:
            self.lbl_record_header.config(text="Sin resultados")
            self.status_var.set("No se encontraron resultados para los criterios especificados.")

    def on_select_organization(self, event):
        selected = self.tree.selection()
        if not selected:
            return
        idx = int(selected[0])
        org_data = self.current_results[idx]

        # Actualizar pestaña tipo Base de Datos
        self.populate_db_record(org_data)

        # Actualizar pestaña JSON Raw
        formatted_json = json.dumps(org_data, indent=4, ensure_ascii=False)
        self.txt_json.delete("1.0", tk.END)
        self.txt_json.insert("1.0", formatted_json)

    def export_json(self):
        if not self.current_results:
            return

        file_path = filedialog.asksaveasfilename(
            defaultextension=".json",
            filetypes=[("Archivos JSON", "*.json"), ("Todos los archivos", "*.*")],
            title="Guardar toda la información descargada",
            initialfile="ror_resultados_completos.json"
        )

        if file_path:
            try:
                export_payload = {
                    "total_descargados": len(self.current_results),
                    "organizaciones": self.current_results
                }
                with open(file_path, "w", encoding="utf-8") as f:
                    json.dump(export_payload, f, indent=4, ensure_ascii=False)
                messagebox.showinfo("Exportación Exitosa", f"Se guardaron {len(self.current_results)} registros completos en:\n{file_path}")
            except Exception as e:
                messagebox.showerror("Error al guardar", f"No se pudo guardar el archivo:\n{e}")

    def update_status(self, text):
        self.root.after(0, lambda: self.status_var.set(text))

    def handle_error(self, error_msg):
        self.btn_search.config(state=tk.NORMAL)
        self.btn_stop.config(state=tk.DISABLED)
        self.is_downloading_all = False
        self.status_var.set("Error en la consulta.")
        messagebox.showerror("Error de API ROR", f"Ocurrió un error al consultar la API:\n\n{error_msg}")
    def show_search_help(self):
        help_win = tk.Toplevel(self.root)
        help_win.title("Ayuda: Cómo usar los campos de búsqueda de ROR")
        help_win.geometry("760x560")
        help_win.minsize(600, 400)
        help_win.transient(self.root)

        container = ttk.Frame(help_win, padding=12)
        container.pack(fill=tk.BOTH, expand=True)

        ttk.Label(
            container,
            text="Guía de Parámetros de Consulta (API ROR v2)",
            font=("Segoe UI", 12, "bold")
        ).pack(anchor=tk.W, pady=(0, 8))

        txt_help = scrolledtext.ScrolledText(container, wrap=tk.WORD, font=("Segoe UI", 10), padx=10, pady=10)
        txt_help.pack(fill=tk.BOTH, expand=True)

        help_content = (
            "1. Query (Búsqueda general)\n"
            "   • Significado: Busca texto libre en los campos principales de la organización (nombres, acrónimos, ubicaciones, etc.) usando coincidencia por relevancia.\n"
            "   • Ejemplo: consejo superior de investigaciones cientificas\n\n"
            "2. Query.advanced (Búsqueda por campo / sintaxis avanzada)\n"
            "   • Significado: Permite apuntar a campos específicos de la estructura JSON de ROR mediante expresiones de consulta.\n"
            "   • Ejemplos:\n"
            "     - names.value:Oxford\n"
            "     - locations.geonames_details.country_code:ES\n"
            "     - types:education AND names.value:Madrid\n\n"
            "3. Affiliation (Cadena de afiliación)\n"
            "   • Significado: Diseñado para identificar una organización a partir de una cadena de afiliación académica o científica tal como aparece en un artículo o metadato.\n"
            "   • Ejemplo: Department of Physics, University of Granada, Spain\n\n"
            "4. Filter (Filtros exactos)\n"
            "   • Significado: Restringe los resultados por valores exactos en campos filtrables. Se pueden combinar varios separados por coma.\n"
            "   • Ejemplos:\n"
            "     - country.country_code:ES\n"
            "     - types:education\n"
            "     - country.country_code:ES,types:facility\n\n"
            "5. ROR ID Directo (Opcional)\n"
            "   • Significado: Consulta directamente un registro concreto por su identificador ROR (si se rellena, tiene prioridad sobre los demás filtros).\n"
            "   • Ejemplos: 02y3ad647  o  https://ror.org/02y3ad647\n\n"
            "6. Página y Descarga Masiva\n"
            "   • Página: Indica desde qué página de resultados comenzar la consulta.\n"
            "   • all_results=true: Incluye organizaciones con estado inactivo ('inactive') o retirado ('withdrawn').\n"
            "   • Descargar TODAS las páginas automáticamente: Recorre todas las páginas disponibles hasta reunir todos los registros coincidentes."
        )

        txt_help.insert("1.0", help_content)
        txt_help.configure(state=tk.DISABLED)

        btn_close = ttk.Button(container, text="Cerrar", command=help_win.destroy)
        btn_close.pack(anchor=tk.E, pady=(10, 0))

if __name__ == "__main__":
    root = tk.Tk()
    app = RORClientApp(root)
    root.mainloop()