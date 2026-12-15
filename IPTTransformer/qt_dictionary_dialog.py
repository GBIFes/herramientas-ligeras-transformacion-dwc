"""
qt_dictionary_dialog.py
=======================
Consulta del diccionario Darwin Core (términos por Core y Extensión) y
actualización desde un JSON validado, en PySide6.
"""

import json
import os
import shutil
import tempfile

from PySide6.QtWidgets import (
    QComboBox, QDialog, QFileDialog, QHBoxLayout, QHeaderView, QLabel,
    QLineEdit, QMessageBox, QPushButton, QTableWidget, QTableWidgetItem,
    QVBoxLayout,
)

from dwc_manager import get_dictionary_path, load_dwc_database, save_dictionary, validate_dictionary


class DictionaryBrowserDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("📖 Diccionario Darwin Core")
        self.resize(1000, 640)

        self.db = load_dwc_database()

        layout = QVBoxLayout(self)

        fila1 = QHBoxLayout()
        fila1.addWidget(QLabel("Categoría:"))
        self.combo_categoria = QComboBox()
        self.combo_categoria.addItems(["Cores", "Extensions"])
        self.combo_categoria.currentTextChanged.connect(self.refrescar_componentes)
        fila1.addWidget(self.combo_categoria)
        fila1.addWidget(QLabel("Tipo DwC-A:"))
        self.combo_componente = QComboBox()
        self.combo_componente.currentTextChanged.connect(self.rellenar_tabla)
        fila1.addWidget(self.combo_componente)
        fila1.addWidget(QLabel("Buscar:"))
        self.entrada_buscar = QLineEdit()
        self.entrada_buscar.textChanged.connect(lambda _t: self.rellenar_tabla())
        fila1.addWidget(self.entrada_buscar)
        fila1.addStretch()
        btn_actualizar = QPushButton("📥 Actualizar desde JSON...")
        btn_actualizar.clicked.connect(self.actualizar_desde_json)
        fila1.addWidget(btn_actualizar)
        layout.addLayout(fila1)

        self.lbl_info = QLabel("")
        self.lbl_info.setWordWrap(True)
        layout.addWidget(self.lbl_info)

        self.tabla = QTableWidget()
        self.tabla.setColumnCount(3)
        self.tabla.setHorizontalHeaderLabels(["Término", "Definición", "Ejemplo"])
        self.tabla.horizontalHeader().setSectionResizeMode(1, QHeaderView.Stretch)
        self.tabla.setEditTriggers(QTableWidget.NoEditTriggers)
        layout.addWidget(self.tabla)

        self.refrescar_componentes()

    def refrescar_componentes(self):
        componentes = list(self.db.get(self.combo_categoria.currentText(), {}).keys())
        self.combo_componente.blockSignals(True)
        self.combo_componente.clear()
        self.combo_componente.addItems(componentes)
        self.combo_componente.blockSignals(False)
        if componentes:
            self.combo_componente.setCurrentIndex(0)
        self.rellenar_tabla()

    def rellenar_tabla(self):
        self.tabla.setRowCount(0)
        datos = self.db.get(self.combo_categoria.currentText(), {}).get(self.combo_componente.currentText())
        if not isinstance(datos, dict):
            self.lbl_info.setText("Sin datos para este tipo.")
            return
        terminos = datos.get("terms", {})
        filtro = self.entrada_buscar.text().strip().casefold()
        coincidencias = 0
        for termino, meta in terminos.items():
            if filtro and filtro not in termino.casefold() and filtro not in str(meta.get("definition", "")).casefold():
                continue
            fila = self.tabla.rowCount()
            self.tabla.insertRow(fila)
            for col, valor in enumerate((termino, meta.get("definition", ""), meta.get("example", ""))):
                item = QTableWidgetItem(str(valor))
                item.setToolTip(str(valor))
                self.tabla.setItem(fila, col, item)
            coincidencias += 1
        texto = (f"{self.combo_componente.currentText()}: {datos.get('description', '')}  |  "
                 f"{len(terminos)} términos")
        if filtro:
            texto += f" ({coincidencias} coincidencias)"
        self.lbl_info.setText(texto)

    def actualizar_desde_json(self):
        ruta, _ = QFileDialog.getOpenFileName(
            self, "Seleccionar JSON del diccionario", "",
            "JSON (*.json);;Todos los archivos (*.*)"
        )
        if not ruta:
            return
        try:
            with open(ruta, encoding="utf-8-sig") as handle:
                data = validate_dictionary(json.load(handle))
        except Exception as exc:
            QMessageBox.critical(self, "Diccionario no válido", str(exc))
            return

        respuesta = QMessageBox.question(
            self, "Actualizar diccionario",
            f"Se reemplazará el diccionario local por:\n{os.path.basename(ruta)}\n\n"
            "Se guardará antes una copia de seguridad. ¿Continuar?",
            QMessageBox.Yes | QMessageBox.No
        )
        if respuesta != QMessageBox.Yes:
            return
        backup_path = None
        try:
            destino = get_dictionary_path()
            if os.path.exists(destino):
                with tempfile.NamedTemporaryFile(
                    prefix="dwc_dictionary_", suffix=".bak.json",
                    dir=os.path.dirname(destino), delete=False
                ) as backup:
                    backup_path = backup.name
                shutil.copy2(destino, backup_path)
            save_dictionary(data)
        except Exception as exc:
            QMessageBox.critical(self, "Error", f"No se pudo actualizar el diccionario:\n{exc}")
            return
        self.db = load_dwc_database()
        self.refrescar_componentes()
        mensaje = "Diccionario actualizado correctamente."
        if backup_path:
            mensaje += f"\nCopia de seguridad: {backup_path}"
        QMessageBox.information(self, "Diccionario", mensaje)
