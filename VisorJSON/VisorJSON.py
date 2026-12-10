"""
VisorJSONRelacional
===================
Abre cualquier archivo JSON y lo reconstruye como un conjunto de tablas
relacionadas (claves primarias y foraneas) al estilo de un lector de base de
datos relacional, con filtros, ordenacion, navegacion entre tablas y exportacion
a CSV o SQLite.
"""

import csv
import json
from pathlib import Path
import sqlite3
import tkinter as tk
from tkinter import filedialog, messagebox, ttk


def _is_scalar(val) -> bool:
    return val is None or isinstance(val, (str, int, float, bool))


def _format_scalar(val) -> str:
    if val is None:
        return ""
    if isinstance(val, bool):
        return "true" if val else "false"
    return str(val)


def _clean_ident(name: str) -> str:
    cleaned = "".join(c if c.isalnum() or c == "_" else "_" for c in name.strip())
    cleaned = cleaned.strip("_").lower()
    if not cleaned:
        cleaned = "campo"
    if cleaned[0].isdigit():
        cleaned = f"c_{cleaned}"
    return cleaned


def flatten_json_to_tables(data) -> dict[str, list[dict]]:
    """
    Reconstruye una estructura JSON arbitraria en tablas relacionales:
    - Cada tabla tiene '_id' como clave primaria.
    - Las tablas hijas tienen '<tabla_padre>_id' como clave foranea.
    - Los objetos anidados escalares se aplanan con '<campo>__<subcampo>'.
    - Las listas de escalares generan una tabla '<tabla>__<campo>' con 'valor'.
    - Las listas de objetos generan una tabla '<tabla>__<campo>' con sus columnas.
    """
    tables: dict[str, list[dict]] = {}
    counters: dict[str, int] = {}

    def next_id(table_name: str) -> int:
        counters[table_name] = counters.get(table_name, 0) + 1
        return counters[table_name]

    def ensure_table(table_name: str):
        if table_name not in tables:
            tables[table_name] = []

    def insert_object(
        table_name: str,
        obj: dict,
        parent_fk_name: str | None = None,
        parent_fk_val: int | None = None,
    ) -> int:
        ensure_table(table_name)
        row_id = next_id(table_name)
        row: dict = {"_id": row_id}
        if parent_fk_name and parent_fk_val is not None:
            row[parent_fk_name] = parent_fk_val

        child_tasks: list[tuple[str, object]] = []

        def walk_fields(prefix: str, value):
            if _is_scalar(value):
                col = _clean_ident(prefix)
                row[col] = _format_scalar(value)
            elif isinstance(value, dict):
                if not value:
                    row[_clean_ident(prefix)] = "{}"
                for k, v in value.items():
                    sub_prefix = f"{prefix}__{k}" if prefix else str(k)
                    walk_fields(sub_prefix, v)
            elif isinstance(value, list):
                child_table = f"{table_name}__{_clean_ident(prefix)}"
                child_tasks.append((child_table, value))

        for k, v in obj.items():
            walk_fields(str(k), v)

        tables[table_name].append(row)

        fk_col = f"{table_name}_id"
        for child_table, seq in child_tasks:
            for elem in seq:
                if isinstance(elem, dict):
                    insert_object(child_table, elem, fk_col, row_id)
                elif isinstance(elem, list):
                    nested_table = f"{child_table}_items"
                    ensure_table(nested_table)
                    nested_id = next_id(nested_table)
                    tables[nested_table].append(
                        {
                            "_id": nested_id,
                            fk_col: row_id,
                            "valor_json": json.dumps(elem, ensure_ascii=False),
                        }
                    )
                else:
                    ensure_table(child_table)
                    item_id = next_id(child_table)
                    tables[child_table].append(
                        {
                            "_id": item_id,
                            fk_col: row_id,
                            "valor": _format_scalar(elem),
                        }
                    )

        return row_id

    if isinstance(data, list):
        for elem in data:
            if isinstance(elem, dict):
                insert_object("root", elem)
            else:
                ensure_table("root")
                rid = next_id("root")
                tables["root"].append({"_id": rid, "valor": _format_scalar(elem)})
    elif isinstance(data, dict):
        insert_object("root", data)
    else:
        ensure_table("root")
        tables["root"].append({"_id": 1, "valor": _format_scalar(data)})

    # Garantizar que todas las filas de una misma tabla compartan las mismas claves
    for tname, rows in tables.items():
        all_cols: list[str] = []
        seen = set()
        for r in rows:
            for col in r.keys():
                if col not in seen:
                    seen.add(col)
                    all_cols.append(col)
        tables[tname] = [{c: r.get(c, "") for c in all_cols} for r in rows]

    return tables


