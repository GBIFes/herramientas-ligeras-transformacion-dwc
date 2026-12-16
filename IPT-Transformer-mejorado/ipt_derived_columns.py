"""
ipt_derived_columns.py
======================
Asistente para derivar columnas nuevas a partir de una columna "verbatim".
Casos implementados:
  - Altitud: verbatimElevation/verbatimAltitude -> minimum/maximumElevationInMeters
    (rangos, unidades antiguas: pies, yardas, brazas).
  - Fecha del evento: verbatimEventDate -> eventDate (rango con "/"), year,
    month, day, startDayOfYear, endDayOfYear según las reglas DwC:
      * rango de días en el mismo mes: year y month rellenos, day vacío
      * rango de meses en el mismo año: year relleno, month y day vacíos
      * rango de años: year, month y day vacíos
      * fecha simple: year, month y day rellenos
    Si el valor no puede interpretarse se propone registrarlo en eventRemarks.

Flujo: analizar los valores registrados -> proponer -> editar manualmente
(doble clic) -> insertar las columnas nuevas a continuación de la original.
Las columnas destino que ya existen no se modifican automáticamente: la vista
previa muestra el valor existente y el propuesto entre corchetes.
"""

import re
from datetime import datetime

import tkinter as tk
from tkinter import ttk, messagebox, simpledialog

from ui_copy import enable_tree_copy, enable_label_copy


# --------------------------------------------------------------------------
# Intérprete de altitudes
# --------------------------------------------------------------------------

_FACTORES = (
    (r"braza|brazas|fathom", 1.8288, "brazas"),
    (r"\byd\b|yarda|yard", 0.9144, "yardas"),
    (r"\bft\b|ft\.|feet|foot|pies|pie\b|'", 0.3048, "pies"),
)

_NUM = re.compile(r"\d+(?:[.,]\d+)?")
_SEP_RANGO = re.compile(r"\s*(?:-|–|—|a\b|to\b|al\b|/)\s*")
_MILES = re.compile(r"^\d{1,3}(?:\.\d{3})+$")


def _a_float(texto):
    """Convierte '1.234,5' / '1,500' / '500.5' respetando separadores verosímiles."""
    t = texto.strip().replace(" ", "")
    if "," in t and "." in t:
        t = t.replace(".", "").replace(",", ".")
    elif "," in t:
        parte = t.split(",")[-1]
        t = t.replace(",", "") if len(parte) == 3 else t.replace(",", ".")
    if _MILES.match(t):
        t = t.replace(".", "")
    return float(t)


def _formatear(valor):
    if valor is None:
        return ""
    valor = round(valor, 2)
    if valor == int(valor):
        return str(int(valor))
    return f"{valor:g}"


def analizar_altitud(texto):
    """Interpreta un valor verbatim de altitud.

    Devuelve (minimo, maximo, nota) en metros como texto. El guion entre dos
    números se interpreta como separador de rango, nunca como signo negativo.
    """
    original = str(texto).strip()
    if not original:
        return "", "", "vacío"

    bajo = original.lower()
    factor, unidad = 1.0, "metros"
    for patron, f, nombre in _FACTORES:
        if re.search(patron, bajo):
            factor, unidad = f, nombre
            break

    # Números sin signo: el guion se trata como separador de rango.
    numeros = _NUM.findall(bajo)
    if not numeros:
        return "", "", "sin números"

    valores = [_a_float(n) * factor for n in numeros]
    if _SEP_RANGO.search(bajo) and len(valores) >= 2:
        minimo, maximo = min(valores[:2]), max(valores[:2])
        nota = f"rango ({unidad})" if factor != 1.0 else "rango"
    else:
        minimo = maximo = valores[0]
        nota = f"ok ({unidad})" if factor != 1.0 else "ok"
        if len(valores) > 1:
            nota += "; se usa el primer valor"

    return _formatear(minimo), _formatear(maximo), nota


def analizar_columna_altitud(valores):
    propuesta = {}
    for valor in valores:
        clave = str(valor)
        if clave not in propuesta:
            propuesta[clave] = analizar_altitud(clave)
    return propuesta


def es_columna_altitud(nombre):
    return bool(re.search(r"verbatim.*(alt|elev)|alt.*verbatim|elev.*verbatim", nombre, re.I))


# --------------------------------------------------------------------------
# Intérprete de fechas de evento
# --------------------------------------------------------------------------

