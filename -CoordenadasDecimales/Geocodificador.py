"""
Autoría y referencias:
- Estándar Darwin Core (DwC) y pruebas de calidad de datos de biodiversidad:
  TDWG Biodiversity Data Quality (https://github.com/tdwg/bdq) y Darwin Core Terms.
- Método Punto-Radio (Point-Radius) para cálculo de incertidumbre espacial:
  Wieczorek, J., Guo, Q., & Hijmans, R. J. (2004). The point-radius method for
  georeferencing locality descriptions and calculating associated uncertainty.
  International Journal of Geographical Information Science, 18(8), 745-767.
- Patrones de acceso a GeoNames en Python:
  Documentación oficial de GeoNames Web Services (https://www.geonames.org/export/web-services.html)
  y ejemplos comunitarios en GitHub (ej. gist e1541d15699c4d2d8c98).
- Inspiración en herramientas open-source de incertidumbre DwC en GitHub:
  rtdeb/GeoPick (https://github.com/rtdeb/GeoPick).

Propósito:
  Interfaz gráfica en Tkinter sobre el geolocalizador Darwin Core con método
  Punto-Radio. Permite cargar un CSV, configurar gaceteros (GeoNames / Nominatim)
  e IA gratuita opcional para pistas de localidad, ejecutar el proceso sin bloquear
  la interfaz y exportar el CSV resultante con columnas Darwin Core.
"""

from __future__ import annotations

import json
import math
import os
import re
import threading
import time
import tkinter as tk
from tkinter import filedialog, messagebox, scrolledtext, ttk
from typing import Any, Callable, Dict, List, Optional, Tuple

import pandas as pd
import requests


DWC_TARGET_COLUMNS = [
    "decimalLatitude",
    "decimalLongitude",
    "geodeticDatum",
    "coordinateUncertaintyInMeters",
    "georeferenceSources",
    "georeferenceRemarks",
]


def _is_missing(val: Any) -> bool:
    if val is None or (isinstance(val, float) and math.isnan(val)):
        return True
    s = str(val).strip()
    return s == "" or s.lower() in {"nan", "none", "null", "na", "n/a"}


def ensure_dwc_columns(df: pd.DataFrame) -> pd.DataFrame:
    """Crea las columnas Darwin Core necesarias si aún no existen en la tabla."""
    for col in DWC_TARGET_COLUMNS:
        if col not in df.columns:
            df[col] = pd.NA
    return df


def parse_free_ai_locality_hints(
    locality_text: str,
    context_text: str,
    provider: Optional[str] = None,
    api_key: Optional[str] = None,
) -> Optional[Dict[str, Any]]:
    """
    Extrae pistas estructuradas de localidad usando una API con capa gratuita
    (Gemini o Groq). No solicita coordenadas de memoria al modelo.
    """
    prov = (provider or "").lower().strip()
    gemini_key = (api_key if prov == "gemini" and api_key else os.getenv("GEMINI_API_KEY", "")).strip()
    groq_key = (api_key if prov == "groq" and api_key else os.getenv("GROQ_API_KEY", "")).strip()

    if not prov:
        if gemini_key:
            prov = "gemini"
        elif groq_key:
            prov = "groq"
        else:
            return None

    prompt = (
        "Extrae pistas de geolocalización de la localidad (NO inventes coordenadas).\n"
        "Devuelve SOLO un JSON válido con las claves:\n"
        '{"target_place": str|null, "distance_meters": float|null, '
        '"movement_type": "river"|"river_bends"|"flight"|"walk"|"road"|"generic"|null, '
        '"river_bends": int|null, "flight_hours": float|null, '
        '"elevation_range_m": float|null, "notes": str}\n'
        f"Contexto administrativo: {context_text}\n"
        f"Localidad: {locality_text}"
    )

    try:
        if prov == "gemini" and gemini_key:
            url = (
                "https://generativelanguage.googleapis.com/v1beta/models/"
                f"gemini-2.5-flash:generateContent?key={gemini_key}"
            )
            payload = {
                "contents": [{"parts": [{"text": prompt}]}],
                "generationConfig": {"temperature": 0.0, "responseMimeType": "application/json"},
            }
            resp = requests.post(url, json=payload, timeout=20)
            resp.raise_for_status()
            data = resp.json()
            raw_text = data["candidates"][0]["content"]["parts"][0]["text"]
            return json.loads(raw_text)

        if prov == "groq" and groq_key:
            url = "https://api.groq.com/openai/v1/chat/completions"
            headers = {
                "Authorization": f"Bearer {groq_key}",
                "Content-Type": "application/json",
            }
            payload = {
                "model": "llama-3.3-70b-versatile",
                "temperature": 0.0,
                "response_format": {"type": "json_object"},
                "messages": [{"role": "user", "content": prompt}],
            }
            resp = requests.post(url, headers=headers, json=payload, timeout=20)
            resp.raise_for_status()
            data = resp.json()
            raw_text = data["choices"][0]["message"]["content"]
            return json.loads(raw_text)
    except Exception:
        return None

    return None


