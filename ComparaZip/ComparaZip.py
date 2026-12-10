#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Comparador visual de archivos ZIP.
- Muestra dos ZIP en árboles independientes.
- Compara archivos por nombre base, sin tener en cuenta sus carpetas.
- Comprueba tamaño, fecha/hora de modificación guardada en el ZIP y SHA-256.
- No extrae los archivos: lee su contenido directamente desde el ZIP.
"""

import csv
import hashlib
import os
import zipfile
import tkinter as tk
from tkinter import ttk, filedialog, messagebox


def format_size(value):
    units = ("B", "KB", "MB", "GB", "TB")
    size = float(value)
    for unit in units:
        if size < 1024 or unit == units[-1]:
            return f"{size:.0f} {unit}" if unit == "B" else f"{size:.2f} {unit}"
        size /= 1024
    return f"{value} B"


def zip_datetime(info):
    try:
        return "%04d-%02d-%02d %02d:%02d:%02d" % info.date_time
    except Exception:
        return "Desconocida"


def sha256_zip_member(zf, member_name):
    digest = hashlib.sha256()
    with zf.open(member_name, "r") as stream:
        while True:
            chunk = stream.read(1024 * 1024)
            if not chunk:
                break
            digest.update(chunk)
    return digest.hexdigest()


class ZipComparatorApp:
    def __init__(self, root):
        self.root = root
        self.root.title("Comparador de archivos ZIP")
        self.root.geometry("1450x850")
        self.root.minsize(1050, 650)

        self.zip_paths = [None, None]
        self.zip_entries = [[], []]
        self.results = []

        self._build_ui()

    def _build_ui(self):
        top = ttk.Frame(self.root, padding=10)
        top.pack(fill="x")

        ttk.Label(
            top, text="Comparador de archivos ZIP",
            font=("Segoe UI", 17, "bold")
        ).pack(anchor="w")
        ttk.Label(
            top,
            text=("Compara archivos por nombre, independientemente de su "
                  "ubicación dentro de cada ZIP.")
        ).pack(anchor="w", pady=(2, 8))

        selectors = ttk.Frame(top)
        selectors.pack(fill="x")

        self.path_vars = [tk.StringVar(value="Ningún ZIP seleccionado"),
                          tk.StringVar(value="Ningún ZIP seleccionado")]

        for index, title in enumerate(("ZIP 1 · Origen", "ZIP 2 · Comparación")):
            frame = ttk.LabelFrame(selectors, text=title, padding=8)
            frame.grid(row=0, column=index, sticky="nsew",
                       padx=(0, 6) if index == 0 else (6, 0))
            ttk.Button(
                frame, text="Seleccionar ZIP...",
                command=lambda i=index: self.select_zip(i)
            ).pack(side="left")
            ttk.Label(
                frame, textvariable=self.path_vars[index],
                wraplength=480
            ).pack(side="left", padx=10, fill="x", expand=True)

        selectors.columnconfigure(0, weight=1)
        selectors.columnconfigure(1, weight=1)

        actions = ttk.Frame(top)
        actions.pack(fill="x", pady=(10, 0))
        ttk.Button(
            actions, text="Comparar archivos",
            command=self.compare
        ).pack(side="left")
        ttk.Button(
            actions, text="Exportar resultados CSV",
            command=self.export_csv
        ).pack(side="left", padx=8)
        ttk.Button(
            actions, text="Limpiar resultados",
            command=self.clear_results
        ).pack(side="left")
        self.status_var = tk.StringVar(value="Seleccione los dos archivos ZIP.")
        ttk.Label(actions, textvariable=self.status_var).pack(side="right")

        panes = ttk.Panedwindow(self.root, orient="horizontal")
        panes.pack(fill="both", expand=True, padx=10, pady=(0, 8))

        self.archive_trees = []
        for title in ("Contenido del ZIP 1", "Contenido del ZIP 2"):
            frame = ttk.LabelFrame(panes, text=title, padding=5)
            tree = ttk.Treeview(frame, columns=("kind", "size", "date"),
                                show="tree headings")
            tree.heading("#0", text="Carpeta / archivo")
            tree.heading("kind", text="Tipo")
            tree.heading("size", text="Tamaño")
            tree.heading("date", text="Fecha ZIP")
            tree.column("#0", width=300, minwidth=150)
            tree.column("kind", width=75, anchor="center")
            tree.column("size", width=95, anchor="e")
            tree.column("date", width=145, anchor="center")
            yscroll = ttk.Scrollbar(frame, orient="vertical",
                                    command=tree.yview)
            xscroll = ttk.Scrollbar(frame, orient="horizontal",
                                    command=tree.xview)
            tree.configure(yscrollcommand=yscroll.set,
                           xscrollcommand=xscroll.set)
            tree.grid(row=0, column=0, sticky="nsew")
            yscroll.grid(row=0, column=1, sticky="ns")
            xscroll.grid(row=1, column=0, sticky="ew")
            frame.rowconfigure(0, weight=1)
            frame.columnconfigure(0, weight=1)
            panes.add(frame, weight=1)
            self.archive_trees.append(tree)

        results_frame = ttk.LabelFrame(
            self.root, text="Resultados de la comparación", padding=5
        )
        results_frame.pack(fill="both", expand=True, padx=10, pady=(0, 10))

        columns = ("status", "name", "size1", "size2", "date1", "date2",
                   "path1", "path2", "details")
        self.result_tree = ttk.Treeview(
            results_frame, columns=columns, show="headings", height=11
        )
        headings = {
            "status": "Resultado",
            "name": "Nombre",
            "size1": "Tamaño ZIP 1",
            "size2": "Tamaño ZIP 2",
            "date1": "Fecha ZIP 1",
            "date2": "Fecha ZIP 2",
            "path1": "Ubicación en ZIP 1",
            "path2": "Ubicación en ZIP 2",
            "details": "Detalle",
        }
        widths = {
            "status": 175, "name": 180, "size1": 100, "size2": 100,
            "date1": 135, "date2": 135, "path1": 260, "path2": 260,
            "details": 250
        }
        for col in columns:
            self.result_tree.heading(col, text=headings[col])
            self.result_tree.column(
                col, width=widths[col], minwidth=75,
                anchor="w" if col in ("name", "path1", "path2", "details", "status")
                else "center"
            )

        result_y = ttk.Scrollbar(results_frame, orient="vertical",
                                 command=self.result_tree.yview)
        result_x = ttk.Scrollbar(results_frame, orient="horizontal",
                                 command=self.result_tree.xview)
        self.result_tree.configure(yscrollcommand=result_y.set,
                                   xscrollcommand=result_x.set)
        self.result_tree.grid(row=0, column=0, sticky="nsew")
        result_y.grid(row=0, column=1, sticky="ns")
        result_x.grid(row=1, column=0, sticky="ew")
        results_frame.rowconfigure(0, weight=1)
        results_frame.columnconfigure(0, weight=1)

        self.result_tree.tag_configure("equal", foreground="#16733b")
        self.result_tree.tag_configure("different", foreground="#a15c00")
        self.result_tree.tag_configure("only", foreground="#9b2525")

    def select_zip(self, index):
        path = filedialog.askopenfilename(
            title="Seleccione un archivo ZIP",
            filetypes=[("Archivos ZIP", "*.zip"), ("Todos los archivos", "*.*")]
        )
        if not path:
            return

        try:
            with zipfile.ZipFile(path, "r") as zf:
                bad_member = zf.testzip()
                if bad_member:
                    raise zipfile.BadZipFile(
                        f"El archivo contiene una entrada dañada: {bad_member}"
                    )
                entries = [
                    info for info in zf.infolist()
                    if not info.is_dir()
                ]
        except (OSError, zipfile.BadZipFile) as exc:
            messagebox.showerror("No se pudo abrir el ZIP", str(exc))
            return

        self.zip_paths[index] = path
        self.zip_entries[index] = entries
        self.path_vars[index].set(path)
        self._populate_archive_tree(index)
        self.status_var.set(
            f"ZIP {index + 1}: {len(entries)} archivos cargados."
        )
        self.clear_results()

    def _populate_archive_tree(self, index):
        tree = self.archive_trees[index]
        tree.delete(*tree.get_children())

        root_id = tree.insert(
            "", "end", text=os.path.basename(self.zip_paths[index]),
            values=("ZIP", "", ""), open=True
        )
        folders = {"": root_id}

        for info in sorted(self.zip_entries[index],
                           key=lambda x: x.filename.lower()):
            normalized = info.filename.replace("\\", "/").strip("/")
            parts = [p for p in normalized.split("/") if p]
            if not parts:
                continue

            parent = root_id
            current = ""
            for folder in parts[:-1]:
                current = f"{current}/{folder}" if current else folder
                if current not in folders:
                    folders[current] = tree.insert(
                        parent, "end", text=folder,
                        values=("Carpeta", "", ""), open=False
                    )
                parent = folders[current]

            tree.insert(
                parent, "end", text=parts[-1],
                values=("Archivo", format_size(info.file_size),
                        zip_datetime(info))
            )

    def _index_by_basename(self, entries):
        index = {}
        for info in entries:
            # La comparación no distingue mayúsculas/minúsculas.
            basename = info.filename.replace("\\", "/").rstrip("/").split("/")[-1]
            index.setdefault(basename.casefold(), []).append(info)
        return index

    def compare(self):
        if not all(self.zip_paths):
            messagebox.showwarning(
                "Faltan archivos", "Seleccione los dos archivos ZIP antes de comparar."
            )
            return

        self.clear_results()
        self.status_var.set("Comparando contenido... espere.")
        self.root.update_idletasks()

        try:
            with zipfile.ZipFile(self.zip_paths[0], "r") as zf1, \
                 zipfile.ZipFile(self.zip_paths[1], "r") as zf2:
                left = self._index_by_basename(self.zip_entries[0])
                right = self._index_by_basename(self.zip_entries[1])

                hashes = [{}, {}]

                def get_hash(side, zf, info):
                    key = info.filename
                    if key not in hashes[side]:
                        hashes[side][key] = sha256_zip_member(zf, key)
                    return hashes[side][key]

                rows = []
                all_names = sorted(set(left) | set(right))

                for name_key in all_names:
                    left_items = list(left.get(name_key, []))
                    right_items = list(right.get(name_key, []))

                    # Primero empareja los contenidos idénticos, incluso si
                    # hay varios archivos con el mismo nombre.
                    unmatched_right = right_items[:]
                    pairs = []
                    remaining_left = []

                    for item1 in left_items:
                        digest1 = get_hash(0, zf1, item1)
                        match = None
                        for item2 in unmatched_right:
                            if digest1 == get_hash(1, zf2, item2):
                                match = item2
                                break
                        if match is not None:
                            pairs.append((item1, match))
                            unmatched_right.remove(match)
                        else:
                            remaining_left.append(item1)

                    # Los que quedan con el mismo nombre se emparejan para
                    # informar diferencias de tamaño, fecha o contenido.
                    while remaining_left and unmatched_right:
                        pairs.append((remaining_left.pop(0),
                                      unmatched_right.pop(0)))

                    for item1, item2 in pairs:
                        hash_equal = (
                            get_hash(0, zf1, item1) == get_hash(1, zf2, item2)
                        )
                        size_equal = item1.file_size == item2.file_size
                        date_equal = item1.date_time == item2.date_time

                        if hash_equal:
                            status = "IDÉNTICO"
                            detail = "Contenido SHA-256 idéntico"
                            tag = "equal"
                        else:
                            status = "MISMO NOMBRE, DIFERENTE"
                            differences = []
                            if not size_equal:
                                differences.append("tamaño")
                            if not date_equal:
                                differences.append("fecha")
                            differences.append("contenido")
                            detail = "Difiere: " + ", ".join(differences)
                            tag = "different"

                        rows.append({
                            "status": status,
                            "name": item1.filename.split("/")[-1],
                            "size1": item1.file_size,
                            "size2": item2.file_size,
                            "date1": zip_datetime(item1),
                            "date2": zip_datetime(item2),
                            "path1": item1.filename,
                            "path2": item2.filename,
                            "details": detail,
                            "tag": tag,
                        })

                    for item in remaining_left:
                        rows.append({
                            "status": "SOLO EN ZIP 1",
                            "name": item.filename.split("/")[-1],
                            "size1": item.file_size, "size2": "",
                            "date1": zip_datetime(item), "date2": "",
                            "path1": item.filename, "path2": "",
                            "details": "No existe otro archivo con ese nombre",
                            "tag": "only",
                        })

                    for item in unmatched_right:
                        rows.append({
                            "status": "SOLO EN ZIP 2",
                            "name": item.filename.split("/")[-1],
                            "size1": "", "size2": item.file_size,
                            "date1": "", "date2": zip_datetime(item),
                            "path1": "", "path2": item.filename,
                            "details": "No existe otro archivo con ese nombre",
                            "tag": "only",
                        })

                self.results = rows
                for row in rows:
                    self.result_tree.insert(
                        "", "end",
                        values=(
                            row["status"], row["name"],
                            format_size(row["size1"]) if row["size1"] != "" else "",
                            format_size(row["size2"]) if row["size2"] != "" else "",
                            row["date1"], row["date2"],
                            row["path1"], row["path2"], row["details"]
                        ),
                        tags=(row["tag"],)
                    )

                identical = sum(r["status"] == "IDÉNTICO" for r in rows)
                different = sum(r["status"] == "MISMO NOMBRE, DIFERENTE" for r in rows)
                only1 = sum(r["status"] == "SOLO EN ZIP 1" for r in rows)
                only2 = sum(r["status"] == "SOLO EN ZIP 2" for r in rows)
                self.status_var.set(
                    f"Idénticos: {identical} | Diferentes: {different} | "
                    f"Solo ZIP 1: {only1} | Solo ZIP 2: {only2}"
                )

        except (OSError, zipfile.BadZipFile, RuntimeError, NotImplementedError) as exc:
            messagebox.showerror("Error durante la comparación", str(exc))
            self.status_var.set("La comparación no pudo completarse.")

    def clear_results(self):
        self.result_tree.delete(*self.result_tree.get_children())
        self.results = []

    def export_csv(self):
        if not self.results:
            messagebox.showinfo("Sin resultados", "Primero realice una comparación.")
            return

        path = filedialog.asksaveasfilename(
            title="Guardar informe",
            defaultextension=".csv",
            filetypes=[("CSV", "*.csv")]
        )
        if not path:
            return

        fields = [
            "status", "name", "size1", "size2", "date1", "date2",
            "path1", "path2", "details"
        ]
        try:
            with open(path, "w", newline="", encoding="utf-8-sig") as file:
                writer = csv.DictWriter(file, fieldnames=fields, delimiter=";")
                writer.writeheader()
                for row in self.results:
                    writer.writerow({field: row[field] for field in fields})
            messagebox.showinfo("Informe guardado", f"Se guardó el informe en:\n{path}")
        except OSError as exc:
            messagebox.showerror("Error al guardar", str(exc))


def main():
    root = tk.Tk()
    try:
        style = ttk.Style()
        if "vista" in style.theme_names():
            style.theme_use("vista")
        elif "clam" in style.theme_names():
            style.theme_use("clam")
    except tk.TclError:
        pass

    ZipComparatorApp(root)
    root.mainloop()


if __name__ == "__main__":
    main()