_FORMATOS = (
    ("%Y-%m-%dT%H:%M:%S", "fecha_hora"),
    ("%Y-%m-%dT%H:%M", "fecha_hora"),
    ("%Y-%m-%d %H:%M:%S", "fecha_hora"),
    ("%Y-%m-%d %H:%M", "fecha_hora"),
    ("%d/%m/%Y %H:%M:%S", "fecha_hora"),
    ("%d/%m/%Y %H:%M", "fecha_hora"),
    ("%Y-%m-%d", "fecha"),
    ("%d/%m/%Y", "fecha"),
    ("%d-%m-%Y", "fecha"),
    ("%Y-%m", "mes"),
    ("%m/%Y", "mes"),
    ("%Y", "anio"),
)


def _parsear_parte(texto):
    """Intenta interpretar una parte de fecha; devuelve (datetime, tipo, ISO)."""
    t = str(texto).strip().rstrip("Zz")
    # Normalizar separadores habituales de hora ("06/04/1977 | 13:00").
    t_norm = re.sub(r"\s+", " ", t.replace("|", " ")).strip()
    for candidato in (t, t_norm):
        for formato, tipo in _FORMATOS:
            try:
                dt = datetime.strptime(candidato, formato)
            except ValueError:
                continue
            if tipo == "anio":
                return dt, tipo, dt.strftime("%Y")
            if tipo == "mes":
                return dt, tipo, dt.strftime("%Y-%m")
            if tipo == "fecha_hora":
                return dt, tipo, dt.strftime("%Y-%m-%dT%H:%M:%S")
            return dt, tipo, dt.strftime("%Y-%m-%d")
    return None, None, t


def _ordinario(dt):
    return dt.timetuple().tm_yday


def _componentes_fecha(t):
    """Interpreta d/m/Y, m/Y, Y con '?' como componente desconocido.

    Devuelve un diccionario {year, precision, [month], [day], [day_end]} donde
    precision es 'd', 'm' o 'y'; day_end solo aparece en rangos de días
    (p. ej. "22-26/6/1981"). Devuelve None si no reconoce el formato.
    """
    t = str(t).strip().replace("¿", "?")
    t = re.sub(r"\s+", " ", t).strip(" -–")
    if not t or t.strip("?") == "":
        return None
    if re.fullmatch(r"\d{4}", t):
        return {"year": int(t), "precision": "y"}
    partes = t.split("/")
    if len(partes) == 3:
        d, m, y = (p.strip() for p in partes)
        if not re.fullmatch(r"\d{4}", y):
            return None
        info = {"year": int(y), "precision": "d"}
        if d in ("?", ""):
            info["precision"] = "m"
        elif re.fullmatch(r"\d{1,2}", d) and 1 <= int(d) <= 31:
            info["day"] = int(d)
        elif (rango := re.fullmatch(r"(\d{1,2})\s*[-–a]\s*(\d{1,2})", d)):
            d1, d2 = int(rango[1]), int(rango[2])
            if d1 > d2:
                d1, d2 = d2, d1
            info["day"], info["day_end"] = d1, d2
        else:
            return None
        if m in ("?", ""):
            info["precision"] = "y"
        elif re.fullmatch(r"\d{1,2}", m) and 1 <= int(m) <= 12:
            info["month"] = int(m)
        else:
            return None
        return info
    if len(partes) == 2:
        m, y = (p.strip() for p in partes)
        if not re.fullmatch(r"\d{4}", y):
            return None
        info = {"year": int(y), "precision": "m"}
        if m in ("?", ""):
            info["precision"] = "y"
        elif re.fullmatch(r"\d{1,2}", m) and 1 <= int(m) <= 12:
            info["month"] = int(m)
        else:
            return None
        return info
    return None


def _iso_de(comp):
    """Construye la representación ISO de una fecha simple interpretada."""
    y = comp["year"]
    if comp["precision"] == "y":
        return str(y)
    if comp["precision"] == "m":
        return f"{y}-{comp['month']:02d}"
    return f"{y}-{comp['month']:02d}-{comp['day']:02d}"


def _ordinal_de(comp):
    """Día del año de una fecha con día conocido, o None."""
    from datetime import date
    if comp["precision"] != "d" or "day" not in comp:
        return None
    return date(comp["year"], comp["month"], comp["day"]).timetuple().tm_yday


