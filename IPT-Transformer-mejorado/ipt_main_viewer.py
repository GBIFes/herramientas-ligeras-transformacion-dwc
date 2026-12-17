"""
ipt_main_viewer.py
==================
Qué hace:
    Integra la ventana de entrada (IPTWelcomeWindow), la carga de archivos
    (.xlsx, .xls, .mdb, .accdb, .csv, .txt, .zip), la vista de tablas Core y
    Extensiones en pestañas independientes vinculadas por clave foránea (ya
    existentes o creadas al dividir/normalizar o mover columnas entre
    pestañas), la disposición de tres paneles (columnas/mapeo a la izquierda,
    vista de datos al centro y ficha informativa del término a la derecha), el
    filtrado inteligente de términos DwC según nombre y contenido de la
    columna, la ventana emergente de detalle del término del componente activo
    (sin abrir ventana emergente separada de vocabularios al clicar), la
    derivación "Añadir columna combinada" (dato uniforme o concatenación de
    columnas insertada tras una columna elegida del dataset activo), el filtro
    "Solo sin mapear", la leyenda bajo "Términos DwC probables", la validación
    de esquema en estrella, la resolución de términos duplicados con sufijo
    '(r)' al exportar, el borrado completo con advertencia y la exportación
    con plantilla '<base>IPTT'.

Quién lo llama:
    - ipt_transformer.py como vista principal de la aplicación tras la inicialización.
"""

from copy import deepcopy
from difflib import SequenceMatcher
from pathlib import Path
import re
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
import tkinter.font as tkfont

from dwc_manager import (
    get_core_types,
    get_extension_types,
    get_term_locations,
    get_term_metadata,
    get_term_style_spec,
    get_terms_for_type,
    verify_and_initialize_dictionary,
)
import dwc_vocabularies as vocab_mod
from dwc_vocabularies import has_controlled_vocabulary
from ipt_derived_columns import DerivedColumnDialog
from ipt_dictionary_dialog import DictionaryBrowserDialog, DictionaryHelpDialog
from ipt_dialogs import MultiRecordSplitterDialog
from ipt_export import build_iptt_base_name, export_project, open_directory
from ipt_loader import is_zip_file, list_subitems, load_file_data
from ipt_model import UNMAPPED
from ipt_vocabularies_dialog import ControlledVocabulariesDialog
from ipt_welcome import suggest_iptt_name
from ui_copy import enable_label_copy, enable_tree_copy


def _norm_key(text):
    return re.sub(r"[^a-z0-9]", "", str(text or "").strip().lower())


def _tokenize_name(text):
    spaced = re.sub(r"([a-z])([A-Z])", r"\1 \2", str(text or ""))
    return [tok for tok in re.split(r"[^a-z0-9]+", spaced.lower()) if tok]


def _profile_column_content(col_name, sample_values):
    """Infiere señales semánticas y de formato a partir del nombre y valores de una columna."""
    name_tokens = set(_tokenize_name(col_name))
    norm_name = _norm_key(col_name)
    non_empty = [str(v).strip() for v in sample_values if v is not None and str(v).strip() != ""]

    signals = {
        "lat": False,
        "lon": False,
        "date": False,
        "year": False,
        "month": False,
        "day": False,
        "elevation": False,
        "depth": False,
        "id": False,
        "scientific_name": False,
        "keywords": set(),
    }

    if name_tokens & {"lat", "latitude", "y"} or "lat" in norm_name:
        signals["lat"] = True
    if name_tokens & {"lon", "lng", "long", "longitude", "x"} or "lon" in norm_name:
        signals["lon"] = True
    if name_tokens & {"date", "fecha", "eventdate", "when", "time"} or "date" in norm_name or "fecha" in norm_name:
        signals["date"] = True
    if name_tokens & {"year", "anio", "ano"}:
        signals["year"] = True
    if name_tokens & {"month", "mes"}:
        signals["month"] = True
    if name_tokens & {"day", "dia"}:
        signals["day"] = True
    if name_tokens & {"elev", "elevation", "alt", "altitude", "altura"} or "elev" in norm_name or "alt" in norm_name:
        signals["elevation"] = True
    if name_tokens & {"depth", "profundidad"} or "depth" in norm_name:
        signals["depth"] = True
    if norm_name.endswith("id") or "identifier" in norm_name or "uuid" in norm_name:
        signals["id"] = True
    if name_tokens & {"taxon", "species", "scientific", "name", "binomial", "genero", "genus", "familia", "family"}:
        signals["scientific_name"] = True

    signals["keywords"].update(name_tokens)

    if not non_empty:
        return signals

    float_vals = []
    date_matches = 0
    year_matches = 0
    elev_matches = 0
    sci_matches = 0
    id_matches = 0

    date_re = re.compile(
        r"^(\d{4}-\d{2}-\d{2}([T ]\d{2}:\d{2}(:\d{2})?)?|\d{1,2}[/-]\d{1,2}[/-]\d{2,4}|\d{4}-\d{2}|\d{1,2}/\d{4})$"
    )
    elev_re = re.compile(
        r"^[+-]?\d+(?:[.,]\d+)?\s*(m|meter|meters|metros|ft|feet|pies|yd|yard|yardas|fathom|brazas)?$",
        re.I,
    )
    sci_re = re.compile(r"^[A-Z][a-z]+(?:\s+[a-z][a-z-]+){1,2}$")
    id_re = re.compile(r"^(urn:|http[s]?://|[A-Za-z0-9_-]{2,}:[A-Za-z0-9_.-]+|[A-Z0-9_-]{3,})$")

    for val in non_empty[:80]:
        cleaned_num = val.replace(",", ".")
        try:
            num = float(cleaned_num)
            float_vals.append(num)
        except ValueError:
            pass

        if date_re.match(val):
            date_matches += 1
        if re.fullmatch(r"(17|18|19|20)\d{2}", val):
            year_matches += 1
        if elev_re.match(val) and any(ch.isalpha() for ch in val):
            elev_matches += 1
        if sci_re.match(val):
            sci_matches += 1
        if id_re.match(val):
            id_matches += 1

    total = len(non_empty[:80])
    if float_vals:
        if all(-90.0 <= x <= 90.0 for x in float_vals) and not signals["lon"]:
            signals["lat"] = True
        if all(-180.0 <= x <= 180.0 for x in float_vals) and any(abs(x) > 90.0 for x in float_vals):
            signals["lon"] = True
        if all(1 <= x <= 12 and float(x).is_integer() for x in float_vals) and signals["month"]:
            signals["month"] = True
        if all(1 <= x <= 31 and float(x).is_integer() for x in float_vals) and signals["day"]:
            signals["day"] = True

    if date_matches / total >= 0.5:
        signals["date"] = True
    if year_matches / total >= 0.6:
        signals["year"] = True
    if elev_matches / total >= 0.35:
        signals["elevation"] = True
    if sci_matches / total >= 0.4:
        signals["scientific_name"] = True
    if id_matches / total >= 0.6:
        signals["id"] = True

    return signals


def _score_term_for_column(term_name, meta, col_name, signals):
    """Calcula afinidad entre una columna (nombre + contenido) y un término DwC."""
    norm_col = _norm_key(col_name)
    norm_term = _norm_key(term_name)
    term_tokens = set(_tokenize_name(term_name))
    meta_text = f"{meta.get('label', '')} {meta.get('definition', '')}".lower()

    score = 0.0
    if norm_col and norm_col == norm_term:
        score += 100.0
    elif norm_col and (norm_col in norm_term or norm_term in norm_col):
        score += 45.0

    ratio = SequenceMatcher(None, norm_col, norm_term).ratio() if norm_col and norm_term else 0.0
    if ratio >= 0.65:
        score += ratio * 35.0

    overlap = len(signals["keywords"] & term_tokens)
    score += overlap * 14.0

    t_low = term_name.lower()
    if signals["lat"] and "latitude" in t_low:
        score += 55.0
    if signals["lon"] and "longitude" in t_low:
        score += 55.0
    if signals["date"] and ("date" in t_low or "eventdate" in t_low):
        score += 45.0
    if signals["year"] and t_low == "year":
        score += 65.0
    if signals["month"] and t_low == "month":
        score += 65.0
    if signals["day"] and t_low == "day":
        score += 65.0
    if signals["elevation"] and ("elevation" in t_low or "altitude" in meta_text or "altitud" in meta_text):
        score += 50.0
    if signals["depth"] and ("depth" in t_low or "profundidad" in meta_text):
        score += 50.0
    if signals["id"] and t_low.endswith("id"):
        score += 30.0
    if signals["scientific_name"] and t_low in {
        "scientificname", "taxonrank", "kingdom", "phylum", "class", "order", "family", "genus"
    }:
        score += 40.0

    return score


def build_combined_column_values(fields, rows, mode="concat", uniform_value="", source_cols=None, separator=" ", skip_empty=True):
    """
    Estrategias para generar valores de una columna combinada:
      - mode == 'uniform': rellena cada fila con un dato uniforme/constante.
      - mode == 'concat': concatena valores de varias columnas en orden con un separador.
    """
    col_to_idx = {name: idx for idx, name in enumerate(fields)}
    selected_indices = [col_to_idx[c] for c in (source_cols or []) if c in col_to_idx]
    result = []

    for row in rows:
        if mode == "uniform":
            result.append(str(uniform_value))
        else:
            parts = []
            for idx in selected_indices:
                raw = row[idx] if idx < len(row) else ""
                text = "" if raw is None else str(raw).strip()
                if skip_empty and not text:
                    continue
                parts.append(text)
            result.append(str(separator).join(parts))
    return result