def heuristic_locality_hints(locality_text: str, row: pd.Series) -> Dict[str, Any]:
    """Analizador local sin IA para distancias, vueltas de río, vuelo y altitud."""
    text = locality_text or ""
    low = text.lower()

    distance_meters: Optional[float] = None
    movement_type: Optional[str] = None
    river_bends: Optional[int] = None
    flight_hours: Optional[float] = None
    notes: List[str] = []

    for m in re.finditer(r"(\d+(?:[.,]\d+)?)\s*(km|kil[oó]metros?|m|metros?)\b", low):
        val = float(m.group(1).replace(",", "."))
        unit = m.group(2)
        meters = val * 1000.0 if unit.startswith("k") else val
        distance_meters = max(distance_meters or 0.0, meters)
        notes.append(f"distancia: {val} {unit}")

    m_bends = re.search(
        r"(\d+)\s*(?:vueltas?|curvas?|meandros?|recodos?)\b.*?\b(?:r[ií]o|quebrada|ca[ñn][oó]n|arroyo)?",
        low,
    )
    if m_bends:
        river_bends = int(m_bends.group(1))
        movement_type = "river_bends"
        bend_meters = river_bends * 600.0
        distance_meters = max(distance_meters or 0.0, bend_meters)
        notes.append(f"{river_bends} vueltas de río (~{bend_meters:.0f} m)")
    elif any(k in low for k in ["río", "rio", "aguas arriba", "aguas abajo", "river", "upstream", "downstream"]):
        movement_type = "river"
        if distance_meters is not None:
            distance_meters *= 1.35
            notes.append("sinuosidad fluvial (x1.35)")

    m_flight_h = re.search(r"(\d+(?:[.,]\d+)?)\s*(?:h|hr|hrs|horas?)\s*(?:de\s*)?vuelo", low)
    m_flight_m = re.search(r"(\d+(?:[.,]\d+)?)\s*(?:min|minutos?)\s*(?:de\s*)?vuelo", low)
    if m_flight_h or m_flight_m:
        hours = 0.0
        if m_flight_h:
            hours += float(m_flight_h.group(1).replace(",", "."))
        if m_flight_m:
            hours += float(m_flight_m.group(1).replace(",", ".")) / 60.0
        flight_hours = hours
        movement_type = "flight"
        flight_meters = hours * 180_000.0 * 0.25
        distance_meters = max(distance_meters or 0.0, flight_meters)
        notes.append(f"vuelo ~{hours:.2f} h (~{flight_meters:.0f} m)")

    elevation_range_m: Optional[float] = None
    min_el = pd.to_numeric(row.get("minimumElevationInMeters"), errors="coerce")
    max_el = pd.to_numeric(row.get("maximumElevationInMeters"), errors="coerce")
    if pd.notna(min_el) and pd.notna(max_el) and max_el >= min_el:
        elevation_range_m = float(max_el - min_el)
    else:
        m_el_range = re.search(
            r"(\d+(?:[.,]\d+)?)\s*(?:a|-|–)\s*(\d+(?:[.,]\d+)?)\s*m(?:\s*(?:s\.?n\.?m\.?|asl|m\.a\.s\.l\.?))?",
            low,
        )
        if m_el_range:
            e1 = float(m_el_range.group(1).replace(",", "."))
            e2 = float(m_el_range.group(2).replace(",", "."))
            elevation_range_m = abs(e2 - e1)
            notes.append(f"rango altitudinal ~{elevation_range_m:.0f} m")
        elif re.search(r"\b(\d{3,4})\s*m(?:\s*(?:s\.?n\.?m\.?|asl|m\.a\.s\.l\.?))", low):
            elevation_range_m = 200.0
            notes.append("altitud puntual (banda ~200 m)")

    target_place: Optional[str] = None
    if text:
        m_place = re.search(
            r"(?:cerca de|en|hacia|desde|al norte de|al sur de|al este de|al oeste de|near|in|from)\s+([A-ZÁÉÍÓÚÑa-záéíóúñ][\w\s\-]{1,50}?)(?:,|;|\.| a \d|\s+\d+\s*km|\s+\d+\s*m\b|$)",
            text,
        )
        if m_place:
            target_place = m_place.group(1).strip()

    return {
        "target_place": target_place,
        "distance_meters": distance_meters,
        "movement_type": movement_type,
        "river_bends": river_bends,
        "flight_hours": flight_hours,
        "elevation_range_m": elevation_range_m,
        "notes": "; ".join(notes),
    }


