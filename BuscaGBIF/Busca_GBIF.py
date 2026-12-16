"""
===============================================================================
Busca_GBIF.py - Búsqueda masiva de nombres científicos en GBIF (IEPNB)
===============================================================================

Aplicación de escritorio (Tkinter) que:
    1. Lee un CSV/TSV/TXT con identificadores (taxonID) y/o nombres científicos.
    2. Consulta la API de GBIF (/species/match + /species/{key}) en paralelo.
    3. Genera un TSV de salida con el nombre aceptado, una comparación
       (IGUAL / DIFERENTE / NO_ENCONTRADO / ERROR) y todos los campos JSON
       devueltos por GBIF, con prefijos match_ y species_.

Requisitos:
    pip install requests

Estética y funcionalidad basadas en ScrapEIDOS: panel de bienvenida,
scroll global, secciones numeradas en LabelFrames, Combobox de columnas con
autodetección, barra de progreso con etiqueta y botón principal coloreado.
"""

from __future__ import annotations

import csv
import os
import threading
import time
import tkinter as tk
from concurrent.futures import ThreadPoolExecutor
from tkinter import filedialog, messagebox, ttk
from typing import Any, Callable

import requests

# ============================================================
# CONFIGURACIÓN
# ============================================================

GBIF_MATCH_URL = "https://api.gbif.org/v1/species/match"
GBIF_SPECIES_URL = "https://api.gbif.org/v1/species/{}"

MAX_WORKERS = 5          # hilos de consulta simultáneos
REQUEST_TIMEOUT = 15     # segundos por petición
MAX_RETRIES = 3          # reintentos ante error de red o 429/5xx
RETRY_BACKOFF = 1.5      # factor de espera entre reintentos (segundos base)
MIN_INTERVAL = 0.1       # separación mínima entre peticiones globales (s)

USER_AGENT = "Javier-GBIF-Tool/2.0 (Python; CSV batch name matcher)"

session = requests.Session()
session.headers.update({"User-Agent": USER_AGENT})

_rate_lock = threading.Lock()
_last_request_time = 0.0


# ============================================================
# LECTURA Y ESCRITURA DE CSV
# ============================================================

def detectar_codificacion(ruta: str) -> str:
    """Devuelve la primera codificación con la que el archivo se lee sin error."""
    for enc in ("utf-8", "utf-8-sig", "cp1252", "latin-1"):
        try:
            with open(ruta, "r", encoding=enc) as f:
                f.read(4096)
            return enc
        except UnicodeDecodeError:
            continue
    return "latin-1"


def detectar_dialect(ruta: str) -> csv.Dialect:
    """Detecta el delimitador del archivo (con fallback robusto)."""
    encoding = detectar_codificacion(ruta)
    with open(ruta, "r", encoding=encoding, errors="replace", newline="") as f:
        sample = f.read(4096)
    try:
        return csv.Sniffer().sniff(sample)
    except csv.Error:
        primera = sample.splitlines()[0] if sample.splitlines() else ""
        delim = max(("\t", ";", ","), key=primera.count)

        class _Dialect(csv.Dialect):
            delimiter = delim
            quotechar = '"'
            doublequote = True
            skipinitialspace = False
            lineterminator = "\r\n"
            quoting = csv.QUOTE_MINIMAL

        return _Dialect  # type: ignore[return-value]


def leer_csv_codificado(ruta: str) -> tuple[list[list[str]], str]:
    """Lee un CSV/TSV/TXT detectando codificación y delimitador.

    Returns:
        (filas, codificación). La primera fila es la cabecera.

    Raises:
        ValueError: si el archivo está vacío.
    """
    encoding = detectar_codificacion(ruta)
    dialect = detectar_dialect(ruta)

    with open(ruta, "r", encoding=encoding, errors="replace", newline="") as f:
        rows = list(csv.reader(f, delimiter=dialect.delimiter))

    if not rows:
        raise ValueError("El archivo está vacío.")

    return rows, encoding


