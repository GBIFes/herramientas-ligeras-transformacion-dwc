"""Visor Tkinter con árbol IN -> CO -> DR, filtros en vista y series anuales.

Revisado:
- Import corregido: usa `charts_windows` (nombre real del módulo de gráficas);
  antes importaba `charts_window` y fallaba al arrancar si solo existía charts_windows.py.
- `fq` admite ahora VARIOS filtros separados por espacios respetando comillas
  (p. ej. country:"Spain" kingdom:Plantae); antes solo enviaba el primero.
- Filtros de vista (texto y mín. registros) con retraso de 300 ms para no
  reconstruir el árbol en cada tecla.
- Selección de fila sincronizada con la ventana de gráficas; «Total Global»
  en las gráficas deselecciona el árbol.
"""

from __future__ import annotations

from pathlib import Path
import queue
import re as _re
import sys
import threading
import time
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
from typing import Any

_HERE = str(Path(__file__).resolve().parent)
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

try:
    from charts_windows import TemporalChartsWindow  # noqa: E402
except ImportError as exc:  # pragma: no cover
    raise SystemExit(
        f"No se encontró charts_windows.py junto a visor_gbif_es.py ({exc})."
    )
from progress_popup import ProgressPopup  # noqa: E402
from recolector_gbif_es import collect_snapshot, export_csv  # noqa: E402
from welcome_window import WelcomeWindow  # noqa: E402

ALL_IN = "(Todas las IN)"
ALL_CO = "(Todas las CO)"
ALL_DR = "(Todos los DR)"
ALL_STATUS = "(Todos los estados)"


def _safe_int(val: Any) -> int:
    if val is None or val == "":
        return 0
    try:
        return int(float(val))
    except (TypeError, ValueError):
        return 0


def _split_fqs(raw: str) -> list[str]:
    """Divide varios fq separados por espacios respetando comillas."""
    raw = raw.strip()
    if not raw:
        return []
    return [m.group(0) for m in _re.finditer(r'\S+"[^"]*"|\S+', raw)]