class CombinedColumnDialog(tk.Toplevel):
    """Diálogo para 'Añadir columna combinada' (dato uniforme o concatenación de columnas)."""

    def __init__(self, parent, fields, rows, default_after_col=""):
        super().__init__(parent)
        self.title("Añadir columna combinada")
        self.geometry("560x440")
        self.transient(parent)
        try:
            self.grab_set()
        except Exception:
            pass

        self.fields = list(fields)
        self.rows = list(rows)
        self.result = None

        frm = tk.Frame(self, padx=14, pady=12)
        frm.pack(fill="both", expand=True)

        tk.Label(frm, text="Nombre de la nueva columna:", font=("Segoe UI", 9, "bold")).grid(row=0, column=0, sticky="w", pady=4)
        self.var_new_col = tk.StringVar(value="columna_combinada")
        ttk.Entry(frm, textvariable=self.var_new_col, width=32).grid(row=0, column=1, sticky="ew", pady=4)

        tk.Label(frm, text="Insertar después de (columna):", font=("Segoe UI", 9, "bold")).grid(row=1, column=0, sticky="w", pady=4)
        init_anchor = default_after_col if default_after_col in self.fields else (self.fields[0] if self.fields else "")
        self.var_after_col = tk.StringVar(value=init_anchor)
        ttk.Combobox(frm, textvariable=self.var_after_col, state="readonly", values=self.fields, width=30).grid(
            row=1, column=1, sticky="ew", pady=4
        )

        tk.Label(frm, text="Estrategia de llenado:", font=("Segoe UI", 9, "bold")).grid(row=2, column=0, sticky="w", pady=4)
        self.var_mode = tk.StringVar(value="concat")
        mode_box = tk.Frame(frm)
        mode_box.grid(row=2, column=1, sticky="w", pady=4)
        ttk.Radiobutton(mode_box, text="Concatenación de columnas", variable=self.var_mode, value="concat", command=self._toggle_mode).pack(side="left", padx=(0, 10))
        ttk.Radiobutton(mode_box, text="Dato uniforme", variable=self.var_mode, value="uniform", command=self._toggle_mode).pack(side="left")

        self.uniform_frame = tk.LabelFrame(frm, text=" Dato uniforme ", font=("Segoe UI", 8, "bold"), padx=8, pady=6)
        self.uniform_frame.grid(row=3, column=0, columnspan=2, sticky="ew", pady=6)
        tk.Label(self.uniform_frame, text="Valor constante:", font=("Segoe UI", 8, "bold")).pack(side="left", padx=(0, 6))
        self.var_uniform = tk.StringVar(value="")
        ttk.Entry(self.uniform_frame, textvariable=self.var_uniform, width=38).pack(side="left", fill="x", expand=True)

        self.concat_frame = tk.LabelFrame(frm, text=" Concatenación de columnas ", font=("Segoe UI", 8, "bold"), padx=8, pady=6)
        self.concat_frame.grid(row=4, column=0, columnspan=2, sticky="nsew", pady=6)
        frm.rowconfigure(4, weight=1)
        frm.columnconfigure(1, weight=1)

        sep_row = tk.Frame(self.concat_frame)
        sep_row.pack(fill="x", pady=(0, 6))
        tk.Label(sep_row, text="Separador:", font=("Segoe UI", 8, "bold")).pack(side="left", padx=(0, 4))
        self.var_sep = tk.StringVar(value=" - ")
        ttk.Entry(sep_row, textvariable=self.var_sep, width=10).pack(side="left", padx=(0, 12))
        self.var_skip_empty = tk.BooleanVar(value=True)
        ttk.Checkbutton(sep_row, text="Omitir vacíos", variable=self.var_skip_empty).pack(side="left")

        tk.Label(self.concat_frame, text="Selecciona columnas a concatenar (en orden):", font=("Segoe UI", 8)).pack(anchor="w")
        self.lb_cols = tk.Listbox(self.concat_frame, selectmode="extended", height=6)
        for c in self.fields:
            self.lb_cols.insert(tk.END, c)
        self.lb_cols.pack(fill="both", expand=True, pady=(4, 0))

        btn_bar = tk.Frame(self, padx=14, pady=10)
        btn_bar.pack(fill="x")
        ttk.Button(btn_bar, text="Aplicar", command=self._apply).pack(side="right", padx=(6, 0))
        ttk.Button(btn_bar, text="Cancelar", command=self.destroy).pack(side="right")

        self._toggle_mode()

    def _toggle_mode(self):
        is_uniform = self.var_mode.get() == "uniform"
        state = "normal" if is_uniform else "disabled"
        for child in self.uniform_frame.winfo_children():
            try:
                child.configure(state=state)
            except Exception:
                pass
        c_state = "disabled" if is_uniform else "normal"
        for child in self.concat_frame.winfo_children():
            try:
                child.configure(state=c_state)
            except Exception:
                pass
        self.lb_cols.configure(state=c_state)

    def _apply(self):
        new_name = self.var_new_col.get().strip()
        if not new_name:
            messagebox.showwarning("Nombre requerido", "Indica un nombre para la nueva columna.", parent=self)
            return
        if new_name in self.fields:
            messagebox.showwarning("Columna duplicada", f"Ya existe una columna llamada '{new_name}'.", parent=self)
            return

        anchor_col = self.var_after_col.get().strip()
        insert_idx = (self.fields.index(anchor_col) + 1) if anchor_col in self.fields else len(self.fields)

        mode = self.var_mode.get()
        chosen_cols = [self.fields[i] for i in self.lb_cols.curselection()] if mode == "concat" else []
        if mode == "concat" and not chosen_cols:
            messagebox.showwarning("Selecciona columnas", "Elige al menos una columna para concatenar.", parent=self)
            return

        col_values = build_combined_column_values(
            fields=self.fields,
            rows=self.rows,
            mode=mode,
            uniform_value=self.var_uniform.get(),
            source_cols=chosen_cols,
            separator=self.var_sep.get(),
            skip_empty=self.var_skip_empty.get(),
        )

        new_fields = list(self.fields)
        new_fields.insert(insert_idx, new_name)

        new_rows = []
        for row_i, r in enumerate(self.rows):
            updated = list(r)
            while len(updated) < len(self.fields):
                updated.append("")
            val = col_values[row_i] if row_i < len(col_values) else ""
            updated.insert(insert_idx, val)
            new_rows.append(updated)

        self.result = (new_fields, new_rows, new_name)
        self.destroy()


class TermDetailPopup(tk.Toplevel):
    """Ventana emergente con los detalles completos de un término DwC para el componente activo."""

    def __init__(self, parent, term_name, category, component_type, meta, spec, locations, vocab_values):
        super().__init__(parent)
        self.title(f"Detalle del término DwC — {term_name}")
        self.geometry("540x430")
        self.transient(parent)

        header = tk.Frame(self, padx=14, pady=10, bg="#f4f6f9")
        header.pack(fill="x")

        lbl_title = tk.Label(
            header,
            text=term_name,
            font=("Segoe UI", 12, "bold"),
            fg="#1f6fb2",
            bg="#f4f6f9",
            anchor="w",
        )
        lbl_title.pack(fill="x")
        enable_label_copy(lbl_title)

        req_txt = "Mandatorio" if spec.get("required") else "Opcional"
        multi_txt = "Sí (varios Cores/Extensiones)" if spec.get("multi_location") else "No"
        lbl_sub = tk.Label(
            header,
            text=f"Componente activo: {category} / {component_type}   |   Obligatoriedad: {req_txt}   |   En varios: {multi_txt}",
            font=("Segoe UI", 9, "bold"),
            fg="#1b7f3b" if spec.get("multi_location") else "#333333",
            bg="#f4f6f9",
            anchor="w",
            wraplength=505,
            justify="left",
        )
        lbl_sub.pack(fill="x", pady=(4, 0))
        enable_label_copy(lbl_sub)

        body_frame = tk.Frame(self, padx=14, pady=10)
        body_frame.pack(fill="both", expand=True)

        txt = tk.Text(body_frame, wrap="word", font=("Segoe UI", 9), relief=tk.FLAT, padx=6, pady=6)
        sc = ttk.Scrollbar(body_frame, orient="vertical", command=txt.yview)
        txt.configure(yscrollcommand=sc.set)
        sc.pack(side="right", fill="y")
        txt.pack(fill="both", expand=True)

        loc_str = ", ".join(f"{cat}:{comp}" for cat, comp, _ in (locations or [])) or f"{category}:{component_type}"
        lines = [
            f"Etiqueta: {meta.get('label', term_name)}",
            "",
            "Definición:",
            meta.get("definition", "Sin definición disponible."),
            "",
            f"Ejemplo: {meta.get('example') or 'N/A'}",
            "",
            f"Ubicaciones en el diccionario: {loc_str}",
        ]
        if vocab_values:
            lines.extend([
                "",
                f"Vocabulario controlado ({len(vocab_values)} valores): {', '.join(str(v) for v in vocab_values[:30])}",
            ])

        txt.insert("1.0", "\n".join(lines))
        txt.configure(state="disabled")

        footer = tk.Frame(self, padx=14, pady=8)
        footer.pack(fill="x")
        ttk.Button(footer, text="Cerrar", command=self.destroy).pack(side="right")