def build_query_hierarchy(row: pd.Series, hints: Dict[str, Any]) -> List[Tuple[str, str]]:
    """Genera consultas de mayor a menor especificidad administrativa."""
    country = "" if _is_missing(row.get("country")) else str(row.get("country")).strip()
    state = "" if _is_missing(row.get("stateProvince")) else str(row.get("stateProvince")).strip()
    county = "" if _is_missing(row.get("county")) else str(row.get("county")).strip()
    muni = "" if _is_missing(row.get("municipality")) else str(row.get("municipality")).strip()
    locality = "" if _is_missing(row.get("locality")) else str(row.get("locality")).strip()
    if not locality and not _is_missing(row.get("verbatimLocality")):
        locality = str(row.get("verbatimLocality")).strip()

    specific_place = hints.get("target_place") or locality
    queries: List[Tuple[str, str]] = []

    def _join(parts: List[str]) -> str:
        return ", ".join([p for p in parts if p])

    if specific_place:
        q1 = _join([specific_place, muni, county, state, country])
        if q1:
            queries.append(("locality_full", q1))
        q2 = _join([specific_place, state, country])
        if q2 and q2 != q1:
            queries.append(("locality_state_country", q2))

    if muni:
        q3 = _join([muni, county, state, country])
        if q3:
            queries.append(("municipality", q3))

    if county:
        q4 = _join([county, state, country])
        if q4:
            queries.append(("county", q4))

    if state:
        q5 = _join([state, country])
        if q5:
            queries.append(("stateProvince", q5))

    if country:
        queries.append(("country", country))

    return queries


def query_geonames(query_text: str, username: str) -> Optional[Dict[str, Any]]:
    if not username:
        return None
    url = "http://api.geonames.org/searchJSON"
    params = {"q": query_text, "maxRows": 1, "username": username, "style": "MEDIUM"}
    resp = requests.get(url, params=params, timeout=15)
    resp.raise_for_status()
    geonames = resp.json().get("geonames") or []
    if not geonames:
        return None

    top = geonames[0]
    lat = float(top["lat"])
    lng = float(top["lng"])
    fcl = str(top.get("fcl") or "")
    fcode = str(top.get("fcode") or "")

    if fcode == "PCLI":
        extent_m = 250_000.0
    elif fcode == "ADM1":
        extent_m = 60_000.0
    elif fcode == "ADM2":
        extent_m = 25_000.0
    elif fcode in {"ADM3", "ADM4", "PPLA", "PPLA2"}:
        extent_m = 10_000.0
    elif fcl == "P":
        extent_m = 3_000.0
    else:
        extent_m = 5_000.0

    return {
        "lat": lat,
        "lng": lng,
        "extent_m": extent_m,
        "source": f"GeoNames:{top.get('geonameId', '')} ({top.get('name', query_text)})",
    }


