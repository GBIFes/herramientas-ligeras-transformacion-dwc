# -*- coding: utf-8 -*-
"""
Módulo 1: Términos Darwin Core (clase Location), orden estratificado de búsqueda
(de lo concreto a lo genérico, incluidas marinas e islas hasta continent) y autodetección.
"""

import re

# Orden estratificado de búsqueda espacial (de más concreto a más genérico,
# incluyendo modificadores de altitud/profundidad y entidades marinas/insulares).
STRATIFIED_SEARCH_KEYS = [
    "verbatimLocality", "locality", "municipality", "county", "stateProvince",
    "island", "islandGroup", "waterBody", "higherGeography",
    "country", "countryCode", "continent",
    # Campos descriptivos: se mantienen asignables, pero nunca forman contexto geográfico.
    "locationRemarks", "verbatimElevation", "minimumElevationInMeters",
    "maximumElevationInMeters", "verbatimDepth", "minimumDepthInMeters",
    "maximumDepthInMeters",
]

STRATIFIED_DESCRIPTIONS = {
    "verbatimLocality": "Estrato 1 · Localidad literal original (más concreto)",
    "locality": "Estrato 2 · Localidad normalizada / topónimo concreto",
    "locationRemarks": "Auxiliar · Observaciones (no se usa como contexto geográfico)",
    "verbatimElevation": "Estrato 4 · Altitud literal (restringe cota altitudinal)",
    "minimumElevationInMeters": "Estrato 5 · Altitud mínima (m) (restringe cota inferior)",
    "maximumElevationInMeters": "Estrato 6 · Altitud máxima (m) (restringe cota superior)",
    "verbatimDepth": "Estrato 7 · Profundidad/batimetría literal (entornos marinos/acuáticos)",
    "minimumDepthInMeters": "Estrato 8 · Profundidad mínima (m)",
    "maximumDepthInMeters": "Estrato 9 · Profundidad máxima (m)",
    "municipality": "Estrato 10 · Municipio / entidad local",
    "county": "Estrato 11 · Comarca / condado / subregión",
    "stateProvince": "Estrato 12 · Provincia / estado / región",
    "islandGroup": "Estrato 13 · Archipiélago / grupo de islas",
    "island": "Estrato 14 · Isla",
    "waterBody": "Estrato 15 · Masa de agua / entorno marino (mar, océano, golfo, río, embalse)",
    "higherGeography": "Estrato 16 · Geografía superior / cuenca / región natural",
    "country": "Estrato 17 · País",
    "countryCode": "Estrato 18 · Código de país (ISO)",
    "continent": "Estrato 19 · Continente (más genérico)",
}

DWC_HIERARCHY_KEYS = STRATIFIED_SEARCH_KEYS

DWC_ELEVATION_DEPTH_KEYS = [
    "verbatimElevation",
    "minimumElevationInMeters",
    "maximumElevationInMeters",
    "verticalDatum",
    "verbatimDepth",
    "minimumDepthInMeters",
    "maximumDepthInMeters",
]

DWC_COORD_META_KEYS = [
    "locationID",
    "higherGeographyID",
    "decimalLatitude",
    "decimalLongitude",
    "verbatimCoordinates",
    "verbatimLatitude",
    "verbatimLongitude",
    "verbatimCoordinateSystem",
    "verbatimSRS",
    "geodeticDatum",
    "coordinateUncertaintyInMeters",
    "coordinatePrecision",
    "pointRadiusSpatialFit",
    "footprintWKT",
    "footprintSRS",
    "footprintSpatialFit",
    "georeferencedBy",
    "georeferencedDate",
    "georeferenceProtocol",
    "georeferenceSources",
    "georeferenceVerificationStatus",
    "georeferenceRemarks",
]

ALL_DWC_GEOREF_KEYS = list(dict.fromkeys(
    STRATIFIED_SEARCH_KEYS + DWC_ELEVATION_DEPTH_KEYS + DWC_COORD_META_KEYS
))

DWC_OUTPUT_HEADERS = [
    "occurrenceID_or_ID",
    "verbatimCoordinates",
    "decimalLatitude",
    "decimalLongitude",
    "geodeticDatum",
    "coordinateUncertaintyInMeters",
    "footprintWKT",
    "pointRadiusSpatialFit",
    "georeferenceProtocol",
    "georeferenceSources",
    "georeferenceRemarks",
    "conversionStatus",
]


def normalize_term_name(name):
    return re.sub(r"[^a-z0-9]", "", (name or "").strip().lower())


def detect_dwc_columns_from_headers(headers):
    """Devuelve un diccionario {termino_dwc: indice_str} a partir de las cabeceras."""
    detected = {}
    for idx, h in enumerate(headers or []):
        norm = normalize_term_name(h)
        for term in ALL_DWC_GEOREF_KEYS:
            if norm == term.lower():
                detected[term] = str(idx)
    return detected