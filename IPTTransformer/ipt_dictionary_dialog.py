"""
ipt_dictionary_dialog.py
========================
Diálogo para consultar el diccionario Darwin Core (términos por Core y por
Extensión, con definición y ejemplo) y actualizarlo desde un JSON validado.
"""

import json
import os
import shutil
import tempfile

import tkinter as tk
from tkinter import ttk, filedialog, messagebox

from dwc_manager import get_dictionary_path, load_dwc_database, save_dictionary, validate_dictionary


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

        self.db = load_dwc_database()
        self.refrescar_componentes()

    def refrescar_componentes(self):
        categoria = self.var_categoria.get()
        componentes = list(self.db.get(categoria, {}).keys())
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
                 f"{len(terminos)} términos" + (f" ({coincidencias} coincidencias)" if filtro else "")
        )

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
            destino = get_dictionary_path()
            if os.path.exists(destino):
                with tempfile.NamedTemporaryFile(
                    prefix="dwc_dictionary_", suffix=".bak.json",
                    dir=os.path.dirname(destino), delete=False
                ) as backup:
                    backup_path = backup.name
                shutil.copy2(destino, backup_path)
            save_dictionary(data)
        except Exception as exc:
            messagebox.showerror("Error", f"No se pudo actualizar el diccionario:\n{exc}", parent=self)
            return
        self.db = load_dwc_database()
        self.refrescar_componentes()
        mensaje = "Diccionario actualizado correctamente."
        if os.path.exists(destino):
            mensaje += f"\nCopia de seguridad: {backup_path}"
        messagebox.showinfo("Diccionario", mensaje, parent=self)