class VisorJSONRelacionalApp:
    def __init__(self, root: tk.Tk, initial_file: Path | None = None):
        self.root = root
        self.root.title("Visor JSON Relacional")
        self.root.geometry("1440x780")

        self.tables: dict[str, list[dict]] = {}
        self.current_table: str = ""
        self.current_columns: list[str] = []
        self.sort_col: str = "_id"
        self.sort_asc: bool = True
        self.current_path: Path | None = None

        self._build_ui()

        if initial_file and initial_file.exists():
            self.load_json_file(initial_file)

    def _build_ui(self):
        top = ttk.Frame(self.root, padding=8)
        top.pack(fill=tk.X)

        ttk.Button(top, text="Abrir JSON...", command=self.open_file_dialog).pack(
            side=tk.LEFT
        )
        ttk.Button(
            top, text="Exportar tabla a CSV", command=self.export_current_csv
        ).pack(side=tk.LEFT, padx=(8, 0))
        ttk.Button(
            top, text="Exportar todo a SQLite (.db)", command=self.export_sqlite
        ).pack(side=tk.LEFT, padx=(6, 0))

        ttk.Label(top, text="Tabla:").pack(side=tk.LEFT, padx=(20, 4))
        self.combo_tables = ttk.Combobox(top, state="readonly", width=34)
        self.combo_tables.pack(side=tk.LEFT)
        self.combo_tables.bind(
            "<<ComboboxSelected>>", lambda _e: self._on_table_selected()
        )

        ttk.Label(top, text="Buscar:").pack(side=tk.LEFT, padx=(18, 4))
        self.entry_search = ttk.Entry(top, width=28)
        self.entry_search.pack(side=tk.LEFT)
        self.entry_search.bind("<KeyRelease>", lambda _e: self._refresh_grid())

        ttk.Button(
            top, text="Limpiar", command=self._clear_search
        ).pack(side=tk.LEFT, padx=(6, 0))

        self.lbl_info = ttk.Label(self.root, text="Sin archivo cargado.", padding=(8, 2))
        self.lbl_info.pack(fill=tk.X)

        body = ttk.Frame(self.root, padding=(8, 4, 8, 8))
        body.pack(fill=tk.BOTH, expand=True)

        self.tree = ttk.Treeview(body, show="headings")
        vsb = ttk.Scrollbar(body, orient=tk.VERTICAL, command=self.tree.yview)
        hsb = ttk.Scrollbar(body, orient=tk.HORIZONTAL, command=self.tree.xview)
        self.tree.configure(yscrollcommand=vsb.set, xscrollcommand=hsb.set)

        self.tree.grid(row=0, column=0, sticky="nsew")
        vsb.grid(row=0, column=1, sticky="ns")
        hsb.grid(row=1, column=0, sticky="ew")
        body.rowconfigure(0, weight=1)
        body.columnconfigure(0, weight=1)

        self.tree.bind("<Double-1>", self._on_double_click)

        self.status_var = tk.StringVar(
            value="Consejo: haz doble clic en una columna de clave foranea (*_id) para saltar a la tabla relacionada."
        )
        ttk.Label(
            self.root,
            textvariable=self.status_var,
            relief=tk.SUNKEN,
            anchor=tk.W,
            padding=(6, 3),
        ).pack(fill=tk.X, side=tk.BOTTOM)

    def open_file_dialog(self):
        path_str = filedialog.askopenfilename(
            title="Seleccionar archivo JSON",
            filetypes=[("Archivos JSON", "*.json"), ("Todos los archivos", "*.*")],
        )
        if path_str:
            self.load_json_file(Path(path_str))

    def load_json_file(self, path: Path):
        try:
            raw_text = path.read_text(encoding="utf-8")
            data = json.loads(raw_text)
        except Exception as exc:
            messagebox.showerror("Error al leer JSON", f"No se pudo cargar '{path.name}':\n{exc}")
            return

        self.current_path = path
        self.tables = flatten_json_to_tables(data)
        table_names = list(self.tables.keys())
        self.combo_tables["values"] = table_names
        if table_names:
            self.combo_tables.set(table_names[0])
            self._select_table(table_names[0])
        self.root.title(f"Visor JSON Relacional — {path.name}")
        self.status_var.set(
            f"Cargado '{path.name}': {len(table_names)} tablas reconstruidas."
        )

    def _clear_search(self):
        self.entry_search.delete(0, tk.END)
        self._refresh_grid()

    def _on_table_selected(self):
        name = self.combo_tables.get()
        if name:
            self._select_table(name)

    def _select_table(self, name: str, highlight_id: str | None = None):
        if name not in self.tables:
            return
        self.current_table = name
        self.combo_tables.set(name)
        rows = self.tables[name]
        cols = list(rows[0].keys()) if rows else ["_id"]
        self.current_columns = cols
        self.sort_col = "_id" if "_id" in cols else cols[0]
        self.sort_asc = True

        self.tree["columns"] = cols
        for c in cols:
            marker = " (FK)" if c != "_id" and c.endswith("_id") else (" (PK)" if c == "_id" else "")
            self.tree.heading(
                c,
                text=f"{c}{marker}",
                command=lambda col=c: self._sort_by(col),
            )
            width = 85 if c == "_id" or c.endswith("_id") else 190
            self.tree.column(c, width=width, anchor=tk.W, stretch=False)

        self._refresh_grid(highlight_id=highlight_id)

    def _sort_by(self, col: str):
        if self.sort_col == col:
            self.sort_asc = not self.sort_asc
        else:
            self.sort_col = col
            self.sort_asc = True
        self._refresh_grid()

    def _refresh_grid(self, highlight_id: str | None = None):
        if not self.current_table:
            return
        rows = list(self.tables.get(self.current_table, []))
        query = self.entry_search.get().strip().lower()

        if query:
            rows = [
                r
                for r in rows
                if any(query in str(r.get(c, "")).lower() for c in self.current_columns)
            ]

        def sort_key(r: dict):
            val = str(r.get(self.sort_col, ""))
            if val.isdigit():
                return (0, int(val), "")
            return (1, 0, val.lower())

        rows.sort(key=sort_key, reverse=not self.sort_asc)

        self.tree.delete(*self.tree.get_children())
        target_iid = None

        for idx, r in enumerate(rows):
            iid = f"r_{idx}"
            values = [r.get(c, "") for c in self.current_columns]
            self.tree.insert("", tk.END, iid=iid, values=values)
            if highlight_id is not None and str(r.get("_id", "")) == str(highlight_id):
                target_iid = iid

        if target_iid:
            self.tree.selection_set(target_iid)
            self.tree.focus(target_iid)
            self.tree.see(target_iid)

        total_in_table = len(self.tables.get(self.current_table, []))
        self.lbl_info.config(
            text=(
                f"Tabla actual: {self.current_table} | "
                f"Mostrando {len(rows)} de {total_in_table} filas | "
                f"Columnas: {len(self.current_columns)}"
            )
        )

    def _on_double_click(self, event: tk.Event):
        col_id = self.tree.identify_column(event.x)
        row_id = self.tree.identify_row(event.y)
        if not col_id or not row_id:
            return
        try:
            col_idx = int(col_id.replace("#", "")) - 1
        except ValueError:
            return
        if col_idx < 0 or col_idx >= len(self.current_columns):
            return

        col_name = self.current_columns[col_idx]
        if col_name != "_id" and col_name.endswith("_id"):
            parent_table = col_name[:-3]
            vals = self.tree.item(row_id, "values")
            if col_idx < len(vals) and vals[col_idx] and parent_table in self.tables:
                fk_val = vals[col_idx]
                self._select_table(parent_table, highlight_id=fk_val)
                self.status_var.set(
                    f"Navegado a {parent_table} donde _id = {fk_val}"
                )

    def export_current_csv(self):
        if not self.current_table:
            messagebox.showwarning("Sin datos", "Primero abra un archivo JSON.")
            return
        default_name = f"{self.current_table}.csv"
        out_path = filedialog.asksaveasfilename(
            title="Exportar tabla a CSV",
            initialfile=default_name,
            defaultextension=".csv",
            filetypes=[("CSV", "*.csv")],
        )
        if not out_path:
            return
        rows = self.tables[self.current_table]
        with open(out_path, "w", encoding="utf-8-sig", newline="") as fh:
            writer = csv.writer(fh, delimiter=";")
            writer.writerow(self.current_columns)
            for r in rows:
                writer.writerow([r.get(c, "") for c in self.current_columns])
        messagebox.showinfo("Exportado", f"Tabla '{self.current_table}' guardada en:\n{out_path}")

    def export_sqlite(self):
        if not self.tables:
            messagebox.showwarning("Sin datos", "Primero abra un archivo JSON.")
            return
        default_name = (
            f"{self.current_path.stem}_relacional.db"
            if self.current_path
            else "json_relacional.db"
        )
        out_path = filedialog.asksaveasfilename(
            title="Exportar base SQLite",
            initialfile=default_name,
            defaultextension=".db",
            filetypes=[("SQLite DB", "*.db *.sqlite *.sqlite3")],
        )
        if not out_path:
            return

        conn = sqlite3.connect(out_path)
        try:
            for tname, rows in self.tables.items():
                cols = list(rows[0].keys()) if rows else ["_id"]
                col_defs = []
                for c in cols:
                    if c == "_id":
                        col_defs.append('"_id" INTEGER PRIMARY KEY')
                    elif c.endswith("_id"):
                        parent = c[:-3]
                        if parent in self.tables:
                            col_defs.append(
                                f'"{c}" INTEGER REFERENCES "{parent}"("_id")'
                            )
                        else:
                            col_defs.append(f'"{c}" TEXT')
                    else:
                        col_defs.append(f'"{c}" TEXT')
                conn.execute(f'DROP TABLE IF EXISTS "{tname}"')
                conn.execute(f'CREATE TABLE "{tname}" ({", ".join(col_defs)})')
                if rows:
                    placeholders = ", ".join("?" for _ in cols)
                    quoted_cols = ", ".join(f'"{c}"' for c in cols)
                    conn.executemany(
                        f'INSERT INTO "{tname}" ({quoted_cols}) VALUES ({placeholders})',
                        [[r.get(c, "") for c in cols] for r in rows],
                    )
            conn.commit()
        finally:
            conn.close()

        messagebox.showinfo(
            "SQLite generado",
            f"Se exportaron {len(self.tables)} tablas relacionadas a:\n{out_path}",
        )


def main():
    root = tk.Tk()
    default_json = Path(__file__).resolve().parent / "digital_csic_gbif.json"
    VisorJSONRelacionalApp(root, initial_file=default_json)
    root.mainloop()


if __name__ == "__main__":
    main()