class VisorGbifEsApp(tk.Tk):
    """Ventana principal atomizada con árbol IN -> CO -> DR, filtros y gráficas."""

    def __init__(
        self,
        snapshot_path: Path = Path("gbif_es_snapshot.json"),
        initial_snapshot: dict[str, Any] | None = None,
        auto_refresh: bool = False,
        initial_query: str = "kingdom:Plantae",
        initial_fqs: list[str] | None = None,
        force_refresh: bool = False,
    ) -> None:
        super().__init__()
        self.snapshot_path = snapshot_path
        self.title("Visor GBIF.es — Árbol IN → CO → DR y Series Anuales")
        self.geometry("1440x900")
        self.minsize(1100, 680)

        self.snapshot: dict[str, Any] | None = initial_snapshot
        self._node_scopes: dict[str, tuple[str, set[str]]] = {}
        self._queue: queue.Queue[tuple[str, Any]] = queue.Queue()
        self._popup: ProgressPopup | None = None
        self._charts: TemporalChartsWindow | None = None
        self._cancel_event: threading.Event | None = None
        self._refresh_started_at: float | None = None
        self._active_filtered_snapshot: dict[str, Any] | None = None
        self._render_job: str | None = None

        self._in_lookup: dict[str, str] = {ALL_IN: ""}
        self._co_lookup: dict[str, str] = {ALL_CO: ""}
        self._dr_lookup: dict[str, str] = {ALL_DR: ""}

        self._build_ui()
        self.query_var.set(initial_query)
        fqs_list = list(initial_fqs) if initial_fqs is not None else ['country:"Spain"']
        self.fq_var.set(" ".join(fqs_list))

        if self.snapshot:
            self._populate_filter_options()
            self._render_tree()

        self.after(80, self._poll)
        if auto_refresh or not self.snapshot:
            self.after(180, lambda: self._refresh_from_api(force=force_refresh))

    def _build_ui(self) -> None:
        top = ttk.Frame(self, padding=(10, 8, 10, 4))
        top.pack(fill=tk.X)

        ttk.Label(top, text="Consulta API (q=):").pack(side=tk.LEFT, padx=(0, 4))
        self.query_var = tk.StringVar(value="kingdom:Plantae")
        ttk.Entry(top, textvariable=self.query_var, width=24).pack(
            side=tk.LEFT, padx=(0, 8)
        )

        ttk.Label(top, text="Filtro API (fq, separados por espacios):").pack(
            side=tk.LEFT, padx=(0, 4)
        )
        self.fq_var = tk.StringVar(value='country:"Spain"')
        ttk.Entry(top, textvariable=self.fq_var, width=32).pack(
            side=tk.LEFT, padx=(0, 8)
        )

        ttk.Button(
            top,
            text="Refrescar desde API",
            command=lambda: self._refresh_from_api(force=False),
        ).pack(side=tk.LEFT, padx=(0, 6))
        ttk.Button(
            top, text="Ver gráficas anuales", command=self._open_charts
        ).pack(side=tk.LEFT, padx=(0, 6))
        ttk.Button(top, text="Exportar CSV", command=self._export_csv).pack(
            side=tk.RIGHT
        )

        filter_box = ttk.LabelFrame(
            self,
            text="Filtros en vista del catálogo (IN / CO / DR / Estado / Registros)",
            padding=(10, 6),
        )
        filter_box.pack(fill=tk.X, padx=10, pady=(2, 4))

        row1 = ttk.Frame(filter_box)
        row1.pack(fill=tk.X, pady=(0, 4))

        ttk.Label(row1, text="Institución (IN):").pack(side=tk.LEFT, padx=(0, 4))
        self.filter_in_var = tk.StringVar(value=ALL_IN)
        self.filter_in_combo = ttk.Combobox(
            row1, textvariable=self.filter_in_var, state="readonly", width=28
        )
        self.filter_in_combo.pack(side=tk.LEFT, padx=(0, 10))
        self.filter_in_combo.bind("<<ComboboxSelected>>", self._on_filter_in_change)

        ttk.Label(row1, text="Colección (CO):").pack(side=tk.LEFT, padx=(0, 4))
        self.filter_co_var = tk.StringVar(value=ALL_CO)
        self.filter_co_combo = ttk.Combobox(
            row1, textvariable=self.filter_co_var, state="readonly", width=28
        )
        self.filter_co_combo.pack(side=tk.LEFT, padx=(0, 10))
        self.filter_co_combo.bind("<<ComboboxSelected>>", self._on_filter_co_change)

        ttk.Label(row1, text="Dataset (DR):").pack(side=tk.LEFT, padx=(0, 4))
        self.filter_dr_var = tk.StringVar(value=ALL_DR)
        self.filter_dr_combo = ttk.Combobox(
            row1, textvariable=self.filter_dr_var, state="readonly", width=30
        )
        self.filter_dr_combo.pack(side=tk.LEFT)
        self.filter_dr_combo.bind(
            "<<ComboboxSelected>>", lambda *_: self._render_tree()
        )

        row2 = ttk.Frame(filter_box)
        row2.pack(fill=tk.X)

        ttk.Label(row2, text="Estado métricas:").pack(side=tk.LEFT, padx=(0, 4))
        self.filter_status_var = tk.StringVar(value=ALL_STATUS)
        self.filter_status_combo = ttk.Combobox(
            row2, textvariable=self.filter_status_var, state="readonly", width=24
        )
        self.filter_status_combo.pack(side=tk.LEFT, padx=(0, 10))
        self.filter_status_combo.bind(
            "<<ComboboxSelected>>", lambda *_: self._render_tree()
        )

        ttk.Label(row2, text="Mín. registros:").pack(side=tk.LEFT, padx=(0, 4))
        self.min_records_var = tk.StringVar(value="")
        ttk.Entry(row2, textvariable=self.min_records_var, width=10).pack(
            side=tk.LEFT, padx=(0, 10)
        )
        self.min_records_var.trace_add("write", lambda *_: self._schedule_render())

        ttk.Label(row2, text="Buscar texto:").pack(side=tk.LEFT, padx=(0, 4))
        self.search_text_var = tk.StringVar(value="")
        ttk.Entry(row2, textvariable=self.search_text_var, width=26).pack(
            side=tk.LEFT, padx=(0, 10)
        )
        self.search_text_var.trace_add("write", lambda *_: self._schedule_render())

        ttk.Button(
            row2, text="Limpiar filtros", command=self._reset_view_filters
        ).pack(side=tk.LEFT)

        self.summary_var = tk.StringVar(value="Listo para cargar o refrescar datos.")
        ttk.Label(
            self,
            textvariable=self.summary_var,
            padding=(10, 4),
            font=("Segoe UI", 9, "bold"),
        ).pack(anchor=tk.W)

        cols = ("nivel", "uid", "sub", "reg", "dl", "bajados", "cit", "estado")
        self.tree = ttk.Treeview(self, columns=cols, show="tree headings")
        self.tree.heading("#0", text="Entidad (IN → CO → DR)", anchor=tk.W)
        for col, title, anc, w in [
            ("nivel", "Nivel", tk.CENTER, 60),
            ("uid", "UID", tk.W, 90),
            ("sub", "Sub-elementos", tk.CENTER, 120),
            ("reg", "Σ Registros", tk.E, 120),
            ("dl", "Σ Descargas", tk.E, 110),
            ("bajados", "Σ Reg. bajados", tk.E, 130),
            ("cit", "Σ Citas", tk.E, 100),
            ("estado", "Estado", tk.W, 170),
        ]:
            self.tree.heading(col, text=title, anchor=anc)
            self.tree.column(col, width=w, anchor=anc)

        self.tree.column("#0", width=440)
        self.tree.tag_configure(
            "in", font=("Segoe UI", 9, "bold"), foreground="#111111"
        )
        self.tree.tag_configure(
            "co", font=("Segoe UI", 9, "italic"), foreground="#145A32"
        )
        self.tree.tag_configure("dr", font=("Segoe UI", 9), foreground="#1B4F72")
        self.tree.bind("<<TreeviewSelect>>", self._on_select)
        self.tree.pack(fill=tk.BOTH, expand=True, padx=10, pady=(0, 10))

    def _schedule_render(self) -> None:
        """Diferencia 300 ms la recreación del árbol al escribir en filtros."""
        if self._render_job is not None:
            try:
                self.after_cancel(self._render_job)
            except Exception:  # noqa: BLE001
                pass
        self._render_job = self.after(300, self._render_tree)

    def _populate_filter_options(self) -> None:
        snap = self.snapshot or {}
        insts = snap.get("institutions", [])
        drs = snap.get("datasets", [])
        stats_map = snap.get("stats_by_uid", {})

        prev_in = self.filter_in_var.get()
        self._in_lookup = {ALL_IN: ""}
        in_vals = [ALL_IN]
        for i in insts:
            disp = f"[{i['uid']}] {i['label']}"
            self._in_lookup[disp] = i["uid"]
            in_vals.append(disp)
        self.filter_in_combo["values"] = in_vals
        if prev_in not in self._in_lookup:
            self.filter_in_var.set(ALL_IN)

        self._refresh_co_and_dr_combos(reset_co=False, reset_dr=False)

        prev_st = self.filter_status_var.get()
        statuses = sorted(
            {
                str((stats_map.get(d["uid"]) or {}).get("status") or "SIN_DATO")
                for d in drs
            }
        )
        st_vals = [ALL_STATUS, *statuses]
        self.filter_status_combo["values"] = st_vals
        if prev_st not in st_vals:
            self.filter_status_var.set(ALL_STATUS)

    def _refresh_co_and_dr_combos(
        self, reset_co: bool = True, reset_dr: bool = True
    ) -> None:
        snap = self.snapshot or {}
        cos = snap.get("collections", [])
        drs = snap.get("datasets", [])

        in_uid = self._in_lookup.get(self.filter_in_var.get(), "")
        prev_co = self.filter_co_var.get()
        prev_dr = self.filter_dr_var.get()

        avail_cos = [
            c for c in cos if not in_uid or c.get("institution_uid") == in_uid
        ]
        self._co_lookup = {ALL_CO: ""}
        co_vals = [ALL_CO]
        for c in avail_cos:
            disp = f"[{c['uid']}] {c['label']}"
            self._co_lookup[disp] = c["uid"]
            co_vals.append(disp)
        self.filter_co_combo["values"] = co_vals
        if reset_co or prev_co not in self._co_lookup:
            self.filter_co_var.set(ALL_CO)

        co_uid = self._co_lookup.get(self.filter_co_var.get(), "")
        avail_drs = [
            d
            for d in drs
            if (not in_uid or d.get("institution_uid") == in_uid)
            and (not co_uid or d.get("collection_uid") == co_uid)
        ]
        self._dr_lookup = {ALL_DR: ""}
        dr_vals = [ALL_DR]
        for d in avail_drs:
            disp = f"[{d['uid']}] {d['label']}"
            self._dr_lookup[disp] = d["uid"]
            dr_vals.append(disp)
        self.filter_dr_combo["values"] = dr_vals
        if reset_dr or prev_dr not in self._dr_lookup:
            self.filter_dr_var.set(ALL_DR)

    def _on_filter_in_change(self, _: Any = None) -> None:
        self._refresh_co_and_dr_combos(reset_co=True, reset_dr=True)
        self._render_tree()

    def _on_filter_co_change(self, _: Any = None) -> None:
        self._refresh_co_and_dr_combos(reset_co=False, reset_dr=True)
        self._render_tree()

    def _reset_view_filters(self) -> None:
        self.filter_in_var.set(ALL_IN)
        self.filter_co_var.set(ALL_CO)
        self.filter_dr_var.set(ALL_DR)
        self.filter_status_var.set(ALL_STATUS)
        self.min_records_var.set("")
        self.search_text_var.set("")
        self._refresh_co_and_dr_combos(reset_co=True, reset_dr=True)
        self._render_tree()

    def _parse_fqs(self) -> list[str]:
        return _split_fqs(self.fq_var.get())

    def _open_popup(self, title: str, cancel_event: threading.Event | None) -> None:
        if self._popup is not None and self._popup.winfo_exists():
            self._popup.destroy()
        self._popup = ProgressPopup(self, title=title, cancel_event=cancel_event)

    def _close_popup(self) -> None:
        if self._popup is not None and self._popup.winfo_exists():
            self._popup.destroy()
        self._popup = None
        self._cancel_event = None
        self._refresh_started_at = None

    def _refresh_from_api(self, force: bool = False) -> None:
        q = self.query_var.get().strip() or "kingdom:Plantae"
        fqs = self._parse_fqs()
        cancel_ev = threading.Event()
        self._cancel_event = cancel_ev
        self._refresh_started_at = time.perf_counter()
        self._open_popup("Recopilando y refrescando catálogo...", cancel_ev)

        def _worker() -> None:
            try:
                snap = collect_snapshot(
                    query=q,
                    fqs=fqs,
                    max_workers=6,
                    force_refresh=force,
                    snapshot_path=self.snapshot_path,
                    progress_cb=lambda msg, cur, tot: self._queue.put(
                        ("prog", (msg, (cur / max(tot, 1)) * 100.0))
                    ),
                    cancel_event=cancel_ev,
                )
                self._queue.put(("done", snap))
            except Exception as exc:  # noqa: BLE001
                self._queue.put(("err", str(exc)))

        threading.Thread(target=_worker, daemon=True).start()

    def _format_eta(self, pct: float) -> str:
        if self._refresh_started_at is None or pct <= 1.0:
            return f"{pct:.1f}% · ETA: calculando..."
        elapsed = max(time.perf_counter() - self._refresh_started_at, 0.1)
        remaining = max((elapsed * (100.0 - pct)) / pct, 0.0)
        return (
            f"{pct:.1f}% · Transcurrido: {elapsed:.0f}s · "
            f"Restante aprox.: {remaining:.0f}s"
        )

    def _poll(self) -> None:
        try:
            while True:
                kind, payload = self._queue.get_nowait()
                if kind == "prog" and self._popup is not None:
                    msg, pct = payload
                    self._popup.update_progress(msg, pct, self._format_eta(pct))
                elif kind == "done":
                    self._close_popup()
                    self.snapshot = payload
                    self._populate_filter_options()
                    self._render_tree()
                    if self._charts and self._charts.winfo_exists():
                        self._charts.reload_scopes()
                        self._charts.show_total_global()
                elif kind == "err":
                    self._close_popup()
                    self.summary_var.set(f"Error: {payload}")
                    messagebox.showerror(
                        "Error al refrescar", str(payload), parent=self
                    )
        except queue.Empty:
            pass
        finally:
            self.after(80, self._poll)

    def _compute_filtered_snapshot(self) -> dict[str, Any]:
        snap = self.snapshot or {}
        stats_map = snap.get("stats_by_uid", {})
        all_insts = snap.get("institutions", [])
        all_cos = snap.get("collections", [])
        all_drs = snap.get("datasets", [])

        sel_in = self._in_lookup.get(self.filter_in_var.get(), "")
        sel_co = self._co_lookup.get(self.filter_co_var.get(), "")
        sel_dr = self._dr_lookup.get(self.filter_dr_var.get(), "")
        sel_status = self.filter_status_var.get()
        text_q = self.search_text_var.get().strip().lower()

        min_rec_raw = self.min_records_var.get().strip()
        min_rec = int(min_rec_raw) if min_rec_raw.isdigit() else 0

        def _dr_matches(d: dict[str, Any]) -> bool:
            if sel_in and d.get("institution_uid") != sel_in:
                return False
            if sel_co and d.get("collection_uid") != sel_co:
                return False
            if sel_dr and d.get("uid") != sel_dr:
                return False
            if _safe_int(d.get("records")) < min_rec:
                return False
            st = stats_map.get(d.get("uid")) or {}
            st_name = str(st.get("status") or "SIN_DATO")
            if sel_status != ALL_STATUS and st_name != sel_status:
                return False
            if text_q:
                hay = (
                    f"{d.get('uid', '')} {d.get('label', '')} "
                    f"{d.get('institution_uid', '')} "
                    f"{d.get('collection_uid') or ''} {st_name}"
                ).lower()
                if text_q not in hay:
                    return False
            return True

        filtered_drs = [d for d in all_drs if _dr_matches(d)]
        active_dr_uids = {d["uid"] for d in filtered_drs}
        active_co_uids = {
            d["collection_uid"] for d in filtered_drs if d.get("collection_uid")
        }
        active_in_uids = {d["institution_uid"] for d in filtered_drs}

        if not sel_dr and min_rec == 0 and sel_status == ALL_STATUS:
            for c in all_cos:
                if sel_in and c.get("institution_uid") != sel_in:
                    continue
                if sel_co and c.get("uid") != sel_co:
                    continue
                if not text_q or text_q in (
                    f"{c.get('uid', '')} {c.get('label', '')}".lower()
                ):
                    active_co_uids.add(c["uid"])
                    active_in_uids.add(c["institution_uid"])

            for i in all_insts:
                if sel_in and i.get("uid") != sel_in:
                    continue
                if not text_q or text_q in (
                    f"{i.get('uid', '')} {i.get('label', '')}".lower()
                ):
                    active_in_uids.add(i["uid"])

        filtered_cos = [c for c in all_cos if c.get("uid") in active_co_uids]
        filtered_insts = [i for i in all_insts if i.get("uid") in active_in_uids]

        has_any_filter = bool(
            sel_in
            or sel_co
            or sel_dr
            or sel_status != ALL_STATUS
            or min_rec > 0
            or text_q
        )
        total_rec = (
            sum(_safe_int(d.get("records")) for d in filtered_drs)
            if has_any_filter
            else _safe_int(snap.get("total_records", 0))
        )

        return {
            **snap,
            "total_records": total_rec,
            "institutions": filtered_insts,
            "collections": filtered_cos,
            "datasets": filtered_drs,
            "active_dr_uids": active_dr_uids,
        }

    def _render_tree(self) -> None:
        self._render_job = None
        self.tree.delete(*self.tree.get_children())
        self._node_scopes.clear()

        view_snap = self._compute_filtered_snapshot()
        self._active_filtered_snapshot = view_snap
        stats_map = view_snap.get("stats_by_uid", {})

        insts = view_snap.get("institutions", [])
        cos = view_snap.get("collections", [])
        drs = view_snap.get("datasets", [])

        co_by_in: dict[str, list[dict[str, Any]]] = {}
        for c in cos:
            co_by_in.setdefault(c["institution_uid"], []).append(c)
        dr_by_in_co: dict[tuple[str, str | None], list[dict[str, Any]]] = {}
        for d in drs:
            dr_by_in_co.setdefault(
                (d["institution_uid"], d.get("collection_uid")), []
            ).append(d)

        tot_dl = sum(
            _safe_int((stats_map.get(d["uid"]) or {}).get("downloads", 0))
            for d in drs
        )
        tot_rec = sum(
            _safe_int((stats_map.get(d["uid"]) or {}).get("downloaded_records", 0))
            for d in drs
        )
        tot_cit = sum(
            _safe_int((stats_map.get(d["uid"]) or {}).get("citations", 0))
            for d in drs
        )

        self.summary_var.set(
            f"q={view_snap.get('query', '')} | IN: {len(insts)} | CO: {len(cos)} | "
            f"DR: {len(drs)} | "
            f"Σ Registros: {_safe_int(view_snap.get('total_records', 0)):,} | "
            f"Σ Descargas: {tot_dl:,} | "
            f"Σ Reg. bajados: {tot_rec:,} | Σ Citas: {tot_cit:,}"
        )

        for i in insts:
            i_uid = i["uid"]
            i_cos = co_by_in.get(i_uid, [])
            i_direct_drs = dr_by_in_co.get((i_uid, None), [])
            i_all_dr_uids = {
                d["uid"]
                for c in i_cos
                for d in dr_by_in_co.get((i_uid, c["uid"]), [])
            } | {d["uid"] for d in i_direct_drs}
            i_dl = sum(
                _safe_int((stats_map.get(u) or {}).get("downloads", 0))
                for u in i_all_dr_uids
            )
            i_rec = sum(
                _safe_int((stats_map.get(u) or {}).get("downloaded_records", 0))
                for u in i_all_dr_uids
            )
            i_cit = sum(
                _safe_int((stats_map.get(u) or {}).get("citations", 0))
                for u in i_all_dr_uids
            )

            in_node = self.tree.insert(
                "",
                tk.END,
                text=i["label"],
                values=(
                    "IN",
                    i_uid,
                    f"{len(i_cos)} CO / {len(i_all_dr_uids)} DR",
                    f"{_safe_int(i.get('records')):,}",
                    f"{i_dl:,}",
                    f"{i_rec:,}",
                    f"{i_cit:,}",
                    "OK",
                ),
                open=True,
                tags=("in",),
            )
            self._node_scopes[in_node] = (
                f"[IN {i_uid}] {i['label']}",
                i_all_dr_uids,
            )

            for c in i_cos:
                c_uid = c["uid"]
                c_drs = dr_by_in_co.get((i_uid, c_uid), [])
                c_uids = {d["uid"] for d in c_drs}
                c_dl = sum(
                    _safe_int((stats_map.get(u) or {}).get("downloads", 0))
                    for u in c_uids
                )
                c_rec = sum(
                    _safe_int((stats_map.get(u) or {}).get("downloaded_records", 0))
                    for u in c_uids
                )
                c_cit = sum(
                    _safe_int((stats_map.get(u) or {}).get("citations", 0))
                    for u in c_uids
                )
                co_node = self.tree.insert(
                    in_node,
                    tk.END,
                    text=c["label"],
                    values=(
                        "CO",
                        c_uid,
                        f"{len(c_drs)} DR",
                        f"{_safe_int(c.get('records')):,}",
                        f"{c_dl:,}",
                        f"{c_rec:,}",
                        f"{c_cit:,}",
                        "OK",
                    ),
                    open=False,
                    tags=("co",),
                )
                self._node_scopes[co_node] = (
                    f"[CO {c_uid}] {c['label']}",
                    c_uids,
                )

                for d in c_drs:
                    st = stats_map.get(d["uid"]) or {}
                    dr_node = self.tree.insert(
                        co_node,
                        tk.END,
                        text=d["label"],
                        values=(
                            "DR",
                            d["uid"],
                            "—",
                            f"{_safe_int(d.get('records')):,}",
                            f"{_safe_int(st.get('downloads', 0)):,}",
                            f"{_safe_int(st.get('downloaded_records', 0)):,}",
                            f"{_safe_int(st.get('citations', 0)):,}",
                            str(st.get("status") or "SIN_DATO"),
                        ),
                        tags=("dr",),
                    )
                    self._node_scopes[dr_node] = (
                        f"[DR {d['uid']}] {d['label']}",
                        {d["uid"]},
                    )

            for d in i_direct_drs:
                st = stats_map.get(d["uid"]) or {}
                dr_node = self.tree.insert(
                    in_node,
                    tk.END,
                    text=d["label"],
                    values=(
                        "DR",
                        d["uid"],
                        "—",
                        f"{_safe_int(d.get('records')):,}",
                        f"{_safe_int(st.get('downloads', 0)):,}",
                        f"{_safe_int(st.get('downloaded_records', 0)):,}",
                        f"{_safe_int(st.get('citations', 0)):,}",
                        str(st.get("status") or "SIN_DATO"),
                    ),
                    tags=("dr",),
                )
                self._node_scopes[dr_node] = (
                    f"[DR {d['uid']}] {d['label']}",
                    {d["uid"]},
                )

        if self._charts and self._charts.winfo_exists():
            self._charts.reload_scopes()
            self._on_select(None)

    def _on_select(self, _: Any) -> None:
        if self._charts is None or not self._charts.winfo_exists():
            return
        sel = self.tree.selection()
        if sel and sel[0] in self._node_scopes:
            lbl, uids = self._node_scopes[sel[0]]
            self._charts.update_scope(lbl, uids)
        else:
            active_uids = (self._active_filtered_snapshot or {}).get(
                "active_dr_uids"
            )
            if active_uids is not None:
                self._charts.update_scope(
                    "Selección filtrada", set(active_uids)
                )
            else:
                self._charts.show_total_global()

    def _deselect_tree(self) -> None:
        sel = self.tree.selection()
        if sel:
            self.tree.selection_remove(sel[0])

    def _open_charts(self) -> None:
        if not self.snapshot:
            return
        if self._charts is None or not self._charts.winfo_exists():
            self._charts = TemporalChartsWindow(
                self,
                lambda: self._active_filtered_snapshot or self.snapshot,
                on_back_to_tree=self._deselect_tree,
            )
        else:
            self._charts.reload_scopes()
            self._charts.lift()
        self._on_select(None)

    def _export_csv(self) -> None:
        target = self._active_filtered_snapshot or self.snapshot
        if not target:
            return
        dest = filedialog.asksaveasfilename(
            parent=self,
            title="Exportar catálogo a CSV",
            defaultextension=".csv",
            filetypes=[("CSV", "*.csv"), ("Todos los archivos", "*.*")],
            initialfile="gbif_es_catalogo.csv",
        )
        if not dest:
            return
        try:
            export_csv(target, Path(dest))
        except Exception as exc:  # noqa: BLE001
            messagebox.showerror("Error al exportar", str(exc), parent=self)
            return
        messagebox.showinfo(
            "Exportado", f"CSV guardado en:\n{dest}", parent=self
        )


def main() -> None:
    snap_path = Path(__file__).resolve().parent / "gbif_es_snapshot.json"

    def open_existing(snap: dict[str, Any], chosen_path: Path) -> None:
        app = VisorGbifEsApp(
            snapshot_path=chosen_path,
            initial_snapshot=snap,
            auto_refresh=False,
            initial_query=str(snap.get("query") or "kingdom:Plantae"),
            initial_fqs=list(snap.get("fqs") or []),
        )
        app.mainloop()

    def start_collection(
        query: str, fqs: list[str], force: bool, chosen_path: Path
    ) -> None:
        app = VisorGbifEsApp(
            snapshot_path=chosen_path,
            initial_snapshot=None,
            auto_refresh=True,
            initial_query=query,
            initial_fqs=fqs,
            force_refresh=force,
        )
        app.mainloop()

    welcome = WelcomeWindow(
        snapshot_path=snap_path,
        on_open_existing=open_existing,
        on_start_collection=start_collection,
    )
    welcome.mainloop()


if __name__ == "__main__":
    main()