"""
qt_derived_columns.py
=====================
Diálogo PySide6 para derivar columnas nuevas a partir de una columna
"verbatim" (altitud, fecha del evento). Reutiliza los intérpretes de
ipt_derived_columns y permite editar las propuestas directamente en la tabla.
"""

from datetime import date

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QHBoxLayout, QHeaderView, QLabel,
    QLineEdit, QMessageBox, QPushButton, QTableWidget, QTableWidgetItem,
    QVBoxLayout, QWidget,
)

from ipt_derived_columns import (
    CASO_ALTITUD, CASO_FECHA,
    analizar_altitud, analizar_fecha_evento,
    es_columna_altitud, es_columna_fecha,
)

SIN_INTERPRETAR_BG = "#ffe3e3"
EDITADO_BG = "#fff6d6"


def _iso_de(comp):
    y = comp["year"]
    if comp["precision"] == "y":
        return str(y)
    if comp["precision"] == "m":
        return f"{y}-{comp['month']:02d}"
    return f"{y}-{comp['month']:02d}-{comp['day']:02d}"


def _ordinal_de(comp):
    if comp["precision"] != "d" or "day" not in comp:
        return None
    return date(comp["year"], comp["month"], comp["day"]).timetuple().tm_yday


class DerivedColumnsDialog(QDialog):
    """Deriva columnas nuevas a partir de una verbatim, con edición previa."""

    def __init__(self, parent, headers, rows):
        super().__init__(parent)
        self.setWindowTitle("➕ Insertar columnas derivadas")
        self.resize(1050, 680)

        self.headers = list(headers)
        self.rows = [list(r) for r in rows]
        self.edits = {}      # (fila, columna) -> valor editado manualmente
        self.result = None   # (nuevos_headers, nuevas_filas)
        self.propuestas = {}
        self._cargando = False

        layout = QVBoxLayout(self)

        fila1 = QHBoxLayout()
        fila1.addWidget(QLabel("Tipo de derivación:"))
        self.combo_caso = QComboBox()
        self.combo_caso.addItems([CASO_ALTITUD, CASO_FECHA])
        self.combo_caso.currentTextChanged.connect(self._cambio_caso)
        fila1.addWidget(self.combo_caso)
        self.frame_parametros = QWidget()
        self.layout_parametros = QHBoxLayout(self.frame_parametros)
        self.layout_parametros.setContentsMargins(0, 0, 0, 0)
        fila1.addWidget(self.frame_parametros)
        fila1.addStretch()
        layout.addLayout(fila1)

        fila2 = QHBoxLayout()
        fila2.addWidget(QLabel("Columna origen:"))
        self.combo_origen = QComboBox()
        self.combo_origen.addItems(self.headers)
        fila2.addWidget(self.combo_origen)
        self.btn_analizar = QPushButton("🔍 Analizar valores")
        self.btn_analizar.clicked.connect(self.analizar)
        fila2.addWidget(self.btn_analizar)
        fila2.addStretch()
        layout.addLayout(fila2)

        self.lbl_resumen = QLabel("")
        self.lbl_resumen.setWordWrap(True)
        layout.addWidget(self.lbl_resumen)

        self.tabla = QTableWidget()
        self.tabla.itemChanged.connect(self._celda_editada)
        layout.addWidget(self.tabla)

        fila3 = QHBoxLayout()
        btn_ok = QPushButton("✅ Insertar columnas")
        btn_ok.clicked.connect(self.aceptar)
        fila3.addWidget(btn_ok)
        fila3.addStretch()
        btn_cancel = QPushButton("Cancelar")
        btn_cancel.clicked.connect(self.reject)
        fila3.addWidget(btn_cancel)
        layout.addLayout(fila3)

        self._cambio_caso()

    # ---------------- configuración según caso ----------------

    def _cambio_caso(self):
        while self.layout_parametros.count():
            item = self.layout_parametros.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        self.edits = {}
        self.cols_destino = []
        self.checks = {}

        if self.var_caso_altitud():
            preferida = next((h for h in self.headers if es_columna_altitud(h)), None)
            if preferida:
                self.combo_origen.setCurrentText(preferida)
            self.var_min = QLineEdit("minimumElevationInMeters")
            self.var_max = QLineEdit("maximumElevationInMeters")
            self.layout_parametros.addWidget(QLabel("Nueva columna mín:"))
            self.layout_parametros.addWidget(self.var_min)
            self.layout_parametros.addWidget(QLabel("Nueva columna máx:"))
            self.layout_parametros.addWidget(self.var_max)
            self.destino_fijo = True
        else:
            preferida = next((h for h in self.headers if es_columna_fecha(h)), None)
            if preferida:
                self.combo_origen.setCurrentText(preferida)
            for col in ("eventDate", "year", "month", "day",
                        "startDayOfYear", "endDayOfYear", "eventRemarks"):
                check = QCheckBox(col)
                check.setChecked(col in ("eventDate", "year", "month", "day"))
                self.layout_parametros.addWidget(check)
                self.checks[col] = check
            self.destino_fijo = False
        self._limpiar_preview()

    def var_caso_altitud(self):
        return self.combo_caso.currentText() == CASO_ALTITUD

    def _columnas_elegidas(self):
        if self.destino_fijo:
            return [v.text().strip() for v in (self.var_min, self.var_max) if v.text().strip()]
        return [c for c, check in self.checks.items() if check.isChecked()]

    # ---------------- análisis ----------------

    def _limpiar_preview(self):
        self._cargando = True
        self.tabla.clear()
        self.tabla.setRowCount(0)
        self.tabla.setColumnCount(0)
        self._cargando = False

    def _propuesta_de(self, clave, columnas):
        if self.var_caso_altitud():
            minimo, maximo, nota = analizar_altitud(clave)
            return {columnas[0]: minimo, columnas[1]: maximo, "nota": nota}
        propuesta = analizar_fecha_evento(clave)
        return {c: propuesta.get(c, "") for c in columnas} | {"nota": propuesta.get("nota", "")}

    def analizar(self):
        origen = self.combo_origen.currentText()
        if not origen:
            return
        idx = self.headers.index(origen)
        columnas = self._columnas_elegidas()
        if not columnas:
            QMessageBox.warning(self, "Aviso", "Selecciona al menos una columna de destino.")
            return
        if self.destino_fijo and len(set(columnas)) != len(columnas):
            QMessageBox.warning(self, "Aviso", "Los nombres de las columnas nuevas deben ser distintos.")
            return

        self.propuestas = {}
        for fila in self.rows:
            clave = str(fila[idx]).strip()
            if clave and clave not in self.propuestas:
                self.propuestas[clave] = self._propuesta_de(clave, columnas)

        encabezados = ["Fila", f"Original ({origen})"] + columnas + ["Interpretación"]
        self._limpiar_preview()
        self.tabla.setColumnCount(len(encabezados))
        self.tabla.setHorizontalHeaderLabels(encabezados)
        self.tabla.horizontalHeader().setSectionResizeMode(QHeaderView.Interactive)

        indices_existentes = {c: self.headers.index(c) for c in columnas if c in self.headers}

        filas_con_datos = 0
        no_interpretadas = 0
        self._cargando = True
        for i, fila in enumerate(self.rows):
            clave = str(fila[idx]).strip()
            if not clave:
                continue
            filas_con_datos += 1
            propuesta = self.propuestas[clave]
            if propuesta.get("nota", "").startswith("sin interpretar"):
                no_interpretadas += 1

            valores = [str(i + 1), clave]
            for col in columnas:
                editada = self.edits.get((i, col))
                prop = editada if editada is not None else propuesta.get(col, "")
                existente = str(fila[indices_existentes[col]]) if col in indices_existentes else ""
                if existente.strip():
                    valores.append(existente if prop in ("", existente) else f"{existente} [{prop}]")
                else:
                    valores.append(prop)
            nota = propuesta.get("nota", "")
            if any((i, c) in self.edits for c in columnas):
                nota += " (editado)"

            fila_tabla = self.tabla.rowCount()
            self.tabla.insertRow(fila_tabla)
            for j, valor in enumerate(valores):
                item = QTableWidgetItem(str(valor))
                if j in (0, 1, len(valores) - 1):
                    item.setFlags(item.flags() & ~Qt.ItemIsEditable)
                if nota.startswith("sin interpretar"):
                    item.setBackground(SIN_INTERPRETAR_BG)
                elif "(editado)" in nota:
                    item.setBackground(EDITADO_BG)
                self.tabla.setItem(fila_tabla, j, item)
        self._cargando = False
        self.tabla.resizeColumnsToContents()

        texto = f"{filas_con_datos} filas con datos, {no_interpretadas} sin interpretar."
        ya_existentes = [c for c in columnas if c in self.headers]
        if ya_existentes:
            texto += (f"  Columnas ya existentes: {', '.join(ya_existentes)} "
                      "(no se muestran arriba si coincide; sus celdas vacías sí se rellenan).")
        self.lbl_resumen.setText(texto)
        self.lbl_resumen.setStyleSheet("color: #d9534f;" if no_interpretadas else "color: #289530;")

    def _celda_editada(self, item):
        if self._cargando or item.row() < 0:
            return
        columna = item.column()
        if columna < 2 or columna >= self.tabla.columnCount() - 1:
            return
        col = self._columnas_elegidas()[columna - 2]
        fila_i = int(self.tabla.item(item.row(), 0).text()) - 1
        valor = item.text().strip()
        if "[" in valor and valor.endswith("]"):
            valor = valor[valor.rindex("[") + 1:-1]
        self.edits[(fila_i, col)] = valor
        self._refrescar_estilos()

    def _refrescar_estilos(self):
        self._cargando = True
        col_count = self.tabla.columnCount()
        for r in range(self.tabla.rowCount()):
            item_nota = self.tabla.item(r, col_count - 1)
            nota = item_nota.text() if item_nota else ""
            fila_i = int(self.tabla.item(r, 0).text()) - 1
            editado = any((fila_i, c) in self.edits for c in self._columnas_elegidas())
            color = EDITADO_BG if editado else (
                SIN_INTERPRETAR_BG if nota.startswith("sin interpretar") else None)
            for c in range(col_count):
                item = self.tabla.item(r, c)
                if item:
                    item.setBackground(color) if color else item.setData(Qt.BackgroundRole, None)
        self._cargando = False

    # ---------------- aceptar ----------------

    def aceptar(self):
        origen = self.combo_origen.currentText()
        if not self.propuestas:
            QMessageBox.warning(self, "Aviso", "Analiza primero los valores.")
            return
        columnas = self._columnas_elegidas()
        if not columnas:
            QMessageBox.warning(self, "Aviso", "Selecciona al menos una columna de destino.")
            return
        if self.destino_fijo and len(set(columnas)) != len(columnas):
            QMessageBox.warning(self, "Aviso", "Los nombres de las columnas nuevas deben ser distintos.")
            return
        duplicadas = [c for c in columnas if c in self.headers]
        insertar = [c for c in columnas if c not in self.headers]
        if not insertar:
            QMessageBox.information(
                self, "Nada que insertar",
                "Todas las columnas seleccionadas ya existen. "
                "Solo se rellenarán las celdas vacías de esas columnas si continúas."
            )

        pendientes = [p.get("nota", "") for p in self.propuestas.values()
                      if p.get("nota", "").startswith("sin interpretar")]
        if pendientes:
            respuesta = QMessageBox.question(
                self, "Valores sin interpretar",
                f"Hay {len(pendientes)} valores sin interpretar que quedarán vacíos en las columnas nuevas.\n¿Continuar?",
                QMessageBox.Yes | QMessageBox.No
            )
            if respuesta != QMessageBox.Yes:
                return

        idx = self.headers.index(origen)
        nuevos_headers = list(self.headers)
        for desplazamiento, col in enumerate(insertar, 1):
            nuevos_headers.insert(idx + desplazamiento, col)
        posicion = {c: nuevos_headers.index(c) for c in columnas}

        nuevas_filas = []
        for i, fila in enumerate(self.rows):
            nueva = list(fila)
            clave = str(fila[idx]).strip()
            propuesta = self.propuestas.get(clave, {})
            # Insertar en orden ASCENDENTE de posición para no desplazar
            # las celdas ya colocadas.
            for col in sorted(insertar, key=lambda c: posicion[c]):
                editada = self.edits.get((i, col))
                valor = editada if editada is not None else propuesta.get(col, "")
                nueva.insert(posicion[col], valor)
            # Columnas ya existentes: rellenar solo las celdas vacías.
            for col in duplicadas:
                j = posicion[col]
                if not str(nueva[j]).strip():
                    editada = self.edits.get((i, col))
                    nueva[j] = editada if editada is not None else propuesta.get(col, "")
            nuevas_filas.append(nueva)

        self.result = (nuevos_headers, nuevas_filas)
        self.accept()
