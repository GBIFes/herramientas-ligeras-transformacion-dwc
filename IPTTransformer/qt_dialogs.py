"""
qt_dialogs.py
=============
Asistente de normalización (segregación Core/Extensión) en PySide6,
con soporte de IPTDatasetAnalyzer.
"""

from PySide6.QtWidgets import (
    QDialog, QHBoxLayout, QLabel, QListWidget, QMessageBox, QPushButton,
    QComboBox, QVBoxLayout, QWidget,
)

from dwc_manager import get_extension_types
from ipt_analyzer import IPTDatasetAnalyzer
from ipt_model import split_dataset

MARCA_VARIABLE = "⚠️ [VARIABLE] "


class MultiRecordSplitterDialog(QDialog):
    """Asistente iterativo de doble panel para normalización en estrella."""

    def __init__(self, parent, headers, rows, id_col, dataset_name="Core"):
        super().__init__(parent)
        self.setWindowTitle(f"Asistente de Normalización DwC-A ({dataset_name})")
        self.resize(1000, 650)

        self.headers = list(headers)
        self.rows = rows
        self.id_col = id_col
        self.extracted_datasets = []
        self.clean_rows = [list(r) for r in rows]
        self.changed = False
        self.analyzer = IPTDatasetAnalyzer(headers, rows, id_col)
        self._recalcular()

        layout = QVBoxLayout(self)

        self.lbl_titulo = QLabel(f"🔍 Análisis Inteligente para: '{dataset_name}' (ID: {id_col})")
        layout.addWidget(self.lbl_titulo)
        self.lbl_diag = QLabel("")
        self.lbl_diag.setWordWrap(True)
        layout.addWidget(self.lbl_diag)

        layout.addWidget(QLabel(
            "Seleccione los campos del panel izquierdo (Core) y muévalos al panel derecho (Extensión).\n"
            "Los campos marcados como [VARIABLE] contienen múltiples valores por ID."
        ))

        fila_tipo = QHBoxLayout()
        fila_tipo.addWidget(QLabel("Tipo Extensión:"))
        self.combo_ext_type = QComboBox()
        self.combo_ext_type.addItems(get_extension_types())
        if "EMoF" in [self.combo_ext_type.itemText(i) for i in range(self.combo_ext_type.count())]:
            self.combo_ext_type.setCurrentText("EMoF")
        fila_tipo.addWidget(self.combo_ext_type)
        fila_tipo.addStretch()
        layout.addLayout(fila_tipo)

        paneles = QHBoxLayout()
        panel_izq = QWidget()
        layout_izq = QVBoxLayout(panel_izq)
        layout_izq.addWidget(QLabel("📂 Campos en Tabla Core (Disponibles)"))
        self.lb_core = QListWidget()
        self.lb_core.setSelectionMode(QListWidget.MultiSelection)
        layout_izq.addWidget(self.lb_core)
        paneles.addWidget(panel_izq)

        botones = QVBoxLayout()
        btn_der = QPushButton("➡️ Mover")
        btn_der.clicked.connect(self.mover_a_extension)
        botones.addWidget(btn_der)
        btn_izq = QPushButton("⬅️ Regresar")
        btn_izq.clicked.connect(self.mover_a_core)
        botones.addWidget(btn_izq)
        botones.addStretch()
        paneles.addLayout(botones)

        panel_der = QWidget()
        layout_der = QVBoxLayout(panel_der)
        layout_der.addWidget(QLabel("🚀 Campos hacia Nueva Extensión (Rama)"))
        self.lb_ext = QListWidget()
        self.lb_ext.setSelectionMode(QListWidget.MultiSelection)
        layout_der.addWidget(self.lb_ext)
        paneles.addWidget(panel_der)
        layout.addLayout(paneles)

        fila_acciones = QHBoxLayout()
        btn_ejecutar = QPushButton("⚡ Ejecutar Segregación y Salvar Rama")
        btn_ejecutar.clicked.connect(self.ejecutar_segregacion)
        fila_acciones.addWidget(btn_ejecutar)
        fila_acciones.addStretch()
        btn_fin = QPushButton("✅ Finalizar Asistente")
        btn_fin.clicked.connect(self.accept)
        fila_acciones.addWidget(btn_fin)
        layout.addLayout(fila_acciones)

        self._poblar_listas()
        self._refrescar_diagnostico()

    # ---------------- helpers ----------------

    def _nombre_limpio(self, texto):
        return texto.replace(MARCA_VARIABLE, "").strip()

    def _poblar_listas(self):
        self.current_core_headers = [h for h in self.headers if h.lower() != self.id_col.lower()]
        self.current_ext_headers = []
        self.lb_core.clear()
        self.lb_ext.clear()
        for h in self.current_core_headers:
            self.lb_core.addItem(f"{MARCA_VARIABLE}{h}" if h in self.varying_cols else f"   {h}")

    def _recalcular(self):
        self.duplicate_rows = self.analyzer.filtrar_duplicados()
        self.varying_cols = self.analyzer.detectar_columnas_variables(self.duplicate_rows)
        self.resumen_analisis = self.analyzer.generar_resumen_analisis()

    def _refrescar_diagnostico(self):
        self.lbl_diag.setText(self.resumen_analisis["diagnostico_texto"])
        color = "#d9534f" if self.resumen_analisis["sugiere_jerarquia"] else "#289530"
        self.lbl_diag.setStyleSheet(f"color: {color}; font-style: italic;")

    def _seleccion(self, lista):
        return [self._nombre_limpio(lista.item(i).text())
                for i in range(lista.count()) if lista.item(i).isSelected()]

    def mover_a_extension(self):
        for nombre in self._seleccion(self.lb_core):
            if nombre in self.current_core_headers:
                self.current_core_headers.remove(nombre)
            if nombre not in self.current_ext_headers:
                self.current_ext_headers.append(nombre)
        self._poblar_con_estado()

    def mover_a_core(self):
        for nombre in self._seleccion(self.lb_ext):
            if nombre in self.current_ext_headers:
                self.current_ext_headers.remove(nombre)
            if nombre not in self.current_core_headers:
                self.current_core_headers.append(nombre)
        self._poblar_con_estado()

    def _poblar_con_estado(self):
        self.lb_core.clear()
        for h in self.current_core_headers:
            self.lb_core.addItem(f"{MARCA_VARIABLE}{h}" if h in self.varying_cols else f"   {h}")
        self.lb_ext.clear()
        for h in self.current_ext_headers:
            self.lb_ext.addItem(f"{MARCA_VARIABLE}{h}" if h in self.varying_cols else f"   {h}")

    def ejecutar_segregacion(self):
        if not self.current_ext_headers:
            QMessageBox.warning(self, "Aviso", "No ha seleccionado ninguna columna para la extensión.")
            return
        try:
            headers, rows, extension = split_dataset(
                self.headers, self.rows, self.id_col,
                list(self.current_ext_headers), self.combo_ext_type.currentText()
            )
        except ValueError as exc:
            QMessageBox.warning(self, "Normalización no aplicada", str(exc))
            return
        self.extracted_datasets.append(extension)
        self.headers, self.rows = headers, rows
        self.clean_rows = [list(r) for r in rows]
        self.changed = True
        self.analyzer = IPTDatasetAnalyzer(headers, rows, self.id_col)
        self._recalcular()
        self._poblar_listas()
        self._refrescar_diagnostico()
        if not self.duplicate_rows:
            QMessageBox.information(self, "Normalización Completa",
                                    "¡Ya no quedan registros duplicados en esta tabla!")
            self.accept()
