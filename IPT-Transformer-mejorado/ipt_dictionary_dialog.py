"""
ipt_dictionary_dialog.py
========================
Diálogo para consultar el diccionario Darwin Core (términos por Core y por
Extensión, con definición y ejemplo), actualizarlo desde un JSON validado y
refrescarlo desde internet (lista oficial de términos DwC publicada por TDWG).
"""

import csv
import io
import json
import os
import shutil
import tempfile
import threading
import urllib.request
import webbrowser

import tkinter as tk
from tkinter import ttk, filedialog, messagebox

from dwc_manager import get_dictionary_path, load_dwc_database, save_dictionary, validate_dictionary
from dwc_schemas import (
    descargar_esquemas, URL_PAGINA_ESQUEMAS,
    GRUPOS_EXTENSIONES, GRUPOS_POR_DEFECTO,
)
from ui_copy import enable_tree_copy, enable_label_copy

# Lista oficial de términos Darwin Core publicada por TDWG (CSV legible por
# máquina, con label, definición y ejemplos de cada término).
FUENTE_DWC_CSV = "https://raw.githubusercontent.com/tdwg/rs.tdwg.org/master/terms/terms.csv"

# Clase DwC de origen (columna organizedInClass) -> componente local donde se
# añaden los términos que aún no existan en el diccionario.
_CLASES_A_COMPONENTE = {
    "dwc:Occurrence": ("Cores", "Occurrence"),
    "dwc:Taxon": ("Cores", "Taxon"),
    "dwc:Event": ("Cores", "Event"),
    "dwc:MaterialSample": ("Cores", "MaterialSample"),
    "dwc:MaterialEntity": ("Cores", "MaterialSample"),
    "dwc:MeasurementOrFact": ("Extensions", "EMoF"),
}


def _descargar_terminos_dwc():
    """Descarga y parsea la lista oficial de términos DwC de TDWG.

    Devuelve {nombre: {label, definition, example, clase}}. Excluye clases
    (nombres con mayúscula inicial) y términos marcados como obsoletos.
    """
    with urllib.request.urlopen(FUENTE_DWC_CSV, timeout=30) as respuesta:
        texto = respuesta.read().decode("utf-8")
    terminos = {}
    for fila in csv.DictReader(io.StringIO(texto)):
        nombre = (fila.get("term_localName") or "").strip()
        if not nombre or nombre[0].isupper():
            continue  # clases del vocabulario, no términos de datos
        if (fila.get("term_deprecated") or "").strip():
            continue  # términos retirados del estándar
        terminos[nombre] = {
            "label": (fila.get("label") or "").strip(),
            "definition": (fila.get("rdfs_comment") or "").strip(),
            "example": (fila.get("examples") or "").strip(),
            "clase": (fila.get("tdwgutility_organizedInClass") or "").strip(),
        }
    if not terminos:
        raise ValueError("La fuente no devolvió términos reconocibles.")
    return terminos