def escribir_csv_salida(ruta_salida: str, filas: list[list[Any]]) -> None:
    """Escribe las filas en un TSV UTF-8, citando todos los campos."""
    with open(ruta_salida, "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(
            f, delimiter="\t", quotechar='"',
            quoting=csv.QUOTE_ALL, lineterminator="\n",
        )
        writer.writerows(filas)


# ============================================================
# CONSULTA GBIF
# ============================================================

def _get_con_reintentos(url: str, **kwargs: Any) -> dict[str, Any]:
    """GET con reintentos ante errores de red y HTTP 429/5xx."""
    global _last_request_time

    ultimo_error: Exception | None = None
    for intento in range(MAX_RETRIES + 1):
        with _rate_lock:
            espera = MIN_INTERVAL - (time.monotonic() - _last_request_time)
            if espera > 0:
                time.sleep(espera)
            _last_request_time = time.monotonic()

        try:
            r = session.get(url, timeout=REQUEST_TIMEOUT, **kwargs)
            if r.status_code in (429, 500, 502, 503, 504):
                ultimo_error = requests.HTTPError(f"HTTP {r.status_code}")
            else:
                r.raise_for_status()
                return r.json()
        except requests.RequestException as e:
            ultimo_error = e

        if intento < MAX_RETRIES:
            time.sleep(RETRY_BACKOFF ** intento)

    assert ultimo_error is not None
    raise ultimo_error


def buscar_en_gbif(nombre: str) -> dict[str, Any]:
    """Resuelve un nombre científico en GBIF.

    Returns:
        dict con status ("OK" | "NO_MATCH" | "ERROR"), y según el caso
        "match", "species" o "error".
    """
    nombre = nombre.strip()
    if not nombre:
        return {"status": "ERROR", "error": "Nombre vacío en la fila"}

    try:
        data = _get_con_reintentos(GBIF_MATCH_URL, params={"name": nombre})
    except Exception as e:
        return {"status": "ERROR", "error": f"match: {type(e).__name__}: {e}"}

    usage_key = data.get("usageKey")
    if not usage_key:
        return {"status": "NO_MATCH", "match": data}

    try:
        sp = _get_con_reintentos(GBIF_SPECIES_URL.format(usage_key))
    except Exception as e:
        return {"status": "ERROR", "error": f"species: {type(e).__name__}: {e}"}

    return {"status": "OK", "match": data, "species": sp}


# ============================================================
# JSON → FILA TABULAR
# ============================================================

def json_a_fila(taxon_id: str, nombre_original: str, resultado: dict[str, Any]) -> dict[str, Any]:
    """Convierte el resultado de GBIF en una fila de salida plana."""
    fila: dict[str, Any] = {
        "taxonID": taxon_id,
        "scientificName_original": nombre_original,
    }

    if resultado["status"] == "NO_MATCH":
        fila["comparacion"] = "NO_ENCONTRADO"
        return fila

    if resultado["status"] == "ERROR":
        fila["comparacion"] = "ERROR"
        fila["error"] = resultado["error"]
        return fila

    import json as _json

    def plana(v: Any) -> Any:
        if isinstance(v, (dict, list)):
            return _json.dumps(v, ensure_ascii=False)
        if v is None:
            return ""
        return v

    match_json = resultado["match"]
    species_json = resultado["species"]

    nombre_gbif = species_json.get("scientificName", "")
    fila["scientificName_GBIF"] = nombre_gbif

    normalizar = lambda s: " ".join(s.lower().split())
    fila["comparacion"] = (
        "IGUAL" if normalizar(nombre_original) == normalizar(nombre_gbif) else "DIFERENTE"
    )

    for k, v in match_json.items():
        fila[f"match_{k}"] = plana(v)
    for k, v in species_json.items():
        fila[f"species_{k}"] = plana(v)

    return fila


# ============================================================
# PROCESAMIENTO EN HILO SEPARADO
# ============================================================