def query_nominatim(query_text: str, user_agent: str) -> Optional[Dict[str, Any]]:
    url = "https://nominatim.openstreetmap.org/search"
    params = {"q": query_text, "format": "jsonv2", "limit": 1}
    headers = {"User-Agent": user_agent}
    resp = requests.get(url, params=params, headers=headers, timeout=15)
    resp.raise_for_status()
    results = resp.json()
    if not results:
        return None

    top = results[0]
    lat = float(top["lat"])
    lon = float(top["lon"])
    extent_m = 5_000.0

    bbox = top.get("boundingbox")
    if bbox and len(bbox) == 4:
        s_lat, n_lat, w_lon, e_lon = map(float, bbox)
        d_lat = abs(n_lat - s_lat) * 111_320.0
        d_lon = abs(e_lon - w_lon) * 111_320.0 * math.cos(math.radians(lat))
        extent_m = max(500.0, 0.5 * math.hypot(d_lat, d_lon))

    return {
        "lat": lat,
        "lng": lon,
        "extent_m": extent_m,
        "source": f"Nominatim ({top.get('display_name', query_text)[:60]})",
    }


def compute_point_radius_uncertainty(
    extent_m: float,
    hints: Dict[str, Any],
    granularity_level: str,
) -> Tuple[int, str]:
    level_multiplier = {
        "locality_full": 1.0,
        "locality_state_country": 1.25,
        "municipality": 1.15,
        "county": 1.15,
        "stateProvince": 1.10,
        "country": 1.0,
    }.get(granularity_level, 1.2)

    base_radius = extent_m * level_multiplier
    centering_error = 0.25 * base_radius
    dist_m = hints.get("distance_meters")
    distance_uncertainty = float(dist_m) if dist_m is not None else 0.0
    elev_range = hints.get("elevation_range_m")
    elevation_uncertainty = (float(elev_range) * 3.5) if elev_range is not None else 0.0

    combined = max(
        base_radius + centering_error,
        math.sqrt((base_radius + centering_error) ** 2 + distance_uncertainty**2 + elevation_uncertainty**2),
    )
    uncertainty_m = max(100, int(math.ceil(combined)))

    parts = [
        f"nivel={granularity_level}",
        f"ext_base={extent_m:.0f}m",
        f"centrado={centering_error:.0f}m",
    ]
    if distance_uncertainty > 0:
        parts.append(f"distancia_desc={distance_uncertainty:.0f}m")
    if elevation_uncertainty > 0:
        parts.append(f"altitud_est={elevation_uncertainty:.0f}m")
    if hints.get("notes"):
        parts.append(f"pistas=[{hints['notes']}]")

    return uncertainty_m, "; ".join(parts)


