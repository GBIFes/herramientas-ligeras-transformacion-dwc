"""
ipt_dictionary_dialog.py
========================
Qué hace:
    Proporciona el visor y gestor del diccionario Darwin Core (Cores y Extensiones):
    - Aplica formato visual a los términos según obligatoriedad (negrita para
      mandatorios, cursiva para opcionales) y presencia en varios Cores/Extensiones
      (color verde, combinando negrita o cursiva según el contexto).
    - Muestra una leyenda visible de estilos y abre una ventana de ayuda con las
      reglas de visualización, exportación IPTT y vocabularios controlados.
    - Al pulsar/seleccionar un término abre una ventana con toda su información y
      las ubicaciones donde aparece.
    - Permite actualizar el diccionario desde internet (TDWG + esquemas DwC-A) o
      desde un JSON local, conservando 'required' y creando copia de seguridad.

Quién lo llama:
    - La ventana principal y los menús de consulta de metadatos/diccionario de
      IPT-Transformer (ipt_transformer.py y el visor principal).
"""

import csv
import io
import json
import os
import shutil
import tempfile
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
import tkinter.font as tkfont
import urllib.request
import webbrowser

from dwc_manager import (
    get_dictionary_path,
    get_term_locations,
    get_term_style_spec,
    is_term_required,
    load_dwc_database,
    save_dictionary,
    validate_dictionary,
)
from dwc_schemas import (
    GRUPOS_EXTENSIONES,
    GRUPOS_POR_DEFECTO,
    URL_PAGINA_ESQUEMAS,
    descargar_esquemas,
)
from ui_copy import enable_label_copy, enable_tree_copy

FUENTE_DWC_CSV = "https://raw.githubusercontent.com/tdwg/rs.tdwg.org/master/terms/terms.csv"

_CLASES_A_COMPONENTE = {
    "dwc:Occurrence": ("Cores", "Occurrence"),
    "dwc:Taxon": ("Cores", "Taxon"),
    "dwc:Event": ("Cores", "Event"),
    "dwc:MaterialSample": ("Extensions", "MaterialSample"),
    "dwc:MaterialEntity": ("Extensions", "MaterialSample"),
    "dwc:MeasurementOrFact": ("Extensions", "EMoF"),
}


def _descargar_terminos_dwc():
    """Descarga y parsea la lista oficial de términos DwC de TDWG."""
    with urllib.request.urlopen(FUENTE_DWC_CSV, timeout=30) as respuesta:
        texto = respuesta.read().decode("utf-8")
    terminos = {}
    for fila in csv.DictReader(io.StringIO(texto)):
        nombre = (fila.get("term_localName") or "").strip()
        if not nombre or nombre[0].isupper():
            continue
        if (fila.get("term_deprecated") or "").strip():
            continue
        terminos[nombre] = {
            "label": (fila.get("label") or "").strip(),
            "definition": (fila.get("rdfs_comment") or "").strip(),
            "example": (fila.get("examples") or "").strip(),
            "clase": (fila.get("tdwgutility_organizedInClass") or "").strip(),
        }
    if not terminos:
        raise ValueError("La fuente no devolvió términos reconocibles.")
    return terminos


