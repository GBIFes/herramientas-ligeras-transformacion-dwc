"""Ventana secundaria de evolución anual, árbol desplegable por ámbito y filtros.

Revisado:
- Botones de expansión: Expandir todo, Contraer todo, jerarquía completa.
- «Solo IN / Solo CO / Solo DR» ahora FILTRAN el árbol a ese nivel: solo se
  muestran las filas de ese nivel (lista plana), no una simple apertura.
- Gráfica 1 vuelve a «Datasets publicados por año» (primera publicación, uuid
  nuevo) y añade una SEGUNDA serie en azul con las actualizaciones del
  dataset (mismo uuid, fechas de modificación posteriores, campo
  «updates_by_year» del snapshot).
- Descargas y registros descargados se disgregan SIEMPRE por el año real del
  evento; los registros sin fecha resolvable NO se acumulan al año actual:
  se contabilizan aparte («N sin fecha») para no falsear la serie.
- Filtro de años protegido contra entradas no numéricas.
- Las 4 gráficas se muestran/ocultan con casillas y se reparten el espacio
  (1 → pantalla completa, 2 → mitades, 3 → 2+1, 4 → 2x2 corregido).
- Lectura de series doble: usa «annual» del snapshot nuevo o, en su defecto,
  los mapas by_year del snapshot validado (claves de texto "2023").
"""

from __future__ import annotations

import csv
from datetime import datetime, timezone
from pathlib import Path
import sys
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
from typing import Any

_SCRIPT_DIR = str(Path(__file__).resolve().parent)
if _SCRIPT_DIR not in sys.path:
    sys.path.insert(0, _SCRIPT_DIR)

from gbif_es_client import safe_int


def _extract_year_int(raw: Any) -> int | None:
    if raw is None:
        return None
    if isinstance(raw, (int, float)):
        y = int(raw)
        return y if 1900 <= y <= 2100 else None
    s = str(raw).strip()
    if len(s) >= 4 and s[:4].isdigit():
        y = int(s[:4])
        if 1900 <= y <= 2100:
            return y
    return None


