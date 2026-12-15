"""
qt_viewer.py
============
Visor en esquema de estrella para PySide6: mapeo dinámico, ordenación,
edición de registros, columnas derivadas, reestructuración y exportación.
"""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QAbstractItemView, QCheckBox, QComboBox, QFileDialog, QHBoxLayout,
    QHeaderView, QLabel, QMessageBox, QPushButton, QScrollArea, QSplitter,
    QTabWidget, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget,
)

from dwc_manager import get_term_metadata, get_terms_for_type
from qt_dialogs import MultiRecordSplitterDialog
from qt_derived_columns import DerivedColumnsDialog
from ipt_export import export_project, open_directory
from ipt_model import UNMAPPED

ROL_FILA = Qt.UserRole


class DatasetPanel(QWidget):
    """Tabla + fila de mapeo para un Core o una Extensión."""

    def __init__(self, cfg, is_core, on_row_selected=None, on_structure_change=None):
        super().__init__()
        self.cfg = cfg
        self.is_core = is_core
        self.on_row_selected = on_row_selected
        self.on_structure_change = on_structure_change
        self.fields = list(cfg["fields"])
        self.rows = [list(r) for r in cfg["rows"]]
        self.filtered_rows = list(self.rows)
        self.mapping_combos = []
        self._cargando = False

        self.id_or_fk_col = cfg.get("id_col") if is_core else cfg.get("fk_col")
        self.ipt_terms = get_terms_for_type(cfg["tipo"], is_core=is_core) or \
            ["coreID", "id", "name", "value", "remarks"]

        layout = QVBoxLayout(self)
        layout.setContentsMargins(4, 4, 4, 4)

        cabecera = QHBoxLayout()
        texto = (f"📂 {cfg['tipo']} | {'ID Principal: ' if is_core else 'FK Core: '}"
                 f"{self.id_or_fk_col}")
        lbl = QLabel(f"<b>{texto}</b>  (doble clic en celdas para editar registros)")
        lbl.setStyleSheet("color: #1f6fb2;")
        cabecera.addWidget(lbl)
        btn_derivadas = QPushButton("➕ Columnas derivadas...")
        btn_derivadas.clicked.connect(self.abrir_columnas_derivadas)
        cabecera.addWidget(btn_derivadas)
        if not is_core:
            btn_todos = QPushButton("🔄 Ver Todos")
            btn_todos.clicked.connect(self.quitar_filtro_fk)
            cabecera.addWidget(btn_todos)
        cabecera.addStretch()
        layout.addLayout(cabecera)

        # Fila de mapeo en un área desplazable horizontal.
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFixedHeight(44)
        interior = QWidget()
        self.mapping_layout = QHBoxLayout(interior)
        self.mapping_layout.setContentsMargins(2, 2, 2, 2)
        scroll.setWidget(interior)
        layout.addWidget(scroll)

        self.tabla = QTableWidget()
        self.tabla.setEditTriggers(QAbstractItemView.DoubleClicked)
        self.tabla.setSortingEnabled(True)
        self.tabla.itemChanged.connect(self._celda_editada)
        if is_core:
            self.tabla.itemSelectionChanged.connect(self._seleccion_fila)
        layout.addWidget(self.tabla)

        self._construir_mapeo()
        self._poblar_tabla()

    # ---------------- construcción ----------------

    def _construir_mapeo(self):
        for combo in self.mapping_combos:
            combo.deleteLater()
        self.mapping_combos = []
        while self.mapping_layout.count():
            item = self.mapping_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

        mapping = self.cfg.get("mapping", {})
        for j, col_name in enumerate(self.fields):
            es_fk = (not self.is_core and col_name.lower() == str(self.id_or_fk_col).lower())
            combo = QComboBox()
            combo.addItem(UNMAPPED)
            combo.addItems(self.ipt_terms)
            if es_fk:
                combo.setCurrentText("coreID")
                combo.setEnabled(False)
                combo.setToolTip("🔒 Clave Foránea (FK), mapeada a 'coreID'.")
            else:
                if any(t.lower() == col_name.lower() for t in self.ipt_terms):
                    combo.setCurrentText(next(t for t in self.ipt_terms if t.lower() == col_name.lower()))
                else:
                    combo.setCurrentText(mapping.get(col_name, UNMAPPED))
                combo.setToolTip(self._tooltip_termino(combo.currentText(), col_name))
                combo.currentTextChanged.connect(
                    lambda texto, c=combo, n=col_name: self._mapeo_cambiado(texto, c, n)
                )
            combo.setMinimumWidth(140)
            self.mapping_layout.addWidget(combo)
            self.mapping_combos.append(combo)
        self.mapping_layout.addStretch()
        self.persist_mapping()

    def _tooltip_termino(self, termino, col_name):
        if termino == UNMAPPED:
            return f"Columna: '{col_name}'\nSeleccione un término Darwin Core."
        meta = get_term_metadata(self.cfg["tipo"], termino, is_core=self.is_core)
        return (f"📌 {meta.get('label')}\n\n📖 {meta.get('definition')}\n\n"
                f"💡 Ejemplo: {meta.get('example')}")

    def _mapeo_cambiado(self, texto, combo, col_name):
        if self._cargando or texto == UNMAPPED:
            self.persist_mapping()
            return
        for otra in self.mapping_combos:
            if otra is not combo and otra.currentText() == texto:
                QMessageBox.warning(self, "Término Duplicado", f"El término '{texto}' ya está asignado.")
                combo.blockSignals(True)
                combo.setCurrentText(UNMAPPED)
                combo.blockSignals(False)
                break
        combo.setToolTip(self._tooltip_termino(combo.currentText(), col_name))
        self.persist_mapping()

    def persist_mapping(self):
        self.cfg["mapping"] = {
            field: combo.currentText() for field, combo in zip(self.fields, self.mapping_combos)
        }

    # ---------------- tabla ----------------

    def _poblar_tabla(self):
        self._cargando = True
        self.tabla.setSortingEnabled(False)
        self.tabla.clear()
        self.tabla.setColumnCount(len(self.fields))
        self.tabla.setHorizontalHeaderLabels(self.fields)
        self.tabla.setRowCount(len(self.filtered_rows))
        for i, fila in enumerate(self.filtered_rows):
            idx_real = next(n for n, r in enumerate(self.rows) if r is fila)
            for j, valor in enumerate(fila):
                item = QTableWidgetItem("" if valor is None else str(valor))
                item.setData(ROL_FILA, idx_real)
                self.tabla.setItem(i, j, item)
        self.tabla.setSortingEnabled(True)
        self.tabla.resizeColumnsToContents()
        self._cargando = False

    def _celda_editada(self, item):
        if self._cargando:
            return
        idx_real = item.data(ROL_FILA)
        if idx_real is None or item.column() >= len(self.fields):
            return
        nuevo = item.text()
        self.rows[idx_real][item.column()] = nuevo
        if self.cfg.get("rows") and idx_real < len(self.cfg["rows"]):
            self.cfg["rows"][idx_real][item.column()] = nuevo

    def _seleccion_fila(self):
        if not self.is_core or not self.on_row_selected:
            return
        items = self.tabla.selectedItems()
        if not items:
            return
        idx_real = items[0].data(ROL_FILA)
        try:
            col_id = self.fields.index(self.id_or_fk_col)
            self.on_row_selected(str(self.rows[idx_real][col_id]))
        except (ValueError, IndexError):
            pass

    # ---------------- acciones ----------------

    def actualizar_filas(self, nuevas_filas):
        self.rows = [list(r) for r in nuevas_filas]
        self.cfg["rows"] = [list(r) for r in self.rows]
        self.filtered_rows = list(self.rows)
        self._poblar_tabla()

    def filtrar_por_fk(self, core_id_val):
        try:
            fk = self.fields.index(self.id_or_fk_col)
        except ValueError:
            fk = 0
        self.filtered_rows = [r for r in self.rows if str(r[fk]) == str(core_id_val)]
        self._poblar_tabla()

    def quitar_filtro_fk(self):
        self.filtered_rows = list(self.rows)
        self._poblar_tabla()

    def abrir_columnas_derivadas(self):
        dialog = DerivedColumnsDialog(self, self.fields, self.rows)
        if not dialog.exec():
            return
        if not dialog.result:
            return
        nuevos_headers, nuevas_filas = dialog.result
        self.fields = list(nuevos_headers)
        self.cfg["fields"] = list(self.fields)
        self.cfg["mapping"] = {f: t for f, t in self.cfg.get("mapping", {}).items() if f in self.fields}
        self._construir_mapeo()
        self.actualizar_filas(nuevas_filas)

    def disparar_analizador(self):
        """Abre el asistente de segregación (solo tiene sentido en el Core)."""
        dialog = MultiRecordSplitterDialog(self, self.fields, self.rows,
                                           self.id_or_fk_col, dataset_name=self.cfg["tipo"])
        if not dialog.exec():
            return
        if dialog.changed:
            self.fields = list(dialog.headers)
            self.cfg["fields"] = list(self.fields)
            self.cfg["mapping"] = {f: t for f, t in self.cfg.get("mapping", {}).items() if f in self.fields}
            self._construir_mapeo()
            self.actualizar_filas(dialog.clean_rows)
        for nueva_ext in dialog.extracted_datasets:
            if self.on_structure_change:
                self.on_structure_change(nueva_ext)


