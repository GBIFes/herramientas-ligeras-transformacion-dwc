"""
qt_transformer.py
=================
Versión PySide6 de IPT-Transformer. Entrada: python qt_transformer.py.
Reutiliza la lógica no gráfica de la versión Tkinter (ipt_loader, ipt_model,
ipt_analyzer, ipt_export, dwc_manager, ipt_derived_columns).
"""

import logging
import sys
from pathlib import Path

from PySide6.QtWidgets import QApplication, QMainWindow, QStackedWidget

LOG_DIR = Path.home() / ".ipt_transformer"


def main():
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    logging.basicConfig(
        filename=LOG_DIR / "application.log", level=logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s", encoding="utf-8"
    )

    app = QApplication(sys.argv)
    app.setApplicationName("IPT-Transformer")

    ventana = QMainWindow()
    ventana.setWindowTitle("IPT-Transformer | Normalización y mapeo")
    ventana.resize(1280, 800)
    ventana.setMinimumSize(1024, 660)

    pila = QStackedWidget()
    ventana.setCentralWidget(pila)

    # Import diferido para que los errores de arranque queden en el log.
    from qt_welcome import WelcomeWidget
    bienvenida = WelcomeWidget(pila)
    pila.addWidget(bienvenida)

    ventana.show()
    return app.exec()


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception:
        logging.exception("Error al iniciar")
        print(f"No se pudo iniciar IPT-Transformer. Consulte {LOG_DIR / 'application.log'}.",
              file=sys.stderr)
        raise