def procesar_csv(ruta_csv: str, idx_id: int | None, idx_name: int | None,
                 ruta_salida: str, cb: dict[str, Callable]) -> None:
    """Procesa el CSV completo: lee, consulta GBIF en paralelo y escribe el TSV.

    cb admite las claves: log, progreso, estado, fin_exito, fin_error,
    comprobar_cancelado.
    """
    log: Callable[[str], None] = cb["log"]
    progreso: Callable[[int, str], None] = cb["progreso"]

    rows, _enc = leer_csv_codificado(ruta_csv)
    cabecera = rows[0]

    salida_filas: list[dict[str, Any]] = []
    columnas_set: set[str] = {"taxonID", "scientificName_original", "comparacion"}
    omitidas = 0

    executor = ThreadPoolExecutor(max_workers=MAX_WORKERS)
    tareas: list[tuple[int, str, str, Any]] = []

    try:
        for n, row in enumerate(rows[1:], start=2):
            if cb["comprobar_cancelado"]():
                log("⏹ Cancelado por el usuario.\n")
                return
            if not any(c.strip() for c in row):
                continue
            faltan = (idx_id is not None and len(row) <= idx_id) or \
                     (idx_name is not None and len(row) <= idx_name)
            if faltan or (idx_id is None and idx_name is None):
                omitidas += 1
                continue
            taxon_id = row[idx_id].strip() if idx_id is not None else ""
            nombre = row[idx_name].strip() if idx_name is not None else ""
            tareas.append((n, taxon_id, nombre, executor.submit(buscar_en_gbif, nombre)))

        total = len(tareas)
        progreso(0, f"Procesando {total} registros…")

        for completados, (linea, taxon_id, nombre, future) in enumerate(tareas, start=1):
            if cb["comprobar_cancelado"]():
                log("⏹ Cancelado por el usuario.\n")
                return

            resultado = future.result()
            fila = json_a_fila(taxon_id, nombre, resultado)
            salida_filas.append(fila)
            columnas_set.update(fila.keys())

            if resultado["status"] == "OK":
                texto = (f"L{linea} {taxon_id}: {nombre} → "
                         f"{fila.get('scientificName_GBIF', '')} "
                         f"({fila.get('species_key', '')}) [{fila['comparacion']}]\n")
            elif resultado["status"] == "NO_MATCH":
                texto = f"L{linea} {taxon_id}: {nombre} → NO ENCONTRADO\n"
            else:
                texto = f"L{linea} {taxon_id}: {nombre} → ERROR ({resultado['error']})\n"
            log(texto)

            pct = int(completados / total * 100) if total else 100
            progreso(pct, f"Progreso: {completados}/{total} ({pct}%)")
    finally:
        executor.shutdown(wait=False, cancel_futures=True)

    if omitidas:
        log(f"Filas omitidas (vacías o sin datos suficientes): {omitidas}\n")

    columnas = ["taxonID", "scientificName_original", "comparacion"] + sorted(
        c for c in columnas_set if c not in ("taxonID", "scientificName_original", "comparacion")
    )
    filas_finales = [columnas] + [
        [fila.get(c, "") for c in columnas] for fila in salida_filas
    ]
    escribir_csv_salida(ruta_salida, filas_finales)

    cb["fin_exito"](f"Archivo generado:\n{ruta_salida}\n\nRegistros procesados: {len(salida_filas)}")


# ============================================================
# PUNTO DE ENTRADA PRINCIPAL (GUI)
# ============================================================