def georeference_dataframe(
    df: pd.DataFrame,
    geonames_user: Optional[str] = None,
    use_nominatim: bool = True,
    ai_provider: Optional[str] = None,
    ai_api_key: Optional[str] = None,
    sleep_sec: float = 1.0,
    log_cb: Optional[Callable[[str], None]] = None,
    progress_cb: Optional[Callable[[int, int], None]] = None,
    stop_event: Optional[threading.Event] = None,
) -> pd.DataFrame:
    df = ensure_dwc_columns(df.copy())
    user_agent = f"dwc-point-radius-tk/1.0 ({geonames_user or 'research@example.org'})"
    total = len(df)

    for pos, (idx, row) in enumerate(df.iterrows(), start=1):
        if stop_event and stop_event.is_set():
            if log_cb:
                log_cb("Proceso detenido por el usuario.")
            break

        has_lat = not _is_missing(row.get("decimalLatitude"))
        has_lon = not _is_missing(row.get("decimalLongitude"))
        if has_lat and has_lon:
            if log_cb:
                log_cb(f"[{pos}/{total}] Fila {idx}: ya tiene coordenadas decimales; se omite.")
            if progress_cb:
                progress_cb(pos, total)
            continue

        locality_str = ""
        for col in ["locality", "verbatimLocality"]:
            if not _is_missing(row.get(col)):
                locality_str = str(row.get(col)).strip()
                break

        admin_context = " | ".join(
            f"{c}={row[c]}"
            for c in ["continent", "country", "stateProvince", "county", "municipality"]
            if c in df.columns and not _is_missing(row[c])
        )

        ai_hints = parse_free_ai_locality_hints(
            locality_str, admin_context, provider=ai_provider, api_key=ai_api_key
        )
        heur_hints = heuristic_locality_hints(locality_str, row)

        hints = dict(heur_hints)
        if ai_hints:
            if ai_hints.get("target_place"):
                hints["target_place"] = ai_hints["target_place"]
            if ai_hints.get("distance_meters") is not None:
                hints["distance_meters"] = max(
                    float(hints.get("distance_meters") or 0.0),
                    float(ai_hints["distance_meters"]),
                )
            if ai_hints.get("elevation_range_m") is not None:
                hints["elevation_range_m"] = max(
                    float(hints.get("elevation_range_m") or 0.0),
                    float(ai_hints["elevation_range_m"]),
                )
            if ai_hints.get("notes"):
                hints["notes"] = f"{hints.get('notes', '')}; IA: {ai_hints['notes']}".strip("; ")

        queries = build_query_hierarchy(row, hints)
        hit: Optional[Dict[str, Any]] = None
        used_level = "unknown"

        for level, q_text in queries:
            if geonames_user:
                try:
                    hit = query_geonames(q_text, geonames_user)
                except Exception:
                    hit = None
            if hit is None and use_nominatim:
                try:
                    time.sleep(sleep_sec)
                    hit = query_nominatim(q_text, user_agent=user_agent)
                except Exception:
                    hit = None
            if hit is not None:
                used_level = level
                break

        if hit is not None:
            unc_m, remark = compute_point_radius_uncertainty(
                extent_m=hit["extent_m"],
                hints=hints,
                granularity_level=used_level,
            )
            df.at[idx, "decimalLatitude"] = round(hit["lat"], 6)
            df.at[idx, "decimalLongitude"] = round(hit["lng"], 6)
            if _is_missing(row.get("geodeticDatum")):
                df.at[idx, "geodeticDatum"] = "WGS84"
            df.at[idx, "coordinateUncertaintyInMeters"] = unc_m
            df.at[idx, "georeferenceSources"] = hit["source"]
            df.at[idx, "georeferenceRemarks"] = (
                f"Metodo Punto-Radio (6 decimales solo por formato, no indican precision). {remark}"
            )
            if log_cb:
                log_cb(
                    f"[{pos}/{total}] Fila {idx}: ({round(hit['lat'], 6)}, {round(hit['lng'], 6)}) "
                    f"| radio={unc_m} m | {hit['source']}"
                )
        else:
            df.at[idx, "georeferenceRemarks"] = (
                "No se encontro coincidencia en gacetero; revise divisiones administrativas o localidad."
            )
            if log_cb:
                log_cb(f"[{pos}/{total}] Fila {idx}: sin coincidencia en gacetero.")

        if progress_cb:
            progress_cb(pos, total)

    return df


