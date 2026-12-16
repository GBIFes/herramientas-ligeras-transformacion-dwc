"""
dwc_schemas.py
==============
Descarga y análisis de los esquemas oficiales de tablas DwC-A.

Fuentes:
- Esquemas mantenidos por el Darwin Core Maintenance Group (TDWG):
  https://dwc.tdwg.org/schemas/ -> rs.tdwg.org/dwc-a/schemas
  (Cores Event/Occurrence/Taxon y extensiones oficiales).
- Catálogo de extensiones registrado en GBIF: https://rs.gbif.org
  (SpeciesProfile, Description, TypesAndSpecimen, Identifier, Reference,
  DNA Derived Data, Multimedia, Audiovisual/Audubon...).

Los esquemas usan el formato de extensión de GBIF: para cada tabla Core o
Extensión de un DwC-A describen la lista oficial de propiedades con su
etiqueta, definición, comentarios, ejemplos y traducciones (incluido el
español). Este módulo los descarga, los guarda tal cual en una carpeta
local y los convierte a la estructura del diccionario DwC.

Sin dependencias externas: urllib + xml.etree (biblioteca estándar).
"""

import os
import urllib.request
import xml.etree.ElementTree as ET

BASE_TDWG = "http://rs.tdwg.org/dwc-a/schemas"
BASE_GBIF = "https://rs.gbif.org/extension"

# URL de la página oficial de referencia de esquemas DwC-A (se abre en el
# navegador desde el diálogo del diccionario).
URL_PAGINA_ESQUEMAS = "https://dwc.tdwg.org/schemas/#32-dwc-a-extension-tables"

# ----------------------------------------------------------------------
# Clasificación de extensiones en grupos (categoría de la ventana)
# ----------------------------------------------------------------------

GRUPO_TAXON = "1. Listados Taxonómicos (Taxon Core)"
GRUPO_EVENTO = "2. Eventos y Registros (Event/Occurrence Core)"
GRUPO_TRANSVERSAL = "3. Transversales y Multimedia"
GRUPO_PERSONALIZADA = "4. Extensiones Personalizadas"

GRUPOS_EXTENSIONES = (GRUPO_TAXON, GRUPO_EVENTO, GRUPO_TRANSVERSAL, GRUPO_PERSONALIZADA)

# Grupo asignado a componentes ya existentes que no tienen esquema propio
# en la lista de descargas.
GRUPOS_POR_DEFECTO = {
    "VernacularName": GRUPO_TAXON,
    "Distribution": GRUPO_TAXON,
    "Multimedia": GRUPO_TRANSVERSAL,
}

# ----------------------------------------------------------------------
# Esquemas a descargar: (categoría, componente local) -> (URL, grupo)
# ----------------------------------------------------------------------

ESQUEMAS_DWC_A = {
    # Cores oficiales TDWG
    ("Cores", "Event"): (f"{BASE_TDWG}/core/event.xml", ""),
    ("Cores", "Occurrence"): (f"{BASE_TDWG}/core/occurrence.xml", ""),
    ("Cores", "Taxon"): (f"{BASE_TDWG}/core/taxon.xml", ""),
    # Extensiones oficiales TDWG
    ("Extensions", "EMoF"): (f"{BASE_TDWG}/extension/measurements_or_facts.xml", GRUPO_EVENTO),
    ("Extensions", "ResourceRelationship"): (f"{BASE_TDWG}/extension/resource_relationship.xml", GRUPO_TRANSVERSAL),
    ("Extensions", "Identification"): (f"{BASE_TDWG}/extension/identification_history.xml", GRUPO_EVENTO),
    ("Extensions", "ChronometricAge"): (f"{BASE_TDWG}/extension/chronometric_age.xml", GRUPO_EVENTO),
    ("Extensions", "Humboldt"): (f"{BASE_TDWG}/extension/humboldt.xml", GRUPO_EVENTO),
    # Extensiones registradas en el catálogo oficial de GBIF (rs.gbif.org)
    ("Extensions", "SpeciesProfile"): (f"{BASE_GBIF}/gbif/1.0/speciesprofile.xml", GRUPO_TAXON),
    ("Extensions", "Description"): (f"{BASE_GBIF}/gbif/1.0/description.xml", GRUPO_TAXON),
    ("Extensions", "TypesAndSpecimen"): (f"{BASE_GBIF}/gbif/1.0/typesandspecimen.xml", GRUPO_TAXON),
    ("Extensions", "Identifier"): (f"{BASE_GBIF}/gbif/1.0/identifier.xml", GRUPO_TAXON),
    ("Extensions", "Reference"): (f"{BASE_GBIF}/gbif/1.0/references.xml", GRUPO_TAXON),
    ("Extensions", "DNADerivedData"): (f"{BASE_GBIF}/gbif/1.0/dna_derived_data_2024-07-11.xml", GRUPO_EVENTO),
    ("Extensions", "MaterialSample"): ("https://rs.gbif.org/extension/ggbn/materialsample.xml", GRUPO_EVENTO),
    ("Extensions", "Multimedia"): (f"{BASE_GBIF}/gbif/1.0/multimedia.xml", GRUPO_TRANSVERSAL),
    ("Extensions", "Audiovisual"): (f"{BASE_GBIF}/ac/audiovisual_2026-02-24.xml", GRUPO_TRANSVERSAL),
}

