"""
qt_welcome.py
=============
Pantalla inicial PySide6: selección e inspección del Core, ramas opcionales
y acceso al diccionario DwC. Al cargar la estrella muestra el visor.
"""

import os

from PySide6.QtWidgets import (
    QComboBox, QFileDialog, QHBoxLayout, QLabel, QListWidget, QMessageBox,
    QPushButton, QStackedWidget, QVBoxLayout, QWidget,
)

from ipt_loader import inspect_file_headers, load_file_data
from dwc_manager import get_core_types, get_extension_types
from ipt_analyzer import IPTDatasetAnalyzer
from ipt_model import validate_dataset
from qt_dialogs import MultiRecordSplitterDialog
from qt_dictionary_dialog import DictionaryBrowserDialog
from qt_viewer import ViewerWindow

IDS_PREFERIDOS = {"Taxon": "taxonID", "Event": "eventID",
                  "Occurrence": "occurrenceID", "MaterialSample": "materialSampleID"}


class WelcomeWidget(QWidget):
    def __init__(self, pila: QStackedWidget):
        super().__init__()
        self.pila = pila
        self.core_file_path = None
        self.core_headers = []
        self.external_extensions = []

        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 20, 20, 20)

        titulo = QLabel("🌟 IPT-Transformer | Normalización y Mapeo Relacional")
        titulo.setStyleSheet("font-size: 16px; font-weight: bold; color: #1f6fb2;")
        layout.addWidget(titulo)
        layout.addWidget(QLabel(
            "Configure el Core y opcionalmente añada ficheros de ramas (extensiones) "
            "para construir la estrella DwC-A."
        ))

        # --- Core ---
        caja_core = QLabel(" 📂 Fichero Core (Tabla Principal) ")
        caja_core.setStyleSheet("font-weight: bold; border: 1px solid #cccccc; padding: 8px;")
        layout.addWidget(caja_core)

        fila_archivo = QHBoxLayout()
        self.lbl_core_file = QLabel("Ningún archivo Core seleccionado")
        self.lbl_core_file.setStyleSheet("color: #777777; font-style: italic;")
        fila_archivo.addWidget(self.lbl_core_file)
        btn_examinar = QPushButton("📁 Examinar Core...")
        btn_examinar.clicked.connect(self.examinar_core)
        fila_archivo.addWidget(btn_examinar)
        btn_dic = QPushButton("📖 Diccionario DwC...")
        btn_dic.clicked.connect(self.abrir_diccionario)
        fila_archivo.addWidget(btn_dic)
        fila_archivo.addStretch()
        layout.addLayout(fila_archivo)

        fila_params = QHBoxLayout()
        fila_params.addWidget(QLabel("Tipo de Core:"))
        self.combo_core_type = QComboBox()
        core_types = get_core_types()
        self.combo_core_type.addItems(core_types)
        if "Taxon" in core_types:
            self.combo_core_type.setCurrentText("Taxon")
        fila_params.addWidget(self.combo_core_type)
        fila_params.addWidget(QLabel("Columna ID Principal:"))
        self.combo_id_col = QComboBox()
        fila_params.addWidget(self.combo_id_col)
        fila_params.addStretch()
        layout.addLayout(fila_params)

        # --- Ramas ---
        caja_ext = QLabel(" 🌿 Ramas / Extensiones Opcionales ")
        caja_ext.setStyleSheet("font-weight: bold; border: 1px solid #cccccc; padding: 8px;")
        layout.addWidget(caja_ext)

        fila_ext = QHBoxLayout()
        fila_ext.addWidget(QLabel("Tipo de Extensión:"))
        self.combo_ext_type = QComboBox()
        ext_types = get_extension_types()
        self.combo_ext_type.addItems(ext_types)
        if "EMoF" in ext_types:
            self.combo_ext_type.setCurrentText("EMoF")
        fila_ext.addWidget(self.combo_ext_type)
        btn_rama = QPushButton("➕ Cargar Fichero de Rama...")
        btn_rama.clicked.connect(self.añadir_rama_externa)
        fila_ext.addWidget(btn_rama)
        fila_ext.addStretch()
        layout.addLayout(fila_ext)

        self.lb_ramas = QListWidget()
        self.lb_ramas.setMaximumHeight(100)
        layout.addWidget(self.lb_ramas)

        layout.addStretch()
        self.btn_cargar = QPushButton("🚀 Cargar Estrella Completa (Core y Ramas)")
        self.btn_cargar.setEnabled(False)
        self.btn_cargar.clicked.connect(self.procesar_y_lanzar)
        layout.addWidget(self.btn_cargar)

        self.visor = None

    # ---------------- acciones ----------------

    def examinar_core(self):
        ruta, _ = QFileDialog.getOpenFileName(
            self, "Seleccionar archivo Core", "",
            "Archivos Tabulares / Texto (*.txt *.csv *.tsv);;Todos los archivos (*.*)"
        )
        if not ruta:
            return
        try:
            headers, _preview = inspect_file_headers(ruta)
            self.core_file_path = ruta
            self.core_headers = headers
            self.lbl_core_file.setText(os.path.basename(ruta))
            self.lbl_core_file.setStyleSheet("color: #28a745; font-weight: bold;")

            self.combo_id_col.blockSignals(True)
            self.combo_id_col.clear()
            self.combo_id_col.addItems(headers)
            self.combo_id_col.blockSignals(False)

            preferido = IDS_PREFERIDOS.get(self.combo_core_type.currentText())
            elegido = next((h for h in headers if preferido and h.casefold() == str(preferido).casefold()),
                           next((h for h in headers if h.casefold().endswith("id")), headers[0] if headers else ""))
            self.combo_id_col.setCurrentText(elegido)
            self.btn_cargar.setEnabled(True)
        except Exception as exc:
            QMessageBox.critical(self, "Error de Lectura", f"No se pudo inspeccionar el Core:\n{exc}")

    def abrir_diccionario(self):
        dialog = DictionaryBrowserDialog(self)
        dialog.exec()
        # Recargar tipos por si el diccionario se actualizó.
        core_types = get_core_types()
        self.combo_core_type.clear()
        self.combo_core_type.addItems(core_types)
        if "Taxon" in core_types:
            self.combo_core_type.setCurrentText("Taxon")
        ext_types = get_extension_types()
        self.combo_ext_type.clear()
        self.combo_ext_type.addItems(ext_types)
        if "EMoF" in ext_types:
            self.combo_ext_type.setCurrentText("EMoF")

    def añadir_rama_externa(self):
        if not self.core_file_path:
            QMessageBox.warning(self, "Core requerido", "Cargue primero el fichero Core.")
            return
        ruta, _ = QFileDialog.getOpenFileName(
            self, "Seleccionar archivo de extensión (Rama)", "",
            "Archivos Tabulares / Texto (*.txt *.csv *.tsv);;Todos los archivos (*.*)"
        )
        if not ruta:
            return
        ext_type = self.combo_ext_type.currentText()
        if not ext_type:
            QMessageBox.warning(self, "Aviso", "Seleccione un tipo de extensión válido.")
            return
        try:
            ext_headers, ext_rows = load_file_data(ruta)
            if not ext_headers:
                raise ValueError("El fichero de rama está vacío o no tiene cabeceras.")

            candidatos = [self.combo_id_col.currentText(), "coreID"]
            fk_col = next((h for c in candidatos for h in ext_headers
                           if h.casefold() == str(c).casefold()), None)
            if fk_col is None:
                from PySide6.QtWidgets import QInputDialog
                fk_col, ok = QInputDialog.getItem(
                    self, "Columna de relación",
                    "Cabecera que contiene los IDs del Core:",
                    ext_headers, 0, False
                )
                if not ok:
                    return
            ext_config = {
                "tipo": ext_type, "fk_col": fk_col,
                "self_id_col": f"{ext_type.lower()}ID", "self_parent_col": "",
                "fields": ext_headers, "rows": ext_rows, "is_hierarchical": False,
                "source_path": ruta,
            }
            self.external_extensions.append(ext_config)
            self.lb_ramas.addItem(f"🌿 Rama [{ext_type}] -> {os.path.basename(ruta)} ({len(ext_rows)} registros)")
        except Exception as exc:
            QMessageBox.critical(self, "Error", f"No se pudo cargar el fichero de rama:\n{exc}")

    def procesar_y_lanzar(self):
        if not self.core_file_path:
            return
        core_type = self.combo_core_type.currentText()
        id_col = self.combo_id_col.currentText()
        if not id_col:
            QMessageBox.warning(self, "Aviso", "Debe seleccionar una columna para el ID principal del Core.")
            return
        try:
            headers, rows = load_file_data(self.core_file_path)
            analyzer = IPTDatasetAnalyzer(headers, rows, id_col)
            duplicados = analyzer.filtrar_duplicados()
            generated_exts = []

            if duplicados:
                respuesta = QMessageBox.question(
                    self, "IDs Duplicados en Core",
                    f"Se han detectado registros duplicados en la columna '{id_col}' del Core.\n\n"
                    "¿Desea abrir el asistente de normalización para extraer ramas adicionales automáticamente?",
                    QMessageBox.Yes | QMessageBox.No
                )
                if respuesta == QMessageBox.Yes:
                    dialog = MultiRecordSplitterDialog(self, headers, rows, id_col, dataset_name=core_type)
                    dialog.exec()
                    if dialog.changed:
                        rows = dialog.clean_rows
                        headers = dialog.headers
                    generated_exts = dialog.extracted_datasets

            all_extensions = self.external_extensions + generated_exts
            errors = validate_dataset({"fields": headers, "rows": rows, "id_col": id_col}, is_core=True)
            if errors:
                QMessageBox.critical(self, "Core no válido", "\n".join(errors))
                return
            core_ids = {str(row[headers.index(id_col)]) for row in rows}
            for extension in all_extensions:
                errores = validate_dataset(extension, core_ids=core_ids)
                if errores:
                    raise ValueError(f"Extensión {extension['tipo']}: " + "\n".join(errores))

            self.abrir_visor(headers, rows, core_type, id_col, all_extensions)
        except Exception as exc:
            QMessageBox.critical(self, "Error", f"No se pudo procesar el dataset:\n{exc}")

    def abrir_visor(self, headers, rows, core_type, id_col, ext_configs):
        core_config = {"tipo": core_type, "id_col": id_col, "fields": headers, "rows": rows}
        datasets_config = [core_config] + list(ext_configs)

        if self.visor is None:
            self.visor = ViewerWindow(self.pila, volver_callback=self._volver_a_bienvenida)
            self.pila.addWidget(self.visor)
        self.visor.load_datasets(datasets_config, self.core_file_path, core_config, ext_configs)
        self.pila.setCurrentWidget(self.visor)

    def _volver_a_bienvenida(self):
        self.pila.setCurrentWidget(self)