class GeorefApp(tk.Tk):
    """Ventana principal de la aplicación Tkinter."""

    def __init__(self) -> None:
        super().__init__()
        self.title("Georreferenciador Darwin Core - Método Punto-Radio")
        self.geometry("820x640")
        self.minsize(720, 560)

        self._stop_event = threading.Event()
        self._worker_thread: Optional[threading.Thread] = None

        self.var_input = tk.StringVar()
        self.var_output = tk.StringVar()
        self.var_geonames = tk.StringVar(value=os.getenv("GEONAMES_USERNAME", ""))
        self.var_nominatim = tk.BooleanVar(value=True)
        self.var_ai_provider = tk.StringVar(value="ninguna")
        self.var_ai_key = tk.StringVar(value="")
        self.var_sleep = tk.StringVar(value="1.0")

        self._build_ui()

    def _build_ui(self) -> None:
        pad = {"padx": 10, "pady": 6}

        # Archivos de entrada y salida
        frm_files = ttk.LabelFrame(self, text="Archivos CSV (Darwin Core)")
        frm_files.pack(fill="x", **pad)

        ttk.Label(frm_files, text="CSV Entrada:").grid(row=0, column=0, sticky="w", padx=6, pady=4)
        ttk.Entry(frm_files, textvariable=self.var_input).grid(row=0, column=1, sticky="ew", padx=4, pady=4)
        ttk.Button(frm_files, text="Examinar...", command=self._pick_input).grid(row=0, column=2, padx=6, pady=4)

        ttk.Label(frm_files, text="CSV Salida:").grid(row=1, column=0, sticky="w", padx=6, pady=4)
        ttk.Entry(frm_files, textvariable=self.var_output).grid(row=1, column=1, sticky="ew", padx=4, pady=4)
        ttk.Button(frm_files, text="Guardar como...", command=self._pick_output).grid(row=1, column=2, padx=6, pady=4)
        frm_files.columnconfigure(1, weight=1)

        # Gaceteros e IA gratuita
        frm_cfg = ttk.LabelFrame(self, text="Gaceteros y extracción de pistas (IA gratuita opcional)")
        frm_cfg.pack(fill="x", **pad)

        ttk.Label(frm_cfg, text="Usuario GeoNames:").grid(row=0, column=0, sticky="w", padx=6, pady=4)
        ttk.Entry(frm_cfg, textvariable=self.var_geonames, width=26).grid(row=0, column=1, sticky="w", padx=4, pady=4)

        ttk.Checkbutton(
            frm_cfg,
            text="Usar Nominatim (OpenStreetMap)",
            variable=self.var_nominatim,
        ).grid(row=0, column=2, sticky="w", padx=8, pady=4)

        ttk.Label(frm_cfg, text="Pausa (s):").grid(row=0, column=3, sticky="e", padx=4, pady=4)
        ttk.Entry(frm_cfg, textvariable=self.var_sleep, width=6).grid(row=0, column=4, sticky="w", padx=4, pady=4)

        ttk.Label(frm_cfg, text="IA gratuita:").grid(row=1, column=0, sticky="w", padx=6, pady=4)
        cmb_ai = ttk.Combobox(
            frm_cfg,
            textvariable=self.var_ai_provider,
            values=["ninguna", "gemini", "groq"],
            state="readonly",
            width=14,
        )
        cmb_ai.grid(row=1, column=1, sticky="w", padx=4, pady=4)

        ttk.Label(frm_cfg, text="API Key IA:").grid(row=1, column=2, sticky="e", padx=6, pady=4)
        ttk.Entry(frm_cfg, textvariable=self.var_ai_key, show="*", width=28).grid(
            row=1, column=3, columnspan=2, sticky="ew", padx=4, pady=4
        )
        frm_cfg.columnconfigure(4, weight=1)

        # Botones de control y progreso
        frm_act = ttk.Frame(self)
        frm_act.pack(fill="x", padx=10, pady=4)

        self.btn_run = ttk.Button(frm_act, text="Iniciar geolocalización", command=self._start_job)
        self.btn_run.pack(side="left", padx=(0, 6))

        self.btn_stop = ttk.Button(frm_act, text="Detener", command=self._stop_job, state="disabled")
        self.btn_stop.pack(side="left", padx=(0, 12))

        self.progress = ttk.Progressbar(frm_act, mode="determinate")
        self.progress.pack(side="left", fill="x", expand=True)

        # Registro de actividad
        frm_log = ttk.LabelFrame(self, text="Registro del proceso Punto-Radio")
        frm_log.pack(fill="both", expand=True, **pad)

        self.txt_log = scrolledtext.ScrolledText(frm_log, height=16, state="disabled", wrap="word")
        self.txt_log.pack(fill="both", expand=True, padx=6, pady=6)

    def _pick_input(self) -> None:
        path = filedialog.askopenfilename(
            title="Seleccionar CSV de entrada",
            filetypes=[("Archivos CSV", "*.csv"), ("Todos los archivos", "*.*")],
        )
        if path:
            self.var_input.set(path)
            if not self.var_output.get().strip():
                base, ext = os.path.splitext(path)
                self.var_output.set(f"{base}_dwc_georef{ext or '.csv'}")

    def _pick_output(self) -> None:
        path = filedialog.asksaveasfilename(
            title="Guardar CSV resultante",
            defaultextension=".csv",
            filetypes=[("Archivos CSV", "*.csv"), ("Todos los archivos", "*.*")],
        )
        if path:
            self.var_output.set(path)

    def _append_log(self, msg: str) -> None:
        def _write() -> None:
            self.txt_log.configure(state="normal")
            self.txt_log.insert("end", msg + "\n")
            self.txt_log.see("end")
            self.txt_log.configure(state="disabled")

        self.after(0, _write)

    def _set_progress(self, current: int, total: int) -> None:
        def _upd() -> None:
            self.progress["maximum"] = max(1, total)
            self.progress["value"] = current

        self.after(0, _upd)

    def _start_job(self) -> None:
        in_path = self.var_input.get().strip()
        out_path = self.var_output.get().strip()
        if not in_path or not os.path.isfile(in_path):
            messagebox.showwarning("Archivo faltante", "Selecciona un archivo CSV de entrada válido.")
            return
        if not out_path:
            messagebox.showwarning("Salida faltante", "Indica una ruta para el CSV de salida.")
            return

        try:
            sleep_sec = max(0.0, float(self.var_sleep.get().strip() or "1.0"))
        except ValueError:
            messagebox.showwarning("Pausa inválida", "El tiempo de pausa debe ser un número (ej. 1.0).")
            return

        provider = self.var_ai_provider.get().strip()
        ai_provider = None if provider == "ninguna" else provider
        ai_key = self.var_ai_key.get().strip() or None
        geonames_user = self.var_geonames.get().strip() or None
        use_nominatim = self.var_nominatim.get()

        self._stop_event.clear()
        self.btn_run.configure(state="disabled")
        self.btn_stop.configure(state="normal")
        self._set_progress(0, 1)
        self._append_log(f"Cargando {in_path}...")

        def _worker() -> None:
            try:
                df_in = pd.read_csv(in_path)
                df_out = georeference_dataframe(
                    df=df_in,
                    geonames_user=geonames_user,
                    use_nominatim=use_nominatim,
                    ai_provider=ai_provider,
                    ai_api_key=ai_key,
                    sleep_sec=sleep_sec,
                    log_cb=self._append_log,
                    progress_cb=self._set_progress,
                    stop_event=self._stop_event,
                )
                df_out.to_csv(out_path, index=False)
                self._append_log(f"Guardado completado en: {out_path}")
                self.after(0, lambda: messagebox.showinfo("Listo", f"Proceso finalizado.\nArchivo: {out_path}"))
            except Exception as exc:
                self._append_log(f"Error: {exc}")
                self.after(0, lambda: messagebox.showerror("Error", str(exc)))
            finally:
                self.after(0, self._reset_buttons)

        self._worker_thread = threading.Thread(target=_worker, daemon=True)
        self._worker_thread.start()

    def _stop_job(self) -> None:
        self._stop_event.set()
        self._append_log("Solicitando detención...")

    def _reset_buttons(self) -> None:
        self.btn_run.configure(state="normal")
        self.btn_stop.configure(state="disabled")


if __name__ == "__main__":
    app = GeorefApp()
    app.mainloop()