_NS_EXTENSION = "{http://rs.gbif.org/extension/}"
_NS_DCTERMS = "{http://purl.org/dc/terms/}"
_NS_XMLLANG = "{http://www.w3.org/XML/1998/namespace}lang"


def _descargar(url, timeout=30):
    with urllib.request.urlopen(url, timeout=timeout) as respuesta:
        return respuesta.read()


def _traduccion_es(prop):
    """Devuelve la traducción al español de una propiedad, o None."""
    for trad in prop.findall(_NS_EXTENSION + "translation"):
        if trad.get(_NS_XMLLANG) == "es":
            return trad
    return None


def _parsear_esquema(datos_xml):
    """Convierte un XML de esquema DwC-A en (meta, terminos).

    meta: título, rowType, namespace, descripción, fecha de emisión y grupo.
    terminos: {nombre: {label, definition, example, comments, qualName,
    required}} con preferencia por el texto en español cuando existe.
    """
    raiz = ET.fromstring(datos_xml)
    meta = {
        "titulo": raiz.get(_NS_DCTERMS + "title") or raiz.get("title", ""),
        "rowType": raiz.get("rowType", ""),
        "namespace": raiz.get("namespace", ""),
        "descripcion": raiz.get(_NS_DCTERMS + "description") or "",
        "emitido": raiz.get(_NS_DCTERMS + "issued") or "",
    }
    terminos = {}
    for prop in raiz.findall(_NS_EXTENSION + "property"):
        nombre = (prop.get("name") or "").strip()
        if not nombre:
            continue
        etiqueta = prop.get("label") or nombre
        definicion = prop.get(_NS_DCTERMS + "description") or ""
        traduccion = _traduccion_es(prop)
        if traduccion is not None:
            etiqueta = traduccion.get("label") or etiqueta
            definicion = traduccion.get(_NS_DCTERMS + "description") or definicion
        terminos[nombre] = {
            "label": etiqueta,
            "definition": definicion,
            "example": prop.get("examples") or "",
            "comments": prop.get("comments") or "",
            "qualName": prop.get("qualName") or "",
            "required": prop.get("required", "false"),
        }
    return meta, terminos


def descargar_esquemas(carpeta_destino, progreso=None):
    """Descarga todos los esquemas, los guarda y los parsea.

    carpeta_destino: carpeta donde se copian los XML oficiales tal cual
    (se crea si no existe; los archivos previos se sobrescriben).
    progreso: función opcional progreso(clave, total) para informar a la UI.
    Devuelve {(categoria, componente): (meta, terminos)}, con meta["grupo"]
    asignado a las extensiones.
    """
    os.makedirs(carpeta_destino, exist_ok=True)
    resultado = {}
    total = len(ESQUEMAS_DWC_A)
    for numero, (clave, (url, grupo)) in enumerate(ESQUEMAS_DWC_A.items(), 1):
        if progreso:
            progreso(clave, total)
        datos = _descargar(url)
        nombre_archivo = url.rsplit("/", 1)[-1]
        with open(os.path.join(carpeta_destino, nombre_archivo), "wb") as destino:
            destino.write(datos)
        meta, terminos = _parsear_esquema(datos)
        meta["grupo"] = grupo
        meta["url"] = url
        resultado[clave] = (meta, terminos)
    return resultado