class TermDetailDialog(tk.Toplevel):
    """Ventana que muestra toda la información de un término seleccionado."""

    def __init__(self, parent, term_name, category, component_type, meta, db):
        super().__init__(parent)
        self.title(f"Detalle del término — {term_name}")
        self.geometry("760x540")
        try:
            self.grab_set()
        except Exception:
            pass

        locations = get_term_locations(term_name, db=db)
        style_spec = get_term_style_spec(
            term_name, meta=meta, category=category, component_type=component_type, db=db
        )

        header = tk.Frame(self, padx=14, pady=10)
        header.pack(fill="x")

        title_lbl = tk.Label(
            header,
            text=term_name,
            font=("Segoe UI", 13, "bold"),
            fg=style_spec["fg"] or "#1f6fb2",
            anchor="w",
        )
        title_lbl.pack(fill="x")
        enable_label_copy(title_lbl)

        status_text = (
            f"Contexto actual: {category} / {component_type}  |  "
            f"Obligatoriedad: {'Mandatorio' if style_spec['required'] else 'Opcional'}  |  "
            f"Presencia en múltiples componentes: {'Sí (' + str(len(locations)) + ')' if style_spec['multi_location'] else 'No (1)'}"
        )
        status_lbl = tk.Label(header, text=status_text, font=("Segoe UI", 9, "italic"), fg="#444444", anchor="w")
        status_lbl.pack(fill="x", pady=(4, 0))
        enable_label_copy(status_lbl)

        text_box = tk.Text(self, wrap="word", font=("Segoe UI", 9), padx=12, pady=10)
        sc = ttk.Scrollbar(self, orient="vertical", command=text_box.yview)
        text_box.configure(yscrollcommand=sc.set)
        sc.pack(side="right", fill="y")
        text_box.pack(fill="both", expand=True, padx=(14, 0), pady=(0, 10))

        lines = [
            f"Término (localName): {term_name}",
            f"Etiqueta (label): {meta.get('label', term_name)}",
            f"Nombre cualificado (qualName): {meta.get('qualName') or 'N/A'}",
            f"Mandatorio en {component_type}: {'Sí' if style_spec['required'] else 'No (Opcional)'}",
            "",
            "Definición:",
            meta.get("definition") or "Sin definición disponible.",
            "",
            "Ejemplo:",
            meta.get("example") or "N/A",
            "",
            "Comentarios:",
            meta.get("comments") or "Sin comentarios adicionales.",
            "",
            f"Aparece en {len(locations)} Core(s)/Extensión(es):",
        ]
        for cat, comp, c_meta in locations:
            req_here = "Mandatorio" if is_term_required(term_name, meta=c_meta, category=cat, component_type=comp) else "Opcional"
            lines.append(f"  • {cat} -> {comp} [{req_here}]")
            if c_meta.get("definition") and c_meta.get("definition") != meta.get("definition"):
                lines.append(f"      Definición en {comp}: {c_meta.get('definition')}")

        text_box.insert("1.0", "\n".join(lines))
        text_box.configure(state="disabled")

        btns = tk.Frame(self, padx=14, pady=8)
        btns.pack(fill="x")
        ttk.Button(btns, text="Cerrar", command=self.destroy).pack(side="right")


class DictionaryHelpDialog(tk.Toplevel):
    """Ventana de ayuda con la leyenda de estilos y guía de uso del visor."""

    def __init__(self, parent):
        super().__init__(parent)
        self.title("Ayuda y leyenda — Diccionario Darwin Core")
        self.geometry("760x500")
        try:
            self.grab_set()
        except Exception:
            pass

        txt = tk.Text(self, wrap="word", font=("Segoe UI", 9), padx=14, pady=12)
        sc = ttk.Scrollbar(self, orient="vertical", command=txt.yview)
        txt.configure(yscrollcommand=sc.set)
        sc.pack(side="right", fill="y")
        txt.pack(fill="both", expand=True)

        content = (
            "LEYENDA VISUAL DE TÉRMINOS\n"
            "• Negrita: término mandatorio (obligatorio) en el Core o Extensión actual.\n"
            "• Cursiva: término opcional en el Core o Extensión actual.\n"
            "• Color verde: término presente en varios Cores y/o Extensiones.\n"
            "  - Verde + negrita: presente en varios sitios y mandatorio en este contexto.\n"
            "  - Verde + cursiva: presente en varios sitios y opcional en este contexto.\n\n"
            "CONSULTA DE TÉRMINOS\n"
            "• Pulsa o haz doble clic sobre un término en la tabla para abrir su ficha "
            "completa con toda la información y los Cores/Extensiones donde aparece.\n"
            "• Filtra por Categoría (Cores / Extensions), Grupo, Tipo DwC-A o texto de búsqueda.\n\n"
            "ACTUALIZACIÓN Y EXPORTACIÓN IPTT\n"
            "• 'Actualizar desde internet...' descarga la lista oficial de TDWG y los esquemas "
            "XML DwC-A, guardando copia de seguridad previa.\n"
            "• La exportación genera archivos delimitados por tabulador en UTF-8, con '.' como "
            "indicador decimal, comillas para texto y la plantilla '<base>IPTT'."
        )
        txt.insert("1.0", content)
        txt.configure(state="disabled")

        bottom = tk.Frame(self, padx=14, pady=8)
        bottom.pack(fill="x")
        ttk.Button(bottom, text="Cerrar", command=self.destroy).pack(side="right")


