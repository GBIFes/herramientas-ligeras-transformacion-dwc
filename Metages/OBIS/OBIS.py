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


class OBISActorsClientApp:
    def __init__(self, root):
        self.root = root
        self.root.title("Cliente API OBIS - Instituciones, Personas y Publicadores")
        self.root.geometry("1280x800")
        self.root.minsize(980, 640)

        self.base_url = "https://api.obis.org/v3"
        self.raw_records = []
        self.extracted_rows = []
        self.is_downloading_all = False

        self.setup_ui()

    def setup_ui(self):
        style = ttk.Style()
        style.theme_use("clam")

        # --- PANEL SUPERIOR: PARÁMETROS DE CONSULTA ---
        search_frame = ttk.LabelFrame(self.root, text="Parámetros de Consulta OBIS (Instituciones / Personas / Publicadores)", padding=10)
        search_frame.pack(fill=tk.X, padx=10, pady=5)

        ttk.Label(search_frame, text="Endpoint origen:").grid(row=0, column=0, sticky=tk.W, pady=3)
        self.combo_endpoint = ttk.Combobox(
            search_frame,
            values=["institute", "dataset", "occurrence"],
            state="readonly",
            width=16
        )
        self.combo_endpoint.set("institute")
        self.combo_endpoint.grid(row=0, column=1, sticky=tk.W, padx=5, pady=3)

        ttk.Label(search_frame, text="Enfocar vista en:").grid(row=0, column=2, sticky=tk.W, pady=3, padx=(10, 0))
        self.combo_focus = ttk.Combobox(
            search_frame,
            values=["Todos (Institución + Persona + Publicador)", "Solo Instituciones", "Solo Personas", "Solo Publicadores"],
            state="readonly",
            width=34
        )
        self.combo_focus.set("Todos (Institución + Persona + Publicador)")
        self.combo_focus.grid(row=0, column=3, sticky=tk.EW, padx=5, pady=3)
        self.combo_focus.bind("<<ComboboxSelected>>", lambda e: self.refresh_extracted_view())

        ttk.Label(search_frame, text="Filtro texto rápido:").grid(row=0, column=4, sticky=tk.W, pady=3, padx=(10, 0))
        self.entry_text_filter = ttk.Entry(search_frame, width=22)
        self.entry_text_filter.grid(row=0, column=5, sticky=tk.EW, padx=5, pady=3)
        self.entry_text_filter.bind("<KeyRelease>", lambda e: self.refresh_extracted_view())

        ttk.Label(search_frame, text="Otros argumentos (clave=valor):").grid(row=1, column=0, sticky=tk.W, pady=3)
        self.entry_extra_args = ttk.Entry(search_frame)
        self.entry_extra_args.grid(row=1, column=1, columnspan=5, sticky=tk.EW, padx=5, pady=3)

        options_frame = ttk.Frame(search_frame)
        options_frame.grid(row=2, column=0, columnspan=6, sticky=tk.EW, pady=(8, 0))

        ttk.Label(options_frame, text="Tamaño lote (size):").pack(side=tk.LEFT)
        self.spin_size = ttk.Spinbox(options_frame, from_=1, to=10000, width=7)
        self.spin_size.set(500)
        self.spin_size.pack(side=tk.LEFT, padx=(5, 15))

        ttk.Label(options_frame, text="Offset inicial:").pack(side=tk.LEFT)
        self.spin_offset = ttk.Spinbox(options_frame, from_=0, to=10000000, increment=500, width=9)
        self.spin_offset.set(0)
        self.spin_offset.pack(side=tk.LEFT, padx=(5, 15))

        self.var_fetch_all = tk.BooleanVar(value=False)
        ttk.Checkbutton(
            options_frame,
            text="Descargar TODOS los registros automáticamente",
            variable=self.var_fetch_all
        ).pack(side=tk.LEFT)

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

        self.btn_search = ttk.Button(btn_frame, text="Consultar OBIS", command=self.start_search)
        self.btn_search.pack(side=tk.LEFT, padx=5)

        search_frame.columnconfigure(3, weight=1)
        search_frame.columnconfigure(5, weight=1)

        # --- PANEL CENTRAL: LISTA DE ENTIDADES + VISOR CON PESTAÑAS ---
        paned = ttk.PanedWindow(self.root, orient=tk.HORIZONTAL)
        paned.pack(fill=tk.BOTH, expand=True, padx=10, pady=5)

        left_frame = ttk.LabelFrame(paned, text="Instituciones, Personas y Publicadores Detectados", padding=5)
        paned.add(left_frame, weight=1)

        columns = ("rol", "nombre", "identificador", "origen")
        self.tree = ttk.Treeview(left_frame, columns=columns, show="headings", selectmode="browse")
        self.tree.heading("rol", text="Categoría")
        self.tree.heading("nombre", text="Nombre / Organización / Persona")
        self.tree.heading("identificador", text="ID / Código / Rol")
        self.tree.heading("origen", text="Campo / Origen")

        self.tree.column("rol", width=115)
        self.tree.column("nombre", width=230)
        self.tree.column("identificador", width=140)
        self.tree.column("origen", width=130)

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
        self.status_var = tk.StringVar(value="Listo. Elige endpoint, añade argumentos y consulta OBIS.")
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
        help_win.title("Ayuda: Instituciones, Personas y Publicadores en OBIS")
        help_win.geometry("780x580")
        help_win.minsize(620, 420)
        help_win.transient(self.root)

        container = ttk.Frame(help_win, padding=12)
        container.pack(fill=tk.BOTH, expand=True)

        ttk.Label(
            container,
            text="Guía de Consulta — Instituciones, Personas y Publicadores (OBIS API v3)",
            font=("Segoe UI", 12, "bold")
        ).pack(anchor=tk.W, pady=(0, 8))

        txt_help = scrolledtext.ScrolledText(container, wrap=tk.WORD, font=("Segoe UI", 10), padx=10, pady=10)
        txt_help.pack(fill=tk.BOTH, expand=True)

        help_content = (
            "1. Endpoints recomendados para este enfoque\n"
            "   • institute: Devuelve directamente instituciones registradas en OBIS.\n"
            "   • dataset: Devuelve conjuntos de datos; de aquí se extraen publicadores,\n"
            "     instituciones asociadas y personas de contacto/autoría.\n"
            "   • occurrence: Devuelve registros de presencia; permite extraer códigos/IDs de\n"
            "     institución y personas asociadas al registro (según campos presentes en el JSON).\n\n"
            "2. Enfocar vista en\n"
            "   • Filtra en la tabla izquierda qué tipo de entidad quieres revisar:\n"
            "     - Solo Instituciones\n"
            "     - Solo Personas\n"
            "     - Solo Publicadores\n\n"
            "3. Otros argumentos (clave=valor)\n"
            "   • Escribe cualquier parámetro de la API de OBIS separado por comas o punto y coma.\n"
            "   • Ejemplos:\n"
            "     - En dataset: q=marine, startdate=2018-01-01\n"
            "     - En occurrence: scientificname=Thunnus thynnus, startdate=2020-01-01\n"
            "     - En institute: size=100\n\n"
            "4. Descarga completa y Exportación\n"
            "   • Activa 'Descargar TODOS los registros automáticamente' para traer todas las páginas.\n"
            "   • 'Exportar JSON Completo' guarda todos los registros brutos descargados."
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

    def build_request_url(self, offset_val, size_val):
        endpoint = self.combo_endpoint.get().strip()
        params = self.parse_extra_args(self.entry_extra_args.get())
        params["size"] = str(size_val)
        params["offset"] = str(offset_val)
        query_string = urllib.parse.urlencode(params)
        return f"{self.base_url}/{endpoint}?{query_string}"

    def fetch_url(self, url):
        headers = {"Accept": "application/json", "User-Agent": "Python-OBIS-Actors-Client/1.0"}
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
            size_val = int(self.spin_size.get())
            offset_val = int(self.spin_offset.get())
            if size_val <= 0 or offset_val < 0:
                raise ValueError("El tamaño de lote debe ser > 0 y el offset >= 0.")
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

        if self.var_fetch_all.get():
            self.is_downloading_all = True
            self.btn_stop.config(state=tk.NORMAL)

        thread = threading.Thread(target=self.execute_search, args=(offset_val, size_val), daemon=True)
        thread.start()

    def execute_search(self, start_offset, size_val):
        try:
            current_offset = start_offset
            total_available = 0
            fetch_all = self.var_fetch_all.get()

            while True:
                url = self.build_request_url(current_offset, size_val)
                self.update_status(f"Consultando: {url}")

                data = self.fetch_url(url)

                if isinstance(data, dict):
                    items = data.get("results", [])
                    total_available = data.get("total", len(items))
                elif isinstance(data, list):
                    items = data
                    total_available = len(items)
                else:
                    items = [data]
                    total_available = 1

                self.raw_records.extend(items)
                self.update_status(
                    f"Descargados {len(self.raw_records)} de {total_available} registros (offset {current_offset})..."
                )

                if not fetch_all or not self.is_downloading_all:
                    break
                if len(items) < size_val or len(self.raw_records) >= total_available:
                    break

                current_offset += size_val

            self.root.after(0, self.finish_download, total_available)

        except Exception as e:
            self.root.after(0, self.handle_error, str(e))

    def extract_actors_from_record(self, record, endpoint):
        """Extrae instituciones, personas y publicadores desde un registro de OBIS."""
        found = []
        if not isinstance(record, dict):
            return found

        if endpoint == "institute":
            inst_name = record.get("name") or record.get("title") or "Institución sin nombre"
            inst_id = str(record.get("id") or record.get("_id") or "")
            found.append({
                "category": "Institución",
                "name": str(inst_name),
                "identifier": inst_id,
                "source": "institute",
                "detail_obj": record
            })
            return found

        # Publicadores en dataset / occurrence
        pub = record.get("publisher")
        if isinstance(pub, dict):
            pub_name = pub.get("name") or pub.get("title") or str(pub)
            pub_id = str(pub.get("id") or "")
            found.append({
                "category": "Publicador",
                "name": str(pub_name),
                "identifier": pub_id,
                "source": "publisher",
                "detail_obj": pub
            })
        elif isinstance(pub, str) and pub.strip():
            found.append({
                "category": "Publicador",
                "name": pub.strip(),
                "identifier": "",
                "source": "publisher",
                "detail_obj": {"publisher": pub.strip(), "parent_record": record}
            })

        # Instituciones asociadas en dataset / occurrence
        institutes_list = record.get("institutes")
        if isinstance(institutes_list, list):
            for inst in institutes_list:
                if isinstance(inst, dict):
                    found.append({
                        "category": "Institución",
                        "name": str(inst.get("name") or inst.get("title") or inst),
                        "identifier": str(inst.get("id") or ""),
                        "source": "institutes[]",
                        "detail_obj": inst
                    })
                elif inst:
                    found.append({
                        "category": "Institución",
                        "name": str(inst),
                        "identifier": "",
                        "source": "institutes[]",
                        "detail_obj": {"institute": inst, "parent_record": record}
                    })

        for inst_key in ("institutionCode", "institutionID"):
            val = record.get(inst_key)
            if val:
                found.append({
                    "category": "Institución",
                    "name": str(val),
                    "identifier": inst_key,
                    "source": inst_key,
                    "detail_obj": {inst_key: val, "parent_record": record}
                })

        # Personas (contactos, creadores, responsables de registro)
        for list_key, role_label in [("contacts", "Contacto"), ("creators", "Creador"), ("metadata_contacts", "Contacto metadatos")]:
            plist = record.get(list_key)
            if isinstance(plist, list):
                for p in plist:
                    if isinstance(p, dict):
                        full_name = (
                            p.get("individualName")
                            or p.get("name")
                            or " ".join(x for x in [p.get("firstName"), p.get("lastName")] if x)
                            or str(p)
                        )
                        ident = str(p.get("email") or p.get("userId") or p.get("role") or "")
                        found.append({
                            "category": "Persona",
                            "name": str(full_name),
                            "identifier": ident,
                            "source": f"{list_key} ({role_label})",
                            "detail_obj": p
                        })
                    elif p:
                        found.append({
                            "category": "Persona",
                            "name": str(p),
                            "identifier": role_label,
                            "source": list_key,
                            "detail_obj": {"person": p, "parent_record": record}
                        })

        for person_field in ("recordedBy", "identifiedBy"):
            pval = record.get(person_field)
            if pval:
                found.append({
                    "category": "Persona",
                    "name": str(pval),
                    "identifier": person_field,
                    "source": person_field,
                    "detail_obj": {person_field: pval, "parent_record": record}
                })

        return found

    def finish_download(self, total_available):
        self.btn_search.config(state=tk.NORMAL)
        self.btn_stop.config(state=tk.DISABLED)
        self.is_downloading_all = False

        endpoint = self.combo_endpoint.get().strip()
        all_actors = []
        for rec in self.raw_records:
            all_actors.extend(self.extract_actors_from_record(rec, endpoint))

        self.extracted_rows = all_actors
        if self.raw_records:
            self.btn_export.config(state=tk.NORMAL)

        self.refresh_extracted_view()
        self.status_var.set(
            f"Completado: {len(self.raw_records)} registros brutos descargados (total reportado: {total_available}) "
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
        self.combo_endpoint.set("institute")
        self.combo_focus.set("Todos (Institución + Persona + Publicador)")
        self.entry_text_filter.delete(0, tk.END)
        self.entry_extra_args.delete(0, tk.END)
        self.spin_size.set(500)
        self.spin_offset.set(0)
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
        self.status_var.set("Deteniendo descarga tras completar el lote actual...")

    def export_json(self):
        if not self.raw_records:
            return

        file_path = filedialog.asksaveasfilename(
            defaultextension=".json",
            filetypes=[("Archivos JSON", "*.json"), ("Todos los archivos", "*.*")],
            title="Guardar toda la información descargada de OBIS",
            initialfile="obis_actores_completo.json"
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
        self.status_var.set("Error en la consulta a OBIS.")
        messagebox.showerror("Error de API OBIS", f"Ocurrió un error al consultar OBIS:\n\n{error_msg}")


if __name__ == "__main__":
    root = tk.Tk()
    app = OBISActorsClientApp(root)
    root.mainloop()