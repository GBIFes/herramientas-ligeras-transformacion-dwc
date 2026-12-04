"""Ventana de bienvenida: explica el propósito, comprueba datos previos y lanza la ejecución.

Revisado:
- Si no se detecta el archivo snapshot, el campo «Archivo snapshot» queda vacío
  y la línea de estadísticas muestra 0 IN, 0 CO, 0 DR.
- Eliminado el cuadro «Abrir el visor directamente...» y el de «Forzar recarga API».
- Dos botones: «Visualizar datos» (activo solo si hay snapshot válido cargado)
  y «Ejecutar búsqueda» (recarga desde la API).
- Las estadísticas se muestran en cuanto se selecciona un archivo válido.
"""

from __future__ import annotations

from datetime import datetime
import json
from pathlib import Path
import tkinter as tk
from tkinter import filedialog, ttk
from typing import Any, Callable


WELCOME_DESCRIPTION = (
    "Este programa construye y explora la jerarquía de instituciones (IN), "
    "colecciones (CO) y recursos/datasets (DR) de GBIF.es, cruzándolos con "
    "las métricas de descargas, registros descargados, citas científicas y "
    "series anuales de GBIF.org.\n\n"
    "Qué obtendrás:\n"
    "• Un árbol sumatorio IN → CO → DR con totales de registros, descargas y citas.\n"
    "• Gráficas anuales interactivas (datasets activos, citas, descargas "
    "y registros descargados) filtrables por Total Global, IN, CO o DR.\n"
    "• Exportación a CSV (separador ';') tanto del catálogo como de las series anuales.\n\n"
    "Opciones:\n"
    "• «Visualizar datos»: abre el visor con el snapshot ya recopilado (instantáneo).\n"
    "• «Ejecutar búsqueda»: recopila los datos desde las APIs (puede tardar)."
)