class TemporalChartsWindow(tk.Toplevel):
    """Ventana de series anuales con árbol IN -> CO -> DR, filtros y exportación."""

    def __init__(
        self,
        master: tk.Misc,
        snapshot_getter: Any,
        on_back_to_tree: Any = None,
    ) -> None:
        super().__init__(master)
        self.snapshot_getter = snapshot_getter
        self.on_back_to_tree = on_back_to_tree
        self.title("Evolución Anual — Publicación de Datasets, Citas y Descargas")
        self.geometry("1340x860")
        self.minsize(1020, 680)

        self._scope_label = "Total Global"
        self._dr_uids: set[str] = set()
        self._yearly_rows: list[dict[str, int]] = []
        self._chart_vars: dict[str, tk.BooleanVar] = {}
        self._chart_cards: dict[str, ttk.LabelFrame] = {}
        self._chart_canvases: dict[str, tk.Canvas] = {}

        self._tree_node_scopes: dict[str, tuple[str, set[str]]] = {}
        self._scope_level = "all"
        self._in_display_to_uid: dict[str, str] = {"Todas": ""}
        self._co_display_to_uid: dict[str, str] = {"Todas": ""}
        self._dr_display_to_uid: dict[str, str] = {"Todos": ""}

        self._build_ui()
        self.reload_scopes()
        self.show_total_global()

    def _build_ui(self) -> None:
        top = ttk.Frame(self, padding=(10, 8, 10, 4))
        top.pack(fill=tk.X)

        self.scope_var = tk.StringVar(value="Ámbito visualizado: Total Global")
        ttk.Label(
            top,
            textvariable=self.scope_var,
            font=("Segoe UI", 10, "bold"),
            foreground="#1B4F72",
        ).pack(side=tk.LEFT)

        ttk.Button(top, text="Exportar CSV anual", command=self._export_csv).pack(
            side=tk.RIGHT, padx=(6, 0)
        )
        ttk.Button(top, text="Total Global", command=self.show_total_global).pack(
            side=tk.RIGHT
        )

        filter_box = ttk.LabelFrame(
            self, text="Filtros de ámbito y rango temporal", padding=(8, 6)
        )
        filter_box.pack(fill=tk.X, padx=10, pady=(0, 6))

        row1 = ttk.Frame(filter_box)
        row1.pack(fill=tk.X, pady=(0, 6))

        ttk.Label(row1, text="Institución (IN):").pack(side=tk.LEFT, padx=(0, 4))
        self.in_var = tk.StringVar(value="Todas")
        self.in_combo = ttk.Combobox(
            row1, textvariable=self.in_var, state="readonly", width=28
        )
        self.in_combo.pack(side=tk.LEFT, padx=(0, 10))
        self.in_combo.bind("<<ComboboxSelected>>", self._on_in_selected)

        ttk.Label(row1, text="Colección (CO):").pack(side=tk.LEFT, padx=(0, 4))
        self.co_var = tk.StringVar(value="Todas")
        self.co_combo = ttk.Combobox(
            row1, textvariable=self.co_var, state="readonly", width=28
        )
        self.co_combo.pack(side=tk.LEFT, padx=(0, 10))
        self.co_combo.bind("<<ComboboxSelected>>", self._on_co_selected)

        ttk.Label(row1, text="Dataset (DR):").pack(side=tk.LEFT, padx=(0, 4))
        self.dr_var = tk.StringVar(value="Todos")
        self.dr_combo = ttk.Combobox(
            row1, textvariable=self.dr_var, state="readonly", width=30
        )
        self.dr_combo.pack(side=tk.LEFT)
        self.dr_combo.bind("<<ComboboxSelected>>", self._on_dr_selected)

        row2 = ttk.Frame(filter_box)
        row2.pack(fill=tk.X)

        ttk.Label(row2, text="Año inicio:").pack(side=tk.LEFT, padx=(0, 4))
        self.year_from_var = tk.StringVar(value="")
        self.year_from_combo = ttk.Combobox(
            row2, textvariable=self.year_from_var, state="readonly", width=9
        )
        self.year_from_combo.pack(side=tk.LEFT, padx=(0, 8))
        self.year_from_combo.bind(
            "<<ComboboxSelected>>", lambda *_: self._apply_year_filter()
        )

        ttk.Label(row2, text="Año fin:").pack(side=tk.LEFT, padx=(0, 4))
        self.year_to_var = tk.StringVar(value="")
        self.year_to_combo = ttk.Combobox(
            row2, textvariable=self.year_to_var, state="readonly", width=9
        )
        self.year_to_combo.pack(side=tk.LEFT, padx=(0, 8))
        self.year_to_combo.bind(
            "<<ComboboxSelected>>", lambda *_: self._apply_year_filter()
        )

        ttk.Button(row2, text="Todos los años", command=self._reset_years).pack(
            side=tk.LEFT, padx=(0, 12)
        )

        ttk.Label(row2, text="Gráficas:").pack(side=tk.LEFT, padx=(0, 4))

        main_pane = ttk.PanedWindow(self, orient=tk.HORIZONTAL)
        main_pane.pack(fill=tk.BOTH, expand=True, padx=10, pady=(0, 6))

        left_panel = ttk.LabelFrame(
            main_pane, text="Árbol desplegable IN → CO → DR", padding=(6, 4)
        )
        main_pane.add(left_panel, weight=1)

        tree_row = ttk.Frame(left_panel)
        tree_row.pack(fill=tk.X, pady=(0, 4))
        ttk.Button(tree_row, text="Expandir todo", command=self._expand_all).pack(
            side=tk.LEFT, padx=(0, 4)
        )
        ttk.Button(tree_row, text="Contraer todo", command=self._collapse_all).pack(
            side=tk.LEFT, padx=(0, 4)
        )
        ttk.Button(tree_row, text="Árbol completo", command=lambda: self._set_level("all")).pack(
            side=tk.LEFT, padx=(0, 4)
        )
        ttk.Button(tree_row, text="Solo IN", command=lambda: self._set_level("in")).pack(
            side=tk.LEFT, padx=(0, 4)
        )
        ttk.Button(tree_row, text="Solo CO", command=lambda: self._set_level("co")).pack(
            side=tk.LEFT, padx=(0, 4)
        )
        ttk.Button(tree_row, text="Solo DR", command=lambda: self._set_level("dr")).pack(
            side=tk.LEFT
        )

        t_cols = ("nivel", "dr_cnt")
        self.scope_tree = ttk.Treeview(
            left_panel, columns=t_cols, show="tree headings", height=22
        )
        self.scope_tree.heading("#0", text="Entidad", anchor=tk.W)
        self.scope_tree.heading("nivel", text="Tipo", anchor=tk.CENTER)
        self.scope_tree.heading("dr_cnt", text="DR", anchor=tk.E)
        self.scope_tree.column("#0", width=240, anchor=tk.W)
        self.scope_tree.column("nivel", width=48, anchor=tk.CENTER)
        self.scope_tree.column("dr_cnt", width=55, anchor=tk.E)
        self.scope_tree.tag_configure(
            "in", font=("Segoe UI", 9, "bold"), foreground="#111111"
        )
        self.scope_tree.tag_configure(
            "co", font=("Segoe UI", 9, "italic"), foreground="#145A32"
        )
        self.scope_tree.tag_configure(
            "dr", font=("Segoe UI", 9), foreground="#1B4F72"
        )
        self.scope_tree.bind("<<TreeviewSelect>>", self._on_tree_select)

        t_ysb = ttk.Scrollbar(
            left_panel, orient=tk.VERTICAL, command=self.scope_tree.yview
        )
        self.scope_tree.configure(yscrollcommand=t_ysb.set)
        self.scope_tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        t_ysb.pack(side=tk.RIGHT, fill=tk.Y)

        right_panel = ttk.Frame(main_pane)
        main_pane.add(right_panel, weight=3)

        grid = ttk.Frame(right_panel, padding=(4, 2, 2, 4))
        grid.pack(fill=tk.BOTH, expand=True)
        self._grid = grid

        specs = (
            ("pub", "1. Registros publicados (verde) y actualizados (azul), con acumulado", "Publicación"),
            ("cit", "2. Citas científicas por año, con acumulado", "Citas"),
            ("dl", "3. Registros descargados por año, con acumulado", "Reg. descargados"),
            ("rec", "4. Eventos de descarga por año", "Descargas"),
        )
        for key, title, short in specs:
            var = tk.BooleanVar(value=True)
            self._chart_vars[key] = var
            ttk.Checkbutton(
                row2,
                text=short,
                variable=var,
                command=self._relayout,
            ).pack(side=tk.LEFT, padx=(0, 8))
            card = ttk.LabelFrame(grid, text=title, padding=(6, 4))
            canvas = tk.Canvas(card, bg="#FFFFFF", highlightthickness=0)
            canvas.pack(fill=tk.BOTH, expand=True)
            self._chart_cards[key] = card
            self._chart_canvases[key] = canvas

        tbl_frame = ttk.LabelFrame(self, text="Detalle anual", padding=(8, 4))
        tbl_frame.pack(fill=tk.X, padx=10, pady=(0, 8))

        cols = (
            "year", "pub_rec", "upd_rec", "pub_n", "upd_n",
            "cit", "dl", "rec_dl", "avg",
        )
        self.tree = ttk.Treeview(tbl_frame, columns=cols, show="headings", height=6)
        headers = {
            "year": ("Año", tk.CENTER, 70),
            "pub_rec": ("Reg. publicados*", tk.E, 130),
            "upd_rec": ("Reg. actualizados*", tk.E, 135),
            "pub_n": ("Datasets pub.", tk.E, 105),
            "upd_n": ("Actualizaciones", tk.E, 110),
            "cit": ("Citas cient.", tk.E, 90),
            "dl": ("Eventos descarga", tk.E, 120),
            "rec_dl": ("Reg. descargados", tk.E, 135),
            "avg": ("Media reg/desc.", tk.E, 115),
        }
        for c, (txt, anc, w) in headers.items():
            self.tree.heading(c, text=txt, anchor=anc)
            self.tree.column(c, width=w, anchor=anc)
        self.tree.tag_configure(
            "total", font=("Segoe UI", 9, "bold"), background="#EEF2F5"
        )

        ysb = ttk.Scrollbar(tbl_frame, orient=tk.VERTICAL, command=self.tree.yview)
        self.tree.configure(yscrollcommand=ysb.set)
        self.tree.pack(side=tk.LEFT, fill=tk.X, expand=True)
        ysb.pack(side=tk.RIGHT, fill=tk.Y)

        self.bind("<Configure>", lambda _: self._redraw())
        self._relayout()

    # ----- Expansión del árbol de ámbitos (iterativa, sin desbordes) -----

    def _iter_descendants(self, item_id: str):
        stack = list(self.scope_tree.get_children(item_id))
        while stack:
            current = stack.pop(0)
            yield current
            stack.extend(self.scope_tree.get_children(current))

    def _expand_all(self) -> None:
        for root in self.scope_tree.get_children(""):
            self.scope_tree.item(root, open=True)
            for node in self._iter_descendants(root):
                self.scope_tree.item(node, open=True)

    def _collapse_all(self) -> None:
        for root in self.scope_tree.get_children(""):
            self.scope_tree.item(root, open=False)
            for node in self._iter_descendants(root):
                self.scope_tree.item(node, open=False)

    def _set_level(self, level: str) -> None:
        """Fila solo de un nivel: reconstruye el árbol mostrando únicamente
        las filas de ese nivel (IN, CO o DR), en lista plana."""
        self._scope_level = level
        self._populate_scope_tree()

    # ----- Árbol de ámbitos -----

    def _populate_scope_tree(self) -> None:
        self.scope_tree.delete(*self.scope_tree.get_children())
        self._tree_node_scopes.clear()

        snap = self.snapshot_getter() or {}
        insts = snap.get("institutions", [])
        cos = snap.get("collections", [])
        drs = snap.get("datasets", [])

        co_by_in: dict[str, list[dict[str, Any]]] = {}
        for c in cos:
            co_by_in.setdefault(c.get("institution_uid", ""), []).append(c)

        dr_by_in_co: dict[tuple[str, str | None], list[dict[str, Any]]] = {}
        for d in drs:
            dr_by_in_co.setdefault(
                (d.get("institution_uid", ""), d.get("collection_uid")), []
            ).append(d)

        level = self._scope_level

        if level == "in":
            # Solo IN: filas planas de instituciones, sin hijos.
            for inst in insts:
                i_uid = inst.get("uid", "")
                i_label = inst.get("label", i_uid)
                i_cos = co_by_in.get(i_uid, [])
                i_direct_drs = dr_by_in_co.get((i_uid, None), [])
                i_all_dr_uids = {
                    d["uid"]
                    for c in i_cos
                    for d in dr_by_in_co.get((i_uid, c.get("uid", "")), [])
                } | {d["uid"] for d in i_direct_drs}
                in_node = self.scope_tree.insert(
                    "",
                    tk.END,
                    text=i_label,
                    values=("IN", len(i_all_dr_uids)),
                    open=False,
                    tags=("in",),
                )
                self._tree_node_scopes[in_node] = (
                    f"[IN {i_uid}] {i_label}",
                    i_all_dr_uids,
                )
            return

        if level == "co":
            # Solo CO: filas planas de colecciones, etiquetadas con su IN.
            for co in cos:
                c_uid = co.get("uid", "")
                c_label = co.get("label", c_uid)
                i_uid = co.get("institution_uid", "")
                i_label = next(
                    (
                        i.get("label", i_uid)
                        for i in insts
                        if i.get("uid", "") == i_uid
                    ),
                    i_uid,
                )
                c_dr_uids = {
                    d["uid"] for d in dr_by_in_co.get((i_uid, c_uid), [])
                }
                co_node = self.scope_tree.insert(
                    "",
                    tk.END,
                    text=f"[{i_label}] {c_label}",
                    values=("CO", len(c_dr_uids)),
                    open=False,
                    tags=("co",),
                )
                self._tree_node_scopes[co_node] = (
                    f"[CO {c_uid}] {c_label}",
                    c_dr_uids,
                )
            return

        if level == "dr":
            # Solo DR: filas planas de datasets, etiquetados con su IN y CO.
            for d in drs:
                d_uid = d.get("uid", "")
                d_label = d.get("label", d_uid)
                i_uid = d.get("institution_uid", "")
                i_label = next(
                    (
                        i.get("label", i_uid)
                        for i in insts
                        if i.get("uid", "") == i_uid
                    ),
                    i_uid,
                )
                co_uid = d.get("collection_uid") or ""
                co_label = next(
                    (
                        c.get("label", co_uid)
                        for c in cos
                        if c.get("uid", "") == co_uid
                    ),
                    co_uid,
                )
                prefix = f"[{i_label}]"
                if co_label:
                    prefix += f" [{co_label}]"
                dr_node = self.scope_tree.insert(
                    "",
                    tk.END,
                    text=f"{prefix} {d_label}",
                    values=("DR", 1),
                    open=False,
                    tags=("dr",),
                )
                self._tree_node_scopes[dr_node] = (
                    f"[DR {d_uid}] {d_label}",
                    {d_uid},
                )
            return

        # Nivel "all": jerarquía completa IN -> CO -> DR.
        for inst in insts:
            i_uid = inst.get("uid", "")
            i_label = inst.get("label", i_uid)
            i_cos = co_by_in.get(i_uid, [])
            i_direct_drs = dr_by_in_co.get((i_uid, None), [])
            i_all_dr_uids = {
                d["uid"]
                for c in i_cos
                for d in dr_by_in_co.get((i_uid, c.get("uid", "")), [])
            } | {d["uid"] for d in i_direct_drs}

            in_node = self.scope_tree.insert(
                "",
                tk.END,
                text=i_label,
                values=("IN", len(i_all_dr_uids)),
                open=False,
                tags=("in",),
            )
            self._tree_node_scopes[in_node] = (
                f"[IN {i_uid}] {i_label}",
                i_all_dr_uids,
            )

            for co in i_cos:
                c_uid = co.get("uid", "")
                c_label = co.get("label", c_uid)
                c_drs = dr_by_in_co.get((i_uid, c_uid), [])
                c_dr_uids = {d["uid"] for d in c_drs}

                co_node = self.scope_tree.insert(
                    in_node,
                    tk.END,
                    text=c_label,
                    values=("CO", len(c_dr_uids)),
                    open=False,
                    tags=("co",),
                )
                self._tree_node_scopes[co_node] = (
                    f"[CO {c_uid}] {c_label}",
                    c_dr_uids,
                )

                for dr in c_drs:
                    d_uid = dr.get("uid", "")
                    d_label = dr.get("label", d_uid)
                    dr_node = self.scope_tree.insert(
                        co_node,
                        tk.END,
                        text=d_label,
                        values=("DR", 1),
                        open=False,
                        tags=("dr",),
                    )
                    self._tree_node_scopes[dr_node] = (
                        f"[DR {d_uid}] {d_label}",
                        {d_uid},
                    )

            for dr in i_direct_drs:
                d_uid = dr.get("uid", "")
                d_label = dr.get("label", d_uid)
                dr_node = self.scope_tree.insert(
                    in_node,
                    tk.END,
                    text=d_label,
                    values=("DR", 1),
                    open=False,
                    tags=("dr",),
                )
                self._tree_node_scopes[dr_node] = (
                    f"[DR {d_uid}] {d_label}",
                    {d_uid},
                )

    def _on_tree_select(self, _: Any) -> None:
        sel = self.scope_tree.selection()
        if not sel:
            return
        node_id = sel[0]
        if node_id in self._tree_node_scopes:
            lbl, uids = self._tree_node_scopes[node_id]
            self.update_scope(lbl, uids)

    def reload_scopes(self) -> None:
        """Recarga el árbol desplegable y los combos de IN, CO y DR."""
        snap = self.snapshot_getter() or {}
        insts = snap.get("institutions", [])
        cos = snap.get("collections", [])
        drs = snap.get("datasets", [])

        self._populate_scope_tree()

        self._in_display_to_uid = {"Todas": ""}
        in_values = ["Todas"]
        for i in insts:
            disp = f"[{i['uid']}] {i['label']}"
            self._in_display_to_uid[disp] = i["uid"]
            in_values.append(disp)
        self.in_combo["values"] = in_values
        if self.in_var.get() not in self._in_display_to_uid:
            self.in_var.set("Todas")

        self._populate_co_and_dr_combos(
            inst_uid=self._in_display_to_uid.get(self.in_var.get(), ""),
            co_uid="",
            cos=cos,
            drs=drs,
        )

    def _populate_co_and_dr_combos(
        self,
        inst_uid: str,
        co_uid: str,
        cos: list[dict[str, Any]],
        drs: list[dict[str, Any]],
    ) -> None:
        filtered_cos = [
            c for c in cos if not inst_uid or c.get("institution_uid") == inst_uid
        ]
        self._co_display_to_uid = {"Todas": ""}
        co_values = ["Todas"]
        for c in filtered_cos:
            disp = f"[{c['uid']}] {c['label']}"
            self._co_display_to_uid[disp] = c["uid"]
            co_values.append(disp)
        self.co_combo["values"] = co_values
        self.co_var.set("Todas")

        filtered_drs = [
            d
            for d in drs
            if (not inst_uid or d.get("institution_uid") == inst_uid)
            and (not co_uid or d.get("collection_uid") == co_uid)
        ]
        self._dr_display_to_uid = {"Todos": ""}
        dr_values = ["Todos"]
        for d in filtered_drs:
            disp = f"[{d['uid']}] {d['label']}"
            self._dr_display_to_uid[disp] = d["uid"]
            dr_values.append(disp)
        self.dr_combo["values"] = dr_values
        self.dr_var.set("Todos")

    def _on_in_selected(self, _: Any) -> None:
        snap = self.snapshot_getter() or {}
        cos = snap.get("collections", [])
        drs = snap.get("datasets", [])
        in_disp = self.in_var.get()
        in_uid = self._in_display_to_uid.get(in_disp, "")

        self._populate_co_and_dr_combos(in_uid=in_uid, co_uid="", cos=cos, drs=drs)

        if not in_uid:
            self.show_total_global()
            return

        dr_uids = {d["uid"] for d in drs if d.get("institution_uid") == in_uid}
        self.update_scope(f"[IN {in_uid}] {in_disp}", dr_uids)

    def _on_co_selected(self, _: Any) -> None:
        snap = self.snapshot_getter() or {}
        drs = snap.get("datasets", [])
        in_uid = self._in_display_to_uid.get(self.in_var.get(), "")
        co_disp = self.co_var.get()
        co_uid = self._co_display_to_uid.get(co_disp, "")

        filtered_drs = [
            d
            for d in drs
            if (not in_uid or d.get("institution_uid") == in_uid)
            and (not co_uid or d.get("collection_uid") == co_uid)
        ]
        self._dr_display_to_uid = {"Todos": ""}
        dr_values = ["Todos"]
        for d in filtered_drs:
            disp = f"[{d['uid']}] {d['label']}"
            self._dr_display_to_uid[disp] = d["uid"]
            dr_values.append(disp)
        self.dr_combo["values"] = dr_values
        self.dr_var.set("Todos")

        if not co_uid:
            if in_uid:
                uids_in = {
                    d["uid"] for d in drs if d.get("institution_uid") == in_uid
                }
                self.update_scope(f"[IN {in_uid}] {self.in_var.get()}", uids_in)
            else:
                self.show_total_global()
            return

        uids_co = {d["uid"] for d in filtered_drs}
        self.update_scope(f"[CO {co_uid}] {co_disp}", uids_co)

    def _on_dr_selected(self, _: Any) -> None:
        snap = self.snapshot_getter() or {}
        drs = snap.get("datasets", [])
        in_uid = self._in_display_to_uid.get(self.in_var.get(), "")
        co_uid = self._co_display_to_uid.get(self.co_var.get(), "")
        dr_disp = self.dr_var.get()
        dr_uid = self._dr_display_to_uid.get(dr_disp, "")

        if not dr_uid:
            if co_uid:
                uids_co = {
                    d["uid"]
                    for d in drs
                    if (not in_uid or d.get("institution_uid") == in_uid)
                    and d.get("collection_uid") == co_uid
                }
                self.update_scope(f"[CO {co_uid}] {self.co_var.get()}", uids_co)
            elif in_uid:
                uids_in = {
                    d["uid"] for d in drs if d.get("institution_uid") == in_uid
                }
                self.update_scope(f"[IN {in_uid}] {self.in_var.get()}", uids_in)
            else:
                self.show_total_global()
            return

        self.update_scope(f"[DR {dr_uid}] {dr_disp}", {dr_uid})

    # ----- Rango temporal -----

    def _reset_years(self) -> None:
        self.year_from_var.set("")
        self.year_to_var.set("")
        self._recompute()
        self._redraw()

    def _apply_year_filter(self) -> None:
        yf = self.year_from_var.get().strip()
        yt = self.year_to_var.get().strip()
        if not yf.isdigit():
            yf = ""
        if not yt.isdigit():
            yt = ""
        if yf and yt and int(yf) > int(yt):
            yt = yf
        if self.year_from_var.get() != yf:
            self.year_from_var.set(yf)
        if self.year_to_var.get() != yt:
            self.year_to_var.set(yt)
        self._recompute()
        self._redraw()

    # ----- Distribución de gráficas visibles -----

    def _relayout(self) -> None:
        visible = [
            k for k in ("pub", "cit", "dl", "rec") if self._chart_vars[k].get()
        ]
        if not visible:
            self._chart_vars["pub"].set(True)
            visible = ["pub"]

        n = len(visible)
        if n == 1:
            specs = [(0, 0, 1, 1)]
        elif n == 2:
            specs = [(0, 0, 1, 1), (0, 1, 1, 1)]
        elif n == 3:
            specs = [(0, 0, 1, 1), (0, 1, 1, 1), (1, 0, 1, 2)]
        else:
            specs = [(0, 0, 1, 1), (0, 1, 1, 1), (1, 0, 1, 1), (1, 1, 1, 1)]

        positions = dict(zip(visible, specs))

        self._grid.rowconfigure(0, weight=1)
        self._grid.rowconfigure(1, weight=1 if n >= 3 else 0)
        self._grid.columnconfigure(0, weight=1)
        self._grid.columnconfigure(1, weight=1 if n >= 2 else 0)

        for key, (r, c, rs, cs) in positions.items():
            self._chart_cards[key].grid(
                row=r,
                column=c,
                rowspan=rs,
                columnspan=cs,
                sticky="nsew",
                padx=5,
                pady=4,
            )
        for key, card in self._chart_cards.items():
            if key not in positions:
                card.grid_remove()
        self.after_idle(self._redraw)

    # ----- Series anuales -----

    def show_total_global(self) -> None:
        snap = self.snapshot_getter() or {}
        all_uids = {d["uid"] for d in snap.get("datasets", [])}
        self.in_var.set("Todas")
        self.co_var.set("Todas")
        self.dr_var.set("Todos")
        self.update_scope(f"Total Global ({len(all_uids)} DR)", all_uids)
        if callable(self.on_back_to_tree):
            self.on_back_to_tree()

    def update_scope(self, label: str, dr_uids: set[str]) -> None:
        self._scope_label = label
        self._dr_uids = set(dr_uids)
        self.scope_var.set(f"Ámbito visualizado: {label}")
        self._recompute()
        self._redraw()

    def _recompute(self) -> None:
        snap = self.snapshot_getter() or {}
        stats_map = snap.get("stats_by_uid", {})
        # Registros actuales de cada DR (faceta del recolector), usados para
        # las series de registros por publicación/actualización. NOTA: GBIF.org
        # no publica el histórico de registros por versión, así que es el
        # recuento actual del recurso (aproximación), no el de cada versión.
        records_map: dict[str, int] = {
            d.get("uid", ""): safe_int(d.get("records"))
            for d in snap.get("datasets", [])
        }

        pub_rec_m: dict[int, int] = {}   # registros incorporados con la publicación
        upd_rec_m: dict[int, int] = {}   # registros implicados en actualizaciones
        pub_cnt_m: dict[int, int] = {}   # nº de datasets publicados
        upd_cnt_m: dict[int, int] = {}   # nº de actualizaciones
        dl_m: dict[int, int] = {}        # eventos de descarga
        rec_m: dict[int, int] = {}       # registros descargados
        cit_m: dict[int, int] = {}       # citas

        for uid in self._dr_uids:
            st = stats_map.get(uid)
            if not isinstance(st, dict):
                continue
            dr_records = records_map.get(uid, 0)

            ann = st.get("annual")
            ann = ann if isinstance(ann, dict) else {}

            # FIX: «annual» y los mapas «*_by_year» contienen LAS MISMAS
            # cifras (lo confirma el snapshot). Sumar ambas duplicaba las
            # descargas, los registros descargados y las citas. Se usa
            # «annual» si existe y, solo si está vacío, los mapas.
            if ann:
                for y_raw, row in ann.items():
                    yr = _extract_year_int(y_raw)
                    if yr is None or not isinstance(row, dict):
                        continue
                    # Un evento con año futuro es un error de resolución de
                    # fecha: se reasigna al año en curso.
                    now_y = datetime.now(timezone.utc).year
                    if yr > now_y:
                        yr = now_y
                    cit_m[yr] = cit_m.get(yr, 0) + safe_int(row.get("citations"))
                    dl_m[yr] = dl_m.get(yr, 0) + safe_int(row.get("downloads"))
                    rec_m[yr] = rec_m.get(yr, 0) + safe_int(
                        row.get("downloaded_records")
                    )
            else:
                for k, v in (st.get("downloads_by_year") or {}).items():
                    yr = _extract_year_int(k)
                    if yr is not None:
                        dl_m[yr] = dl_m.get(yr, 0) + safe_int(v)
                for k, v in (st.get("downloaded_records_by_year") or {}).items():
                    yr = _extract_year_int(k)
                    if yr is not None:
                        rec_m[yr] = rec_m.get(yr, 0) + safe_int(v)
                for k, v in (st.get("citations_by_year") or {}).items():
                    yr = _extract_year_int(k)
                    if yr is not None:
                        cit_m[yr] = cit_m.get(yr, 0) + safe_int(v)

            # Publicación: solo el año de la PRIMERA publicación (uuid nuevo).
            activity: set[int] = set()
            for k in (
                list(ann)
                + list(st.get("downloads_by_year") or {})
                + list(st.get("downloaded_records_by_year") or {})
                + list(st.get("citations_by_year") or {})
            ):
                yr = _extract_year_int(k)
                if yr is not None:
                    activity.add(yr)

            first_pub = _extract_year_int(st.get("pub_year"))
            if first_pub is None and activity:
                first_pub = min(activity)
            if first_pub is not None:
                pub_cnt_m[first_pub] = pub_cnt_m.get(first_pub, 0) + 1
                pub_rec_m[first_pub] = pub_rec_m.get(first_pub, 0) + dr_records

            # Actualizaciones del mismo dataset (uuid constante): cuentan
            # eventos de actualización; los registros implicados se contabilizan
            # UNA vez por año (una actualización reemplaza registros, no añade).
            updates_map = st.get("updates_by_year") or {}
            n_updates_any = 0
            for k, v in updates_map.items():
                yr = _extract_year_int(k)
                cnt = safe_int(v)
                if yr is None or cnt <= 0:
                    continue
                n_updates_any += cnt
                upd_cnt_m[yr] = upd_cnt_m.get(yr, 0) + cnt
            for yr in updates_map:
                yri = _extract_year_int(yr)
                if yri is not None and yri in upd_cnt_m:
                    upd_rec_m[yri] = upd_rec_m.get(yri, 0) + dr_records

        years_all = (
            set(pub_rec_m) | set(upd_rec_m) | set(pub_cnt_m) | set(upd_cnt_m)
            | set(dl_m) | set(rec_m) | set(cit_m)
        )
        if not years_all:
            self._yearly_rows = []
            self.year_from_combo["values"] = []
            self.year_to_combo["values"] = []
            self.tree.delete(*self.tree.get_children())
            return

        sorted_years = [str(y) for y in range(min(years_all), max(years_all) + 1)]
        self.year_from_combo["values"] = sorted_years
        self.year_to_combo["values"] = sorted_years

        yf_raw = self.year_from_var.get().strip()
        yt_raw = self.year_to_var.get().strip()
        yr_start = int(yf_raw) if yf_raw.isdigit() else min(years_all)
        yr_end = int(yt_raw) if yt_raw.isdigit() else max(years_all)
        if yr_start > yr_end:
            yr_start, yr_end = yr_end, yr_start

        rows: list[dict[str, float]] = []
        for yr in range(min(years_all), max(years_all) + 1):
            if not (yr_start <= yr <= yr_end):
                continue
            dl_ev = dl_m.get(yr, 0)
            dl_rec = rec_m.get(yr, 0)
            rows.append(
                {
                    "year": yr,
                    "pub_rec": pub_rec_m.get(yr, 0),
                    "upd_rec": upd_rec_m.get(yr, 0),
                    "pub_n": pub_cnt_m.get(yr, 0),
                    "upd_n": upd_cnt_m.get(yr, 0),
                    "cit": cit_m.get(yr, 0),
                    "dl": dl_ev,
                    "rec_dl": dl_rec,
                    "avg": (dl_rec / dl_ev) if dl_ev else 0,
                }
            )
        self._yearly_rows = rows
        self.tree.delete(*self.tree.get_children())
        for r in reversed(rows):
            self.tree.insert(
                "",
                tk.END,
                values=(
                    r["year"],
                    f"{int(r['pub_rec']):,}",
                    f"{int(r['upd_rec']):,}",
                    f"{int(r['pub_n']):,}",
                    f"{int(r['upd_n']):,}",
                    f"{int(r['cit']):,}",
                    f"{int(r['dl']):,}",
                    f"{int(r['rec_dl']):,}",
                    f"{r['avg']:,.1f}",
                ),
            )
        if rows:
            tot_dl = sum(int(x["dl"]) for x in rows)
            tot_rec = sum(int(x["rec_dl"]) for x in rows)
            self.tree.insert(
                "",
                tk.END,
                values=(
                    "TOTAL",
                    f"{sum(int(x['pub_rec']) for x in rows):,}",
                    f"{sum(int(x['upd_rec']) for x in rows):,}",
                    f"{sum(int(x['pub_n']) for x in rows):,}",
                    f"{sum(int(x['upd_n']) for x in rows):,}",
                    f"{sum(int(x['cit']) for x in rows):,}",
                    f"{tot_dl:,}",
                    f"{tot_rec:,}",
                    f"{(tot_rec / tot_dl):,.1f}" if tot_dl else "0,0",
                ),
                tags=("total",),
            )

    # ----- Dibujo -----

    def _redraw(self) -> None:
        cfg = {
            # (clave datos, color barras, clave extra, color extra, acumulativas)
            # acumulativas: None | "main" (una línea gris) | "dual" (dos líneas,
            # con los mismos colores que las barras).
            "pub": ("pub_rec", "#145A32", "upd_rec", "#1F618D", "dual"),
            "cit": ("cit", "#7D3C98", None, None, "main"),
            "dl": ("rec_dl", "#1B4F72", None, None, "main"),
            "rec": ("dl", "#2874A6", None, None, None),
        }
        for key, canvas in self._chart_canvases.items():
            if self._chart_vars[key].get():
                k, bc, ek, ec, cum = cfg[key]
                self._draw_single(canvas, k, bc, ek, ec, cum)

    def _draw_single(
        self,
        canvas: tk.Canvas,
        key: str,
        bar_color: str,
        extra_key: str | None = None,
        extra_color: str | None = None,
        cum_mode: str | None = None,
    ) -> None:
        canvas.delete("all")
        w = max(canvas.winfo_width(), 280)
        h = max(canvas.winfo_height(), 160)
        if not self._yearly_rows:
            canvas.create_text(
                w // 2, h // 2, text="Sin datos anuales", fill="#666666"
            )
            return

        pl, pr, pt, pb = 68, (96 if cum_mode in ("main", "dual") else 16), 24, 28
        pw = max(w - pl - pr, 60)
        ph = max(h - pt - pb, 50)
        vals = [float(r[key]) for r in self._yearly_rows]
        evals = [float(r[extra_key]) for r in self._yearly_rows] if extra_key else []
        max_v = max([*vals, *evals, 1.0])

        for i in range(5):
            frac = i / 4.0
            y = pt + ph - frac * ph
            canvas.create_line(pl, y, w - pr, y, fill="#ECEFF1")
            canvas.create_text(
                pl - 6,
                y,
                text=f"{int(round(max_v * frac)):,}",
                anchor=tk.E,
                font=("Segoe UI", 8),
                fill="#555555",
            )

        n = len(self._yearly_rows)
        slot = pw / max(n, 1)
        grouped = extra_key is not None
        bw = max(min(slot * (0.65 / (2 if grouped else 1)), 26), 3)
        step_x = max(1, n // 8)

        for idx, r in enumerate(self._yearly_rows):
            cx = pl + (idx + 0.5) * slot
            v = float(r[key])
            if grouped:
                # Barras agrupadas: registros de publicación (verde) a la
                # izquierda y de actualización (azul) a la derecha.
                if v > 0:
                    bh = (v / max_v) * ph
                    canvas.create_rectangle(
                        cx - bw - 1,
                        pt + ph - bh,
                        cx - 1,
                        pt + ph,
                        fill=bar_color,
                        outline="",
                    )
                ev = float(r[extra_key])
                if ev > 0:
                    eh = (ev / max_v) * ph
                    canvas.create_rectangle(
                        cx + 1,
                        pt + ph - eh,
                        cx + bw + 1,
                        pt + ph,
                        fill=extra_color or "#1F618D",
                        outline="",
                    )
            else:
                if v > 0:
                    bh = (v / max_v) * ph
                    canvas.create_rectangle(
                        cx - bw / 2,
                        pt + ph - bh,
                        cx + bw / 2,
                        pt + ph,
                        fill=bar_color,
                        outline="",
                    )
                    # Etiqueta de valor sobre la barra (solo si hay pocos
                    # años y no es una serie agrupada, para no saturar).
                    if n <= 40:
                        txt = f"{int(v):,}".replace(",", ".")
                        canvas.create_text(
                            cx,
                            max(pt + ph - bh - 7, 8),
                            text=txt,
                            font=("Segoe UI", 7),
                            fill="#333333",
                        )
            if idx % step_x == 0 or idx == n - 1:
                canvas.create_text(
                    cx,
                    pt + ph + 12,
                    text=str(r["year"]),
                    font=("Segoe UI", 8),
                    fill="#333333",
                )

        # Líneas acumulativas, con su propia escala (eje derecho) para que
        # puedan superar el máximo anual.
        if cum_mode in ("main", "dual"):
            if cum_mode == "main":
                series: list[tuple[str, str]] = [(key, "#111111")]
            else:  # dual: acumuladas con el color de cada serie de barras
                series = [
                    (key, bar_color),
                    (extra_key or key, extra_color or "#1F618D"),
                ]
            cum_series: list[tuple[str, list[float]]] = []
            for skey, scol in series:
                vals_s: list[float] = []
                run = 0.0
                for r in self._yearly_rows:
                    run += float(r[skey])
                    vals_s.append(run)
                cum_series.append((scol, vals_s))
            lmax = max(
                (vals_s[-1] for _, vals_s in cum_series), default=0.0
            )
            lmax = max(lmax, 1.0)
            # Etiquetas del eje derecho (escala acumulada).
            for i in range(5):
                frac = i / 4.0
                y = pt + ph - frac * ph
                canvas.create_text(
                    w - pr + 6,
                    y,
                    text=f"{int(round(lmax * frac)):,}",
                    anchor=tk.W,
                    font=("Segoe UI", 8),
                    fill="#999999",
                )
            for scol, vals_s in cum_series:
                cpts = [
                    (pl + (idx + 0.5) * slot, pt + ph - (a / lmax) * ph)
                    for idx, a in enumerate(vals_s)
                ]
                if len(cpts) >= 2:
                    coords = [c for p in cpts for c in p]
                    canvas.create_line(
                        *coords, fill=scol, width=2, dash=(4, 3)
                    )

        # Leyenda.
        if extra_key or cum_mode in ("main", "dual"):
            x = w - 250
            if extra_key:
                canvas.create_rectangle(
                    x, 8, x + 12, 18, fill=bar_color, outline=""
                )
                canvas.create_text(
                    x + 18, 13, anchor=tk.W,
                    text="Publicación", font=("Segoe UI", 7), fill="#333333",
                )
                x = w - 150
                canvas.create_rectangle(
                    x, 8, x + 12, 18, fill=extra_color or "#1F618D", outline=""
                )
                canvas.create_text(
                    x + 18, 13, anchor=tk.W,
                    text="Actualización", font=("Segoe UI", 7), fill="#333333",
                )
            if cum_mode == "dual":
                # Muestras de línea acumulativa con el color de cada serie.
                canvas.create_line(
                    x + 12, 26, x + 24, 26,
                    fill=bar_color, width=2, dash=(4, 3),
                )
                canvas.create_text(
                    x + 30, 26, anchor=tk.W,
                    text="Publicación (acum.)",
                    font=("Segoe UI", 7), fill="#333333",
                )
                canvas.create_line(
                    x + 12, 38, x + 24, 38,
                    fill=extra_color or "#1F618D", width=2, dash=(4, 3),
                )
                canvas.create_text(
                    x + 30, 38, anchor=tk.W,
                    text="Actualización (acum.)",
                    font=("Segoe UI", 7), fill="#333333",
                )
            elif cum_mode == "main":
                canvas.create_text(
                    w - pr, 8, anchor=tk.NE,
                    text="· · · acumulado", font=("Segoe UI", 7),
                    fill="#555555",
                )

    def _export_csv(self) -> None:
        if not self._yearly_rows:
            messagebox.showinfo(
                "Sin datos", "No hay serie anual que exportar.", parent=self
            )
            return
        path = filedialog.asksaveasfilename(
            parent=self,
            defaultextension=".csv",
            filetypes=[("CSV", "*.csv")],
            initialfile="serie_anual_gbif_es.csv",
        )
        if not path:
            return
        with open(path, "w", newline="", encoding="utf-8-sig") as f:
            w = csv.writer(f, delimiter=";")
            w.writerow(
                [
                    "ambito",
                    "year",
                    "registros_publicados",
                    "registros_actualizados",
                    "datasets_publicados",
                    "actualizaciones",
                    "citas",
                    "eventos_descarga",
                    "registros_descargados",
                    "media_reg_por_descarga",
                ]
            )
            for r in self._yearly_rows:
                w.writerow(
                    [
                        self._scope_label,
                        r["year"],
                        int(r["pub_rec"]),
                        int(r["upd_rec"]),
                        int(r["pub_n"]),
                        int(r["upd_n"]),
                        int(r["cit"]),
                        int(r["dl"]),
                        int(r["rec_dl"]),
                        f"{r['avg']:.1f}".replace(".", ","),
                    ]
                )
        messagebox.showinfo(
            "Exportado", f"Archivo guardado en:\n{path}", parent=self
        )