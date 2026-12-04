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


class IndexHerbariorumClientApp:
    def __init__(self, root):
        self.root = root
        self.root.title("Cliente API Index Herbariorum - Instituciones (Herbarios) y Personas")
        self.root.geometry("1280x810")
        self.root.minsize(980, 640)

        self.base_url = "https://sweetgum.nybg.org/science/api/v1"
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
            text="Parámetros de Consulta Index Herbariorum (Herbarios / Personal)",
            padding=10
        )
        search_frame.pack(fill=tk.X, padx=10, pady=5)

        # Fila 0: Endpoint, Código de Herbario directo y País
        ttk.Label(search_frame, text="Endpoint:").grid(row=0, column=0, sticky=tk.W, pady=3)
        self.combo_endpoint = ttk.Combobox(
            search_frame,
            values=["institutions", "staff"],
            state="readonly",
            width=18
        )
        self.combo_endpoint.set("institutions")
        self.combo_endpoint.grid(row=0, column=1, sticky=tk.EW, padx=5, pady=3)

        ttk.Label(search_frame, text="Código Herbario directo (ej. MA, NY, K):").grid(
            row=0, column=2, sticky=tk.W, pady=3, padx=(10, 0)
        )
        self.entry_code = ttk.Entry(search_frame, width=22)
        self.entry_code.grid(row=0, column=3, sticky=tk.EW, padx=5, pady=3)

        ttk.Label(search_frame, text="País (country, ej. Spain):").grid(
            row=0, column=4, sticky=tk.W, pady=3, padx=(10, 0)
        )
        self.entry_country = ttk.Entry(search_frame, width=24)
        self.entry_country.grid(row=0, column=5, sticky=tk.EW, padx=5, pady=3)

        # Fila 1: Enfoque de vista y Filtro rápido local
        ttk.Label(search_frame, text="Enfocar vista en:").grid(row=1, column=0, sticky=tk.W, pady=3)
        self.combo_focus = ttk.Combobox(
            search_frame,
            values=["Todos (Institución + Persona)", "Solo Instituciones (Herbarios)", "Solo Personas (Staff)"],
            state="readonly",
            width=26
        )
        self.combo_focus.set("Todos (Institución + Persona)")
        self.combo_focus.grid(row=1, column=1, sticky=tk.EW, padx=5, pady=3)
        self.combo_focus.bind("<<ComboboxSelected>>", lambda e: self.refresh_extracted_view())

        ttk.Label(search_frame, text="Filtro texto rápido (local):").grid(
            row=1, column=2, sticky=tk.W, pady=3, padx=(10, 0)
        )
        self.entry_text_filter = ttk.Entry(search_frame, width=26)
        self.entry_text_filter.grid(row=1, column=3, columnspan=3, sticky=tk.EW, padx=5, pady=3)
        self.entry_text_filter.bind("<KeyRelease>", lambda e: self.refresh_extracted_view())

        # Fila 2: Cualquier argumento adicional (clave=valor)
        ttk.Label(search_frame, text="Otros argumentos (clave=valor):").grid(row=2, column=0, sticky=tk.W, pady=3)
        self.entry_extra_args = ttk.Entry(search_frame)
        self.entry_extra_args.grid(row=2, column=1, columnspan=5, sticky=tk.EW, padx=5, pady=3)

        # Fila 3: Paginación opcional (limit / offset)
        options_frame = ttk.Frame(search_frame)
        options_frame.grid(row=3, column=0, columnspan=6, sticky=tk.EW, pady=(8, 0))

        self.var_use_paging = tk.BooleanVar(value=True)
        ttk.Checkbutton(
            options_frame,
            text="Usar paginación (limit / offset)",
            variable=self.var_use_paging
        ).pack(side=tk.LEFT, padx=(0, 15))

        ttk.Label(options_frame, text="Límite (limit):").pack(side=tk.LEFT)
        self.spin_limit = ttk.Spinbox(options_frame, from_=1, to=5000, width=6)
        self.spin_limit.set(100)
        self.spin_limit.pack(side=tk.LEFT, padx=(5, 15))

        ttk.Label(options_frame, text="Offset inicial:").pack(side=tk.LEFT)
        self.spin_offset = ttk.Spinbox(options_frame, from_=0, to=1000000, increment=100, width=8)
        self.spin_offset.set(0)
        self.spin_offset.pack(side=tk.LEFT, padx=(5, 15))

        self.var_fetch_all = tk.BooleanVar(value=False)
        ttk.Checkbutton(
            options_frame,
            text="Descargar TODOS los lotes automáticamente",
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

        self.btn_export = ttk.Button(btn_frame, text="Exportar JSON Completo", command=self.export_json, state=tk.DISABLED)
        self.btn_export.pack(side=tk.LEFT, padx=5)

        self.btn_search = ttk.Button(btn_frame, text="Consultar Index Herbariorum", command=self.start_search)
        self.btn_search.pack(side=tk.LEFT, padx=5)

        search_frame.columnconfigure(1, weight=1)
        search_frame.columnconfigure(3, weight=1)
        search_frame.columnconfigure(5, weight=1)

        # --- PANEL CENTRAL: ENTIDADES DETECTADAS + VISOR CON PESTAÑAS ---
        paned = ttk.PanedWindow(self.root, orient=tk.HORIZONTAL)
        paned.pack(fill=tk.BOTH, expand=True, padx=10, pady=5)

        left_frame = ttk.LabelFrame(paned, text="Instituciones (Herbarios) y Personas Detectadas", padding=5)
        paned.add(left_frame, weight=1)

        columns = ("rol", "nombre", "identificador", "origen")
        self.tree = ttk.Treeview(left_frame, columns=columns, show="headings", selectmode="browse")
        self.tree.heading("rol", text="Categoría")
        self.tree.heading("nombre", text="Herbario / Organización / Persona")
        self.tree.heading("identificador", text="Código / País / Correo")
        self.tree.heading("origen", text="Origen")

        self.tree.column("rol", width=110)
        self.tree.column("nombre", width=235)
        self.tree.column("identificador", width=155)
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
        self.status_var = tk.StringVar(value="Listo. Configura tu consulta a Index Herbariorum o abre 'Ayuda de Búsqueda'.")
        status_bar = ttk.Label(self.root, textvariable=self.status_var, relief=tk.SUNKEN, anchor=tk.W, padding=(5, 2))
        status_bar.pack(fill=tk.X, side=tk.BOTTOM)

        for entry in [
            self.entry_code, self.entry_country, self.entry_text_filter, self.entry_extra_args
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
        help_win.title("Ayuda: Cómo consultar Index Herbariorum")
        help_win.geometry("800x600")
        help_win.minsize(640, 440)
        help_win.transient(self.root)

        container = ttk.Frame(help_win, padding=12)
        container.pack(fill=tk.BOTH, expand=True)

        ttk.Label(
            container,
            text="Guía de Consulta — Index Herbariorum REST API (NYBG)",
            font=("Segoe UI", 12, "bold")
        ).pack(anchor=tk.W, pady=(0, 8))

        txt_help = scrolledtext.ScrolledText(container, wrap=tk.WORD, font=("Segoe UI", 10), padx=10, pady=10)
        txt_help.pack(fill=tk.BOTH, expand=True)

        help_content = (
            "1. Endpoints principales\n"
            "   • institutions: Devuelve los herbarios / instituciones registradas y sus datos.\n"
            "   • staff: Devuelve las personas (curadores, directores, investigadores) asociadas\n"
            "     a los herbarios.\n\n"
            "2. Código Herbario directo (ej. MA, NY, K, P)\n"
            "   • Si introduces el código estándar de un herbario (por ejemplo MA para el Real Jardín\n"
            "     Botánico de Madrid), consulta directamente /institutions/{code} (o /staff/{code}).\n\n"
            "3. País y Otros argumentos (clave=valor)\n"
            "   • País (country): Filtra por país en inglés, por ejemplo Spain, France, Mexico.\n"
            "   • Otros argumentos: Cualquier parámetro adicional separado por comas o punto y coma,\n"
            "     por ejemplo:\n"
            "     - organization=Real Jardín Botánico\n"
            "     - state=Madrid\n"
            "     - code=MA\n\n"
            "4. Paginación y Detener Consulta\n"
            "   • Usa 'Usar paginación (limit / offset)' con un límite moderado (ej. 100) para evitar\n"
            "     respuestas demasiado grandes en una sola petición.\n"
            "   • Pulsa 'Detener Consulta' en cualquier momento para cancelar la operación."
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

    def build_request_url(self, offset_val, limit_val):
        endpoint = self.combo_endpoint.get().strip().strip("/")
        herb_code = self.entry_code.get().strip()
        country = self.entry_country.get().strip()
        params = self.parse_extra_args(self.entry_extra_args.get())

        if herb_code:
            encoded_code = urllib.parse.quote(herb_code, safe="")
            qs = urllib.parse.urlencode(params)
            return f"{self.base_url}/{endpoint}/{encoded_code}" + (f"?{qs}" if qs else "")

        if country:
            params["country"] = country

        if self.var_use_paging.get():
            params["limit"] = str(limit_val)
            params["offset"] = str(offset_val)

        qs = urllib.parse.urlencode(params)
        return f"{self.base_url}/{endpoint}" + (f"?{qs}" if qs else "")

    def fetch_url(self, url):
        headers = {"Accept": "application/json", "User-Agent": "Python-IndexHerbariorum-Client/1.0"}
        if HAS_REQUESTS:
            response = requests.get(url, headers=headers, timeout=60)
            if not response.ok:
                detail = response.text[:500].strip()
                raise RuntimeError(f"HTTP {response.status_code} en {url}\nDetalle servidor: {detail}")
            raw_text = response.text
        else:
            req = urllib.request.Request(url, headers=headers)
            try:
                with urllib.request.urlopen(req, timeout=60) as resp:
                    raw_text = resp.read().decode("utf-8", errors="replace")
            except urllib.error.HTTPError as e:
                detail = e.read().decode("utf-8", errors="replace")[:500].strip()
                raise RuntimeError(f"HTTP {e.code} en {url}\nDetalle servidor: {detail}") from e

        try:
            return json.loads(raw_text)
        except json.JSONDecodeError as e:
            try:
                with open("debug_ih_error.txt", "w", encoding="utf-8") as f:
                    f.write(raw_text)
                saved_msg = "Se guardó la respuesta en 'debug_ih_error.txt'."
            except Exception:
                saved_msg = "No se pudo guardar 'debug_ih_error.txt'."
            snippet = raw_text[max(0, e.pos - 120): e.pos + 120]
            raise RuntimeError(
                f"{e}\n{saved_msg}\nFragmento cercano: {snippet}"
            ) from e

    def reset_controls_ui(self, status_text=None):
        def _apply():
            self.btn_search.config(state=tk.NORMAL)
            self.btn_stop.config(text="Detener Consulta", state=tk.DISABLED)
            self.is_downloading_all = False
            self.cancel_requested = False
            if status_text:
                self.status_var.set(status_text)
        self.root.after(0, _apply)

    def start_search(self):
        try:
            self.parse_extra_args(self.entry_extra_args.get())
            limit_val = int(self.spin_limit.get())
            offset_val = int(self.spin_offset.get())
            if limit_val <= 0 or offset_val < 0:
                raise ValueError("El límite debe ser mayor que 0 y el offset mayor o igual que 0.")
        except Exception as e:
            messagebox.showerror("Parámetros inválidos", str(e))
            return

        self.cancel_requested = False
        self.is_downloading_all = bool(self.var_fetch_all.get() and self.var_use_paging.get() and not self.entry_code.get().strip())

        self.btn_search.config(state=tk.DISABLED)
        self.btn_stop.config(text="Detener Consulta", state=tk.NORMAL)
        self.btn_export.config(state=tk.DISABLED)
        self.tree.delete(*self.tree.get_children())
        self.db_tree.delete(*self.db_tree.get_children())
        self.lbl_record_header.config(text="Cargando...")
        self.txt_json.delete("1.0", tk.END)
        self.raw_records = []
        self.extracted_rows = []

        thread = threading.Thread(target=self.execute_search, args=(offset_val, limit_val), daemon=True)
        thread.start()

    def _normalize_items(self, payload):
        if isinstance(payload, list):
            return payload
        if isinstance(payload, dict):
            for key in ("data", "results", "items"):
                if isinstance(payload.get(key), list):
                    return payload[key]
                if isinstance(payload.get(key), dict):
                    return [payload[key]]
            return [payload]
        return [payload]

    def execute_search(self, start_offset, limit_val):
        try:
            herb_code = self.entry_code.get().strip()
            endpoint = self.combo_endpoint.get().strip()
            fetch_all = self.var_fetch_all.get() and self.var_use_paging.get() and not herb_code

            current_offset = start_offset
            seen_fp = set()

            while not self.cancel_requested:
                url = self.build_request_url(current_offset, limit_val)
                self.update_status(f"Consultando: {url}")

                payload = self.fetch_url(url)
                if self.cancel_requested:
                    self.reset_controls_ui("Consulta detenida por el usuario.")
                    return

                items = self._normalize_items(payload)

                fp = json.dumps(items[:3], sort_keys=True, ensure_ascii=False)
                if fp in seen_fp and len(self.raw_records) > 0:
                    break
                seen_fp.add(fp)

                self.raw_records.extend(items)
                self.update_status(f"Descargados {len(self.raw_records)} registros ({endpoint})...")

                if not fetch_all or self.cancel_requested or not self.is_downloading_all or not items or len(items) < limit_val:
                    break

                current_offset += limit_val

            if self.cancel_requested:
                self.reset_controls_ui("Consulta detenida por el usuario.")
                return

            self.root.after(0, self.finish_download, endpoint)

        except Exception as e:
            self.root.after(0, self.handle_error, str(e))

    def extract_actors_from_record(self, record, endpoint):
        """Extrae instituciones (herbarios) y personas (staff) desde registros de Index Herbariorum."""
        found = []
        if not isinstance(record, dict):
            return found

        code = str(record.get("code") or "")

        if endpoint == "institutions":
            org = (
                record.get("organization")
                or record.get("name")
                or record.get("institution")
                or code
                or "Herbario"
            )
            addr = record.get("address") if isinstance(record.get("address"), dict) else {}
            country = addr.get("physicalCountry") or addr.get("postalCountry") or record.get("country") or ""
            ident = f"{code} ({country})" if (code and country) else (code or str(country))

            found.append({
                "category": "Institución",
                "name": str(org),
                "identifier": ident,
                "source": "institutions",
                "detail_obj": record
            })

            staff_list = record.get("staff")
            if isinstance(staff_list, list):
                for person in staff_list:
                    if isinstance(person, dict):
                        pname = (
                            person.get("fullName")
                            or " ".join(x for x in [person.get("firstName"), person.get("lastName")] if x)
                            or person.get("name")
                            or "Miembro del personal"
                        )
                        pident = str(person.get("email") or person.get("position") or code)
                        found.append({
                            "category": "Persona",
                            "name": str(pname),
                            "identifier": pident,
                            "source": f"institutions[{code}].staff",
                            "detail_obj": person
                        })

        elif endpoint == "staff":
            full_name = (
                record.get("fullName")
                or " ".join(x for x in [record.get("firstName"), record.get("lastName")] if x)
                or record.get("name")
                or "Persona"
            )
            contact = record.get("contact") if isinstance(record.get("contact"), dict) else {}
            email = contact.get("email") or record.get("email") or ""
            ident = f"{code} | {email}" if (code and email) else (email or code)

            found.append({
                "category": "Persona",
                "name": str(full_name),
                "identifier": str(ident),
                "source": "staff",
                "detail_obj": record
            })

        return found

    def finish_download(self, endpoint):
        all_actors = []
        for rec in self.raw_records:
            all_actors.extend(self.extract_actors_from_record(rec, endpoint))

        self.extracted_rows = all_actors
        if self.raw_records:
            self.btn_export.config(state=tk.NORMAL)

        self.refresh_extracted_view()
        self.reset_controls_ui(
            f"Completado: {len(self.raw_records)} registros descargados | "
            f"{len(self.extracted_rows)} entidades (instituciones/personas) listadas."
        )

    def refresh_extracted_view(self):
        self.tree.delete(*self.tree.get_children())
        focus = self.combo_focus.get()
        text_filter = self.entry_text_filter.get().strip().lower()

        filtered_indices = []
        for idx, row in enumerate(self.extracted_rows):
            cat = row["category"]
            if focus == "Solo Instituciones (Herbarios)" and cat != "Institución":
                continue
            if focus == "Solo Personas (Staff)" and cat != "Persona":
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
        self.entry_code.delete(0, tk.END)
        self.entry_country.delete(0, tk.END)
        self.combo_focus.set("Todos (Institución + Persona)")
        self.entry_text_filter.delete(0, tk.END)
        self.entry_extra_args.delete(0, tk.END)
        self.var_use_paging.set(True)
        self.spin_limit.set(100)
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
        self.cancel_requested = True
        self.is_downloading_all = False
        self.btn_stop.config(state=tk.DISABLED)
        self.btn_search.config(state=tk.NORMAL)
        self.status_var.set("Deteniendo consulta...")

    def export_json(self):
        if not self.raw_records:
            return

        file_path = filedialog.asksaveasfilename(
            defaultextension=".json",
            filetypes=[("Archivos JSON", "*.json"), ("Todos los archivos", "*.*")],
            title="Guardar toda la información descargada de Index Herbariorum",
            initialfile="index_herbariorum_completo.json"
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
        self.reset_controls_ui("Error en la consulta a Index Herbariorum.")
        messagebox.showerror(
            "Error de API Index Herbariorum",
            f"Ocurrió un error al consultar Index Herbariorum:\n\n{error_msg}"
        )


if __name__ == "__main__":
    root = tk.Tk()
    app = IndexHerbariorumClientApp(root)
    root.mainloop()