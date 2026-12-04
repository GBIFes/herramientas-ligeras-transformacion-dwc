"""Ventana secundaria de evolución anual, árbol desplegable por ámbito y filtros."""

from __future__ import annotations

import csv
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
from typing import Any


class TemporalChartsWindow(tk.Toplevel):
    """Ventana de series anuales con árbol IN -> CO -> DR, filtros y exportación."""

    def __init__(self, master: tk.Misc, snapshot_getter: Any) -> None:
        super().__init__(master)
        self.snapshot_getter = snapshot_getter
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

        tree_btns = ttk.Frame(left_panel)
        tree_btns.pack(fill=tk.X, pady=(0, 4))
        ttk.Button(
            tree_btns, text="Expandir todo", command=self._expand_all
        ).pack(side=tk.LEFT, padx=(0, 4))
        ttk.Button(
            tree_btns, text="Colapsar todo", command=self._collapse_all
        ).pack(side=tk.LEFT, padx=(0, 4))
        ttk.Button(
            tree_btns, text="Solo IN", command=self._show_only_institutions
        ).pack(side=tk.LEFT)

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
            ("pub", "1. Datasets publicados por año", "Publicados"),
            ("cit", "2. Citas científicas por año", "Citas"),
            ("dl", "3. Eventos de descarga por año", "Descargas"),
            ("rec", "4. Registros descargados por año", "Reg. bajados"),
        )
        for key, title, short in specs:
            var = tk.BooleanVar(value=True)
            var.trace_add("write", lambda *_: self._relayout())
            self._chart_vars[key] = var
            ttk.Checkbutton(row2, text=short, variable=var).pack(
                side=tk.LEFT, padx=(0, 8)
            )
            card = ttk.LabelFrame(grid, text=title, padding=(6, 4))
            canvas = tk.Canvas(card, bg="#FFFFFF", highlightthickness=0)
            canvas.pack(fill=tk.BOTH, expand=True)
            self._chart_cards[key] = card
            self._chart_canvases[key] = canvas

        tbl_frame = ttk.LabelFrame(self, text="Detalle anual", padding=(8, 4))
        tbl_frame.pack(fill=tk.X, padx=10, pady=(0, 8))

        cols = ("year", "pub", "cum", "cit", "dl", "rec")
        self.tree = ttk.Treeview(tbl_frame, columns=cols, show="headings", height=6)
        headers = {
            "year": ("Año", tk.CENTER, 90),
            "pub": ("Datasets nuevos", tk.E, 140),
            "cum": ("Datasets acum.", tk.E, 140),
            "cit": ("Citas cient.", tk.E, 130),
            "dl": ("Eventos descarga", tk.E, 150),
            "rec": ("Reg. descargados", tk.E, 170),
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

    def _set_tree_open_recursive(self, item_id: str, is_open: bool) -> None:
        self.scope_tree.item(item_id, open=is_open)
        for child in self.scope_tree.get_children(item_id):
            self._set_tree_open_recursive(child, is_open)

    def _expand_all(self) -> None:
        for item in self.scope_tree.get_children(""):
            self._set_tree_open_recursive(item, True)

    def _collapse_all(self) -> None:
        for item in self.scope_tree.get_children(""):
            self._set_tree_open_recursive(item, False)

    def _show_only_institutions(self) -> None:
        for in_item in self.scope_tree.get_children(""):
            self.scope_tree.item(in_item, open=False)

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

    def _reset_years(self) -> None:
        self.year_from_var.set("")
        self.year_to_var.set("")
        self._recompute()
        self._redraw()

    def _apply_year_filter(self) -> None:
        yf = self.year_from_var.get().strip()
        yt = self.year_to_var.get().strip()
        if yf and yt and int(yf) > int(yt):
            self.year_to_var.set(yf)
        self._recompute()
        self._redraw()

    def _relayout(self) -> None:
        visible = [
            k for k in ("pub", "cit", "dl", "rec") if self._chart_vars[k].get()
        ]
        if not visible:
            self._chart_vars["pub"].set(True)
            return
        positions = {
            1: {visible[0]: (0, 0, 1, 1)},
            2: {visible[0]: (0, 0, 1, 1), visible[1]: (0, 1, 1, 1)},
            3: {
                visible[0]: (0, 0, 1, 1),
                visible[1]: (0, 1, 1, 1),
                visible[2]: (1, 0, 1, 2),
            },
            4: {
                visible[0]: (0, 0, 1, 1),
                visible[1]: (0, 1, 1, 1),
                visible[2]: (1, 0, 1, 1),
                visible[3]: (1, 1, 1, 1),
            },
        }[len(visible)]

        self._grid.rowconfigure(0, weight=1)
        self._grid.rowconfigure(1, weight=1 if len(visible) >= 3 else 0)
        self._grid.columnconfigure(0, weight=1)
        self._grid.columnconfigure(1, weight=1 if len(visible) >= 2 else 0)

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

    def show_total_global(self) -> None:
        snap = self.snapshot_getter() or {}
        all_uids = {d["uid"] for d in snap.get("datasets", [])}
        self.in_var.set("Todas")
        self.co_var.set("Todas")
        self.dr_var.set("Todos")
        self.update_scope(f"Total Global ({len(all_uids)} DR)", all_uids)

    def update_scope(self, label: str, dr_uids: set[str]) -> None:
        self._scope_label = label
        self._dr_uids = set(dr_uids)
        self.scope_var.set(f"Ámbito visualizado: {label}")
        self._recompute()
        self._redraw()

    def _recompute(self) -> None:
        snap = self.snapshot_getter() or {}
        stats_map = snap.get("stats_by_uid", {})

        pub_m: dict[int, int] = {}
        dl_m: dict[int, int] = {}
        rec_m: dict[int, int] = {}
        cit_m: dict[int, int] = {}

        for uid in self._dr_uids:
            st = stats_map.get(uid)
            if not isinstance(st, dict):
                continue
            py = st.get("pub_year")
            if isinstance(py, int):
                pub_m[py] = pub_m.get(py, 0) + 1
            for k, v in (st.get("downloads_by_year") or {}).items():
                dl_m[int(k)] = dl_m.get(int(k), 0) + int(v or 0)
            for k, v in (st.get("downloaded_records_by_year") or {}).items():
                rec_m[int(k)] = rec_m.get(int(k), 0) + int(v or 0)
            for k, v in (st.get("citations_by_year") or {}).items():
                cit_m[int(k)] = cit_m.get(int(k), 0) + int(v or 0)

        years_all = set(pub_m) | set(dl_m) | set(rec_m) | set(cit_m)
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

        rows: list[dict[str, int]] = []
        cum = 0
        for yr in range(min(years_all), max(years_all) + 1):
            p = pub_m.get(yr, 0)
            cum += p
            if yr_start <= yr <= yr_end:
                rows.append(
                    {
                        "year": yr,
                        "pub": p,
                        "cum": cum,
                        "cit": cit_m.get(yr, 0),
                        "dl": dl_m.get(yr, 0),
                        "rec": rec_m.get(yr, 0),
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
                    f"{r['pub']:,}",
                    f"{r['cum']:,}",
                    f"{r['cit']:,}",
                    f"{r['dl']:,}",
                    f"{r['rec']:,}",
                ),
            )
        self.tree.insert(
            "",
            tk.END,
            values=(
                "TOTAL",
                f"{sum(x['pub'] for x in rows):,}",
                f"{rows[-1]['cum'] if rows else 0:,}",
                f"{sum(x['cit'] for x in rows):,}",
                f"{sum(x['dl'] for x in rows):,}",
                f"{sum(x['rec'] for x in rows):,}",
            ),
            tags=("total",),
        )

    def _redraw(self) -> None:
        cfg = {
            "pub": ("pub", "cum", "#145A32", "#111111"),
            "cit": ("cit", None, "#7D3C98", None),
            "dl": ("dl", None, "#1B4F72", None),
            "rec": ("rec", None, "#2874A6", None),
        }
        for key, canvas in self._chart_canvases.items():
            if self._chart_vars[key].get():
                k, lk, bc, lc = cfg[key]
                self._draw_single(canvas, k, lk, bc, lc)

    def _draw_single(
        self,
        canvas: tk.Canvas,
        key: str,
        line_key: str | None,
        bar_color: str,
        line_color: str | None,
    ) -> None:
        canvas.delete("all")
        w = max(canvas.winfo_width(), 280)
        h = max(canvas.winfo_height(), 160)
        if not self._yearly_rows:
            canvas.create_text(w // 2, h // 2, text="Sin datos anuales", fill="#666666")
            return

        pl, pr, pt, pb = 68, 16, 24, 28
        pw = max(w - pl - pr, 60)
        ph = max(h - pt - pb, 50)
        vals = [r[key] for r in self._yearly_rows]
        lvals = [r[line_key] for r in self._yearly_rows] if line_key else []
        max_v = max([*vals, *lvals, 1])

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
        bw = max(min(slot * 0.65, 26), 3)
        step_x = max(1, n // 8)
        pts: list[tuple[float, float]] = []

        for idx, r in enumerate(self._yearly_rows):
            cx = pl + (idx + 0.5) * slot
            v = r[key]
            bh = (v / max_v) * ph
            if v > 0:
                canvas.create_rectangle(
                    cx - bw / 2,
                    pt + ph - bh,
                    cx + bw / 2,
                    pt + ph,
                    fill=bar_color,
                    outline="",
                )
            if line_key is not None:
                pts.append((cx, pt + ph - (r[line_key] / max_v) * ph))
            if idx % step_x == 0 or idx == n - 1:
                canvas.create_text(
                    cx,
                    pt + ph + 12,
                    text=str(r["year"]),
                    font=("Segoe UI", 8),
                    fill="#333333",
                )

        if len(pts) >= 2 and line_color:
            coords = [c for p in pts for c in p]
            canvas.create_line(*coords, fill=line_color, width=2)

    def _export_csv(self) -> None:
        if not self._yearly_rows:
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
                    "datasets_publicados",
                    "datasets_acumulados",
                    "citas",
                    "descargas",
                    "registros_descargados",
                ]
            )
            for r in self._yearly_rows:
                w.writerow(
                    [
                        self._scope_label,
                        r["year"],
                        r["pub"],
                        r["cum"],
                        r["cit"],
                        r["dl"],
                        r["rec"],
                    ]
                )
        messagebox.showinfo("Exportado", f"Archivo guardado en:\n{path}", parent=self)