def _interpretar_simple(t):
    """Devuelve el diccionario de componentes de una fecha simple, o None."""
    comp = _componentes_fecha(t)
    if comp is not None:
        return comp
    dt, tipo, _ = _parsear_parte(t)
    if dt is None:
        return None
    comp = {"year": dt.year, "precision": "d" if tipo in ("fecha", "fecha_hora") else ("m" if tipo == "mes" else "y")}
    if comp["precision"] == "d":
        comp["month"], comp["day"] = dt.month, dt.day
    elif comp["precision"] == "m":
        comp["month"] = dt.month
    return comp


def analizar_fecha_evento(texto):
    """Interpreta un valor verbatim de fecha de evento según las reglas DwC.

    Devuelve un diccionario con claves eventDate, year, month, day,
    startDayOfYear, endDayOfYear y nota. Reglas aplicadas:
      - '?' / '¿' indican componente desconocido (se deja la celda vacía).
      - La conjunción "a" (también '-', '/' entre dos fechas) indica rango.
      - Cuando hay separadores mezclados (- y /), se interpreta cuál separa
        componentes de la fecha y cuál separa las dos fechas del rango.
    """
    original = str(texto).strip()
    vacio = {c: "" for c in ("eventDate", "year", "month", "day",
                             "startDayOfYear", "endDayOfYear")}
    if not original:
        resultado = dict(vacio)
        resultado["nota"] = "vacío"
        return resultado

    t = original.replace("¿", "?")
    # Extraer horas (pueden ser una hora o un rango "11:00-15:00").
    horas = re.findall(r"\d{1,2}:\d{2}(?::\d{2})?", t)
    t_fecha = re.sub(r"\d{1,2}:\d{2}(?::\d{2})?", " ", t)
    t_fecha = re.sub(r"\s+", " ", t_fecha).strip(" -–|")

    # 1) Fecha simple (posible rango de días dentro del mismo mes).
    comp = _interpretar_simple(t_fecha)
    if comp is not None:
        resultado = dict(vacio)
        iso = _iso_de(comp)
        if "day_end" in comp:
            # Rango de días: 22-26/6/1981 -> 1981-06-22/1981-06-26
            inicio = f"{comp['year']}-{comp['month']:02d}-{comp['day']:02d}"
            fin = f"{comp['year']}-{comp['month']:02d}-{comp['day_end']:02d}"
            resultado["eventDate"] = f"{inicio}/{fin}"
            resultado["year"] = str(comp["year"])
            resultado["month"] = str(comp["month"])
            resultado["startDayOfYear"] = str(_ordinal_de(comp))
            comp_fin = dict(comp)
            comp_fin["day"] = comp_fin.pop("day_end")
            resultado["endDayOfYear"] = str(_ordinal_de(comp_fin))
            resultado["nota"] = "rango de días: year/month rellenos, day vacío"
            return resultado

        resultado["eventDate"] = iso
        resultado["year"] = str(comp["year"])
        if comp["precision"] == "d":
            resultado["month"] = str(comp["month"])

            ordinal = str(_ordinal_de(comp))
            if len(horas) == 1:
                resultado["eventDate"] = f"{iso}T{horas[0]}"
                resultado["nota"] = "fecha simple con hora"
            elif len(horas) >= 2:
                resultado["eventDate"] = f"{iso}T{horas[0]}/{iso}T{horas[1]}"
                resultado["nota"] = "rango horario intradía"
            else:
                resultado["nota"] = "fecha simple"
            resultado["day"] = str(comp["day"])
            resultado["startDayOfYear"] = ordinal
            resultado["endDayOfYear"] = ordinal
        elif comp["precision"] == "m":
            resultado["nota"] = "año y mes (día desconocido o ausente)"
        else:
            resultado["nota"] = "año"
        return resultado

    # 2) Rango entre dos fechas: primero la conjunción "a", luego una barra,
    #    luego un guion que separe dos fechas completas (nunca componentes).
    partes_rango = None
    for separador in (r"\s+a(?:l)?\s+", "/", r"[-–]"):
        if separador == "/":
            if t_fecha.count("/") != 1:
                continue
            trozos = t_fecha.split("/")
        else:
            trozos = re.split(separador, t_fecha)
        if len(trozos) != 2:
            continue
        c1, c2 = _interpretar_simple(trozos[0]), _interpretar_simple(trozos[1])
        if c1 is not None and c2 is not None:
            partes_rango = (c1, c2)
            break

    if partes_rango is not None:
        c1, c2 = partes_rango
        resultado = dict(vacio)
        iso1, iso2 = _iso_de(c1), _iso_de(c2)
        if len(horas) >= 2:
            iso1, iso2 = f"{iso1}T{horas[0]}", f"{iso2}T{horas[1]}"
        resultado["eventDate"] = f"{iso1}/{iso2}"
        inicio, fin = _ordinal_de(c1), _ordinal_de(c2)
        if inicio is not None and fin is not None:
            resultado["startDayOfYear"] = str(inicio)
            resultado["endDayOfYear"] = str(fin)
        if c1["year"] != c2["year"]:
            nota = "rango multi-año: year/month/day vacíos"
        elif c1["precision"] == "d" and c2["precision"] == "d" and c1["month"] != c2["month"]:
            resultado["year"] = str(c1["year"])
            nota = "rango multi-mes: year relleno, month/day vacíos"
        elif c1["precision"] == "d" and c2["precision"] == "d":
            resultado["year"] = str(c1["year"])
            resultado["month"] = str(c1["month"])
            nota = "rango de días: year/month rellenos, day vacío"
        else:
            nota = "rango parcial (día desconocido)"
        resultado["nota"] = nota
        return resultado

    # 3) Sin interpretar: se conserva el original en eventRemarks.
    resultado = dict(vacio)
    resultado["nota"] = "sin interpretar"
    resultado["eventRemarks"] = original
    return resultado


