"""
ipt_welcome.py
==============
Qué hace:
    Implementa la ventana inicial de entrada de IPT-Transformer, obligando a
    seleccionar un directorio de salida y un nombre base de salida (con
    sugerencia automática '<archivo>IPTT') antes de avanzar al espacio de
    trabajo, y permitiendo seleccionar un archivo de origen en los formatos
    soportados (.xlsx, .xls, .mdb, .accdb, .csv, .txt, .zip).

Quién lo llama:
    - ipt_transformer.py al iniciar la aplicación o al cambiar la configuración
      de salida del proyecto.
"""

from pathlib import Path
import re
import tkinter as tk
from tkinter import filedialog, messagebox, ttk


SUPPORTED_FILETYPES = [
    ("Todos los formatos compatibles", "*.xlsx *.xls *.mdb *.accdb *.csv *.txt *.zip"),
    ("Excel", "*.xlsx *.xls"),
    ("Access", "*.mdb *.accdb"),
    ("CSV / TXT", "*.csv *.txt"),
    ("ZIP", "*.zip"),
    ("Todos los archivos", "*.*"),
]


def sanitize_base_name(raw_name: str) -> str:
    """Limpia un nombre base para usarlo de forma segura en archivos y carpetas."""
    cleaned = re.sub(r'[\\/:*?"<>|]+', "_", (raw_name or "").strip())
    cleaned = re.sub(r"\s+", "_", cleaned).strip("._")
    return cleaned


def suggest_iptt_name(source_path: str) -> str:
    """Sugiere '<stem>IPTT' a partir de la ruta del archivo de entrada."""
    stem = sanitize_base_name(Path(source_path).stem)
    if not stem:
        return "datasetIPTT"
    if stem.endswith("IPTT"):
        return stem
    return f"{stem}IPTT"


