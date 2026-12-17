"""
ipt_transformer.py
==================
Qué hace:
    Punto de entrada principal de la aplicación IPT-Transformer. Inicializa el
    registro de diagnóstico, crea la ventana raíz Tk y gestiona la transición
    entre la ventana de entrada obligatoria (IPTWelcomeWindow) y el espacio
    de trabajo principal (IPTWorkspaceFrame).

Quién lo llama:
    - Ejecución directa desde consola o lanzador (`python ipt_transformer.py`).
"""

import logging
from pathlib import Path
import sys
import tkinter as tk
from tkinter import messagebox, ttk

from ipt_main_viewer import IPTWorkspaceFrame
from ipt_welcome import IPTWelcomeWindow


def main():
    log_dir = Path.home() / ".ipt_transformer"
    log_dir.mkdir(parents=True, exist_ok=True)
    logging.basicConfig(
        filename=log_dir / "application.log",
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
        encoding="utf-8",
    )
    root = None
    try:
        root = tk.Tk()
        root.title("IPT-Transformer | Normalización y mapeo")
        root.geometry("1200x760")
        root.minsize(1000, 640)
        style = ttk.Style(root)
        if "clam" in style.theme_names():
            style.theme_use("clam")

        root.project_config = {}

        def report_error(exc_type, exc, tb):
            logging.error("Error de interfaz", exc_info=(exc_type, exc, tb))
            messagebox.showerror(
                "Error de aplicación",
                f"{exc}\n\nEl diagnóstico se ha guardado en {log_dir / 'application.log'}.",
                parent=root,
            )

        root.report_callback_exception = report_error

        container = tk.Frame(root)
        container.pack(fill="both", expand=True)

        current_view = {"widget": None}

        def show_workspace(config):
            root.project_config = dict(config)
            logging.info("Configuración de proyecto validada: %s", root.project_config)
            if current_view["widget"] is not None:
                current_view["widget"].destroy()
            workspace = IPTWorkspaceFrame(
                container,
                project_config=root.project_config,
                on_reset_project=lambda: show_welcome(prefill=root.project_config),
            )
            workspace.pack(fill="both", expand=True)
            current_view["widget"] = workspace

        def show_welcome(prefill=None):
            if current_view["widget"] is not None:
                current_view["widget"].destroy()
            welcome = IPTWelcomeWindow(container, on_continue=show_workspace)
            if isinstance(prefill, dict):
                if prefill.get("source_path"):
                    welcome.var_input_path.set(prefill["source_path"])
                if prefill.get("output_dir"):
                    welcome.var_output_dir.set(prefill["output_dir"])
                if prefill.get("base_name"):
                    welcome.var_base_name.set(prefill["base_name"])
            welcome.pack(fill="both", expand=True)
            current_view["widget"] = welcome

        show_welcome()

        root.mainloop()
        return 0
    except Exception:
        logging.exception("Error al iniciar")
        print(
            f"No se pudo iniciar IPT-Transformer. Consulte {log_dir / 'application.log'}.",
            file=sys.stderr,
        )
        if root is not None:
            root.destroy()
        return 1


if __name__ == "__main__":
    raise SystemExit(main())