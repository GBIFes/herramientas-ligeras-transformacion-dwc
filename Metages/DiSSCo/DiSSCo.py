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


class DiSSCoActorsClientApp:
    def __init__(self, root):
        self.root = root
        self.root.title("Cliente API DiSSCo.eu - Instituciones, Personas y Publicadores")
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
            text="Parámetros de Consulta DiSSCo (Instituciones / Personas / Publicadores)",
            padding=10
        )
        search_frame.pack(fill=tk.X, padx=10, pady=5)

        # Fila 0: Entorno base y Endpoint
        ttk.Label(search_frame, text="Servidor API:").grid(row=0, column=0, sticky=tk.W, pady=3)
        self.combo_base_url = ttk.Combobox(
            search_frame,
            values=[
                "https://sandbox.dissco.tech/api",
                "https://api.dissco.eu/api"
            ],
            width=28
        )
        self.combo_base_url.set("https://sandbox.dissco.tech/api")
        self.combo_base_url.grid(row=0, column=1, sticky=tk.EW, padx=5, pady=3)

        ttk.Label(search_frame, text="Endpoint:").grid(row=0, column=2, sticky=tk.W, pady=3, padx=(10, 0))
        self.combo_endpoint = ttk.Combobox(
            search_frame,
            values=[
                "digital-specimen/v1",
                "source-system/v1",
                "annotation/v1",
                "virtual-collection/v1",
                "mas/v1"
            ],
            width=22
        )
        self.combo_endpoint.set("digital-specimen/v1")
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

        # Fila 1: ID directo (Handle / DOI) y Filtro de texto rápido
        ttk.Label(search_frame, text="ID / Handle directo (Opcional):").grid(row=1, column=0, sticky=tk.W, pady=3)
        self.entry_direct_id = ttk.Entry(search_frame, width=28)
        self.entry_direct_id.grid(row=1, column=1, sticky=tk.EW, padx=5, pady=3)

        ttk.Label(search_frame, text="Filtro texto rápido (local):").grid(row=1, column=2, sticky=tk.W, pady=3, padx=(10, 0))
        self.entry_text_filter = ttk.Entry(search_frame, width=22)
        self.entry_text_filter.grid(row=1, column=3, columnspan=3, sticky=tk.EW, padx=5, pady=3)
        self.entry_text_filter.bind("<KeyRelease>", lambda e: self.refresh_extracted_view())

        # Fila 2: Cualquier argumento adicional (clave=valor)
        ttk.Label(search_frame, text="Argumentos API (clave=valor):").grid(row=2, column=0, sticky=tk.W, pady=3)
        self.entry_extra_args = ttk.Entry(search_frame)
        self.entry_extra_args.grid(row=2, column=1, columnspan=5, sticky=tk.EW, padx=5, pady=3)

        # Fila 3: Paginación (pageNumber / pageSize) y descarga automática
        options_frame = ttk.Frame(search_frame)
        options_frame.grid(row=3, column=0, columnspan=6, sticky=tk.EW, pady=(8, 0))

        ttk.Label(options_frame, text="Página inicial (pageNumber):").pack(side=tk.LEFT)
        self.spin_page = ttk.Spinbox(options_frame, from_=1, to=100000, width=7)
        self.spin_page.set(1)
        self.spin_page.pack(side=tk.LEFT, padx=(5, 15))

        ttk.Label(options_frame, text="Tamaño página (pageSize):").pack(side=tk.LEFT)
        self.spin_size = ttk.Spinbox(options_frame, from_=1, to=1000, width=7)
        self.spin_size.set(50)
        self.spin_size.pack(side=tk.LEFT, padx=(5, 15))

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

        self.btn_search = ttk.Button(btn_frame, text="Consultar DiSSCo", command=self.start_search)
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
        self.tree.heading("identificador", text="ID / ROR / ORCID / Rol")
        self.tree.heading("origen", text="Campo / Origen OpenDS")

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
        self.status_var = tk.StringVar(value="Listo. Configura la consulta a DiSSCo o abre 'Ayuda de Búsqueda'.")
        status_bar = ttk.Label(self.root, textvariable=self.status_var, relief=tk.SUNKEN, anchor=tk.W, padding=(5, 2))
        status_bar.pack(fill=tk.X, side=tk.BOTTOM)

        for entry in [self.entry_direct_id, self.entry_text_filter, self.entry_extra_args]:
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
        help_win.title("Ayuda: Cómo consultar DiSSCo.eu")
        help_win.geometry("800x600")
        help_win.minsize(640, 440)
        help_win.transient(self.root)

        container = ttk.Frame(help_win, padding=12)
        container.pack(fill=tk.BOTH, expand=True)

        ttk.Label(
            container,
            text="Guía de Consulta — DiSSCo Digital Specimen & OpenDS API",
            font=("Segoe UI", 12, "bold")
        ).pack(anchor=tk.W, pady=(0, 8))

        txt_help = scrolledtext.ScrolledText(container, wrap=tk.WORD, font=("Segoe UI", 10), padx=10, pady=10)
        txt_help.pack(fill=tk.BOTH, expand=True)

        help_content = (
            "1. Servidor API y Endpoint\n"
            "   • Servidor API: Puedes usar el entorno Sandbox (https://sandbox.dissco.tech/api) o\n"
            "     producción (https://api.dissco.eu/api), o escribir una URL base personalizada.\n"
            "   • Endpoints principales:\n"
            "     - digital-specimen/v1: Especímenes digitales (contienen institución custodia,\n"
            "       agentes/colectores/determinadores y publicador/sistema fuente).\n"
            "     - source-system/v1: Sistemas fuente / instituciones publicadoras conectadas a DiSSCo.\n"
            "     - annotation/v1: Anotaciones sobre especímenes y sus autores/agentes.\n"
            "     - virtual-collection/v1: Colecciones virtuales y sus responsables.\n\n"
            "2. ID / Handle directo (Opcional)\n"
            "   • Si conoces el identificador persistente (DOI / Handle, ej. 20.5000.1025/AAA-111-BBB),\n"
            "     escríbelo aquí para consultar ese recurso directamente.\n\n"
            "3. Argumentos API (clave=valor)\n"
            "   • Permite pasar cualquier parámetro admitido por el endpoint separado por comas o punto y coma.\n"
            "   • Ejemplos en digital-specimen/v1:\n"
            "     - q=Quercus\n"
            "     - organisationId=https://ror.org/02y3ad647\n"
            "     - country=Spain\n"
            "     - discipline=Botany\n\n"
            "4. Extracción de Instituciones, Personas y Publicadores\n"
            "   • El programa inspecciona los campos OpenDS / Darwin Core / Dublin Core del JSON\n"
            "     (ods:organisationName, ods:organisationID, ods:hasAgents, dwc:recordedBy,\n"
            "     dwc:identifiedBy, dcterms:publisher, ods:sourceSystemName, etc.) y los clasifica\n"
            "     en Instituciones, Personas y Publicadores."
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
        direct_id = self.entry_direct_id.get().strip()

        if direct_id:
            clean_id = (
                direct_id.replace("https://doi.org/", "")
                .replace("http://doi.org/", "")
                .replace("https://hdl.handle.net/", "")
                .strip("/")
            )
            return f"{base}/{endpoint}/{clean_id}"

        params = self.parse_extra_args(self.entry_extra_args.get())
        params["pageNumber"] = str(page_num)
        params["pageSize"] = str(page_size)

        query_string = urllib.parse.urlencode(params)
        return f"{base}/{endpoint}?{query_string}"

    def fetch_url(self, url):
        headers = {
            "Accept": "application/vnd.api+json, application/json",
            "User-Agent": "Python-DiSSCo-Actors-Client/1.0"
        }
        if HAS_REQUESTS:
            response = requests.get(url, headers=headers, timeout=30)
            response.raise_for_status()
            return response.json()
        else:
            req = urllib.request.Request(url, headers=headers)
            with urllib.request.urlopen(req, timeout=30) as resp:
                return json.loads(resp.read().decode("utf-8"))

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

        if self.var_fetch_all.get() and not self.entry_direct_id.get().strip():
            self.is_downloading_all = True
            self.btn_stop.config(state=tk.NORMAL)

        thread = threading.Thread(target=self.execute_search, args=(page_num, page_size), daemon=True)
        thread.start()

    def execute_search(self, start_page, page_size):
        try:
            current_page = start_page
            total_records = 0
            fetch_all = self.var_fetch_all.get() and not self.entry_direct_id.get().strip()

            while True:
                url = self.build_request_url(current_page, page_size)
                self.update_status(f"Consultando: {url}")

                payload = self.fetch_url(url)

                # JSON:API de DiSSCo devuelve 'data' (lista o dict único) y opcionalmente 'meta' / 'links'
                if isinstance(payload, dict) and "data" in payload:
                    data_part = payload["data"]
                    meta_part = payload.get("meta", {})
                    links_part = payload.get("links", {})

                    if isinstance(data_part, list):
                        items = data_part
                    elif isinstance(data_part, dict):
                        items = [data_part]
                    else:
                        items = []

                    total_records = (
                        meta_part.get("totalRecords")
                        or meta_part.get("total")
                        or len(items)
                    )
                    has_next = bool(links_part.get("next"))
                elif isinstance(payload, list):
                    items = payload
                    total_records = len(items)
                    has_next = False
                else:
                    items = [payload]
                    total_records = 1
                    has_next = False

                self.raw_records.extend(items)
                self.update_status(
                    f"Descargados {len(self.raw_records)} registros (Página {current_page}, total reportado: {total_records})..."
                )

                if not fetch_all or not self.is_downloading_all:
                    break
                if not items or (not has_next and len(items) < page_size):
                    break

                current_page += 1

            self.root.after(0, self.finish_download, total_records)

        except Exception as e:
            self.root.after(0, self.handle_error, str(e))

    def _get_attr_dict(self, record):
        """Obtiene el diccionario de atributos (soportando estructura JSON:API con 'attributes' o plano)."""
        if not isinstance(record, dict):
            return {}
        if isinstance(record.get("attributes"), dict):
            return record["attributes"]
        return record

    def extract_actors_from_record(self, record):
        """Extrae instituciones, personas y publicadores de un registro OpenDS/JSON:API de DiSSCo."""
        found = []
        if not isinstance(record, dict):
            return found

        attrs = self._get_attr_dict(record)
        rec_id = str(record.get("id") or attrs.get("@id") or attrs.get("dcterms:identifier") or "")

        # 1. Instituciones (campos OpenDS / Darwin Core)
        org_name = attrs.get("ods:organisationName") or attrs.get("dwc:institutionCode") or attrs.get("schema:name")
        org_id = attrs.get("ods:organisationID") or attrs.get("dwc:institutionID") or ""
        if org_name or org_id:
            found.append({
                "category": "Institución",
                "name": str(org_name or org_id),
                "identifier": str(org_id or rec_id),
                "source": "ods:organisationName / ID",
                "detail_obj": record
            })

        # 2. Publicadores / Sistemas fuente (Source System / Publisher)
        pub_name = (
            attrs.get("dcterms:publisher")
            or attrs.get("ods:sourceSystemName")
            or attrs.get("ods:sourceSystemID")
        )
        pub_id = attrs.get("ods:sourceSystemID") or ""
        if pub_name:
            found.append({
                "category": "Publicador",
                "name": str(pub_name),
                "identifier": str(pub_id),
                "source": "dcterms:publisher / sourceSystem",
                "detail_obj": record
            })

        # Si el endpoint consultado es source-system/v1, el propio registro representa un publicador/sistema fuente
        if record.get("type") in ("ods:SourceSystem", "sourceSystem"):
            ss_name = attrs.get("schema:name") or attrs.get("ods:name") or rec_id
            found.append({
                "category": "Publicador",
                "name": str(ss_name),
                "identifier": rec_id,
                "source": "ods:SourceSystem",
                "detail_obj": record
            })

        # 3. Agentes OpenDS (ods:hasAgents -> pueden ser personas u organizaciones con roles)
        agents = attrs.get("ods:hasAgents")
        if isinstance(agents, list):
            for ag in agents:
                if not isinstance(ag, dict):
                    continue
                ag_type = str(ag.get("@type") or ag.get("type") or "")
                ag_name = ag.get("schema:name") or ag.get("name") or ag.get("@id") or "Agente sin nombre"
                ag_id = str(ag.get("@id") or ag.get("ods:agentID") or "")
                roles = ag.get("ods:hasRoles") or []
                role_names = []
                if isinstance(roles, list):
                    for r in roles:
                        if isinstance(r, dict) and r.get("schema:roleName"):
                            role_names.append(str(r["schema:roleName"]))
                        elif isinstance(r, str):
                            role_names.append(r)
                role_str = ", ".join(role_names)

                if "Organization" in ag_type or "Organisation" in ag_type:
                    cat = "Institución"
                else:
                    cat = "Persona"

                found.append({
                    "category": cat,
                    "name": str(ag_name),
                    "identifier": ag_id or role_str,
                    "source": f"ods:hasAgents ({role_str or ag_type or 'agente'})",
                    "detail_obj": ag
                })

        # 4. Campos clásicos Darwin Core de personas (colectores / determinadores)
        for dwc_person_key in ("dwc:recordedBy", "dwc:identifiedBy", "dcterms:creator"):
            val = attrs.get(dwc_person_key)
            if val:
                found.append({
                    "category": "Persona",
                    "name": str(val),
                    "identifier": dwc_person_key,
                    "source": dwc_person_key,
                    "detail_obj": record
                })

        # 5. Entidades embebidas en 'ods:hasEntityRelationships'
        rels = attrs.get("ods:hasEntityRelationships")
        if isinstance(rels, list):
            for rel in rels:
                if not isinstance(rel, dict):
                    continue
                rel_type = str(rel.get("dwc:relationshipOfResource") or "")
                target_id = str(rel.get("dwc:relatedResourceID") or rel.get("ods:relatedResourceURI") or "")
                if any(k in rel_type.lower() for k in ("institution", "organisation", "owner", "custodian")):
                    found.append({
                        "category": "Institución",
                        "name": target_id or rel_type,
                        "identifier": rel_type,
                        "source": "ods:hasEntityRelationships",
                        "detail_obj": rel
                    })
                elif any(k in rel_type.lower() for k in ("collector", "identifier", "person", "author", "creator")):
                    found.append({
                        "category": "Persona",
                        "name": target_id or rel_type,
                        "identifier": rel_type,
                        "source": "ods:hasEntityRelationships",
                        "detail_obj": rel
                    })

        return found

    def finish_download(self, total_records):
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
            f"Completado: {len(self.raw_records)} registros descargados (total reportado: {total_records}) "
            f"| {len(self.extracted_rows)} entidades (instituciones/personas/publicadores) detectadas."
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

        # Mostrar metadatos de nivel raíz (id, type) y desglosar 'attributes' si existe
        for root_key, root_val in obj.items():
            if root_key == "attributes" and isinstance(root_val, dict):
                for attr_k, attr_v in root_val.items():
                    if isinstance(attr_v, dict):
                        for sub_k, sub_v in attr_v.items():
                            self.db_tree.insert(
                                "",
                                tk.END,
                                values=(
                                    attr_k,
                                    str(sub_k),
                                    json.dumps(sub_v, ensure_ascii=False) if isinstance(sub_v, (dict, list)) else str(sub_v),
                                    "objeto"
                                )
                            )
                    elif isinstance(attr_v, list):
                        for i, elem in enumerate(attr_v, start=1):
                            self.db_tree.insert(
                                "",
                                tk.END,
                                values=(
                                    attr_k,
                                    f"{attr_k}[{i}]",
                                    json.dumps(elem, ensure_ascii=False) if isinstance(elem, (dict, list)) else str(elem),
                                    "lista"
                                )
                            )
                    else:
                        self.db_tree.insert(
                            "",
                            tk.END,
                            values=("attributes", str(attr_k), "" if attr_v is None else str(attr_v), type(attr_v).__name__)
                        )
            elif isinstance(root_val, dict):
                for sub_k, sub_v in root_val.items():
                    self.db_tree.insert(
                        "",
                        tk.END,
                        values=(
                            root_key,
                            str(sub_k),
                            json.dumps(sub_v, ensure_ascii=False) if isinstance(sub_v, (dict, list)) else str(sub_v),
                            "objeto"
                        )
                    )
            elif isinstance(root_val, list):
                for i, elem in enumerate(root_val, start=1):
                    self.db_tree.insert(
                        "",
                        tk.END,
                        values=(
                            root_key,
                            f"{root_key}[{i}]",
                            json.dumps(elem, ensure_ascii=False) if isinstance(elem, (dict, list)) else str(elem),
                            "lista"
                        )
                    )
            else:
                self.db_tree.insert(
                    "",
                    tk.END,
                    values=("recurso", str(root_key), "" if root_val is None else str(root_val), type(root_val).__name__)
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
        self.combo_endpoint.set("digital-specimen/v1")
        self.combo_focus.set("Todos (Institución + Persona + Publicador)")
        self.entry_direct_id.delete(0, tk.END)
        self.entry_text_filter.delete(0, tk.END)
        self.entry_extra_args.delete(0, tk.END)
        self.spin_page.set(1)
        self.spin_size.set(50)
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
            title="Guardar toda la información descargada de DiSSCo",
            initialfile="dissco_actores_completo.json"
        )

        if file_path:
            try:
                payload = {
                    "servidor": self.combo_base_url.get(),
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
        self.status_var.set("Error en la consulta a DiSSCo.")
        messagebox.showerror("Error de API DiSSCo", f"Ocurrió un error al consultar DiSSCo:\n\n{error_msg}")


if __name__ == "__main__":
    root = tk.Tk()
    app = DiSSCoActorsClientApp(root)
    root.mainloop()