class IPTWelcomeWindow(tk.Frame):
    """Pantalla inicial que valida la entrada y exige directorio y nombre base."""

    def __init__(self, parent, on_continue=None):
        super().__init__(parent, padx=24, pady=20)
        self.parent = parent
        self.on_continue = on_continue

        self.var_input_path = tk.StringVar()
        self.var_output_dir = tk.StringVar()
        self.var_base_name = tk.StringVar()
        self._user_edited_base = False
        self._updating_base_programmatically = False

        self.var_base_name.trace_add("write", self._on_base_name_changed)

        self._build_ui()

    def _build_ui(self):
        title_lbl = tk.Label(
            self,
            text="IPT-Transformer — Configuración inicial de entrada y salida",
            font=("Segoe UI", 14, "bold"),
            fg="#1f6fb2",
            anchor="w",
        )
        title_lbl.pack(fill="x", pady=(0, 4))

        subtitle_lbl = tk.Label(
            self,
            text=(
                "Selecciona el archivo de datos de origen y define obligatoriamente "
                "el directorio de salida y el nombre base (plantilla sugerida: <archivo>IPTT)."
            ),
            font=("Segoe UI", 9),
            fg="#444444",
            anchor="w",
        )
        subtitle_lbl.pack(fill="x", pady=(0, 16))

        in_box = tk.LabelFrame(
            self,
            text=" 1. Archivo de entrada ",
            font=("Segoe UI", 9, "bold"),
            padx=12,
            pady=10,
        )
        in_box.pack(fill="x", pady=(0, 12))

        tk.Label(in_box, text="Archivo origen:", font=("Segoe UI", 9)).grid(
            row=0, column=0, sticky="w", padx=(0, 8)
        )
        ttk.Entry(in_box, textvariable=self.var_input_path, width=72).grid(
            row=0, column=1, sticky="ew", padx=(0, 8)
        )
        ttk.Button(in_box, text="Examinar...", command=self._browse_input).grid(
            row=0, column=2
        )
        in_box.columnconfigure(1, weight=1)

        out_box = tk.LabelFrame(
            self,
            text=" 2. Destino de salida obligatorio ",
            font=("Segoe UI", 9, "bold"),
            padx=12,
            pady=12,
        )
        out_box.pack(fill="x", pady=(0, 12))

        tk.Label(
            out_box,
            text="Directorio de salida *:",
            font=("Segoe UI", 9, "bold"),
            fg="#b3261e",
        ).grid(row=0, column=0, sticky="w", padx=(0, 8), pady=(0, 10))

        self.entry_output_dir = ttk.Entry(out_box, textvariable=self.var_output_dir, width=72)
        self.entry_output_dir.grid(row=0, column=1, sticky="ew", padx=(0, 8), pady=(0, 10))
        ttk.Button(out_box, text="Seleccionar carpeta...", command=self._browse_output_dir).grid(
            row=0, column=2, pady=(0, 10)
        )

        tk.Label(
            out_box,
            text="Nombre base de salida *:",
            font=("Segoe UI", 9, "bold"),
            fg="#b3261e",
        ).grid(row=1, column=0, sticky="w", padx=(0, 8))

        self.entry_base_name = ttk.Entry(out_box, textvariable=self.var_base_name, width=42)
        self.entry_base_name.grid(row=1, column=1, sticky="w", padx=(0, 8))

        ttk.Button(
            out_box,
            text="Sugerir <base>IPTT",
            command=self._apply_suggested_name,
        ).grid(row=1, column=2, sticky="ew")

        self.lbl_preview = tk.Label(
            out_box,
            text="",
            font=("Segoe UI", 8, "italic"),
            fg="#2c5e2e",
            anchor="w",
        )
        self.lbl_preview.grid(row=2, column=0, columnspan=3, sticky="w", pady=(10, 0))

        out_box.columnconfigure(1, weight=1)

        self.var_output_dir.trace_add("write", lambda *_: self._refresh_preview())
        self.var_base_name.trace_add("write", lambda *_: self._refresh_preview())
        self._refresh_preview()

        actions = tk.Frame(self, pady=8)
        actions.pack(fill="x", side="bottom")

        tk.Label(
            actions,
            text="* Campos obligatorios para continuar",
            font=("Segoe UI", 8),
            fg="#666666",
        ).pack(side="left")

        self.btn_continue = ttk.Button(
            actions,
            text="Continuar →",
            command=self._on_continue_clicked,
        )
        self.btn_continue.pack(side="right")

    def _on_base_name_changed(self, *_):
        if not self._updating_base_programmatically:
            self._user_edited_base = bool(self.var_base_name.get().strip())

    def _browse_input(self):
        selected = filedialog.askopenfilename(
            parent=self.parent,
            title="Seleccionar archivo de entrada",
            filetypes=SUPPORTED_FILETYPES,
        )
        if not selected:
            return
        self.var_input_path.set(selected)

        if not self.var_output_dir.get().strip():
            self.var_output_dir.set(str(Path(selected).parent))

        if not self._user_edited_base or not self.var_base_name.get().strip():
            self._set_suggested_name(suggest_iptt_name(selected))

    def _browse_output_dir(self):
        selected = filedialog.askdirectory(
            parent=self.parent,
            title="Seleccionar directorio de salida",
            initialdir=self.var_output_dir.get().strip() or None,
        )
        if selected:
            self.var_output_dir.set(selected)

    def _set_suggested_name(self, name: str):
        self._updating_base_programmatically = True
        try:
            self.var_base_name.set(name)
        finally:
            self._updating_base_programmatically = False
        self._user_edited_base = False

    def _apply_suggested_name(self):
        source = self.var_input_path.get().strip()
        if source:
            self._set_suggested_name(suggest_iptt_name(source))
        else:
            current = sanitize_base_name(self.var_base_name.get()) or "dataset"
            base_without_suffix = current[:-4] if current.endswith("IPTT") else current
            self._set_suggested_name(f"{base_without_suffix}IPTT")

    def _refresh_preview(self):
        out_dir = self.var_output_dir.get().strip()
        raw_base = self.var_base_name.get().strip()
        safe_base = sanitize_base_name(raw_base)
        if safe_base and not safe_base.endswith("IPTT"):
            suggested = f"{safe_base}IPTT"
        else:
            suggested = safe_base

        if out_dir and suggested:
            sample = Path(out_dir) / f"{suggested}_Core.tsv"
            self.lbl_preview.config(
                text=f"Salida prevista (plantilla): {sample}",
                fg="#2c5e2e",
            )
        else:
            self.lbl_preview.config(
                text="Debes indicar un directorio de salida y un nombre base para habilitar la salida.",
                fg="#b3261e",
            )

    def validate_and_build_config(self) -> dict:
        """Valida los campos obligatorios y devuelve la configuración de salida."""
        output_dir_str = self.var_output_dir.get().strip()
        if not output_dir_str:
            self.entry_output_dir.focus_set()
            raise ValueError("Debes seleccionar un directorio de salida obligatorio.")

        raw_base = self.var_base_name.get().strip()
        if not raw_base:
            self.entry_base_name.focus_set()
            raise ValueError("Debes indicar un nombre base obligatorio para los archivos de salida.")

        safe_base = sanitize_base_name(raw_base)
        if not safe_base:
            self.entry_base_name.focus_set()
            raise ValueError("El nombre base indicado no contiene caracteres válidos.")

        output_dir = Path(output_dir_str)
        try:
            output_dir.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            raise ValueError(f"No se puede usar o crear el directorio de salida:\n{exc}") from exc

        output_prefix = safe_base if safe_base.endswith("IPTT") else f"{safe_base}IPTT"

        return {
            "source_path": self.var_input_path.get().strip(),
            "output_dir": str(output_dir),
            "base_name": safe_base,
            "output_prefix": output_prefix,
        }

    def _on_continue_clicked(self):
        try:
            config = self.validate_and_build_config()
        except ValueError as exc:
            messagebox.showwarning("Datos de salida incompletos", str(exc), parent=self.parent)
            return

        if callable(self.on_continue):
            self.on_continue(config)
        else:
            messagebox.showinfo(
                "Configuración validada",
                f"Directorio: {config['output_dir']}\nNombre base (plantilla): {config['output_prefix']}",
                parent=self.parent,
            )