def es_columna_fecha(nombre):
    return bool(re.search(r"verbatim.*date|verbatim.*fecha|fecha.*verbatim|date.*verbatim", nombre, re.I))


# --------------------------------------------------------------------------
# Diálogo genérico de columnas derivadas
# --------------------------------------------------------------------------

CASO_ALTITUD = "Altitud (minimum/maximumElevationInMeters)"
CASO_FECHA = "Fecha del evento (eventDate, year, month, day...)"

_COLS_FECHA = ("eventDate", "year", "month", "day",
               "startDayOfYear", "endDayOfYear", "eventRemarks")


class DerivedColumnDialog(tk.Toplevel):
    """Deriva columnas nuevas a partir de una verbatim, con análisis y edición previa."""

    def __init__(self, parent, headers, rows):
        super().__init__(parent)
        self.title("➕ Insertar columnas derivadas")
        self.geometry("1000x660")
        try:
            self.grab_set()
        except Exception:
            pass

        self.headers = list(headers)
        self.rows = [list(r) for r in rows]
        self.edits = {}       # (fila, columna) -> valor editado manualmente
        self.result = None    # (nuevos_headers, nuevas_filas)

        config = tk.Frame(self, padx=10, pady=6)
        config.pack(fill="x")

        tk.Label(config, text="Tipo de derivación:", font=("Segoe UI", 9, "bold")).pack(side="left", padx=(0, 4))
        self.var_caso = tk.StringVar(value=CASO_ALTITUD)
        combo_caso = ttk.Combobox(config, textvariable=self.var_caso, state="readonly",
                                  values=[CASO_ALTITUD, CASO_FECHA], width=42)
        combo_caso.pack(side="left", padx=(0, 12))
        combo_caso.bind("<<ComboboxSelected>>", lambda e: self._cambio_caso())

        self.frame_parametros = tk.Frame(config)
        self.frame_parametros.pack(side="left")

        fila2 = tk.Frame(self, padx=10)
        fila2.pack(fill="x")

        tk.Label(fila2, text="Columna origen:", font=("Segoe UI", 9, "bold")).pack(side="left", padx=(0, 4))
        self.combo_origen = ttk.Combobox(fila2, state="readonly", width=30, values=self.headers)
        self.combo_origen.pack(side="left", padx=(0, 12))

        tk.Button(fila2, text="🔍 Analizar valores", command=self.analizar).pack(side="left")

        self.lbl_resumen = tk.Label(self, anchor="w", justify="left", font=("Segoe UI", 9, "italic"))
        self.lbl_resumen.pack(fill="x", padx=12)
        # Doble clic copia el resumen del análisis.
        enable_label_copy(self.lbl_resumen)

        self.marco = tk.LabelFrame(
            self, text=" Vista previa (doble clic en una celda propuesta para editarla) ",
            font=("Segoe UI", 9, "bold"), padx=8, pady=8
        )
        self.marco.pack(fill="both", expand=True, padx=10, pady=(2, 8))

        acciones = tk.Frame(self, padx=10, pady=8)
        acciones.pack(fill="x")
        tk.Button(acciones, text="✅ Insertar columnas", command=self.aceptar,
                  bg="#4CAF50", fg="white", font=("Segoe UI", 10, "bold")).pack(side="left")
        tk.Button(acciones, text="Cancelar", command=self.destroy).pack(side="right")

        self.tree = None
        self._cambio_caso(inicial=True)

    # ---------------- configuración según caso ----------------

    def _cambio_caso(self, inicial=False):
        for widget in self.frame_parametros.winfo_children():
            widget.destroy()
        self.cols_destino = []
        self.checks = {}

        if self.var_caso.get() == CASO_ALTITUD:
            preferida = next((h for h in self.headers if es_columna_altitud(h)), None)
            if preferida:
                self.combo_origen.set(preferida)
            elif self.headers:
                self.combo_origen.set(self.headers[0])

            tk.Label(self.frame_parametros, text="Nueva columna mín:").pack(side="left")
            var_min = tk.StringVar(value="minimumElevationInMeters")
            ttk.Entry(self.frame_parametros, textvariable=var_min, width=24).pack(side="left", padx=(2, 8))
            tk.Label(self.frame_parametros, text="Nueva columna máx:").pack(side="left")
            var_max = tk.StringVar(value="maximumElevationInMeters")
            ttk.Entry(self.frame_parametros, textvariable=var_max, width=24).pack(side="left", padx=2)
            self.cols_destino = [var_min, var_max]
            self.destino_fijo = True
        else:
            preferida = next((h for h in self.headers if es_columna_fecha(h)), None)
            if preferida:
                self.combo_origen.set(preferida)
            elif self.headers:
                self.combo_origen.set(self.headers[0])

            for col in _COLS_FECHA:
                var = tk.BooleanVar(value=col in ("eventDate", "year", "month", "day"))
                ttk.Checkbutton(self.frame_parametros, text=col, variable=var).pack(side="left", padx=3)
                self.checks[col] = var
            self.destino_fijo = False

        self.edits = {}
        self._limpiar_preview()
        if not inicial and self.combo_origen.get():
            self.analizar()

    def _columnas_elegidas(self):
        if self.destino_fijo:
            return [v.get().strip() for v in self.cols_destino if v.get().strip()]
        return [c for c in _COLS_FECHA if self.checks[c].get()]

    def _limpiar_preview(self):
        """Vacía la vista previa sin destruir el widget (los comandos Tcl
        de un Treeview destruido provocan 'invalid command name')."""
        if not self.tree:
            self.tree = ttk.Treeview(self.marco, show="headings")
            sc_y = ttk.Scrollbar(self.marco, orient="vertical", command=self.tree.yview)
            self.tree.configure(yscrollcommand=sc_y.set)
            sc_y.pack(side="right", fill="y")
            self.tree.pack(fill="both", expand=True)
            self.tree.tag_configure("sin_interpretar", background="#ffe3e3")
            self.tree.tag_configure("editado", background="#fff6d6")
            self.tree.bind("<Double-Button-1>", self._editar_celda)
            enable_tree_copy(self.tree)
        self.tree.delete(*self.tree.get_children())

    # ---------------- análisis ----------------

    def analizar(self):
        origen = self.combo_origen.get()
        if not origen:
            return
        idx = self.headers.index(origen)
        columnas = self._columnas_elegidas()
        if not columnas:
            messagebox.showwarning("Aviso", "Selecciona al menos una columna de destino.", parent=self)
            return
        if self.destino_fijo and len(set(columnas)) != len(columnas):
            messagebox.showwarning("Aviso", "Los nombres de las columnas nuevas deben ser distintos.", parent=self)
            return

        es_fecha = self.var_caso.get() == CASO_FECHA
        # Propuestas por valor original (solo filas con datos).
        self.propuestas = {}
        for fila in self.rows:
            clave = str(fila[idx]).strip()
            if clave and clave not in self.propuestas:
                base = analizar_fecha_evento(clave) if es_fecha else self._propuesta_altitud(clave, columnas)
                self.propuestas[clave] = base

        self._limpiar_preview()
        encabezados = ["Fila", f"Original ({origen})"] + columnas + ["Interpretación"]
        self.tree["columns"] = [f"c{i}" for i in range(len(encabezados))]
        for i, titulo in enumerate(encabezados):
            self.tree.heading(f"c{i}", text=titulo)
            self.tree.column(f"c{i}",
                             width=50 if i == 0 else (220 if i == 1 else (260 if i == len(encabezados) - 1 else 130)),
                             stretch=(i not in (0,)))
        self.tree.column(f"c0", stretch=False)

        indices_existentes = {c: self.headers.index(c) for c in columnas if c in self.headers}

        filas_con_datos = 0
        no_interpretadas = 0
        for i, fila in enumerate(self.rows):
            clave = str(fila[idx]).strip()
            if not clave:
                continue  # Sin datos: no se muestra ni se modifica.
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
            etiqueta = ("editado",) if "(editado)" in nota else (
                () if nota.startswith(("ok", "rango", "fecha", "año", "vacío", "editado")) else ("sin_interpretar",))
            self.tree.insert("", "end", iid=str(i), values=valores, tags=etiqueta)

        texto = f"{filas_con_datos} filas con datos, {no_interpretadas} sin interpretar."
        ya_existentes = [c for c in columnas if c in self.headers]
        if ya_existentes:
            texto += (f"  Columnas ya existentes: {', '.join(ya_existentes)} "
                      "(no se muestran arriba si coincide; sus celdas vacías sí se rellenan).")
        self.lbl_resumen.config(text=texto, fg="#d9534f" if no_interpretadas else "#289530")

    def _propuesta_altitud(self, clave, columnas):
        minimo, maximo, nota = analizar_altitud(clave)
        return {columnas[0]: minimo, columnas[1]: maximo, "nota": nota}

    # ---------------- edición ----------------

    def _editar_celda(self, event):
        item = self.tree.identify_row(event.y)
        columna = self.tree.identify_column(event.x)
        if not item:
            return
        try:
            col_idx = int(columna.replace("#", "")) - 1
        except ValueError:
            return
        columnas = self._columnas_elegidas()
        # Solo las celdas de columnas propuestas (no Fila ni Original ni nota).
        if col_idx < 2 or col_idx >= 2 + len(columnas):
            return
        col = columnas[col_idx - 2]
        fila_i = int(item)
        valor_actual = self.tree.set(item, f"c{col_idx}")
        # Si la celda muestra "existente [propuesto]", se edita el propuesto.
        if "[" in valor_actual and valor_actual.endswith("]"):
            valor_actual = valor_actual[valor_actual.rindex("[") + 1:-1]

        nuevo = simpledialog.askstring(
            "Editar valor propuesto",
            f"Fila {fila_i + 1}, columna '{col}':",
            initialvalue=valor_actual, parent=self
        )
        if nuevo is None:
            return
        self.edits[(fila_i, col)] = nuevo.strip()
        self.analizar()

    # ---------------- aceptar ----------------

    def aceptar(self):
        origen = self.combo_origen.get()
        if not self.propuestas:
            messagebox.showwarning("Aviso", "Analiza primero los valores.", parent=self)
            return
        columnas = self._columnas_elegidas()
        if not columnas:
            messagebox.showwarning("Aviso", "Selecciona al menos una columna de destino.", parent=self)
            return
        if self.destino_fijo and len(set(columnas)) != len(columnas):
            messagebox.showwarning("Aviso", "Los nombres de las columnas nuevas deben ser distintos.", parent=self)
            return
        duplicadas = [c for c in columnas if c in self.headers]
        insertar = [c for c in columnas if c not in self.headers]
        if not insertar:
            messagebox.showinfo(
                "Nada que insertar",
                "Todas las columnas seleccionadas ya existen. "
                "Solo se rellenarán las celdas vacías de esas columnas si continúas.",
                parent=self
            )

        pendientes = [v for p in self.propuestas.values()
                      for v in [p.get("nota", "")]
                      if v.startswith("sin interpretar")]
        if pendientes:
            if not messagebox.askyesno(
                "Valores sin interpretar",
                f"Hay {len(pendientes)} valores sin interpretar que quedarán vacíos en las columnas nuevas.\n¿Continuar?",
                parent=self
            ):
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
            # Columnas nuevas: insertar en orden ASCENDENTE de posición; si se
            # insertara en orden inverso, cada inserción posterior desplazaría
            # las celdas ya colocadas y las columnas quedarían corridas.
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
        self.destroy()