class DictionaryBrowserDialog(tk.Toplevel):
    """Consulta y actualización del diccionario DwC local."""

    def __init__(self, parent):
        super().__init__(parent)
        self.title("📖 Diccionario Darwin Core")
        self.geometry("1020x660")
        try:
            self.grab_set()
        except Exception:
            pass

        self._last_opened_term = None

        top = tk.Frame(self, padx=10, pady=8)
        top.pack(fill="x")

        tk.Label(top, text="Categoría:", font=("Segoe UI", 9, "bold")).pack(side="left", padx=(0, 4))
        self.var_categoria = tk.StringVar(value="Cores")
        combo_cat = ttk.Combobox(
            top, textvariable=self.var_categoria, state="readonly",
            values=["Cores", "Extensions"], width=12
        )
        combo_cat.pack(side="left", padx=(0, 10))
        combo_cat.bind("<<ComboboxSelected>>", lambda e: self.refrescar_componentes())

        tk.Label(top, text="Grupo:", font=("Segoe UI", 9, "bold")).pack(side="left", padx=(0, 4))
        self.var_grupo = tk.StringVar(value="Todas")
        self.combo_grupo = ttk.Combobox(
            top, textvariable=self.var_grupo, state="readonly", width=34,
            values=["Todas"] + list(GRUPOS_EXTENSIONES)
        )
        self.combo_grupo.pack(side="left", padx=(0, 10))
        self.combo_grupo.bind("<<ComboboxSelected>>", lambda e: self.refrescar_componentes())

        tk.Label(top, text="Tipo DwC-A:", font=("Segoe UI", 9, "bold")).pack(side="left", padx=(0, 4))
        self.var_componente = tk.StringVar()
        self.combo_componente = ttk.Combobox(
            top, textvariable=self.var_componente, state="readonly", width=20
        )
        self.combo_componente.pack(side="left", padx=(0, 10))
        self.combo_componente.bind("<<ComboboxSelected>>", lambda e: self.rellenar_tabla())

        tk.Label(top, text="Buscar:", font=("Segoe UI", 9, "bold")).pack(side="left", padx=(0, 4))
        self.var_buscar = tk.StringVar()
        entrada = ttk.Entry(top, textvariable=self.var_buscar, width=18)
        entrada.pack(side="left")
        self.var_buscar.trace_add("write", lambda *a: self.rellenar_tabla())

        tk.Button(top, text="❓ Ayuda", command=self.abrir_ayuda, font=("Segoe UI", 8, "bold")).pack(side="right", padx=(0, 4))
        tk.Button(
            top, text="🌐 Actualizar desde internet...", command=self.actualizar_desde_internet,
            bg="#e8eefc", fg="#1f6fb2", font=("Segoe UI", 8, "bold")
        ).pack(side="right", padx=(0, 6))
        tk.Button(
            top, text="🔗 Esquemas oficiales (TDWG)...", command=self.abrir_pagina_esquemas,
            font=("Segoe UI", 8, "bold")
        ).pack(side="right", padx=(0, 6))
        tk.Button(top, text="📥 Actualizar desde JSON...", command=self.actualizar_desde_json).pack(side="right")

        # Leyenda visible de estilos
        legend_bar = tk.Frame(self, padx=12, pady=4, bg="#f4f6f9")
        legend_bar.pack(fill="x", padx=10, pady=(0, 4))

        base_font = tkfont.nametofont("TkDefaultFont")
        font_bold = tkfont.Font(family=base_font.actual("family"), size=9, weight="bold")
        font_italic = tkfont.Font(family=base_font.actual("family"), size=9, slant="italic")
        font_multi_bold = tkfont.Font(family=base_font.actual("family"), size=9, weight="bold")
        font_multi_italic = tkfont.Font(family=base_font.actual("family"), size=9, slant="italic")

        tk.Label(legend_bar, text="Leyenda:", font=("Segoe UI", 9, "bold"), bg="#f4f6f9").pack(side="left", padx=(0, 8))
        tk.Label(legend_bar, text="Mandatorio", font=font_bold, bg="#f4f6f9").pack(side="left", padx=(0, 12))
        tk.Label(legend_bar, text="Opcional", font=font_italic, bg="#f4f6f9").pack(side="left", padx=(0, 12))
        tk.Label(
            legend_bar, text="En varios Cores/Extensiones (mandatorio)",
            font=font_multi_bold, fg="#1b7f3b", bg="#f4f6f9"
        ).pack(side="left", padx=(0, 12))
        tk.Label(
            legend_bar, text="En varios Cores/Extensiones (opcional)",
            font=font_multi_italic, fg="#1b7f3b", bg="#f4f6f9"
        ).pack(side="left", padx=(0, 12))
        tk.Label(
            legend_bar, text="(Pulsa o doble clic en un término para ver toda su información)",
            font=("Segoe UI", 8, "italic"), fg="#555555", bg="#f4f6f9"
        ).pack(side="right")

        info = tk.Label(self, anchor="w", justify="left", font=("Segoe UI", 8, "italic"), fg="#666666")
        info.pack(fill="x", padx=12)
        self.lbl_info = info

        marco = tk.LabelFrame(self, text=" Términos ", font=("Segoe UI", 9, "bold"), padx=8, pady=8)
        marco.pack(fill="both", expand=True, padx=10, pady=(2, 8))

        columnas = ("termino", "definicion", "ejemplo")
        self.tree = ttk.Treeview(marco, columns=columnas, show="headings")
        self.tree.heading("termino", text="Término")
        self.tree.heading("definicion", text="Definición")
        self.tree.heading("ejemplo", text="Ejemplo")
        self.tree.column("termino", width=220, minwidth=150, stretch=False, anchor="w")
        self.tree.column("definicion", width=560, anchor="w")
        self.tree.column("ejemplo", width=180, anchor="w")

        self._configure_tree_tags(base_font)

        sc_y = ttk.Scrollbar(marco, orient="vertical", command=self.tree.yview)
        sc_x = ttk.Scrollbar(marco, orient="horizontal", command=self.tree.xview)
        self.tree.configure(yscrollcommand=sc_y.set, xscrollcommand=sc_x.set)
        sc_y.pack(side="right", fill="y")
        sc_x.pack(side="bottom", fill="x")
        self.tree.pack(fill="both", expand=True)

        self.tree.bind("<<TreeviewSelect>>", self._on_term_selected)
        self.tree.bind("<Double-Button-1>", self._on_term_double_click)

        enable_tree_copy(self.tree)
        enable_label_copy(self.lbl_info)

        self.db = load_dwc_database()
        self.refrescar_componentes()

    def _configure_tree_tags(self, base_font):
        fam = base_font.actual("family")
        sz = base_font.actual("size")
        self._tag_fonts = {
            "req_single": tkfont.Font(family=fam, size=sz, weight="bold", slant="roman"),
            "opt_single": tkfont.Font(family=fam, size=sz, weight="normal", slant="italic"),
            "req_multi": tkfont.Font(family=fam, size=sz, weight="bold", slant="roman"),
            "opt_multi": tkfont.Font(family=fam, size=sz, weight="normal", slant="italic"),
        }
        self.tree.tag_configure("req_single", font=self._tag_fonts["req_single"])
        self.tree.tag_configure("opt_single", font=self._tag_fonts["opt_single"])
        self.tree.tag_configure("req_multi", font=self._tag_fonts["req_multi"], foreground="#1b7f3b")
        self.tree.tag_configure("opt_multi", font=self._tag_fonts["opt_multi"], foreground="#1b7f3b")

    def abrir_ayuda(self):
        DictionaryHelpDialog(self)

    def _open_selected_term_detail(self):
        sel = self.tree.selection()
        if not sel:
            return
        item_id = sel[0]
        vals = self.tree.item(item_id, "values")
        if not vals:
            return
        term_name = str(vals[0])
        categoria = self.var_categoria.get()
        componente = self.var_componente.get()
        meta = self.db.get(categoria, {}).get(componente, {}).get("terms", {}).get(term_name, {})
        TermDetailDialog(self, term_name, categoria, componente, meta, self.db)

    def _on_term_selected(self, _event=None):
        sel = self.tree.selection()
        if not sel:
            return
        vals = self.tree.item(sel[0], "values")
        if not vals:
            return
        term_name = str(vals[0])
        if term_name != self._last_opened_term:
            self._last_opened_term = term_name
            self._open_selected_term_detail()

    def _on_term_double_click(self, _event=None):
        self._last_opened_term = None
        self._open_selected_term_detail()

    def abrir_pagina_esquemas(self):
        try:
            webbrowser.open_new_tab(URL_PAGINA_ESQUEMAS)
        except Exception as exc:
            messagebox.showwarning(
                "Esquemas oficiales",
                f"No se pudo abrir el navegador. Abra manualmente:\n{URL_PAGINA_ESQUEMAS}\n\nDetalle: {exc}",
                parent=self
            )

    def refrescar_componentes(self):
        categoria = self.var_categoria.get()
        self.combo_grupo.configure(
            state="readonly" if categoria == "Extensions" else "disabled"
        )
        componentes = list(self.db.get(categoria, {}).keys())
        if categoria == "Extensions":
            grupo = self.var_grupo.get()
            if grupo and grupo != "Todas":
                componentes = [
                    c for c in componentes
                    if self.db[categoria].get(c, {}).get("grupo", "") == grupo
                ]
        self.combo_componente["values"] = componentes
        if componentes:
            self.var_componente.set(componentes[0])
        else:
            self.var_componente.set("")
        self.rellenar_tabla()

    def rellenar_tabla(self):
        self._last_opened_term = None
        self.tree.delete(*self.tree.get_children())
        categoria = self.var_categoria.get()
        componente = self.var_componente.get()
        datos = self.db.get(categoria, {}).get(componente)
        if not isinstance(datos, dict):
            self.lbl_info.config(text="Sin datos para este tipo.")
            return
        terminos = datos.get("terms", {})
        filtro = self.var_buscar.get().strip().casefold()
        coincidencias = 0
        for termino, meta in terminos.items():
            if (
                filtro
                and filtro not in termino.casefold()
                and filtro not in str(meta.get("definition", "")).casefold()
            ):
                continue
            spec = get_term_style_spec(
                termino, meta=meta, category=categoria, component_type=componente, db=self.db
            )
            if spec["multi_location"]:
                tag = "req_multi" if spec["required"] else "opt_multi"
            else:
                tag = "req_single" if spec["required"] else "opt_single"

            self.tree.insert(
                "",
                "end",
                values=(termino, meta.get("definition", ""), meta.get("example", "")),
                tags=(tag,),
            )
            coincidencias += 1
        self.lbl_info.config(
            text=f"{componente}: {datos.get('description', '')}  |  "
                 f"{len(terminos)} términos"
                 + (f"  |  Grupo: {datos.get('grupo', '')}" if datos.get("grupo") else "")
                 + (f" ({coincidencias} coincidencias)" if filtro else "")
        )

    def _guardar_con_copia(self, data):
        destino = get_dictionary_path()
        backup_path = None
        if os.path.exists(destino):
            with tempfile.NamedTemporaryFile(
                prefix="dwc_dictionary_", suffix=".bak.json",
                dir=os.path.dirname(destino), delete=False
            ) as backup:
                backup_path = backup.name
            shutil.copy2(destino, backup_path)
        save_dictionary(data)
        return destino, backup_path

    def actualizar_desde_internet(self):
        if getattr(self, "_descarga_en_curso", False):
            return
        self._descarga_en_curso = True
        self.lbl_info.config(text="🌐 Descargando términos DwC y esquemas DwC-A desde TDWG...")

        def trabajador():
            try:
                terminos = _descargar_terminos_dwc()
                carpeta = os.path.join(os.path.dirname(get_dictionary_path()), "dwc_schemas")
                esquemas = descargar_esquemas(
                    carpeta,
                    progreso=lambda clave, total: self.after(
                        0, lambda c=clave: self.lbl_info.config(
                            text=f"🌐 Esquema DwC-A {c[1]} ({c[0]})..."
                        )
                    ),
                )
            except Exception as exc:
                self.after(0, lambda: self._error_descarga(exc))
                return
            self.after(0, lambda: self._confirmar_fusion(terminos, esquemas, carpeta))

        threading.Thread(target=trabajador, daemon=True).start()

    def _error_descarga(self, exc):
        self._descarga_en_curso = False
        self.rellenar_tabla()
        messagebox.showerror(
            "Actualizar desde internet",
            f"No se pudo descargar la lista de términos DwC desde:\n{FUENTE_DWC_CSV}\n\n"
            f"Comprueba la conexión a internet. Detalle: {exc}",
            parent=self
        )

    def _confirmar_fusion(self, terminos, esquemas, carpeta_esquemas):
        actualizados, nuevos, sin_componente = self._fusionar(terminos)
        act_esquema, nue_esquema, componentes_nuevos = self._fusionar_esquemas(esquemas)
        self._descarga_en_curso = False
        total_actualizados = actualizados + act_esquema
        total_nuevos = nuevos + nue_esquema
        if total_actualizados == 0 and total_nuevos == 0 and not componentes_nuevos:
            self.rellenar_tabla()
            messagebox.showinfo(
                "Actualizar desde internet",
                "El diccionario local ya está al día con la lista oficial de TDWG.",
                parent=self
            )
            return
        detalle = (
            "Fuente oficial TDWG: lista de términos Darwin Core y esquemas "
            "de tablas DwC-A (dwc.tdwg.org/schemas).\n\n"
            f"• Términos existentes con definición o ejemplo actualizados: {total_actualizados}\n"
            f"• Términos nuevos que se añadirán: {total_nuevos}"
        )
        if componentes_nuevos:
            detalle += ("\n• Componentes nuevos que se crearán como extensión: "
                        + ", ".join(sorted(componentes_nuevos)))
        if sin_componente:
            ejemplo = ", ".join(sorted(sin_componente)[:5])
            detalle += (f"\n• {len(sin_componente)} términos sin componente local "
                        f"reconocido no se añadirán (p. ej. {ejemplo}...)")
        detalle += ("\n\nLos esquemas XML oficiales también se han guardado en:\n"
                    f"{carpeta_esquemas}\n\n"
                    "Se guardará antes una copia de seguridad. ¿Continuar?")
        if not messagebox.askyesno("Actualizar diccionario", detalle, parent=self):
            self.rellenar_tabla()
            return
        try:
            destino, backup_path = self._guardar_con_copia(self.db)
        except Exception as exc:
            messagebox.showerror("Error", f"No se pudo actualizar el diccionario:\n{exc}", parent=self)
            return
        self.db = load_dwc_database()
        self.refrescar_componentes()
        mensaje = "Diccionario y esquemas DwC-A actualizados desde internet."
        if backup_path:
            mensaje += f"\nCopia de seguridad: {backup_path}"
        messagebox.showinfo("Diccionario", mensaje, parent=self)

    def _fusionar_esquemas(self, esquemas):
        actualizados = nuevos = 0
        componentes_nuevos = []
        for (categoria, componente), (meta, terminos) in esquemas.items():
            destino = self.db.get(categoria, {}).get(componente)
            if destino is None:
                self.db.setdefault(categoria, {})[componente] = {
                    "description": meta.get("descripcion", ""),
                    "fk_column_default": "coreID",
                    "self_id_default": "",
                    "self_parent_default": "",
                    "grupo": meta.get("grupo", ""),
                    "terms": {},
                }
                destino = self.db[categoria][componente]
                componentes_nuevos.append(componente)
            grupo = meta.get("grupo") or GRUPOS_POR_DEFECTO.get(componente, "")
            if grupo and not destino.get("grupo"):
                destino["grupo"] = grupo
            terminos_locales = destino.setdefault("terms", {})
            for nombre, remoto in terminos.items():
                req_bool = str(remoto.get("required", "false")).strip().lower() in ("true", "1", "yes")
                local = terminos_locales.get(nombre)
                if local is None:
                    terminos_locales[nombre] = {
                        "label": remoto["label"],
                        "definition": remoto["definition"],
                        "example": remoto["example"],
                        "required": req_bool,
                    }
                    nuevos += 1
                    continue
                cambio = False
                for campo in ("label", "definition", "example"):
                    valor = remoto.get(campo)
                    if valor and valor != local.get(campo):
                        local[campo] = valor
                        cambio = True
                if "required" not in local or local.get("required") != req_bool:
                    local["required"] = req_bool
                    cambio = True
                if cambio:
                    actualizados += 1
        for componente, grupo in GRUPOS_POR_DEFECTO.items():
            destino = self.db.get("Extensions", {}).get(componente)
            if destino is not None and not destino.get("grupo"):
                destino["grupo"] = grupo
        return actualizados, nuevos, componentes_nuevos

    def _fusionar(self, terminos):
        actualizados = nuevos = 0
        sin_componente = set()
        for categoria, componentes in self.db.items():
            if not isinstance(componentes, dict):
                continue
            for nombre, componente in componentes.items():
                if not isinstance(componente, dict):
                    continue
                for termino, meta in componente.get("terms", {}).items():
                    remoto = terminos.get(termino)
                    if not remoto:
                        continue
                    cambio = False
                    for campo in ("label", "definition", "example"):
                        if remoto.get(campo) and remoto[campo] != meta.get(campo):
                            meta[campo] = remoto[campo]
                            cambio = True
                    if cambio:
                        actualizados += 1
        ya_presentes = set()
        for componentes in self.db.values():
            if not isinstance(componentes, dict):
                continue
            for componente in componentes.values():
                if not isinstance(componente, dict):
                    continue
                ya_presentes.update(componente.get("terms", {}))
        for nombre, remoto in terminos.items():
            if nombre in ya_presentes:
                continue
            destino = _CLASES_A_COMPONENTE.get(remoto.get("clase", ""))
            if not destino or destino[0] not in self.db or destino[1] not in self.db.get(destino[0], {}):
                sin_componente.add(nombre)
                continue
            categoria, componente = destino
            self.db[categoria][componente]["terms"][nombre] = {
                "label": remoto["label"] or nombre,
                "definition": remoto["definition"],
                "example": remoto["example"],
                "required": False,
            }
            nuevos += 1
        return actualizados, nuevos, sin_componente

    def actualizar_desde_json(self):
        ruta = filedialog.askopenfilename(
            parent=self, title="Seleccionar JSON del diccionario",
            filetypes=[("JSON", "*.json"), ("Todos los archivos", "*.*")]
        )
        if not ruta:
            return
        try:
            with open(ruta, encoding="utf-8-sig") as handle:
                data = validate_dictionary(json.load(handle))
        except Exception as exc:
            messagebox.showerror("Diccionario no válido", str(exc), parent=self)
            return

        if not messagebox.askyesno(
            "Actualizar diccionario",
            f"Se reemplazará el diccionario local por:\n{os.path.basename(ruta)}\n\n"
            "Se guardará antes una copia de seguridad. ¿Continuar?",
            parent=self
        ):
            return
        try:
            destino, backup_path = self._guardar_con_copia(data)
        except Exception as exc:
            messagebox.showerror("Error", f"No se pudo actualizar el diccionario:\n{exc}", parent=self)
            return
        self.db = load_dwc_database()
        self.refrescar_componentes()
        mensaje = "Diccionario actualizado correctamente."
        if backup_path:
            mensaje += f"\nCopia de seguridad: {backup_path}"
        messagebox.showinfo("Diccionario", mensaje, parent=self)