class WelcomeWindow(tk.Tk):
    """Ventana inicial con explicación, comprobación de snapshot previo y controles de arranque."""

    def __init__(
        self,
        snapshot_path: Path,
        on_open_existing: Callable[[dict[str, Any], Path], None],
        on_start_collection: Callable[[str, list[str], bool, Path], None],
    ) -> None:
        super().__init__()
        self.snapshot_path = snapshot_path
        self.on_open_existing = on_open_existing
        self.on_start_collection = on_start_collection

        self.title("Bienvenido — Explorador de Catálogo y Métricas GBIF.es")
        self.geometry("720x500")
        self.minsize(600, 440)

        self._existing_snapshot: dict[str, Any] | None = None
        self._build_ui()
        self._check_existing_data()

    def _build_ui(self) -> None:
        container = ttk.Frame(self, padding=16)
        container.pack(fill=tk.BOTH, expand=True)

        ttk.Label(
            container,
            text="Explorador de Catálogo y Evolución Anual GBIF.es",
            font=("Segoe UI", 12, "bold"),
            foreground="#1B4F72",
        ).pack(anchor=tk.W, pady=(0, 8))

        info_box = ttk.LabelFrame(
            container, text="¿De qué va el programa y qué se obtiene?", padding=10
        )
        info_box.pack(fill=tk.BOTH, expand=True, pady=(0, 10))

        txt = tk.Text(
            info_box,
            wrap=tk.WORD,
            height=9,
            font=("Segoe UI", 9),
            relief=tk.FLAT,
            bg=self.cget("bg"),
        )
        txt.insert(tk.END, WELCOME_DESCRIPTION)
        txt.configure(state=tk.DISABLED)
        txt.pack(fill=tk.BOTH, expand=True)

        data_box = ttk.LabelFrame(
            container, text="Estado de datos recopilados previamente", padding=10
        )
        data_box.pack(fill=tk.X, pady=(0, 10))

        file_row = ttk.Frame(data_box)
        file_row.pack(fill=tk.X, pady=(0, 6))
        ttk.Label(file_row, text="Archivo snapshot:").pack(side=tk.LEFT, padx=(0, 6))
        self.snap_path_var = tk.StringVar(value="")
        ttk.Entry(file_row, textvariable=self.snap_path_var, width=48).pack(
            side=tk.LEFT, fill=tk.X, expand=True, padx=(0, 6)
        )
        ttk.Button(file_row, text="Buscar...", command=self._browse_snapshot).pack(
            side=tk.LEFT
        )

        self.status_lbl_var = tk.StringVar(
            value="Sin datos: 0 IN, 0 CO, 0 DR."
        )
        ttk.Label(
            data_box, textvariable=self.status_lbl_var, wraplength=650
        ).pack(anchor=tk.W)

        params_box = ttk.Frame(container)
        params_box.pack(fill=tk.X, pady=(0, 12))

        ttk.Label(params_box, text="Consulta (q=):").pack(side=tk.LEFT, padx=(0, 4))
        self.query_var = tk.StringVar(value="kingdom:Plantae")
        ttk.Entry(params_box, textvariable=self.query_var, width=22).pack(
            side=tk.LEFT, padx=(0, 10)
        )

        ttk.Label(params_box, text="Filtro (fq):").pack(side=tk.LEFT, padx=(0, 4))
        self.fq_var = tk.StringVar(value='country:"Spain"')
        ttk.Entry(params_box, textvariable=self.fq_var, width=22).pack(
            side=tk.LEFT, padx=(0, 10)
        )

        btn_bar = ttk.Frame(container)
        btn_bar.pack(fill=tk.X)

        self.view_btn = tk.Button(
            btn_bar,
            text="Visualizar datos",
            command=self._handle_visualize,
            bg="#1B4F72",
            fg="#FFFFFF",
            activebackground="#154360",
            activeforeground="#FFFFFF",
            relief="flat",
            padx=16,
            pady=5,
            font=("Segoe UI", 9, "bold"),
            state=tk.DISABLED,
        )
        self.view_btn.pack(side=tk.LEFT, padx=(0, 8))

        self.exec_btn = tk.Button(
            btn_bar,
            text="Ejecutar búsqueda",
            command=self._handle_search,
            bg="#2E7D32",
            fg="#FFFFFF",
            activebackground="#1B5E20",
            activeforeground="#FFFFFF",
            relief="flat",
            padx=16,
            pady=5,
            font=("Segoe UI", 9, "bold"),
        )
        self.exec_btn.pack(side=tk.LEFT, padx=(0, 8))

        ttk.Button(btn_bar, text="Cerrar", command=self.destroy).pack(side=tk.RIGHT)

    def _browse_snapshot(self) -> None:
        chosen = filedialog.askopenfilename(
            parent=self,
            title="Seleccionar archivo snapshot JSON",
            filetypes=[("JSON", "*.json"), ("Todos los archivos", "*.*")],
        )
        if chosen:
            self.snapshot_path = Path(chosen)
            self.snap_path_var.set(chosen)
            self._check_existing_data()

    def _check_existing_data(self) -> None:
        self._existing_snapshot = None
        self.view_btn.configure(state=tk.DISABLED)

        raw = self.snap_path_var.get().strip()
        if not raw:
            # Sin archivo detectado: campo vacío y estadísticas a cero.
            default_missing = not Path(self.snapshot_path).exists()
            if default_missing:
                self.status_lbl_var.set(
                    "Sin datos: 0 IN, 0 CO, 0 DR. Ejecuta una búsqueda o "
                    "selecciona un archivo snapshot."
                )
                return
            # Hay snapshot por defecto: cárgalo aunque el campo esté vacío.
            self.snap_path_var.set(str(self.snapshot_path))
            self._check_existing_data()
            return

        path = Path(raw)
        self.snapshot_path = path

        if not path.exists():
            self.status_lbl_var.set(
                f"No se encontró el archivo ({path.name}). 0 IN, 0 CO, 0 DR."
            )
            return

        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            if not isinstance(data, dict) or not data.get("datasets"):
                raise ValueError("Snapshot vacío o sin datasets")
            self._existing_snapshot = data
            gen_raw = str(data.get("generated_at_utc") or "")
            gen_txt = gen_raw
            if gen_raw:
                try:
                    dt = datetime.fromisoformat(gen_raw.replace("Z", "+00:00"))
                    gen_txt = dt.astimezone().strftime("%Y-%m-%d %H:%M")
                except ValueError:
                    pass
            n_in = len(data.get("institutions") or [])
            n_co = len(data.get("collections") or [])
            n_dr = len(data.get("datasets") or [])
            q = data.get("query") or ""
            self.status_lbl_var.set(
                f"Datos previos listos ({path.name}) — Consulta: {q} | "
                f"{n_in} IN, {n_co} CO, {n_dr} DR | Fecha: {gen_txt or 'sin fecha'}."
            )
            self.view_btn.configure(state=tk.NORMAL)
        except Exception as exc:  # noqa: BLE001
            self.status_lbl_var.set(
                f"Datos previos no utilizables ({exc}). 0 IN, 0 CO, 0 DR."
            )

    def _handle_visualize(self) -> None:
        """Abre el visor con los datos ya recopilados (solo con snapshot válido)."""
        if self._existing_snapshot is None:
            return
        path = Path(self.snap_path_var.get().strip() or str(self.snapshot_path))
        snap = self._existing_snapshot
        self.destroy()
        self.on_open_existing(snap, path)

    def _handle_search(self) -> None:
        """Lanza la recopilación desde las APIs con los parámetros indicados."""
        q = self.query_var.get().strip() or "kingdom:Plantae"
        fq_raw = self.fq_var.get().strip()
        fqs = [fq_raw] if fq_raw else []
        path = Path(self.snap_path_var.get().strip() or str(self.snapshot_path))
        self.destroy()
        self.on_start_collection(q, fqs, False, path)