class ViewerWindow(QWidget):
    """Ventana de esquema de estrella: panel Core + pestañas de extensiones."""

    def __init__(self, pila, volver_callback):
        super().__init__()
        self.pila = pila
        self.volver_callback = volver_callback
        self.core_config = None
        self.extensions_config = []
        self.original_file_path = None
        self.core_panel = None
        self.ext_panels = []

        layout = QVBoxLayout(self)
        barra = QHBoxLayout()
        titulo = QLabel("<b>🌟 Visor Estrella IPT / Mapeo y Análisis Relacional</b>")
        barra.addWidget(titulo)
        barra.addStretch()
        self.var_excel = QCheckBox("Excel (.xlsx)")
        barra.addWidget(self.var_excel)
        btn_exportar = QPushButton("Guardar / Exportar (TSV, Excel)")
        btn_exportar.clicked.connect(self.ejecutar_guardado_exportacion)
        barra.addWidget(btn_exportar)
        btn_volver = QPushButton("⬅ Volver")
        btn_volver.clicked.connect(self.close_viewer)
        barra.addWidget(btn_volver)
        layout.addLayout(barra)

        self.splitter = QSplitter(Qt.Vertical)
        self.pestañas = QTabWidget()
        self.splitter.addWidget(QWidget())  # hueco del Core (índice 0)
        self.splitter.addWidget(self.pestañas)
        layout.addWidget(self.splitter)

    def load_datasets(self, datasets_config, original_path, core_cfg, ext_cfgs):
        self.original_file_path = original_path
        self.core_config = core_cfg
        self.extensions_config = list(ext_cfgs)
        self.ext_panels = []
        self.pestañas.clear()

        core_cfg = datasets_config[0]
        self.core_panel = DatasetPanel(
            core_cfg, is_core=True,
            on_row_selected=self.on_core_row_selected,
            on_structure_change=self.on_dataset_structure_changed
        )
        # Botón de reestructuración junto al título del Core.
        btn_split = QPushButton("🔍 Analizar/Reestructurar")
        btn_split.clicked.connect(self.core_panel.disparar_analizador)
        barra_core = QHBoxLayout()
        barra_core.addWidget(btn_split)
        barra_core.addStretch()
        contenedor = QWidget()
        v = QVBoxLayout(contenedor)
        v.setContentsMargins(0, 0, 0, 0)
        v.addWidget(self.core_panel)
        v.addLayout(barra_core)
        antiguo = self.splitter.replaceWidget(0, contenedor)
        if antiguo:
            antiguo.deleteLater()

        for ext_cfg in datasets_config[1:]:
            self._añadir_panel_extension(ext_cfg)

    def _añadir_panel_extension(self, ext_cfg):
        panel = DatasetPanel(ext_cfg, is_core=False,
                             on_structure_change=self.on_dataset_structure_changed)
        self.pestañas.addTab(panel, ext_cfg["tipo"])
        self.ext_panels.append(panel)

    def on_core_row_selected(self, core_id_value):
        for panel in self.ext_panels:
            panel.filtrar_por_fk(core_id_value)

    def on_dataset_structure_changed(self, nueva_extension):
        """Una extensión nueva debe apuntar al Core; se valida antes de añadir."""
        if not nueva_extension:
            return
        core_ids = set()
        if self.core_config:
            i = self.core_config["fields"].index(self.core_config["id_col"])
            core_ids = {str(row[i]) for row in self.core_config["rows"]}
        fk_idx = nueva_extension["fields"].index(nueva_extension["fk_col"])
        if any(str(row[fk_idx]) not in core_ids for row in nueva_extension["rows"]):
            QMessageBox.warning(self, "Extensión no válida", "La extensión nueva no está vinculada al Core.")
            return
        if nueva_extension not in self.extensions_config:
            self.extensions_config.append(nueva_extension)
            self._añadir_panel_extension(nueva_extension)

    def ejecutar_guardado_exportacion(self):
        if not self.original_file_path or not self.core_config:
            QMessageBox.warning(self, "Aviso", "No hay datos cargados para exportar.")
            return
        salida = QFileDialog.getExistingDirectory(self, "Seleccionar Directorio de Salida")
        if not salida:
            return
        try:
            carpeta = export_project(
                salida, self.original_file_path, self.core_config,
                self.extensions_config, excel=self.var_excel.isChecked()
            )
        except Exception as exc:
            QMessageBox.critical(self, "Error", f"No se pudo completar la exportación:\n{exc}")
            return
        QMessageBox.information(
            self, "Exportación Exitosa",
            f"Estructura creada correctamente en:\n{carpeta}\n\n"
            "• Copia original en carpeta 'Old'\n"
            "• Tablas y mapeos guardados (project.json).\n"
            "No es un DwC-A completo: no incluye meta.xml ni eml.xml."
        )
        if QMessageBox.question(self, "Abrir Directorio", "¿Desea abrir la carpeta generada?",
                                QMessageBox.Yes | QMessageBox.No) == QMessageBox.Yes:
            try:
                open_directory(carpeta)
            except OSError as exc:
                QMessageBox.warning(self, "Abrir carpeta", str(exc))

    def close_viewer(self):
        respuesta = QMessageBox.question(
            self, "Volver a la carga",
            "Los cambios no exportados se perderán. ¿Desea volver?",
            QMessageBox.Yes | QMessageBox.No
        )
        if respuesta != QMessageBox.Yes:
            return
        self.volver_callback()
