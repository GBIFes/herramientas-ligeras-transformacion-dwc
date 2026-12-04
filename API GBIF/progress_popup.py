"""Ventana emergente de progreso para refrescos y cargas."""

from __future__ import annotations

import threading
import tkinter as tk
from tkinter import ttk


class ProgressPopup(tk.Toplevel):
    """Popup emergente con barra de progreso, ETA y opción de detener."""

    def __init__(
        self,
        master: tk.Misc,
        title: str = "Procesando consulta...",
        cancel_event: threading.Event | None = None,
    ) -> None:
        super().__init__(master)
        self.cancel_event = cancel_event
        self.title(title)
        self.geometry("500x165")
        self.resizable(False, False)
        self.transient(master)

        frame = ttk.Frame(self, padding=14)
        frame.pack(fill=tk.BOTH, expand=True)

        self.msg_var = tk.StringVar(value="Preparando...")
        ttk.Label(
            frame,
            textvariable=self.msg_var,
            wraplength=465,
            font=("Segoe UI", 9),
        ).pack(anchor=tk.W, pady=(0, 8))

        self.bar = ttk.Progressbar(frame, mode="determinate", maximum=100, length=465)
        self.bar.pack(fill=tk.X, pady=(0, 8))

        self.eta_var = tk.StringVar(value="0.0% · ETA: calculando...")
        ttk.Label(
            frame,
            textvariable=self.eta_var,
            font=("Segoe UI", 8, "bold"),
            foreground="#1B4F72",
        ).pack(anchor=tk.W, pady=(0, 8))

        btn_row = ttk.Frame(frame)
        btn_row.pack(fill=tk.X)

        self.cancel_btn = ttk.Button(
            btn_row,
            text="Detener",
            command=self._on_cancel,
            state=tk.NORMAL if cancel_event is not None else tk.DISABLED,
        )
        self.cancel_btn.pack(side=tk.RIGHT)

    def _on_cancel(self) -> None:
        if self.cancel_event is not None:
            self.cancel_event.set()
            self.cancel_btn.configure(state=tk.DISABLED)
            self.msg_var.set("Deteniendo operación en curso...")

    def update_progress(self, message: str, value: float, eta: str = "") -> None:
        if not self.winfo_exists():
            return
        pct = max(0.0, min(100.0, float(value)))
        self.msg_var.set(message)
        self.bar["value"] = pct
        self.eta_var.set(eta if eta else f"{pct:.1f}%")
        self.update_idletasks()