def main() -> None:
    root = tk.Tk()
    root.title("GBIF Masivo - Resolución de Nombres Científicos")
    root.geometry("760x720")
    root.minsize(680, 620)

    # --- Estructura con Barra de Desplazamiento (Scrollbar) Global ---
    main_canvas = tk.Canvas(root, borderwidth=0, highlightthickness=0)
    scrollbar = ttk.Scrollbar(root, orient="vertical", command=main_canvas.yview)
    scrollable_frame = tk.Frame(main_canvas)

    scrollable_frame.bind(
        "<Configure>",
        lambda e: main_canvas.configure(scrollregion=main_canvas.bbox("all"))
    )

    canvas_window = main_canvas.create_window((0, 0), window=scrollable_frame, anchor="nw")

    def _on_canvas_configure(event):
        main_canvas.itemconfig(canvas_window, width=event.width)

    main_canvas.bind("<Configure>", _on_canvas_configure)
    main_canvas.configure(yscrollcommand=scrollbar.set)

    main_canvas.pack(side="left", fill="both", expand=True)
    scrollbar.pack(side="right", fill="y")

    def _on_mousewheel(event):
        main_canvas.yview_scroll(int(-1 * (event.delta / 120)), "units")

    main_canvas.bind_all("<MouseWheel>", _on_mousewheel)

    # --- Variables de estado ---
    ruta_csv = {"path": None}
    en_ejecucion = False
    cancelado = threading.Event()
    btn_cancelar: tk.Button

    # --- Funciones de Interfaz ---
    def actualizar_estado_boton():
        col_i = combo_id.get().strip()
        col_n = combo_nombre.get().strip()
        if ruta_csv["path"] and (col_i or col_n) and not en_ejecucion:
            btn_run.config(state=tk.NORMAL, bg="#4CAF50")
        else:
            btn_run.config(state=tk.DISABLED, bg="#CCCCCC")

    def seleccionar_csv():
        f = filedialog.askopenfilename(
            title="Selecciona un archivo de entrada",
            filetypes=[("Archivos de datos", "*.csv *.tsv *.txt"), ("Todos", "*.*")]
        )
        if not f:
            return
        ruta_csv["path"] = f
        label_csv.config(text=f)

        try:
            encoding = detectar_codificacion(f)
            dialect = detectar_dialect(f)
            import pandas as pd
            df_temp = pd.read_csv(f, sep=dialect.delimiter, nrows=0,
                                  encoding=encoding, engine="python")
            columnas = list(df_temp.columns)

            combo_id['values'] = ["(Ninguna)"] + columnas
            combo_nombre['values'] = ["(Ninguna)"] + columnas
            combo_id.set("(Ninguna)")
            combo_nombre.set("(Ninguna)")

            # Autodetección de columnas por nombre.
            for col in columnas:
                lcol = col.lower()
                if "taxonid" in lcol.replace("_", "") or lcol in ("id", "taxon_id"):
                    combo_id.set(col)
                elif "scientific" in lcol or "taxon" in lcol or "nombre" in lcol:
                    combo_nombre.set(col)
            # Fallback posicional si no hay coincidencias.
            if combo_id.get() == "(Ninguna)" and combo_nombre.get() == "(Ninguna)":
                if len(columnas) >= 2:
                    combo_id.set(columnas[0])
                    combo_nombre.set(columnas[1])
                elif columnas:
                    combo_nombre.set(columnas[0])

            # Sugerir archivo de salida junto al de entrada.
            base = os.path.splitext(os.path.basename(f))[0]
            sugerido = os.path.join(os.path.dirname(f), base + "_GBIF_FULL.tsv")
            salida_entry.delete(0, tk.END)
            salida_entry.insert(0, sugerido)

            actualizar_estado_boton()
        except Exception as e:
            messagebox.showerror("Error", f"No se pudieron leer las columnas:\n{e}")

    def ejecutar():
        nonlocal en_ejecucion
        if en_ejecucion:
            return
        if not ruta_csv["path"]:
            messagebox.showerror("Error", "Selecciona primero un archivo de entrada.")
            return

        col_i = combo_id.get().strip()
        col_n = combo_nombre.get().strip()
        if col_i == "(Ninguna)":
            col_i = ""
        if col_n == "(Ninguna)":
            col_n = ""
        if not col_i and not col_n:
            messagebox.showerror("Error", "Debes seleccionar al menos una columna (taxonID o Nombre Científico).")
            return

        ruta_salida = salida_entry.get().strip()
        if not ruta_salida:
            messagebox.showerror("Error", "Indica el archivo de salida.")
            return
        if not ruta_salida.lower().endswith((".tsv", ".csv", ".txt")):
            ruta_salida += ".tsv"

        # Resolver índices de columnas.
        try:
            encoding = detectar_codificacion(ruta_csv["path"])
            dialect = detectar_dialect(ruta_csv["path"])
            import pandas as pd
            df_temp = pd.read_csv(ruta_csv["path"], sep=dialect.delimiter, nrows=0,
                                  encoding=encoding, engine="python")
            columnas = list(df_temp.columns)
        except Exception as e:
            messagebox.showerror("Error", f"No se pudieron leer las columnas:\n{e}")
            return

        idx_id = columnas.index(col_i) if col_i else None
        idx_name = columnas.index(col_n) if col_n else None

        en_ejecucion = True
        cancelado.clear()
        log_text.delete("1.0", tk.END)
        btn_run.config(state=tk.DISABLED, bg="#CCCCCC")
        btn_cancelar.config(state=tk.NORMAL)
        actualizar_estado_boton()

        def log_desde_hilo(texto):
            root.after(0, lambda: log_text.insert(tk.END, texto))

        def progreso_desde_hilo(pct, mensaje):
            root.after(0, lambda: progress_bar.config(value=pct))
            root.after(0, lambda: lbl_progreso.config(text=mensaje))

        def terminar():
            nonlocal en_ejecucion
            en_ejecucion = False
            root.after(0, lambda: btn_cancelar.config(state="disabled"))
            root.after(0, actualizar_estado_boton)

        cb = {
            "log": log_desde_hilo,
            "progreso": progreso_desde_hilo,
            "fin_exito": lambda msg: (root.after(0, lambda: messagebox.showinfo("Éxito", msg)), terminar()),
            "fin_error": lambda msg: (root.after(0, lambda: messagebox.showerror("Error", msg)), terminar()),
            "comprobar_cancelado": cancelado.is_set,
        }

        def tarea():
            try:
                procesar_csv(ruta_csv["path"], idx_id, idx_name, ruta_salida, cb)
            except Exception as e:
                cb["fin_error"](str(e))

        threading.Thread(target=tarea, daemon=True).start()

    def cancelar():
        cancelado.set()
        log_desde_hilo_local("Cancelando tras la petición en curso…\n")

    def log_desde_hilo_local(texto):
        log_text.insert(tk.END, texto)

    # --- Contenido de la Pantalla de Bienvenida y Configuración ---

    frame_desc = tk.Frame(scrollable_frame, bg="#F5F5F5", padx=10, pady=8, relief=tk.RIDGE, bd=1)
    frame_desc.pack(fill="x", padx=15, pady=8)

    lbl_info_texto = (
        "🎯 PROPÓSITO: Resolución masiva de nombres científicos contra GBIF (Global Biodiversity "
        "Information Facility), con comparación del nombre original y volcado completo de metadatos.\n"
        "📂 ENTRADA: Archivo CSV/TSV/TXT con taxonID y/o nombres científicos.\n"
        "📦 SALIDA: Archivo TSV (UTF-8) con nombre aceptado, comparación (IGUAL/DIFERENTE/"
        "NO_ENCONTRADO) y todos los campos JSON de GBIF (match_* y species_*)."
    )
    tk.Label(frame_desc, text=lbl_info_texto, font=("Segoe UI", 9), bg="#F5F5F5",
             fg="#333333", justify="left", wraplength=660).pack(anchor="w")

    # 1. Archivo de Entrada
    frame_archivo = tk.Frame(scrollable_frame, padx=10, pady=2)
    frame_archivo.pack(fill="x", padx=15, pady=2)

    btn_sel_csv = tk.Button(frame_archivo, text="📁 Archivo Entrada", command=seleccionar_csv,
                            bg="#2196F3", fg="white", font=("Segoe UI", 9, "bold"), padx=6, pady=2)
    btn_sel_csv.pack(side="left", padx=(0, 10))

    label_csv = tk.Label(frame_archivo, text="(ningún archivo seleccionado)",
                         font=("Segoe UI", 9, "italic"), fg="#666666")
    label_csv.pack(side="left", anchor="w")

    # 2. Columnas de Búsqueda
    frame_criterio = tk.LabelFrame(
        scrollable_frame, text=" 2. Columnas de Búsqueda (taxonID y Nombre Científico) ",
        font=("Segoe UI", 9, "bold"), padx=10, pady=6)
    frame_criterio.pack(fill="x", padx=15, pady=5)

    f_sel1 = tk.Frame(frame_criterio)
    f_sel1.pack(fill="x", pady=2)
    tk.Label(f_sel1, text="Columna taxonID:", font=("Segoe UI", 9, "bold"),
             width=18, anchor="w").pack(side="left")
    combo_id = ttk.Combobox(f_sel1, state="readonly", width=35, font=("Segoe UI", 9))
    combo_id.pack(side="left", padx=5)
    combo_id.bind("<<ComboboxSelected>>", lambda e: actualizar_estado_boton())

    f_sel2 = tk.Frame(frame_criterio)
    f_sel2.pack(fill="x", pady=2)
    tk.Label(f_sel2, text="Col. Nombre Científ.:", font=("Segoe UI", 9, "bold"),
             width=18, anchor="w").pack(side="left")
    combo_nombre = ttk.Combobox(f_sel2, state="readonly", width=35, font=("Segoe UI", 9))
    combo_nombre.pack(side="left", padx=5)
    combo_nombre.bind("<<ComboboxSelected>>", lambda e: actualizar_estado_boton())

    tk.Label(frame_criterio,
             text="💡 Nota: si selecciona ambas, taxonID se incluye en la salida junto al nombre "
                  "original; la búsqueda en GBIF se realiza por Nombre Científico.",
             font=("Segoe UI", 8, "italic"), fg="#555555").pack(anchor="w", pady=(4, 2))

    # 3. Archivo de Salida
    frame_salida = tk.LabelFrame(scrollable_frame, text=" 3. Archivo de Salida (UTF-8, TAB) ",
                                 font=("Segoe UI", 9, "bold"), padx=10, pady=6)
    frame_salida.pack(fill="x", padx=15, pady=5)

    salida_entry = tk.Entry(frame_salida, font=("Segoe UI", 9))
    salida_entry.pack(side="left", fill="x", expand=True, padx=(0, 5))

    def explorar_salida():
        f = filedialog.asksaveasfilename(
            title="Selecciona archivo de salida",
            defaultextension=".tsv",
            filetypes=[("TSV files", "*.tsv"), ("CSV files", "*.csv"), ("Todos", "*.*")]
        )
        if f:
            salida_entry.delete(0, tk.END)
            salida_entry.insert(0, f)

    tk.Button(frame_salida, text="Explorar...", command=explorar_salida,
              font=("Segoe UI", 9)).pack(side="left")

    # Estado y Barra de Progreso
    frame_progreso = tk.Frame(scrollable_frame, padx=10, pady=2)
    frame_progreso.pack(fill="x", padx=15, pady=2)

    lbl_progreso = tk.Label(frame_progreso, text="Esperando inicio...", font=("Segoe UI", 9))
    lbl_progreso.pack(anchor="w", pady=1)

    progress_bar = ttk.Progressbar(frame_progreso, orient="horizontal", mode="determinate")
    progress_bar.pack(fill="x", pady=2)

    # Log de búsqueda
    frame_log = tk.LabelFrame(scrollable_frame, text=" Registro de Búsqueda ",
                              font=("Segoe UI", 9, "bold"), padx=6, pady=4)
    frame_log.pack(fill="both", expand=True, padx=15, pady=5)

    log_scroll = ttk.Scrollbar(frame_log, orient="vertical")
    log_text = tk.Text(frame_log, height=10, width=95, font=("Consolas", 8),
                       yscrollcommand=log_scroll.set)
    log_text.pack(side="left", fill="both", expand=True)
    log_scroll.config(command=log_text.yview)
    log_scroll.pack(side="right", fill="y")

    # Botón Principal (deshabilitado hasta que haya archivo y columna seleccionada)
    btn_run = tk.Button(scrollable_frame, text="🔍 Ejecutar búsqueda en GBIF", command=ejecutar,
                        bg="#CCCCCC", fg="white", font=("Segoe UI", 10, "bold"),
                        height=1, width=26, state=tk.DISABLED)
    btn_run.pack(pady=8)

    btn_cancelar = tk.Button(scrollable_frame, text="⏹ Cancelar", command=cancelar,
                             font=("Segoe UI", 9), state="disabled")
    btn_cancelar.pack(pady=(0, 10))

    root.mainloop()


if __name__ == "__main__":
    main()