class IPTWorkspaceFrame(tk.Frame):
    """Espacio de trabajo principal de IPT-Transformer en tres paneles con pestañas Core y Extensiones."""

    def __init__(self, parent, project_config, on_reset_project=None):
        super().__init__(parent, padx=12, pady=10)
        self.parent = parent
        self.project_config = dict(project_config or {})
        self.on_reset_project = on_reset_project

        self.db = verify_and_initialize_dictionary(parent_window=self)
        self.core_types = get_core_types()
        self.ext_types = get_extension_types()

        self.current_source_path = self.project_config.get("source_path", "")
        self.current_zip_member = None
        self.current_subitem = None

        self.core_dataset = {
            "tipo": self.core_types[0] if self.core_types else "Occurrence",
            "source_path": self.current_source_path,
            "fields": [],
            "rows": [],
            "mapping": {},
            "col_dest": {},
            "id_col": "occurrenceID",
            "fk_col": "",
            "self_id_col": "",
            "self_parent_col": "",
        }
        self.extensions = []
        self._syncing_tabs = False
        self._syncing_mapping_controls = False
        self.filter_by_column = True
        self._detail_popup = None

        self._build_ui()
        if self.current_source_path:
            self._prepare_and_load_source(self.current_source_path)

    def _build_ui(self):
        base_font = tkfont.nametofont("TkDefaultFont")
        fam = base_font.actual("family")
        sz = base_font.actual("size")
        self._fonts = {
            "req_single": tkfont.Font(family=fam, size=sz, weight="bold", slant="roman"),
            "opt_single": tkfont.Font(family=fam, size=sz, weight="normal", slant="italic"),
            "req_multi": tkfont.Font(family=fam, size=sz, weight="bold", slant="roman"),
            "opt_multi": tkfont.Font(family=fam, size=sz, weight="normal", slant="italic"),
            "legend_bold": tkfont.Font(family=fam, size=9, weight="bold"),
            "legend_italic": tkfont.Font(family=fam, size=9, slant="italic"),
            "legend_multi_bold": tkfont.Font(family=fam, size=9, weight="bold"),
            "legend_multi_italic": tkfont.Font(family=fam, size=9, slant="italic"),
        }

        top_bar = tk.Frame(self, pady=4)
        top_bar.pack(fill="x")

        out_dir = self.project_config.get("output_dir", "")
        prefix = build_iptt_base_name(
            base_name=self.project_config.get("base_name"),
            original_path=self.current_source_path,
        )
        self.project_config["output_prefix"] = prefix

        self.lbl_project = tk.Label(
            top_bar,
            text=f"Salida obligatoria: {out_dir}  |  Plantilla: {prefix}",
            font=("Segoe UI", 9, "bold"),
            fg="#1f6fb2",
            anchor="w",
        )
        self.lbl_project.pack(side="left", fill="x", expand=True)
        enable_label_copy(self.lbl_project)

        ttk.Button(top_bar, text="📂 Cargar Core...", command=self._choose_new_file).pack(side="right", padx=(4, 0))
        ttk.Button(top_bar, text="🔗 Cargar Extensión...", command=self._load_existing_extension).pack(side="right", padx=(4, 0))
        ttk.Button(top_bar, text="📚 Vocabularios", command=self._open_vocabularies).pack(side="right", padx=(4, 0))
        ttk.Button(top_bar, text="📖 Diccionario", command=self._open_dictionary).pack(side="right", padx=(4, 0))
        ttk.Button(top_bar, text="❓ Ayuda", command=self._open_help).pack(side="right", padx=(4, 0))
        if callable(self.on_reset_project):
            ttk.Button(top_bar, text="⚙ Cambiar salida", command=self.on_reset_project).pack(side="right", padx=(4, 0))

        self.notebook = ttk.Notebook(self)
        self.notebook.pack(fill="x", pady=(4, 4))
        self.notebook.bind("<<NotebookTabChanged>>", lambda _e: self._on_tab_changed())

        ext_tab_actions = tk.Frame(self, pady=2)
        ext_tab_actions.pack(fill="x")
        self.lbl_relation_info = tk.Label(
            ext_tab_actions,
            text="Tabla activa: Core",
            font=("Segoe UI", 9, "bold"),
            fg="#333333",
            anchor="w",
        )
        self.lbl_relation_info.pack(side="left", fill="x", expand=True)
        enable_label_copy(self.lbl_relation_info)

        self.btn_change_fk = ttk.Button(
            ext_tab_actions,
            text="🔑 Cambiar Foreign Key",
            command=self._change_active_extension_fk,
            state="disabled",
        )
        self.btn_change_fk.pack(side="right", padx=(4, 0))

        # Botón Cancelar / Borrar todo justo antes de 'Quitar pestaña extensión'
        self.btn_cancel_clear_all = ttk.Button(
            ext_tab_actions,
            text="✖ Cancelar y borrar todo",
            command=self._cancel_and_clear_all,
        )
        self.btn_cancel_clear_all.pack(side="right", padx=(4, 0))

        self.btn_remove_ext = ttk.Button(
            ext_tab_actions,
            text="🗑 Quitar pestaña extensión",
            command=self._remove_active_extension,
            state="disabled",
        )
        self.btn_remove_ext.pack(side="right", padx=(4, 0))

        cfg_bar = tk.LabelFrame(
            self, text=" Configuración de Tabla y Transformación ", font=("Segoe UI", 9, "bold"), padx=10, pady=6
        )
        cfg_bar.pack(fill="x", pady=(6, 6))

        self.lbl_type_selector = tk.Label(cfg_bar, text="Tipo DwC:", font=("Segoe UI", 9, "bold"))
        self.lbl_type_selector.pack(side="left", padx=(0, 4))
        self.var_active_type = tk.StringVar(value=self.core_dataset["tipo"])
        self.combo_active_type = ttk.Combobox(
            cfg_bar, textvariable=self.var_active_type, state="readonly", values=self.core_types, width=20
        )
        self.combo_active_type.pack(side="left", padx=(0, 10))
        self.combo_active_type.bind("<<ComboboxSelected>>", lambda _e: self._on_active_type_changed())

        self.lbl_key_selector = tk.Label(cfg_bar, text="Columna ID:", font=("Segoe UI", 9, "bold"))
        self.lbl_key_selector.pack(side="left", padx=(0, 4))
        self.var_key_col = tk.StringVar(value=self.core_dataset["id_col"])
        self.combo_key_col = ttk.Combobox(cfg_bar, textvariable=self.var_key_col, state="readonly", width=22)
        self.combo_key_col.pack(side="left", padx=(0, 10))
        self.combo_key_col.bind("<<ComboboxSelected>>", lambda _e: self._on_key_col_changed())

        # Menú '+ Insertar columnas' con derivación estándar y 'Añadir columna combinada'
        self.btn_insert_cols = ttk.Menubutton(cfg_bar, text="➕ Insertar columnas")
        insert_menu = tk.Menu(self.btn_insert_cols, tearoff=False)
        insert_menu.add_command(label="Añadir columna combinada...", command=self._open_combined_column)
        insert_menu.add_command(label="Asistente de columnas derivadas...", command=self._open_derived_columns)
        self.btn_insert_cols["menu"] = insert_menu
        self.btn_insert_cols.pack(side="left", padx=(0, 6))

        ttk.Button(cfg_bar, text="⚡ Normalizar / Segregar", command=self._open_splitter).pack(side="left", padx=(0, 6))

        self.var_export_excel = tk.BooleanVar(value=False)
        ttk.Checkbutton(
            cfg_bar,
            text="Incluir .xlsx (copia Excel junto al .tsv)",
            variable=self.var_export_excel,
        ).pack(side="left", padx=(6, 8))

        tk.Button(
            cfg_bar,
            text="💾 Exportar <base>IPTT",
            command=self._export_now,
            bg="#2e7d32",
            fg="white",
            font=("Segoe UI", 9, "bold"),
        ).pack(side="right")

        # Contenedor principal de TRES paneles con proporciones iniciales garantizadas:
        # 1) Columnas del archivo, destino y términos DwC
        # 2) Vista Previa de Datos
        # 3) Ficha del Término DwC
        paned = ttk.PanedWindow(self, orient="horizontal")
        paned.pack(fill="both", expand=True)

        panel_left = tk.LabelFrame(
            paned, text=" 1. Columnas, Destino y Términos DwC ", font=("Segoe UI", 9, "bold"), padx=6, pady=6
        )
        panel_center = tk.LabelFrame(
            paned, text=" 2. Vista Previa de Datos ", font=("Segoe UI", 9, "bold"), padx=6, pady=6
        )
        panel_right = tk.LabelFrame(
            paned, text=" 3. Ficha del Término DwC ", font=("Segoe UI", 9, "bold"), padx=6, pady=6
        )

        panel_left.configure(width=460)
        panel_center.configure(width=480)
        panel_right.configure(width=300)

        paned.add(panel_left, weight=2)
        paned.add(panel_center, weight=2)
        paned.add(panel_right, weight=1)

        def _force_three_panes():
            try:
                total_w = paned.winfo_width()
                if total_w > 600:
                    paned.sashpos(0, int(total_w * 0.37))
                    paned.sashpos(1, int(total_w * 0.74))
            except Exception:
                pass

        paned.after(150, _force_three_panes)
        paned.after(500, _force_three_panes)

        # --- Panel 1 (Izquierda) ---
        trio_row = tk.Frame(panel_left)
        trio_row.pack(fill="x", pady=(0, 4))

        tk.Label(trio_row, text="Columna:", font=("Segoe UI", 8, "bold")).pack(side="left", padx=(0, 2))
        self.var_source_col = tk.StringVar()
        self.combo_source_col = ttk.Combobox(trio_row, textvariable=self.var_source_col, state="readonly", width=13)
        self.combo_source_col.pack(side="left", padx=(0, 5))
        self.combo_source_col.bind("<<ComboboxSelected>>", lambda _e: self._on_source_col_changed())

        tk.Label(trio_row, text="Término DwC:", font=("Segoe UI", 8, "bold")).pack(side="left", padx=(0, 2))
        self.var_mapped_target = tk.StringVar(value=UNMAPPED)
        self.combo_mapped_target = ttk.Combobox(
            trio_row, textvariable=self.var_mapped_target, state="readonly", width=15
        )
        self.combo_mapped_target.pack(side="left", padx=(0, 5))
        self.combo_mapped_target.bind("<<ComboboxSelected>>", lambda _e: self._on_mapped_target_changed())

        tk.Label(trio_row, text="Destino:", font=("Segoe UI", 8, "bold")).pack(side="left", padx=(0, 2))
        self.var_target_tab = tk.StringVar()
        self.combo_target_tab = ttk.Combobox(trio_row, textvariable=self.var_target_tab, state="readonly", width=15)
        self.combo_target_tab.pack(side="left")
        self.combo_target_tab.bind("<<ComboboxSelected>>", lambda _e: self._on_target_tab_selected())

        actions_row = tk.Frame(panel_left)
        actions_row.pack(fill="x", pady=(0, 6))
        ttk.Button(actions_row, text="Asignar", command=self._assign_selected_term_to_column).pack(side="left", padx=(0, 4))
        ttk.Button(actions_row, text="Limpiar", command=self._clear_selected_source_column).pack(side="left", padx=(0, 4))
        ttk.Button(actions_row, text="Limpiar todo", command=self._clear_all_mappings).pack(side="left", padx=(0, 8))

        self.var_only_unmapped = tk.BooleanVar(value=False)
        ttk.Checkbutton(
            actions_row,
            text="Solo sin mapear",
            variable=self.var_only_unmapped,
            command=self._refresh_file_cols_table,
        ).pack(side="left")

        cols_box = tk.LabelFrame(
            panel_left,
            text=" Columnas del archivo (redimensionable + barra inferior) ",
            font=("Segoe UI", 8, "bold"),
            padx=4,
            pady=4,
        )
        cols_box.pack(fill="x", pady=(0, 6))

        cols_file_spec = ("file_col", "dwc_term", "dest_table")
        self.tree_file_cols = ttk.Treeview(cols_box, columns=cols_file_spec, show="headings", height=5)
        self.tree_file_cols.heading("file_col", text="Columna archivo")
        self.tree_file_cols.heading("dwc_term", text="Término DwC asignado")
        self.tree_file_cols.heading("dest_table", text="Core / Extensión elegida")

        self.tree_file_cols.column("file_col", width=160, minwidth=90, anchor="w", stretch=False)
        self.tree_file_cols.column("dwc_term", width=170, minwidth=90, anchor="w", stretch=False)
        self.tree_file_cols.column("dest_table", width=190, minwidth=110, anchor="w", stretch=False)

        sc_fc_y = ttk.Scrollbar(cols_box, orient="vertical", command=self.tree_file_cols.yview)
        sc_fc_x = ttk.Scrollbar(cols_box, orient="horizontal", command=self.tree_file_cols.xview)
        self.tree_file_cols.configure(yscrollcommand=sc_fc_y.set, xscrollcommand=sc_fc_x.set)
        sc_fc_y.pack(side="right", fill="y")
        sc_fc_x.pack(side="bottom", fill="x")
        self.tree_file_cols.pack(fill="both", expand=True)
        self.tree_file_cols.bind("<<TreeviewSelect>>", self._on_file_col_row_select)
        enable_tree_copy(self.tree_file_cols)

        terms_header_row = tk.Frame(panel_left)
        terms_header_row.pack(fill="x", pady=(0, 2))
        self.lbl_terms_filter = tk.Label(
            terms_header_row,
            text="Términos DwC probables:",
            font=("Segoe UI", 8, "bold"),
            anchor="w",
        )
        self.lbl_terms_filter.pack(side="left", fill="x", expand=True)
        self.btn_toggle_filter = ttk.Button(
            terms_header_row,
            text="Mostrar todos",
            command=self._toggle_terms_filter,
        )
        self.btn_toggle_filter.pack(side="right")

        terms_box = tk.LabelFrame(
            panel_left,
            text=" Términos DwC probables ",
            font=("Segoe UI", 8, "bold"),
            padx=4,
            pady=4,
        )
        terms_box.pack(fill="both", expand=True)

        cols_terms = ("term", "source_col", "vocab")
        self.tree_terms = ttk.Treeview(terms_box, columns=cols_terms, show="headings")
        self.tree_terms.heading("term", text="Término DwC")
        self.tree_terms.heading("source_col", text="Columna Core")
        self.tree_terms.heading("vocab", text="Vocab")
        self.tree_terms.column("term", width=200, minwidth=100, anchor="w", stretch=False)
        self.tree_terms.column("source_col", width=160, minwidth=90, anchor="w", stretch=False)
        self.tree_terms.column("vocab", width=75, minwidth=60, anchor="center", stretch=False)

        self.tree_terms.tag_configure("req_single", font=self._fonts["req_single"])
        self.tree_terms.tag_configure("opt_single", font=self._fonts["opt_single"])
        self.tree_terms.tag_configure("req_multi", font=self._fonts["req_multi"], foreground="#1b7f3b")
        self.tree_terms.tag_configure("opt_multi", font=self._fonts["opt_multi"], foreground="#1b7f3b")

        sc_t_y = ttk.Scrollbar(terms_box, orient="vertical", command=self.tree_terms.yview)
        sc_t_x = ttk.Scrollbar(terms_box, orient="horizontal", command=self.tree_terms.xview)
        self.tree_terms.configure(yscrollcommand=sc_t_y.set, xscrollcommand=sc_t_x.set)
        sc_t_y.pack(side="right", fill="y")
        sc_t_x.pack(side="bottom", fill="x")
        self.tree_terms.pack(fill="both", expand=True)

        self.tree_terms.bind("<<TreeviewSelect>>", self._on_term_select)
        self.tree_terms.bind("<ButtonRelease-1>", self._on_term_single_click)
        self.tree_terms.bind("<Double-Button-1>", self._on_term_double_click)
        enable_tree_copy(self.tree_terms)

        legend = tk.Frame(panel_left, bg="#f4f6f9", padx=6, pady=4)
        legend.pack(fill="x", pady=(4, 0))
        tk.Label(legend, text="Leyenda:", font=("Segoe UI", 8, "bold"), bg="#f4f6f9").pack(side="left", padx=(0, 6))
        tk.Label(legend, text="Mandatorio", font=self._fonts["legend_bold"], bg="#f4f6f9").pack(side="left", padx=(0, 8))
        tk.Label(legend, text="Opcional", font=self._fonts["legend_italic"], bg="#f4f6f9").pack(side="left", padx=(0, 8))
        tk.Label(
            legend, text="En varios (mand.)",
            font=self._fonts["legend_multi_bold"], fg="#1b7f3b", bg="#f4f6f9"
        ).pack(side="left", padx=(0, 8))
        tk.Label(
            legend, text="En varios (opc.)",
            font=self._fonts["legend_multi_italic"], fg="#1b7f3b", bg="#f4f6f9"
        ).pack(side="left")

        # --- Panel 2 (Centro: 2. Vista Previa de Datos) ---
        self.tree_rows = ttk.Treeview(panel_center, show="headings")
        sc_ry = ttk.Scrollbar(panel_center, orient="vertical", command=self.tree_rows.yview)
        sc_rx = ttk.Scrollbar(panel_center, orient="horizontal", command=self.tree_rows.xview)
        self.tree_rows.configure(yscrollcommand=sc_ry.set, xscrollcommand=sc_rx.set)
        sc_ry.pack(side="right", fill="y")
        sc_rx.pack(side="bottom", fill="x")
        self.tree_rows.pack(fill="both", expand=True)
        enable_tree_copy(self.tree_rows)

        # --- Panel 3 (Derecha: 3. Ficha del Término DwC) ---
        self.lbl_detail_title = tk.Label(
            panel_right,
            text="Selecciona un término DwC",
            font=("Segoe UI", 10, "bold"),
            fg="#1f6fb2",
            anchor="w",
            wraplength=280,
        )
        self.lbl_detail_title.pack(fill="x", pady=(0, 4))
        enable_label_copy(self.lbl_detail_title)

        self.lbl_detail_meta = tk.Label(
            panel_right,
            text="",
            font=("Segoe UI", 8, "bold"),
            fg="#444444",
            anchor="w",
            justify="left",
            wraplength=280,
        )
        self.lbl_detail_meta.pack(fill="x", pady=(0, 6))
        enable_label_copy(self.lbl_detail_meta)

        self.txt_detail_body = tk.Text(
            panel_right,
            wrap="word",
            font=("Segoe UI", 9),
            bg="#fafafa",
            relief=tk.FLAT,
            padx=6,
            pady=6,
            state="disabled",
        )
        sc_d = ttk.Scrollbar(panel_right, orient="vertical", command=self.txt_detail_body.yview)
        self.txt_detail_body.configure(yscrollcommand=sc_d.set)
        sc_d.pack(side="right", fill="y")
        self.txt_detail_body.pack(fill="both", expand=True)

        self.lbl_status = tk.Label(self, text="Listo.", font=("Segoe UI", 8, "italic"), fg="#555555", anchor="w")
        self.lbl_status.pack(fill="x", pady=(6, 0))
        enable_label_copy(self.lbl_status)

        self._rebuild_tabs(select_index=0)
        self._sync_active_view()

    def _get_vocab_values_for_term(self, term_name):
        """Obtiene valores de vocabulario controlado si existe un helper compatible."""
        for fn_name in ("get_controlled_vocabulary", "get_vocabulary_terms", "get_vocabulary_values"):
            fn = getattr(vocab_mod, fn_name, None)
            if callable(fn):
                try:
                    res = fn(term_name)
                    if res:
                        return list(res) if isinstance(res, (list, tuple, set)) else [res]
                except Exception:
                    pass
        if self.db is not None:
            for fn_name in ("get_vocabulary", "get_controlled_vocabulary", "get_term_vocabulary"):
                fn = getattr(self.db, fn_name, None)
                if callable(fn):
                    try:
                        res = fn(term_name)
                        if res:
                            return list(res) if isinstance(res, (list, tuple, set)) else [res]
                    except Exception:
                        pass
        return []

    def _open_term_detail_popup(self, term_name):
        """Abre la ventana emergente de Detalle del término del componente activo con su info integrada."""
        if not term_name or term_name == UNMAPPED:
            return
        dataset, is_core = self._active_dataset()
        comp_type = dataset.get("tipo") or ("Occurrence" if is_core else "EMoF")
        category = "Cores" if is_core else "Extensions"
        meta = get_term_metadata(comp_type, term_name, is_core=is_core)
        spec = get_term_style_spec(
            term_name, meta=meta, category=category, component_type=comp_type, db=self.db
        )
        locs = get_term_locations(term_name, db=self.db)
        vocab_vals = self._get_vocab_values_for_term(term_name)

        if self._detail_popup is not None and self._detail_popup.winfo_exists():
            try:
                self._detail_popup.destroy()
            except Exception:
                pass

        self._detail_popup = TermDetailPopup(
            self,
            term_name=term_name,
            category=category,
            component_type=comp_type,
            meta=meta,
            spec=spec,
            locations=locs,
            vocab_values=vocab_vals,
        )

    def _toggle_terms_filter(self):
        self.filter_by_column = not self.filter_by_column
        self.btn_toggle_filter.config(
            text="Filtrar por columna" if not self.filter_by_column else "Mostrar todos"
        )
        self._refresh_terms_list()

    def _cancel_and_clear_all(self):
        """Borra todo lo que hay en pantalla tras advertir que se perderán cambios no salvados."""
        confirmed = messagebox.askyesno(
            "Cancelar y borrar todo",
            "Advertencia: se borrará todo lo que hay en pantalla y se perderá "
            "cualquier cambio o mapeo que no se haya salvado.\n\n"
            "¿Deseas continuar y limpiar toda la pantalla?",
            parent=self,
        )
        if not confirmed:
            return

        self.current_source_path = ""
        self.current_zip_member = None
        self.current_subitem = None
        self.project_config.pop("source_path", None)

        self.core_dataset = {
            "tipo": self.core_types[0] if self.core_types else "Occurrence",
            "source_path": "",
            "fields": [],
            "rows": [],
            "mapping": {},
            "col_dest": {},
            "id_col": "occurrenceID",
            "fk_col": "",
            "self_id_col": "",
            "self_parent_col": "",
        }
        self.extensions = []
        self.var_source_col.set("")
        self.var_mapped_target.set(UNMAPPED)
        self.var_target_tab.set("")
        self.var_only_unmapped.set(False)

        self._rebuild_tabs(select_index=0)
        self._sync_active_view()

        self.lbl_detail_title.config(text="Selecciona un término DwC")
        self.lbl_detail_meta.config(text="")
        self.txt_detail_body.configure(state="normal")
        self.txt_detail_body.delete("1.0", tk.END)
        self.txt_detail_body.configure(state="disabled")
        self.lbl_status.config(text="Pantalla limpiada. Todo el contenido no salvado fue descartado.")

    def _active_ext_index(self):
        idx = self.notebook.index("current") if self.notebook.tabs() else 0
        return None if idx <= 0 else (idx - 1)

    def _active_dataset(self):
        ext_idx = self._active_ext_index()
        if ext_idx is None:
            return self.core_dataset, True
        return self.extensions[ext_idx], False

    def _prune_empty_extensions(self):
        self.extensions = [ext for ext in self.extensions if ext.get("fields")]

    def _rebuild_tabs(self, select_index=0):
        self._prune_empty_extensions()
        self._syncing_tabs = True
        try:
            for tab_id in self.notebook.tabs():
                self.notebook.forget(tab_id)

            core_frame = tk.Frame(self.notebook)
            core_label = f"Core: {self.core_dataset.get('tipo') or 'Occurrence'}"
            self.notebook.add(core_frame, text=core_label)

            for i, ext in enumerate(self.extensions, start=1):
                ext_frame = tk.Frame(self.notebook)
                ext_type = ext.get("tipo") or f"Extension_{i}"
                fk = ext.get("fk_col") or "coreID"
                self.notebook.add(ext_frame, text=f"Extensión: {ext_type} (FK: {fk})")

            if self.notebook.tabs():
                target = max(0, min(select_index, len(self.notebook.tabs()) - 1))
                self.notebook.select(target)
        finally:
            self._syncing_tabs = False
        self._refresh_target_tab_choices()

    def _all_tab_options(self):
        core_label = f"Core: {self.core_dataset.get('tipo') or 'Occurrence'}"
        options = [core_label]
        for i, ext in enumerate(self.extensions, start=1):
            ext_type = ext.get("tipo") or f"Extension_{i}"
            label = f"Extensión: {ext_type}"
            if label not in options:
                options.append(label)
        for et in self.ext_types:
            label = f"Extensión: {et}"
            if label not in options:
                options.append(label)
        for ct in self.core_types:
            label = f"Core: {ct}"
            if label not in options:
                options.append(label)
        return options

    def _dataset_tab_label(self, dataset, is_core):
        comp_type = dataset.get("tipo") or ("Occurrence" if is_core else "EMoF")
        return f"{'Core' if is_core else 'Extensión'}: {comp_type}"

    def _refresh_target_tab_choices(self):
        options = self._all_tab_options()
        self.combo_target_tab["values"] = options
        dataset, is_core = self._active_dataset()
        src_col = self.var_source_col.get().strip()
        assigned_dest = dataset.get("col_dest", {}).get(src_col)
        if assigned_dest and assigned_dest in options:
            self.var_target_tab.set(assigned_dest)
        elif options and self.var_target_tab.get() not in options:
            self.var_target_tab.set(self._dataset_tab_label(dataset, is_core))

    def _on_tab_changed(self):
        if self._syncing_tabs:
            return
        self._sync_active_view()

    def _sync_col_dest_defaults(self, dataset, is_core):
        default_label = self._dataset_tab_label(dataset, is_core)
        col_dest = dataset.setdefault("col_dest", {})
        for h in dataset.get("fields", []):
            if h not in col_dest or not col_dest[h]:
                col_dest[h] = default_label

    def _suggest_term_for_column(self, col_name, dataset, is_core):
        comp_type = dataset.get("tipo") or ("Occurrence" if is_core else "EMoF")
        terms = get_terms_for_type(comp_type, is_core=is_core)
        if not terms or not col_name:
            return None, []
        headers = dataset.get("fields", [])
        rows = dataset.get("rows", [])
        col_idx = headers.index(col_name) if col_name in headers else None
        sample = [r[col_idx] for r in rows[:100] if col_idx is not None and col_idx < len(r)]
        signals = _profile_column_content(col_name, sample)

        scored = []
        for term in terms:
            meta = get_term_metadata(comp_type, term, is_core=is_core)
            sc = _score_term_for_column(term, meta, col_name, signals)
            scored.append((sc, term))

        scored.sort(key=lambda item: (-item[0], item[1]))
        best_score, best_term = scored[0]
        matched_terms = [t for sc, t in scored if sc >= 20.0]
        if not matched_terms:
            matched_terms = [t for _, t in scored[:12]]
        return (best_term if best_score >= 30.0 else None), matched_terms

    def _auto_map_headers(self, dataset, is_core, overwrite=False):
        headers = dataset.get("fields", [])
        if not headers:
            return
        mapping = dataset.setdefault("mapping", {})
        if mapping and not overwrite:
            return
        comp_type = dataset.get("tipo") or ("Occurrence" if is_core else "EMoF")
        terms = get_terms_for_type(comp_type, is_core=is_core)
        exact_set = set(terms)

        for h in headers:
            if not overwrite and h in mapping and mapping[h] not in (None, "", UNMAPPED):
                continue
            if h in exact_set:
                mapping[h] = h
            else:
                suggested, _ = self._suggest_term_for_column(h, dataset, is_core)
                mapping[h] = suggested if suggested else UNMAPPED

    def _refresh_mapping_editor_choices(self):
        dataset, is_core = self._active_dataset()
        comp_type = dataset.get("tipo") or ("Occurrence" if is_core else "EMoF")
        terms = get_terms_for_type(comp_type, is_core=is_core)
        self.combo_mapped_target["values"] = [UNMAPPED] + list(terms)
        self._sync_mapped_target_for_source_col()

    def _sync_mapped_target_for_source_col(self):
        dataset, is_core = self._active_dataset()
        src_col = self.var_source_col.get().strip()
        mapping = dataset.get("mapping", {})
        current_target = mapping.get(src_col) if src_col else None
        suggested, _ = self._suggest_term_for_column(src_col, dataset, is_core)
        target_val = (
            current_target
            if (current_target and current_target != UNMAPPED)
            else (suggested or UNMAPPED)
        )
        self._syncing_mapping_controls = True
        try:
            if target_val not in self.combo_mapped_target["values"]:
                vals = list(self.combo_mapped_target["values"])
                vals.append(target_val)
                self.combo_mapped_target["values"] = vals
            self.var_mapped_target.set(target_val)
            dest_val = dataset.get("col_dest", {}).get(src_col) or self._dataset_tab_label(dataset, is_core)
            if dest_val in self.combo_target_tab["values"]:
                self.var_target_tab.set(dest_val)
        finally:
            self._syncing_mapping_controls = False

    def _center_preview_column(self, col_name):
        """Centra horizontalmente la columna seleccionada en '2. Vista Previa de Datos'."""
        fields = list(self.tree_rows["columns"] or [])
        if not col_name or col_name not in fields:
            return

        total_w = 0
        col_start = 0
        col_w = 140
        for f in fields:
            w = int(self.tree_rows.column(f, "width") or 140)
            if f == col_name:
                col_start = total_w
                col_w = w
            total_w += w

        view_w = max(1, self.tree_rows.winfo_width())
        if total_w <= view_w:
            self.tree_rows.xview_moveto(0.0)
            return

        col_center = col_start + (col_w / 2.0)
        desired_left = col_center - (view_w / 2.0)
        max_left = max(1.0, float(total_w - view_w))
        fraction = max(0.0, min(1.0, desired_left / max_left))
        self.tree_rows.xview_moveto(fraction)

    def _on_source_col_changed(self):
        src_col = self.var_source_col.get().strip()
        self._sync_mapped_target_for_source_col()
        self._refresh_terms_list()
        self._center_preview_column(src_col)

    def _on_file_col_row_select(self, _event=None):
        sel = self.tree_file_cols.selection()
        if not sel:
            return
        vals = self.tree_file_cols.item(sel[0], "values")
        if vals:
            col_name = str(vals[0])
            if col_name in self.combo_source_col["values"]:
                self.var_source_col.set(col_name)
                self._sync_mapped_target_for_source_col()
                self._refresh_terms_list()
                self._center_preview_column(col_name)

    def _on_mapped_target_changed(self):
        """Sincroniza el término elegido en el selector sin mover aún hasta pulsar Asignar."""
        if self._syncing_mapping_controls:
            return
        chosen = self.var_mapped_target.get().strip() or UNMAPPED
        self.lbl_status.config(text=f"Término seleccionado: '{chosen}'. Pulsa 'Asignar' para aplicarlo.")

    def _clear_selected_source_column(self):
        dataset, _ = self._active_dataset()
        src_col = self.var_source_col.get().strip()
        if not src_col:
            messagebox.showwarning("Limpiar mapeo", "Selecciona una columna origen.", parent=self)
            return
        dataset.setdefault("mapping", {})[src_col] = UNMAPPED
        self._sync_mapped_target_for_source_col()
        self._refresh_file_cols_table()
        self._refresh_terms_list()
        self.lbl_status.config(text=f"Mapeo limpiado para la columna '{src_col}'.")

    def _clear_all_mappings(self):
        dataset, _ = self._active_dataset()
        headers = dataset.get("fields", [])
        if not headers:
            messagebox.showwarning("Sin datos", "No hay columnas cargadas en la pestaña activa.", parent=self)
            return
        if not messagebox.askyesno(
            "Limpiar todos los mapeos",
            "¿Deseas dejar todas las columnas de esta pestaña como '(Sin mapear)'?",
            parent=self,
        ):
            return
        dataset["mapping"] = {h: UNMAPPED for h in headers}
        self._sync_mapped_target_for_source_col()
        self._refresh_file_cols_table()
        self._refresh_terms_list()
        self.lbl_status.config(text="Todos los mapeos de la pestaña activa han sido limpiados.")

    def _on_target_tab_selected(self):
        if self._syncing_mapping_controls:
            return
        target_label = self.var_target_tab.get().strip()
        current_label = self._dataset_tab_label(*self._active_dataset())
        if target_label and target_label != current_label:
            self.lbl_status.config(
                text=f"Destino elegido: '{target_label}'. Pulsa 'Asignar' para validar y aplicar."
            )

    def _resolve_assignment_destination(self, target_label, is_src_core):
        """Valida si el destino es un Core no abierto, una extensión existente o una extensión a crear."""
        label = str(target_label or "").strip()
        active_core_type = self.core_dataset.get("tipo") or "Occurrence"
        active_core_label = f"Core: {active_core_type}"

        if not label or label == active_core_label:
            return self.core_dataset, 0, True, False

        if label.startswith("Core:"):
            requested_core = label.split(":", 1)[1].strip() or active_core_type
            if requested_core.casefold() != active_core_type.casefold():
                messagebox.showwarning(
                    "Esquema en estrella: un único Core",
                    f"No puede crearse ni abrirse otro Core ('{requested_core}') distinto al Core activo "
                    f"('{active_core_type}'), ya que el esquema en estrella solo permite un Core "
                    "en el mismo DwC-A.\n\n"
                    "La asignación se realizará en el Core actual.",
                    parent=self,
                )
                self._syncing_mapping_controls = True
                try:
                    self.var_target_tab.set(active_core_label)
                finally:
                    self._syncing_mapping_controls = False
            return self.core_dataset, 0, True, False

        ext_type = label.split(":", 1)[1].strip() if ":" in label else (label or "EMoF")
        for idx, ext in enumerate(self.extensions):
            if (ext.get("tipo") or "").strip().casefold() == ext_type.casefold():
                return ext, idx + 1, False, False

        create_ok = messagebox.askyesno(
            "Crear extensión",
            f"La extensión '{ext_type}' aún no está creada en este proyecto.\n\n"
            "¿Deseas crear la extensión y asignar la columna allí?",
            parent=self,
        )
        if not create_ok:
            return None, None, False, False

        default_fk = self.core_dataset.get("id_col") or "coreID"
        new_ext = {
            "tipo": ext_type,
            "source_path": self.current_source_path,
            "fk_col": default_fk,
            "self_id_col": "",
            "self_parent_col": "",
            "fields": [],
            "rows": [],
            "mapping": {},
            "col_dest": {},
            "is_hierarchical": False,
        }
        self.extensions.append(new_ext)
        return new_ext, len(self.extensions), False, True

    def _move_column_between_datasets(self, src_ds, is_src_core, col_name, dst_ds, new_tab_idx, is_dst_core, chosen_term):
        """Traslada una columna entre Core y Extensión o entre Extensiones y le asigna chosen_term."""
        target_label = self._dataset_tab_label(dst_ds, is_dst_core)
        src_fields = src_ds.get("fields", [])
        if col_name not in src_fields:
            return

        src_idx = src_fields.index(col_name)
        src_rows = src_ds.get("rows", [])
        src_mapping = src_ds.get("mapping", {})
        src_mapping.pop(col_name, None)
        src_ds.get("col_dest", {}).pop(col_name, None)

        core_id_col = self.core_dataset.get("id_col") or "occurrenceID"
        core_fields = self.core_dataset.get("fields", [])
        core_id_idx = core_fields.index(core_id_col) if core_id_col in core_fields else None

        moved_values = [r[src_idx] if src_idx < len(r) else "" for r in src_rows]

        can_remove_from_src = not (is_src_core and col_name == core_id_col)
        if can_remove_from_src:
            src_ds["fields"] = [f for i, f in enumerate(src_fields) if i != src_idx]
            src_ds["rows"] = [
                [val for i, val in enumerate(r) if i != src_idx]
                for r in src_rows
            ]

        dst_fields = list(dst_ds.get("fields", []))
        dst_rows = [list(r) for r in dst_ds.get("rows", [])]
        dst_mapping = dst_ds.setdefault("mapping", {})
        dst_col_dest = dst_ds.setdefault("col_dest", {})

        if not is_dst_core:
            fk_col = dst_ds.get("fk_col") or core_id_col
            dst_ds["fk_col"] = fk_col
            if fk_col not in dst_fields:
                dst_fields.insert(0, fk_col)
                link_vals = (
                    [r[core_id_idx] if core_id_idx is not None and core_id_idx < len(r) else "" for r in self.core_dataset.get("rows", [])]
                    if is_src_core else [""] * len(moved_values)
                )
                for row_i, r in enumerate(dst_rows):
                    r.insert(0, link_vals[row_i] if row_i < len(link_vals) else "")
                dst_mapping[fk_col] = fk_col if fk_col in get_terms_for_type(dst_ds.get("tipo") or "EMoF", is_core=False) else UNMAPPED
                dst_col_dest[fk_col] = target_label

        if not dst_rows and moved_values:
            for row_i, val in enumerate(moved_values):
                base_row = [""] * len(dst_fields)
                if not is_dst_core and dst_fields and dst_fields[0] == dst_ds.get("fk_col") and core_id_idx is not None:
                    c_rows = self.core_dataset.get("rows", [])
                    base_row[0] = c_rows[row_i][core_id_idx] if row_i < len(c_rows) and core_id_idx < len(c_rows[row_i]) else ""
                dst_rows.append(base_row)

        if col_name not in dst_fields:
            dst_fields.append(col_name)
            for row_i, r in enumerate(dst_rows):
                r.append(moved_values[row_i] if row_i < len(moved_values) else "")

        dst_type = dst_ds.get("tipo") or ("Occurrence" if is_dst_core else "EMoF")
        valid_dst_terms = set(get_terms_for_type(dst_type, is_core=is_dst_core))
        if chosen_term in valid_dst_terms:
            dst_mapping[col_name] = chosen_term
        else:
            suggested_dst, _ = self._suggest_term_for_column(col_name, dst_ds, is_dst_core)
            dst_mapping[col_name] = suggested_dst or UNMAPPED
        dst_col_dest[col_name] = target_label

        dst_ds["fields"] = dst_fields
        dst_ds["rows"] = dst_rows

        self._prune_empty_extensions()
        if is_dst_core:
            final_tab_idx = 0
        else:
            final_tab_idx = next(
                (i + 1 for i, e in enumerate(self.extensions) if e is dst_ds),
                new_tab_idx,
            )

        self._rebuild_tabs(select_index=final_tab_idx)
        self.var_source_col.set(col_name)
        self._sync_active_view()
        self.lbl_status.config(
            text=f"Columna '{col_name}' asignada a '{dst_mapping[col_name]}' en '{target_label}'."
        )

    def _refresh_file_cols_table(self):
        self.tree_file_cols.delete(*self.tree_file_cols.get_children())
        dataset, is_core = self._active_dataset()
        headers = dataset.get("fields", [])
        mapping = dataset.get("mapping", {})
        col_dest = dataset.get("col_dest", {})
        default_label = self._dataset_tab_label(dataset, is_core)
        only_unmapped = bool(self.var_only_unmapped.get())
        font = tkfont.nametofont("TkDefaultFont")

        for col in headers:
            term = mapping.get(col) or UNMAPPED
            if only_unmapped and term != UNMAPPED:
                continue
            dest = col_dest.get(col) or default_label
            self.tree_file_cols.insert("", "end", values=(col, term, dest))

        col_headers = {
            "file_col": "Columna archivo",
            "dwc_term": "Término DwC asignado",
            "dest_table": "Core / Extensión elegida",
        }
        col_index = {"file_col": 0, "dwc_term": 1, "dest_table": 2}
        for c_id, h_text in col_headers.items():
            idx = col_index[c_id]
            max_px = font.measure(h_text) + 28
            for iid in self.tree_file_cols.get_children():
                vals = self.tree_file_cols.item(iid, "values")
                if idx < len(vals):
                    max_px = max(max_px, font.measure(str(vals[idx])) + 28)
            self.tree_file_cols.column(c_id, width=max(95, min(max_px, 420)))

    def _sync_active_view(self):
        dataset, is_core = self._active_dataset()
        ext_idx = self._active_ext_index()
        headers = dataset.get("fields", [])

        self._sync_col_dest_defaults(dataset, is_core)
        self.tree_terms.heading(
            "source_col", text="Columna Core" if is_core else "Columna Extensión"
        )

        self.combo_active_type["values"] = self.core_types if is_core else self.ext_types
        default_type = (self.core_types[0] if self.core_types else "Occurrence") if is_core else (
            self.ext_types[0] if self.ext_types else "EMoF"
        )
        current_type = dataset.get("tipo") or default_type
        if current_type not in self.combo_active_type["values"] and self.combo_active_type["values"]:
            current_type = self.combo_active_type["values"][0]
            dataset["tipo"] = current_type
        self.var_active_type.set(current_type)

        self.combo_key_col["values"] = headers
        self.combo_source_col["values"] = headers

        if is_core:
            self.lbl_type_selector.config(text="Core DwC:")
            self.lbl_key_selector.config(text="Columna ID:")
            key_val = dataset.get("id_col") or ""
            if not key_val and headers:
                key_val = next((h for h in headers if h.casefold().endswith("id")), headers[0])
                dataset["id_col"] = key_val
            self.var_key_col.set(key_val)
            self.btn_change_fk.config(state="disabled")
            self.btn_remove_ext.config(state="disabled")
            self.lbl_relation_info.config(
                text=f"Tabla activa: Core ({current_type})  |  ID principal: {key_val or '(sin definir)'}"
            )
        else:
            self.lbl_type_selector.config(text="Extensión DwC:")
            self.lbl_key_selector.config(text="Foreign Key (FK):")
            fk_val = dataset.get("fk_col") or ""
            if not fk_val and headers:
                fk_val = headers[0]
                dataset["fk_col"] = fk_val
            self.var_key_col.set(fk_val)
            self.btn_change_fk.config(state="normal")
            self.btn_remove_ext.config(state="normal")
            core_id = self.core_dataset.get("id_col") or "ID Core"
            self.lbl_relation_info.config(
                text=f"Tabla dependiente #{ext_idx + 1}: {current_type}  |  FK: {fk_val or '(sin definir)'} -> {core_id}"
            )

        if headers and self.var_source_col.get() not in headers:
            self.var_source_col.set(headers[0])
        elif not headers:
            self.var_source_col.set("")

        self._auto_map_headers(dataset, is_core=is_core, overwrite=False)
        self._refresh_target_tab_choices()
        self._refresh_mapping_editor_choices()
        self._refresh_file_cols_table()
        self._refresh_terms_list()
        self._refresh_rows_table()
        if self.var_source_col.get().strip():
            self.after(50, lambda c=self.var_source_col.get().strip(): self._center_preview_column(c))

    def _choose_new_file(self):
        selected = filedialog.askopenfilename(
            parent=self,
            title="Seleccionar archivo de entrada para el Core",
            filetypes=[
                ("Todos los formatos compatibles", "*.xlsx *.xls *.mdb *.accdb *.csv *.txt *.zip"),
                ("Excel", "*.xlsx *.xls"),
                ("Access", "*.mdb *.accdb"),
                ("CSV / TXT", "*.csv *.txt"),
                ("ZIP", "*.zip"),
                ("Todos los archivos", "*.*"),
            ],
        )
        if selected:
            self._prepare_and_load_source(selected)

    def _load_existing_extension(self):
        selected = filedialog.askopenfilename(
            parent=self,
            title="Seleccionar archivo de extensión / tabla dependiente",
            filetypes=[
                ("Todos los formatos compatibles", "*.xlsx *.xls *.mdb *.accdb *.csv *.txt *.zip"),
                ("Excel", "*.xlsx *.xls"),
                ("Access", "*.mdb *.accdb"),
                ("CSV / TXT", "*.csv *.txt"),
                ("ZIP", "*.zip"),
                ("Todos los archivos", "*.*"),
            ],
        )
        if not selected:
            return

        try:
            zip_member, subitem = self._ask_subitem_if_needed(selected)
            if is_zip_file(selected) and zip_member is None:
                return
            headers, rows = load_file_data(selected, subitem=subitem, zip_member=zip_member)
        except Exception as exc:
            messagebox.showerror("Error al cargar extensión", str(exc), parent=self)
            return

        if not headers:
            messagebox.showwarning("Extensión vacía", "La tabla seleccionada no contiene columnas.", parent=self)
            return

        ext_type = self.ext_types[0] if self.ext_types else "EMoF"
        picked_type = self._pick_from_list(
            "Tipo de extensión DwC",
            "Elige el tipo de extensión para la nueva pestaña:",
            self.ext_types or [ext_type],
        )
        if picked_type:
            ext_type = picked_type

        core_id_col = self.core_dataset.get("id_col", "")
        default_fk = next(
            (h for h in headers if h.casefold() in ("coreid", core_id_col.casefold())),
            headers[0],
        )
        picked_fk = self._pick_from_list(
            "Clave foránea (Foreign Key)",
            f"Selecciona la columna de '{Path(selected).name}' que enlaza con el Core ({core_id_col}):",
            headers,
        )
        fk_col = picked_fk or default_fk

        new_ext = {
            "tipo": ext_type,
            "source_path": str(selected),
            "subitem": subitem,
            "zip_member": zip_member,
            "fk_col": fk_col,
            "self_id_col": "",
            "self_parent_col": "",
            "fields": headers,
            "rows": rows,
            "mapping": {},
            "col_dest": {h: f"Extensión: {ext_type}" for h in headers},
            "is_hierarchical": False,
        }
        self._auto_map_headers(new_ext, is_core=False, overwrite=True)
        self.extensions.append(new_ext)
        new_tab_idx = len(self.extensions)
        self._rebuild_tabs(select_index=new_tab_idx)
        self._sync_active_view()
        self.lbl_status.config(
            text=f"Extensión '{ext_type}' cargada desde '{Path(selected).name}' con FK '{fk_col}' ({len(rows)} filas, {len(headers)} columnas)."
        )

    def _change_active_extension_fk(self):
        dataset, is_core = self._active_dataset()
        if is_core:
            return
        headers = dataset.get("fields", [])
        if not headers:
            return
        picked = self._pick_from_list(
            "Cambiar Foreign Key",
            "Selecciona la columna de clave foránea que relaciona esta extensión con el Core:",
            headers,
        )
        if picked:
            dataset["fk_col"] = picked
            cur_idx = self.notebook.index("current")
            self._rebuild_tabs(select_index=cur_idx)
            self._sync_active_view()

    def _remove_active_extension(self):
        ext_idx = self._active_ext_index()
        if ext_idx is None:
            return
        ext_type = self.extensions[ext_idx].get("tipo") or f"Extensión #{ext_idx + 1}"
        if not messagebox.askyesno(
            "Quitar pestaña de extensión",
            f"¿Deseas quitar la pestaña de extensión '{ext_type}'?",
            parent=self,
        ):
            return
        self.extensions.pop(ext_idx)
        self._rebuild_tabs(select_index=0)
        self._sync_active_view()

    def _ask_subitem_if_needed(self, file_path, zip_member=None):
        ext = Path(file_path).suffix.lower()
        if ext == ".zip" and zip_member is None:
            entries = list_subitems(file_path)
            if not entries:
                raise ValueError("El ZIP no contiene archivos compatibles.")
            chosen_member = entries[0] if len(entries) == 1 else self._pick_from_list(
                "Seleccionar archivo dentro del ZIP",
                "Archivos compatibles encontrados en el ZIP:",
                entries,
            )
            if not chosen_member:
                return None, None
            return chosen_member, self._ask_subitem_if_needed(file_path, zip_member=chosen_member)[1]

        items = list_subitems(file_path) if ext != ".zip" else []
        if len(items) > 1:
            picked = self._pick_from_list(
                f"Seleccionar hoja / tabla ({Path(file_path).name})",
                "Elige la hoja o tabla a cargar:",
                items,
            )
            return zip_member, picked
        return zip_member, (items[0] if items else None)

    def _pick_from_list(self, title, prompt, options):
        win = tk.Toplevel(self)
        win.title(title)
        win.geometry("460x320")
        try:
            win.grab_set()
        except Exception:
            pass

        chosen = {"value": None}
        tk.Label(win, text=prompt, font=("Segoe UI", 9, "bold"), anchor="w").pack(fill="x", padx=12, pady=(10, 6))

        lb = tk.Listbox(win, font=("Segoe UI", 9))
        for opt in options:
            lb.insert(tk.END, opt)
        if options:
            lb.selection_set(0)
        lb.pack(fill="both", expand=True, padx=12)

        def confirm():
            sel = lb.curselection()
            if sel:
                chosen["value"] = options[sel[0]]
            win.destroy()

        lb.bind("<Double-Button-1>", lambda _e: confirm())
        btns = tk.Frame(win, padx=12, pady=10)
        btns.pack(fill="x")
        ttk.Button(btns, text="Aceptar", command=confirm).pack(side="right", padx=(6, 0))
        ttk.Button(btns, text="Cancelar", command=win.destroy).pack(side="right")

        self.wait_window(win)
        return chosen["value"]

    def _prepare_and_load_source(self, file_path):
        try:
            zip_member, subitem = self._ask_subitem_if_needed(file_path)
            if is_zip_file(file_path) and zip_member is None:
                return
            headers, rows = load_file_data(file_path, subitem=subitem, zip_member=zip_member)
        except Exception as exc:
            messagebox.showerror("Error al cargar datos", str(exc), parent=self)
            return

        self.current_source_path = str(file_path)
        self.current_zip_member = zip_member
        self.current_subitem = subitem

        suggested = suggest_iptt_name(file_path)
        self.project_config["source_path"] = self.current_source_path
        if not self.project_config.get("base_name"):
            self.project_config["base_name"] = suggested
        self.project_config["output_prefix"] = build_iptt_base_name(
            base_name=self.project_config.get("base_name"),
            original_path=self.current_source_path,
        )
        self.lbl_project.config(
            text=f"Salida obligatoria: {self.project_config.get('output_dir', '')}  |  "
                 f"Plantilla: {self.project_config['output_prefix']}"
        )

        self.core_dataset["source_path"] = self.current_source_path
        self.core_dataset["fields"] = headers
        self.core_dataset["rows"] = rows
        self.core_dataset["mapping"] = {}
        self.core_dataset["col_dest"] = {h: f"Core: {self.core_dataset.get('tipo') or 'Occurrence'}" for h in headers}
        self._auto_map_headers(self.core_dataset, is_core=True, overwrite=True)
        self.extensions = []

        if headers:
            default_id = self.core_dataset.get("id_col", "")
            if default_id not in headers:
                match = next((h for h in headers if h.casefold().endswith("id")), headers[0])
                self.core_dataset["id_col"] = match

        extra_info = f" ({zip_member})" if zip_member else ""
        extra_info += f" [{subitem}]" if subitem else ""
        self.lbl_status.config(
            text=f"Cargado Core '{Path(file_path).name}'{extra_info}: {len(rows)} filas, {len(headers)} columnas."
        )
        self._rebuild_tabs(select_index=0)
        self._sync_active_view()

    def _on_active_type_changed(self):
        dataset, is_core = self._active_dataset()
        dataset["tipo"] = self.var_active_type.get()
        self._auto_map_headers(dataset, is_core=is_core, overwrite=True)
        cur_idx = self.notebook.index("current")
        self._rebuild_tabs(select_index=cur_idx)
        self._sync_active_view()

    def _on_key_col_changed(self):
        dataset, is_core = self._active_dataset()
        val = self.var_key_col.get()
        if is_core:
            dataset["id_col"] = val
        else:
            dataset["fk_col"] = val
        cur_idx = self.notebook.index("current")
        self._rebuild_tabs(select_index=cur_idx)
        self._sync_active_view()

    def _refresh_terms_list(self):
        self.tree_terms.delete(*self.tree_terms.get_children())
        dataset, is_core = self._active_dataset()
        comp_type = dataset.get("tipo") or ("Occurrence" if is_core else "EMoF")
        category = "Cores" if is_core else "Extensions"
        terms = get_terms_for_type(comp_type, is_core=is_core)
        mapping = dataset.get("mapping", {})
        inv_map = {v: k for k, v in mapping.items() if v and v != UNMAPPED}

        src_col = self.var_source_col.get().strip()
        suggested, matched_terms = self._suggest_term_for_column(src_col, dataset, is_core)
        mapped_for_col = mapping.get(src_col)

        if self.filter_by_column and src_col:
            ordered = []
            seen = set()
            if mapped_for_col and mapped_for_col != UNMAPPED and mapped_for_col in terms:
                ordered.append(mapped_for_col)
                seen.add(mapped_for_col)
            if suggested and suggested in terms and suggested not in seen:
                ordered.append(suggested)
                seen.add(suggested)
            for t in matched_terms:
                if t in terms and t not in seen:
                    ordered.append(t)
                    seen.add(t)
            visible_terms = ordered
            self.lbl_terms_filter.config(
                text=f"Términos DwC probables ({len(visible_terms)}/{len(terms)}):"
            )
        else:
            visible_terms = list(terms)
            self.lbl_terms_filter.config(
                text=f"Términos DwC probables — todos ({len(visible_terms)}):"
            )

        for term in visible_terms:
            meta = get_term_metadata(comp_type, term, is_core=is_core)
            spec = get_term_style_spec(
                term, meta=meta, category=category, component_type=comp_type, db=self.db
            )
            if spec["multi_location"]:
                tag = "req_multi" if spec["required"] else "opt_multi"
            else:
                tag = "req_single" if spec["required"] else "opt_single"

            mapped_col = inv_map.get(term, "")
            vocab_flag = "Sí" if has_controlled_vocabulary(term) else ""
            self.tree_terms.insert(
                "", "end", values=(term, mapped_col, vocab_flag), tags=(tag,)
            )

        children = self.tree_terms.get_children()
        if children:
            self.tree_terms.selection_set(children[0])
            self._update_detail_panel_for_item(children[0])

    def _refresh_rows_table(self):
        self.tree_rows.delete(*self.tree_rows.get_children())
        dataset, _ = self._active_dataset()
        fields = list(dataset.get("fields", []))
        rows = dataset.get("rows", [])
        self.tree_rows["columns"] = fields
        for col in fields:
            self.tree_rows.heading(col, text=col)
            self.tree_rows.column(col, width=140, minwidth=80, anchor="w", stretch=False)
        for row in rows[:500]:
            self.tree_rows.insert("", "end", values=row)

    def _update_detail_panel_for_item(self, item_id):
        """Actualiza el panel informativo derecho del término seleccionado en el componente activo."""
        vals = self.tree_terms.item(item_id, "values")
        if not vals:
            return
        term_name = str(vals[0])
        dataset, is_core = self._active_dataset()
        comp_type = dataset.get("tipo") or ("Occurrence" if is_core else "EMoF")
        category = "Cores" if is_core else "Extensions"
        meta = get_term_metadata(comp_type, term_name, is_core=is_core)
        spec = get_term_style_spec(
            term_name, meta=meta, category=category, component_type=comp_type, db=self.db
        )
        locs = get_term_locations(term_name, db=self.db)
        loc_text = ", ".join(f"{cat}:{comp}" for cat, comp, _ in locs) or f"{category}:{comp_type}"
        vocab_vals = self._get_vocab_values_for_term(term_name)

        self.lbl_detail_title.config(text=f"{term_name}")
        self.lbl_detail_meta.config(
            text=(
                f"Componente: {category} / {comp_type}\n"
                f"Obligatoriedad: {'Mandatorio' if spec['required'] else 'Opcional'}  |  "
                f"En varios: {'Sí' if spec['multi_location'] else 'No'}"
            ),
            fg="#1b7f3b" if spec["multi_location"] else "#333333",
        )

        lines = [
            f"Etiqueta: {meta.get('label', term_name)}",
            "",
            "Definición:",
            meta.get("definition", "Sin definición disponible."),
            "",
            f"Ejemplo: {meta.get('example') or 'N/A'}",
            "",
            f"Presente en: {loc_text}",
        ]
        if vocab_vals:
            lines.extend(["", f"Vocabulario controlado ({len(vocab_vals)}): {', '.join(str(v) for v in vocab_vals[:15])}"])

        self.txt_detail_body.configure(state="normal")
        self.txt_detail_body.delete("1.0", tk.END)
        self.txt_detail_body.insert("1.0", "\n".join(lines))
        self.txt_detail_body.configure(state="disabled")

    def _on_term_select(self, _event=None):
        sel = self.tree_terms.selection()
        if not sel:
            return
        vals = self.tree_terms.item(sel[0], "values")
        if not vals:
            return
        term_name = str(vals[0])
        self._syncing_mapping_controls = True
        try:
            self.var_mapped_target.set(term_name)
        finally:
            self._syncing_mapping_controls = False
        mapped_from = str(vals[1]) if len(vals) > 1 else ""
        if mapped_from and mapped_from in self.combo_source_col["values"]:
            self.var_source_col.set(mapped_from)
            self._sync_mapped_target_for_source_col()
            self._center_preview_column(mapped_from)
        self._update_detail_panel_for_item(sel[0])

    def _on_term_single_click(self, event):
        """Muestra el panel y abre la ventana emergente de Detalle del término (sin ventana de vocabularios)."""
        row_id = self.tree_terms.identify_row(event.y)
        if row_id:
            self.tree_terms.selection_set(row_id)
            self._update_detail_panel_for_item(row_id)
            vals = self.tree_terms.item(row_id, "values")
            if vals:
                self._open_term_detail_popup(str(vals[0]))

    def _on_term_double_click(self, _event=None):
        sel = self.tree_terms.selection()
        if sel:
            self._update_detail_panel_for_item(sel[0])
            vals = self.tree_terms.item(sel[0], "values")
            if vals:
                self._open_term_detail_popup(str(vals[0]))
            self._assign_selected_term_to_column()

    def _assign_selected_term_to_column(self):
        """Asigna el término y destino seleccionados a la columna origen con validación de Core/Extensión."""
        dataset, is_src_core = self._active_dataset()
        src_col = self.var_source_col.get().strip()
        if not src_col:
            messagebox.showwarning("Asignar término", "Selecciona una columna origen.", parent=self)
            return

        sel = self.tree_terms.selection()
        chosen_term = self.var_mapped_target.get().strip()
        if (not chosen_term or chosen_term == UNMAPPED) and sel:
            chosen_term = str(self.tree_terms.item(sel[0], "values")[0])
        if not chosen_term:
            chosen_term = UNMAPPED

        target_label = self.var_target_tab.get().strip() or self._dataset_tab_label(dataset, is_src_core)
        dst_ds, new_tab_idx, is_dst_core, created_ext = self._resolve_assignment_destination(
            target_label, is_src_core
        )
        if dst_ds is None:
            return

        resolved_label = self._dataset_tab_label(dst_ds, is_dst_core)
        if dst_ds is not dataset:
            if not created_ext:
                proceed = messagebox.askyesno(
                    "Cambiar de componente",
                    f"La columna '{src_col}' está en '{self._dataset_tab_label(dataset, is_src_core)}' "
                    f"y el destino seleccionado es '{resolved_label}'.\n\n"
                    "¿Deseas trasladar la columna y asignar el término allí?",
                    parent=self,
                )
                if not proceed:
                    return
            self._move_column_between_datasets(
                dataset, is_src_core, src_col, dst_ds, new_tab_idx, is_dst_core, chosen_term
            )
            return

        dataset.setdefault("mapping", {})[src_col] = chosen_term
        dataset.setdefault("col_dest", {})[src_col] = resolved_label
        self._sync_mapped_target_for_source_col()
        self._refresh_file_cols_table()
        self._refresh_terms_list()
        self._center_preview_column(src_col)
        self.lbl_status.config(text=f"Asignado '{chosen_term}' a '{src_col}' en '{resolved_label}'.")

    def _prepare_datasets_for_export(self, core_ds, ext_list):
        """Prepara copias de datasets renombrando términos duplicados como '<termino> (r)'."""
        core_copy = deepcopy(core_ds)
        exts_copy = deepcopy(ext_list)

        def _dedupe_dataset_mapping(ds):
            fields = ds.get("fields", [])
            mapping = ds.setdefault("mapping", {})
            seen_terms = {}
            renamed_notes = []
            for col in fields:
                target = mapping.get(col)
                if not target or target == UNMAPPED:
                    continue
                count = seen_terms.get(target, 0)
                if count == 0:
                    seen_terms[target] = 1
                else:
                    seen_terms[target] = count + 1
                    new_name = f"{target} (r)"
                    while new_name in seen_terms:
                        new_name = f"{new_name} (r)"
                    seen_terms[new_name] = 1
                    mapping[col] = new_name
                    renamed_notes.append(f"{col} -> {new_name}")
            return renamed_notes

        all_renamed = _dedupe_dataset_mapping(core_copy)
        for ext in exts_copy:
            all_renamed.extend(_dedupe_dataset_mapping(ext))
        return core_copy, exts_copy, all_renamed

    def _open_combined_column(self):
        """Abre el diálogo 'Añadir columna combinada' sobre el Core o extensión activa."""
        dataset, is_core = self._active_dataset()
        fields = dataset.get("fields", [])
        rows = dataset.get("rows", [])
        if not fields:
            messagebox.showwarning("Sin datos", "Carga primero un archivo de datos en la pestaña activa.", parent=self)
            return
        anchor = self.var_source_col.get().strip() or (fields[0] if fields else "")
        dlg = CombinedColumnDialog(self, fields, rows, default_after_col=anchor)
        self.wait_window(dlg)
        if dlg.result:
            new_headers, new_rows, new_col = dlg.result
            dataset["fields"] = new_headers
            dataset["rows"] = new_rows
            dataset.setdefault("col_dest", {})[new_col] = self._dataset_tab_label(dataset, is_core)
            self._auto_map_headers(dataset, is_core=is_core, overwrite=False)
            cur_idx = self.notebook.index("current")
            self._rebuild_tabs(select_index=cur_idx)
            self.var_source_col.set(new_col)
            self._sync_active_view()
            self.lbl_status.config(text=f"Columna combinada '{new_col}' añadida tras '{anchor}'.")

    def _open_derived_columns(self):
        dataset, is_core = self._active_dataset()
        fields = dataset.get("fields", [])
        rows = dataset.get("rows", [])
        if not fields:
            messagebox.showwarning("Sin datos", "Carga primero un archivo de datos en la pestaña activa.", parent=self)
            return
        dlg = DerivedColumnDialog(self, fields, rows)
        self.wait_window(dlg)
        if dlg.result:
            new_headers, new_rows = dlg.result
            dataset["fields"] = new_headers
            dataset["rows"] = new_rows
            self._auto_map_headers(dataset, is_core=is_core, overwrite=False)
            cur_idx = self.notebook.index("current")
            self._rebuild_tabs(select_index=cur_idx)
            self._sync_active_view()

    def _open_splitter(self):
        dataset, is_core = self._active_dataset()
        fields = dataset.get("fields", [])
        rows = dataset.get("rows", [])
        key_col = (dataset.get("id_col") if is_core else dataset.get("fk_col") or self.var_key_col.get()).strip()
        if not fields or not key_col:
            messagebox.showwarning("Sin datos", "Carga una tabla y selecciona su columna clave (ID / FK).", parent=self)
            return
        dlg = MultiRecordSplitterDialog(self, fields, rows, key_col, dataset_name=dataset.get("tipo") or "Core")
        self.wait_window(dlg)
        if dlg.changed:
            dataset["fields"] = dlg.headers
            dataset["rows"] = dlg.rows
            for ext_cfg in dlg.extracted_datasets:
                ext_cfg.setdefault("mapping", {})
                ext_cfg.setdefault("fk_col", key_col)
                self._auto_map_headers(ext_cfg, is_core=False, overwrite=True)
                self.extensions.append(ext_cfg)
            last_tab = len(self.extensions) if dlg.extracted_datasets else self.notebook.index("current")
            self._rebuild_tabs(select_index=last_tab)
            self._sync_active_view()

    def _open_dictionary(self):
        sel = self.tree_terms.selection()
        if sel:
            vals = self.tree_terms.item(sel[0], "values")
            if vals:
                self._open_term_detail_popup(str(vals[0]))
        DictionaryBrowserDialog(self)

    def _open_vocabularies(self):
        ControlledVocabulariesDialog(self)

    def _open_help(self):
        DictionaryHelpDialog(self)

    def _export_now(self):
        output_dir = (self.project_config.get("output_dir") or "").strip()
        base_name = (self.project_config.get("base_name") or "").strip()
        if not output_dir or not base_name:
            messagebox.showerror(
                "Salida incompleta",
                "Es obligatorio contar con un directorio de salida y un nombre base.",
                parent=self,
            )
            return
        if not self.core_dataset.get("fields"):
            messagebox.showwarning("Sin datos", "No hay datos cargados en el Core para exportar.", parent=self)
            return

        core_for_export, exts_for_export, renamed_notes = self._prepare_datasets_for_export(
            self.core_dataset, self.extensions
        )

        try:
            folder = export_project(
                output_dir=output_dir,
                original_path=self.current_source_path,
                core=core_for_export,
                extensions=exts_for_export,
                excel=self.var_export_excel.get(),
                base_name=base_name,
            )
        except Exception as exc:
            messagebox.showerror("Error al exportar", str(exc), parent=self)
            return

        extra_msg = ""
        if renamed_notes:
            extra_msg = (
                "\n\nColumnas duplicadas renombradas con '(r)' para permitir salvar:\n- "
                + "\n- ".join(renamed_notes)
            )

        if messagebox.askyesno(
            "Exportación completada",
            f"Archivos exportados en:\n{folder}{extra_msg}\n\n¿Deseas abrir el directorio de salida?",
            parent=self,
        ):
            open_directory(folder)