class DictionaryBrowserDialog(tk.Toplevel):
    """Consulta y actualización del diccionario DwC local."""

    def __init__(self, parent):
        super().__init__(parent)
        self.title("📖 Diccionario Darwin Core")
        self.geometry("980x620")
        try:
            self.grab_set()
        except Exception:
            pass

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

        # Grupo de extensión: filtra el desplegable "Tipo DwC-A" cuando la
        # categoría es Extensions (Listados Taxonómicos, Eventos y Registros,
        # Transversales y Multimedia, Personalizadas).
        tk.Label(top, text="Grupo:", font=("Segoe UI", 9, "bold")).pack(side="left", padx=(0, 4))
        self.var_grupo = tk.StringVar(value="Todas")
        self.combo_grupo = ttk.Combobox(
            top, textvariable=self.var_grupo, state="readonly", width=36,
            values=["Todas"] + list(GRUPOS_EXTENSIONES)
        )
        self.combo_grupo.pack(side="left", padx=(0, 10))
        self.combo_grupo.bind("<<ComboboxSelected>>", lambda e: self.refrescar_componentes())

        tk.Label(top, text="Tipo DwC-A:", font=("Segoe UI", 9, "bold")).pack(side="left", padx=(0, 4))
        self.var_componente = tk.StringVar()
        self.combo_componente = ttk.Combobox(
            top, textvariable=self.var_componente, state="readonly", width=22
        )
        self.combo_componente.pack(side="left", padx=(0, 10))
        self.combo_componente.bind("<<ComboboxSelected>>", lambda e: self.rellenar_tabla())

        tk.Label(top, text="Buscar:", font=("Segoe UI", 9, "bold")).pack(side="left", padx=(0, 4))
        self.var_buscar = tk.StringVar()
        entrada = ttk.Entry(top, textvariable=self.var_buscar, width=20)
        entrada.pack(side="left")
        self.var_buscar.trace_add("write", lambda *a: self.rellenar_tabla())

        tk.Button(top, text="🌐 Actualizar desde internet...", command=self.actualizar_desde_internet,
                  bg="#e8eefc", fg="#1f6fb2", font=("Segoe UI", 8, "bold")).pack(side="right", padx=(0, 6))
        tk.Button(top, text="🔗 Esquemas oficiales (TDWG)...", command=self.abrir_pagina_esquemas,
                  font=("Segoe UI", 8, "bold")).pack(side="right", padx=(0, 6))
        tk.Button(top, text="📥 Actualizar desde JSON...", command=self.actualizar_desde_json).pack(side="right")

        info = tk.Label(
            self, anchor="w", justify="left", font=("Segoe UI", 8, "italic"), fg="#666666"
        )
        info.pack(fill="x", padx=12)
        self.lbl_info = info

        marco = tk.LabelFrame(self, text=" Términos ", font=("Segoe UI", 9, "bold"), padx=8, pady=8)
        marco.pack(fill="both", expand=True, padx=10, pady=(2, 8))

        columnas = ("termino", "definicion", "ejemplo")
        self.tree = ttk.Treeview(marco, columns=columnas, show="headings")
        self.tree.heading("termino", text="Término")
        self.tree.heading("definicion", text="Definición")
        self.tree.heading("ejemplo", text="Ejemplo")
        self.tree.column("termino", width=200, minwidth=140, stretch=False, anchor="w")
        self.tree.column("definicion", width=560, anchor="w")
        self.tree.column("ejemplo", width=180, anchor="w")

        sc_y = ttk.Scrollbar(marco, orient="vertical", command=self.tree.yview)
        sc_x = ttk.Scrollbar(marco, orient="horizontal", command=self.tree.xview)
        self.tree.configure(yscrollcommand=sc_y.set, xscrollcommand=sc_x.set)
        sc_y.pack(side="right", fill="y")
        sc_x.pack(side="bottom", fill="x")
        self.tree.pack(fill="both", expand=True)

        # Copiar términos: Ctrl+C (selección), Ctrl+Mayús+C (tabla completa)
        # o clic derecho para celda / columna / fila / tabla.
        enable_tree_copy(self.tree)
        # Doble clic sobre la línea informativa copia su texto.
        enable_label_copy(self.lbl_info)

        self.db = load_dwc_database()
        self.refrescar_componentes()

    def abrir_pagina_esquemas(self):
        """Abre en el navegador la página oficial de esquemas DwC-A de TDWG."""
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
            if filtro and filtro not in termino.casefold() and filtro not in str(meta.get("definition", "")).casefold():
                continue
            self.tree.insert("", "end", values=(
                termino, meta.get("definition", ""), meta.get("example", "")
            ))
            coincidencias += 1
        self.lbl_info.config(
            text=f"{componente}: {datos.get('description', '')}  |  "
                 f"{len(terminos)} términos"
                 + (f"  |  Grupo: {datos.get('grupo', '')}" if datos.get("grupo") else "")
                 + (f" ({coincidencias} coincidencias)" if filtro else "")
        )

    # ------------------------------------------------------------------
    # Guardado común con copia de seguridad
    # ------------------------------------------------------------------

    def _guardar_con_copia(self, data):
        """Valida, guarda con copia de seguridad y devuelve (destino, backup)."""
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

    # ------------------------------------------------------------------
    # Actualización desde internet (lista oficial TDWG)
    # ------------------------------------------------------------------

    def actualizar_desde_internet(self):
        """Descarga la lista oficial de términos DwC y fusiona el diccionario.

        La descarga y el análisis se hacen en un hilo para no bloquear la
        interfaz; después se pide confirmación mostrando el recuento de
        cambios antes de tocar el diccionario local.
        """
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
        """Fusiona los esquemas DwC-A en el diccionario en memoria.

        - Componentes existentes: actualiza definición/ejemplo/etiqueta de
          sus términos con los valores del esquema (con texto en español
          cuando el esquema lo incluye) y añade los términos que falten.
        - Componentes nuevos (p. ej. ChronometricAge, Humboldt): se crean
          como extensiones con su descripción oficial.
        Devuelve (actualizados, nuevos, componentes_nuevos).
        """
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
            # Clasificación en grupos: la fija el esquema; si no trae, se
            # usa la asignación por defecto sin sobrescribir la existente.
            grupo = meta.get("grupo") or GRUPOS_POR_DEFECTO.get(componente, "")
            if grupo and not destino.get("grupo"):
                destino["grupo"] = grupo
            terminos_locales = destino.setdefault("terms", {})
            for nombre, remoto in terminos.items():
                local = terminos_locales.get(nombre)
                if local is None:
                    terminos_locales[nombre] = {
                        "label": remoto["label"],
                        "definition": remoto["definition"],
                        "example": remoto["example"],
                    }
                    nuevos += 1
                    continue
                cambio = False
                for campo in ("label", "definition", "example"):
                    valor = remoto.get(campo)
                    if valor and valor != local.get(campo):
                        local[campo] = valor
                        cambio = True
                if cambio:
                    actualizados += 1
        # Extensiones sin esquema propio en la descarga: clasificación fija.
        for componente, grupo in GRUPOS_POR_DEFECTO.items():
            destino = self.db.get("Extensions", {}).get(componente)
            if destino is not None and not destino.get("grupo"):
                destino["grupo"] = grupo
        return actualizados, nuevos, componentes_nuevos

    def _fusionar(self, terminos):
        """Fusiona la lista TDWG en el diccionario en memoria.

        - Términos existentes: actualiza label/definición/ejemplo con los
          valores remotos cuando estos existen (no borra contenido local).
        - Términos nuevos: se añaden al componente local indicado por su
          clase DwC; si no hay componente asociado se cuentan aparte.
        Devuelve (actualizados, nuevos, sin_componente).
        """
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
            }
            nuevos += 1
        return actualizados, nuevos, sin_componente

    # ------------------------------------------------------------------
    # Actualización desde un JSON local (sin conexión)
    # ------------------------------------------------------------------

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
