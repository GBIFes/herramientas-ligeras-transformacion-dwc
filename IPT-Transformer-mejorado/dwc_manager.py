"""
dwc_manager.py
==============
Qué hace:
    Gestiona de forma centralizada los metadatos Darwin Core (Cores y Extensiones),
    la inicialización, validación y caché del diccionario JSON local, la consulta
    de términos y metadatos, el cálculo de presencia en múltiples Cores/Extensiones,
    la determinación de obligatoriedad ('required') y las reglas de estilo visual
    (negrita para mandatorios, cursiva para opcionales, verde si están en varios
    componentes).

Quién lo llama:
    - ipt_dictionary_dialog.py, ipt_dialogs.py, dwc_vocabularies.py y los visores
      de términos y mapeo de IPT-Transformer.
"""

import json
import os
import tempfile
from tkinter import messagebox

DICTIONARY_FILENAME = "dwc_dictionary.json"

# Caché en memoria del diccionario: evita releer y revalidar el JSON en cada
# llamada.
_DB_CACHE = {"data": None, "mtime": None}

# Términos habitualmente obligatorios/clave cuando no vienen marcados en el JSON
_DEFAULT_REQUIRED_TERMS = {
    ("Cores", "Occurrence"): {"occurrenceID", "basisOfRecord", "scientificName"},
    ("Cores", "Taxon"): {"taxonID", "scientificName"},
    ("Cores", "Event"): {"eventID"},
    ("Extensions", "EMoF"): {"coreID", "measurementID", "measurementType", "measurementValue"},
    ("Extensions", "Distribution"): {"coreID"},
    ("Extensions", "VernacularName"): {"coreID", "vernacularName"},
    ("Extensions", "Identification"): {"coreID", "identificationID"},
    ("Extensions", "Multimedia"): {"coreID", "identifier"},
    ("Extensions", "ResourceRelationship"): {"coreID", "resourceRelationshipID", "relatedResourceID"},
    ("Extensions", "MaterialSample"): {"coreID", "materialSampleID"},
}


def _term(label, definition, example, required=False):
    return {
        "label": label,
        "definition": definition,
        "example": example,
        "required": bool(required),
    }


DEFAULT_DWC_DATABASE = {
    "Cores": {
        "Occurrence": {
            "description": "Datos de ocurrencias de especímenes, fósiles u observaciones en la naturaleza.",
            "id_column_default": "occurrenceID",
            "terms": {
                "occurrenceID": _term("occurrenceID", "Identificador único de la ocurrencia.", "urn:catalog:MNHN:Bird:12345", True),
                "basisOfRecord": _term("basisOfRecord", "Tipo de evidencia subyacente al registro.", "HumanObservation", True),
                "recordedBy": _term("recordedBy", "Persona(s) que colectaron u observaron el registro.", "Jane Doe"),
                "individualCount": _term("individualCount", "Número de individuos presentes en la ocurrencia.", "1"),
                "sex": _term("sex", "Sexo biológico del organismo registrado.", "Male"),
                "lifeStage": _term("lifeStage", "Estadio de vida o madurez del organismo.", "Adult"),
                "establishmentMeans": _term("establishmentMeans", "Estatus de establecimiento (native, introduced, etc.).", "native"),
                "occurrenceStatus": _term("occurrenceStatus", "Presencia o ausencia del organismo (present, absent).", "present"),
                "scientificName": _term("scientificName", "Nombre científico completo.", "Panthera onca", True),
                "decimalLatitude": _term("decimalLatitude", "Latitud geográfica en sistema decimal WGS84.", "19.4326"),
                "decimalLongitude": _term("decimalLongitude", "Longitud geográfica en sistema decimal WGS84.", "-99.1332"),
                "eventDate": _term("eventDate", "Fecha o intervalo en que ocurrió el registro.", "2026-06-15"),
                "type": _term("type", "Naturaleza o género del recurso (StillImage, Sound, PhysicalObject...).", "PhysicalObject"),
                "language": _term("language", "Idioma del recurso (código ISO 639-1).", "es"),
                "institutionCode": _term("institutionCode", "Código de la institución que custodia el espécimen.", "MNCN"),
                "collectionCode": _term("collectionCode", "Código de la colección dentro de la institución.", "Herpetología"),
                "datasetName": _term("datasetName", "Nombre del dataset al que pertenece el registro.", "Anfibios BOS"),
                "ownerInstitutionCode": _term("ownerInstitutionCode", "Código de la institución propietaria del registro.", "BOS"),
                "catalogNumber": _term("catalogNumber", "Número de catálogo del espécimen en la colección.", "12456"),
                "materialEntityRemarks": _term("materialEntityRemarks", "Notas sobre la entidad material (espécimen o lote).", "Ejemplar adulto en alcohol"),
                "occurrenceRemarks": _term("occurrenceRemarks", "Comentarios libres sobre la ocurrencia.", "Observado durante lluvia"),
                "year": _term("year", "Año del evento de observación o colecta.", "2024"),
                "month": _term("month", "Mes del evento (1-12).", "5"),
                "day": _term("day", "Día del mes del evento.", "17"),
                "verbatimEventDate": _term("verbatimEventDate", "Fecha del evento tal como aparece en la fuente original.", "17/05/2024"),
                "eventTime": _term("eventTime", "Hora del evento.", "21:45"),
                "habitat": _term("habitat", "Hábitat donde se produjo la ocurrencia.", "Riera temporal"),
                "country": _term("country", "País o territorio principal de la localidad.", "España"),
                "countryCode": _term("countryCode", "Código ISO 3166-1 alpha-2 del país.", "ES"),
                "stateProvince": _term("stateProvince", "Comunidad autónoma, provincia o estado.", "Cataluña"),
                "municipality": _term("municipality", "Municipio de la localidad.", "Banyoles"),
                "locality": _term("locality", "Descripción específica del lugar.", "Lago de Banyoles, orilla oeste"),
                "verbatimElevation": _term("verbatimElevation", "Altitud tal como aparece en la fuente original.", "180 m"),
                "geodeticDatum": _term("geodeticDatum", "Sistema de referencia geodésico de las coordenadas.", "WGS84"),
                "coordinateUncertaintyInMeters": _term("coordinateUncertaintyInMeters", "Incertidumbre horizontal de las coordenadas, en metros.", "30"),
                "georeferenceSources": _term("georeferenceSources", "Fuente usada para la georreferenciación.", "ICGC 1:5000"),
                "georeferencesBy": _term("georeferencesBy", "Persona(s) que realizaron la georreferenciación.", "J. Estrada"),
                "georeferencedDate": _term("georeferencedDate", "Fecha en que se georreferenció el registro.", "2024-06-01"),
                "georeferenceRemarks": _term("georeferenceRemarks", "Notas sobre la georreferenciación.", "Centro del municipio"),
                "identifiedBy": _term("identifiedBy", "Persona que realizó la determinación taxonómica.", "Dr. Botanist"),
                "dateIdentified": _term("dateIdentified", "Fecha de la determinación taxonómica.", "2024-06-10"),
                "identificationVerificationStatus": _term("identificationVerificationStatus", "Indica si la determinación ha sido verificada.", "verified"),
                "kingdom": _term("kingdom", "Reino taxonómico.", "Animalia"),
                "phylum": _term("phylum", "Filo o división.", "Chordata"),
                "class": _term("class", "Clase.", "Amphibia"),
                "order": _term("order", "Orden.", "Anura"),
                "family": _term("family", "Familia.", "Alytidae"),
                "genus": _term("genus", "Género.", "Alytes"),
                "subgenus": _term("subgenus", "Subgénero.", "Alytes"),
                "specificEpithet": _term("specificEpithet", "Epíteto específico del nombre científico.", "obstetricans"),
                "infraspecificEpithet": _term("infraspecificEpithet", "Epíteto infraespecífico, si existe.", "almogavarii"),
                "taxonRank": _term("taxonRank", "Rango taxonómico del nombre científico.", "species"),
                "scientificNameAuthorship": _term("scientificNameAuthorship", "Autoría del nombre científico.", "(Bosca, 1875)"),
                "eventID": _term("eventID", "Identificador del evento de muestreo al que pertenece la ocurrencia.", "EV-2026-01"),
                "recordNumber": _term("recordNumber", "Identificador original dado por el colector al registro.", "JE-2024-117"),
                "otherCatalogNumbers": _term("otherCatalogNumbers", "Otros números de catálogo o identificadores del espécimen.", "BOS-A-0099"),
                "reproductiveCondition": _term("reproductiveCondition", "Condición reproductiva del espécimen en el momento de la observación.", "con huevos"),
                "preparationType": _term("preparationType", "Tipo de preparación o conservación del espécimen.", "alcohol 70%"),
                "disposition": _term("disposition", "Ubicación o destino actual del espécimen.", "en colección"),
                "associatedMedia": _term("associatedMedia", "Lista de recursos multimedia asociados al registro.", "https://images.org/foto1.jpg"),
                "associatedReferences": _term("associatedReferences", "Referencias bibliográficas asociadas al registro.", "Estrada 2024, Butll. Soc. Cat. Herp. 30:12"),
                "associatedOccurrences": _term("associatedOccurrences", "Identificadores de otras ocurrencias relacionadas.", "urn:catalog:MNCN:Herp:998"),
                "previousIdentifications": _term("previousIdentifications", "Historial de determinaciones previas del espécimen.", "Alytes obstetricans det. Pérez 1990"),
                "dynamicProperties": _term("dynamicProperties", "Propiedades adicionales en formato JSON u otro estructurado.", '{"peso_g": 12}'),
                "eventRemarks": _term("eventRemarks", "Comentarios sobre el evento de muestreo.", "Muestreo nocturno con linterna"),
                "samplingProtocol": _term("samplingProtocol", "Nombre o descripción del método de muestreo.", "Transecto acústico"),
                "samplingEffort": _term("samplingEffort", "Esfuerzo de muestreo (duración, distancia...).", "45 min / 1 km"),
                "continent": _term("continent", "Continente de la localidad.", "Europa"),
                "waterBody": _term("waterBody", "Masa de agua de la localidad.", "Río Ter"),
                "island": _term("island", "Nombre de la isla de la localidad.", "Menorca"),
                "islandGroup": _term("islandGroup", "Grupo de islas de la localidad.", "Baleares"),
                "county": _term("county", "Condado, comarca o subdivisión secundaria.", "Pla de l'Estany"),
                "higherGeography": _term("higherGeography", "Lista jerárquica de unidades geográficas superiores.", "Europa | España | Cataluña"),
                "locationID": _term("locationID", "Identificador de la localidad en un sistema de referencia.", "LOC-045"),
                "locationAccordingTo": _term("locationAccordingTo", "Fuente de la descripción de la localidad.", "ICGC"),
                "locationRemarks": _term("locationRemarks", "Comentarios sobre la localidad.", "Punto GPS en la orilla"),
                "verbatimLocality": _term("verbatimLocality", "Localidad tal como aparece en la fuente original.", "Bañols, lac"),
                "verbatimCoordinates": _term("verbatimCoordinates", "Coordenadas tal como aparecen en la fuente original.", "31T 468215 4669312"),
                "verbatimCoordinateSystem": _term("verbatimCoordinateSystem", "Sistema de coordenadas original.", "UTM"),
                "verbatimLatitude": _term("verbatimLatitude", "Latitud tal como aparece en la fuente original.", "42°07'54\"N"),
                "verbatimLongitude": _term("verbatimLongitude", "Longitud tal como aparece en la fuente original.", "2°45'32\"E"),
                "verbatimSRS": _term("verbatimSRS", "Sistema de referencia de las coordenadas originales.", "EPSG:4326"),
                "footprintWKT": _term("footprintWKT", "Representación del área como geometría WKT.", "POLYGON((...))"),
                "footprintSRS": _term("footprintSRS", "Sistema de referencia de la geometría WKT.", "EPSG:4326"),
                "footprintSpatialFit": _term("footprintSpatialFit", "Ajuste entre el área representada y la real.", "1"),
                "georeferenceProtocol": _term("georeferenceProtocol", "Protocolo seguido para georreferenciar.", "MaNIS/Georef"),
                "minimumElevationInMeters": _term("minimumElevationInMeters", "Altitud mínima del evento, en metros.", "150"),
                "maximumElevationInMeters": _term("maximumElevationInMeters", "Altitud máxima del evento, en metros.", "210"),
                "minimumDepthInMeters": _term("minimumDepthInMeters", "Profundidad mínima del evento, en metros.", "0"),
                "maximumDepthInMeters": _term("maximumDepthInMeters", "Profundidad máxima del evento, en metros.", "2"),
                "minimumDistanceAboveSurfaceInMeters": _term("minimumDistanceAboveSurfaceInMeters", "Distancia mínima sobre la superficie, en metros.", "0"),
                "maximumDistanceAboveSurfaceInMeters": _term("maximumDistanceAboveSurfaceInMeters", "Distancia máxima sobre la superficie, en metros.", "0"),
                "startDayOfYear": _term("startDayOfYear", "Día del año (1-366) en que empieza el evento.", "138"),
                "endDayOfYear": _term("endDayOfYear", "Día del año (1-366) en que termina el evento.", "138"),
                "identificationID": _term("identificationID", "Identificador de la determinación taxonómica.", "ident-01"),
                "identificationQualifier": _term("identificationQualifier", "Calificador de la determinación (cf., aff., etc.).", "cf."),
                "identificationReferences": _term("identificationReferences", "Referencias usadas para la determinación.", "Salvador & Pleguezuelos 2002"),
                "identificationRemarks": _term("identificationRemarks", "Comentarios sobre la determinación.", "Determinado por canto"),
                "typeStatus": _term("typeStatus", "Estatus nomenclatural del tipo (Holotype, Paratype...).", "Paratype"),
                "higherClassification": _term("higherClassification", "Lista jerárquica de taxones superiores separados por comas o tubos.", "Animalia | Chordata | Amphibia | Anura"),
                "taxonID": _term("taxonID", "Identificador del taxón en una lista o catálogo.", "urn:lsid:amphibianspecies.org:names:3051"),
                "acceptedNameUsage": _term("acceptedNameUsage", "Nombre aceptado si este registro es sinónimo.", "Alytes obstetricans (Bosca, 1875)"),
                "acceptedNameUsageID": _term("acceptedNameUsageID", "Identificador del nombre aceptado.", "urn:lsid:amphibianspecies.org:names:3051"),
                "parentNameUsage": _term("parentNameUsage", "Nombre del taxón superior inmediato.", "Alytes"),
                "parentNameUsageID": _term("parentNameUsageID", "Identificador del taxón superior inmediato.", "urn:lsid:amphibianspecies.org:names:3040"),
                "originalNameUsage": _term("originalNameUsage", "Combinación original con la que se describió el nombre.", "Bombinator obstetricans"),
                "originalNameUsageID": _term("originalNameUsageID", "Identificador de la combinación original.", "urn:lsid:ipni.org:names:320035-2:1"),
                "taxonConceptID": _term("taxonConceptID", "Identificador del concepto taxonómico aplicado.", "https://www.gbif.org/species/5219404"),
                "scientificNameID": _term("scientificNameID", "Identificador del nombre científico (WoRMS, LSID...).", "urn:lsid:marinespecies.org:taxname:126141"),
                "nameAccordingTo": _term("nameAccordingTo", "Fuente según la cual se aplica el nombre.", "Frost 2024"),
                "nameAccordingToID": _term("nameAccordingToID", "Identificador de la fuente de aplicación del nombre.", "https://amphibiansoftheworld.amnh.org/..."),
                "namePublishedIn": _term("namePublishedIn", "Referencia donde se publicó el nombre.", "Bosca 1875, Bull. Soc. Zool. Fr."),
                "namePublishedInID": _term("namePublishedInID", "Identificador de la publicación del nombre.", "https://biodiversitylibrary.org/page/1234"),
                "namePublishedInYear": _term("namePublishedInYear", "Año de publicación del nombre.", "1875"),
                "verbatimTaxonRank": _term("verbatimTaxonRank", "Rango taxonómico tal como aparece en la fuente.", "subsp."),
                "nomenclaturalCode": _term("nomenclaturalCode", "Código de nomenclatura aplicable.", "ICZN"),
                "nomenclaturalStatus": _term("nomenclaturalStatus", "Estatus nomenclatural del nombre.", "nom. conserv."),
                "taxonRemarks": _term("taxonRemarks", "Comentarios sobre el taxón.", "Población introducida"),
                "vernacularName": _term("vernacularName", "Nombre común del organismo.", "Tórtola de vientre amarillo"),
            },
        },
        "Taxon": {
            "description": "Listas de chequeo taxonómicas y clasificación sistemática de especies.",
            "id_column_default": "taxonID",
            "terms": {
                "taxonID": _term("taxonID", "Identificador único del taxón.", "urn:lsid:ipni.org:names:320035-2:1", True),
                "scientificName": _term("scientificName", "Nombre científico con autoría.", "Quercus robur L.", True),
                "acceptedNameUsage": _term("acceptedNameUsage", "Nombre aceptado si este registro es sinónimo.", "Alytes obstetricans (Bosca, 1875)"),
                "parentNameUsage": _term("parentNameUsage", "Nombre del taxón superior inmediato.", "Alytes"),
                "taxonomicStatus": _term("taxonomicStatus", "Estatus taxonómico (accepted, synonym).", "accepted"),
                "taxonRank": _term("taxonRank", "Rango taxonómico (species, genus, family).", "species"),
                "kingdom": _term("kingdom", "Reino taxonómico.", "Plantae"),
                "phylum": _term("phylum", "Filo o división.", "Tracheophyta"),
                "class": _term("class", "Clase.", "Magnoliopsida"),
                "order": _term("order", "Orden.", "Fagales"),
                "family": _term("family", "Familia.", "Fagaceae"),
                "genus": _term("genus", "Género.", "Quercus"),
                "scientificNameAuthorship": _term("scientificNameAuthorship", "Autoría del nombre científico.", "L."),
                "acceptedNameUsageID": _term("acceptedNameUsageID", "Identificador del nombre aceptado si el registro es sinónimo.", "TAX-001"),
                "originalNameUsage": _term("originalNameUsage", "Combinación original con la que se describió el nombre.", "Bombinator obstetricans"),
                "originalNameUsageID": _term("originalNameUsageID", "Identificador de la combinación original.", "TAX-ORIG-001"),
                "parentNameUsageID": _term("parentNameUsageID", "Identificador del taxón superior inmediato.", "TAX-3040"),
                "taxonConceptID": _term("taxonConceptID", "Identificador del concepto taxonómico aplicado.", "https://www.gbif.org/species/5219404"),
                "scientificNameID": _term("scientificNameID", "Identificador del nombre científico en un nomenclátor.", "urn:lsid:marinespecies.org:taxname:126141"),
                "higherClassification": _term("higherClassification", "Lista jerárquica de taxones superiores.", "Animalia | Chordata | Amphibia | Anura"),
                "verbatimTaxonRank": _term("verbatimTaxonRank", "Rango taxonómico tal como aparece en la fuente.", "subsp."),
                "nameAccordingTo": _term("nameAccordingTo", "Fuente según la cual se aplica el nombre.", "Frost 2024"),
                "nameAccordingToID": _term("nameAccordingToID", "Identificador de la fuente de aplicación del nombre.", "https://amphibiansoftheworld.amnh.org/..."),
                "namePublishedIn": _term("namePublishedIn", "Referencia donde se publicó el nombre.", "Bosca 1875, Bull. Soc. Zool. Fr."),
                "namePublishedInID": _term("namePublishedInID", "Identificador de la publicación del nombre.", "https://biodiversitylibrary.org/page/1234"),
                "namePublishedInYear": _term("namePublishedInYear", "Año de publicación del nombre.", "1875"),
                "nomenclaturalCode": _term("nomenclaturalCode", "Código de nomenclatura aplicable.", "ICZN"),
                "nomenclaturalStatus": _term("nomenclaturalStatus", "Estatus nomenclatural del nombre.", "nom. conserv."),
                "vernacularName": _term("vernacularName", "Nombre común del taxón.", "Tórtola de vientre amarillo"),
                "taxonRemarks": _term("taxonRemarks", "Comentarios sobre el taxón.", "Incluye subespecie almogavarii"),
            },
        },
        "Event": {
            "description": "Eventos de muestreo, expediciones ecológicas o estaciones de monitoreo.",
            "id_column_default": "eventID",
            "terms": {
                "eventID": _term("eventID", "Identificador único del evento de muestreo.", "EV-2026-01", True),
                "parentEventID": _term("parentEventID", "ID del evento contenedor superior en jerarquías.", "EV-2026"),
                "fieldNumber": _term("fieldNumber", "Identificador de la excursión o campaña de campo.", "COL-456"),
                "eventDate": _term("eventDate", "Fecha o intervalo del evento (ISO 8601).", "2024-05-17"),
                "samplingProtocol": _term("samplingProtocol", "Nombre o descripción del método de muestreo.", "Trampas de fosa"),
                "habitat": _term("habitat", "Descripción del hábitat del evento.", "Riera mediterránea con bosque de ribera"),
                "decimalLatitude": _term("decimalLatitude", "Latitud geográfica decimal WGS84.", "41.9301"),
                "decimalLongitude": _term("decimalLongitude", "Longitud geográfica decimal WGS84.", "2.2549"),
                "sampleSizeValue": _term("sampleSizeValue", "Valor numérico del tamaño de muestra del evento.", "12"),
                "sampleSizeUnit": _term("sampleSizeUnit", "Unidad del tamaño de muestra.", "trampas-noche"),
                "samplingEffort": _term("samplingEffort", "Esfuerzo de muestreo (duración, distancia...).", "2 h / 500 m"),
                "startDayOfYear": _term("startDayOfYear", "Día del año (1-366) en que empieza el evento.", "138"),
                "endDayOfYear": _term("endDayOfYear", "Día del año (1-366) en que termina el evento.", "140"),
                "verbatimEventDate": _term("verbatimEventDate", "Fecha del evento tal como aparece en la fuente original.", "17-19/05/2024"),
                "eventRemarks": _term("eventRemarks", "Comentarios sobre el evento.", "Lluvia intermitente"),
                "fieldNotes": _term("fieldNotes", "Notas de campo del evento.", "Cuaderno 3, p. 12"),
                "locationID": _term("locationID", "Identificador de la localidad del evento.", "LOC-045"),
                "continent": _term("continent", "Continente de la localidad.", "Europa"),
                "waterBody": _term("waterBody", "Masa de agua de la localidad.", "Río Ter"),
                "country": _term("country", "País o territorio principal de la localidad.", "España"),
                "countryCode": _term("countryCode", "Código ISO 3166-1 alpha-2 del país.", "ES"),
                "stateProvince": _term("stateProvince", "Comunidad autónoma, provincia o estado.", "Cataluña"),
                "county": _term("county", "Condado, comarca o subdivisión secundaria.", "Osona"),
                "municipality": _term("municipality", "Municipio de la localidad.", "Vic"),
                "locality": _term("locality", "Descripción específica del lugar.", "Riera de Sentfores, km 2"),
                "verbatimLocality": _term("verbatimLocality", "Localidad tal como aparece en la fuente original.", "Riera s/n"),
                "minimumElevationInMeters": _term("minimumElevationInMeters", "Altitud mínima del evento, en metros.", "480"),
                "maximumElevationInMeters": _term("maximumElevationInMeters", "Altitud máxima del evento, en metros.", "520"),
                "verbatimElevation": _term("verbatimElevation", "Altitud tal como aparece en la fuente original.", "500 m aprox."),
                "geodeticDatum": _term("geodeticDatum", "Sistema de referencia geodésico de las coordenadas.", "WGS84"),
                "coordinateUncertaintyInMeters": _term("coordinateUncertaintyInMeters", "Incertidumbre horizontal de las coordenadas, en metros.", "50"),
                "footprintWKT": _term("footprintWKT", "Representación del área como geometría WKT.", "LINESTRING(...)"),
                "locationAccordingTo": _term("locationAccordingTo", "Fuente de la descripción de la localidad.", "ICGC"),
                "locationRemarks": _term("locationRemarks", "Comentarios sobre la localidad.", "Tramos 1-3"),
                "eventTime": _term("eventTime", "Hora del evento.", "06:30"),
                "year": _term("year", "Año del evento.", "2024"),
                "month": _term("month", "Mes del evento (1-12).", "5"),
                "day": _term("day", "Día del mes del evento.", "17"),
            },
        },
    },
    "Extensions": {
        "EMoF": {
            "description": "MeasurementOrFact: Mediciones, rasgos fenotípicos, variables ambientales o hechos cuantitativos.",
            "fk_column_default": "coreID",
            "self_id_default": "measurementID",
            "self_parent_default": "parentMeasurementID",
            "terms": {
                "measurementID": _term("measurementID", "ID único de la medida.", "m-01", True),
                "coreID": _term("coreID", "Clave foránea hacia el registro Core.", "occ-123", True),
                "parentMeasurementID": _term("parentMeasurementID", "ID de la medida padre para jerarquías.", "m-00"),
                "measurementType": _term("measurementType", "Variable o rasgo medido.", "Leaf area", True),
                "measurementValue": _term("measurementValue", "Valor de la medición.", "12.5", True),
                "measurementUnit": _term("measurementUnit", "Unidad de medida estándar.", "cm2"),
                "measurementAccuracy": _term("measurementAccuracy", "Precisión del instrumento de medición.", "0.1"),
                "measurementDeterminedBy": _term("measurementDeterminedBy", "Persona u organización que midió.", "Dr. Smith"),
                "measurementMethod": _term("measurementMethod", "Método o protocolo analítico.", "Digital scanner"),
                "measurementRemarks": _term("measurementRemarks", "Notas o comentarios adicionales.", "Hoja sana sin daños"),
                "measurementTypeID": _term("measurementTypeID", "Identificador del tipo de medida en un vocabulario (URI).", "http://vocab.nerc.ac.uk/.../P091"),
                "measurementValueID": _term("measurementValueID", "Identificador del valor en un vocabulario controlado.", "http://vocab.nerc.ac.uk/.../L05"),
                "measurementUnitID": _term("measurementUnitID", "Identificador de la unidad (QUID, UCUM...).", "http://qudt.org/vocab/unit/CentiM"),
                "measurementDeterminedDate": _term("measurementDeterminedDate", "Fecha en que se tomó la medición.", "2024-05-18"),
            },
        },
        "Distribution": {
            "description": "Species Distribution: Estatus geográfico, amenazas, estatus de invasión y regiones.",
            "fk_column_default": "coreID",
            "self_id_default": "distributionID",
            "self_parent_default": "",
            "terms": {
                "distributionID": _term("distributionID", "ID único del registro de distribución.", "dist-01"),
                "coreID": _term("coreID", "Clave foránea hacia el taxón Core.", "taxon-456", True),
                "locality": _term("locality", "Nombre de la localidad geográfica.", "Cataluña"),
                "country": _term("country", "Nombre del país.", "México"),
                "stateProvince": _term("stateProvince", "Estado, provincia o departamento.", "Oaxaca"),
                "occurrenceStatus": _term("occurrenceStatus", "Estatus de presencia en la zona.", "present"),
                "threatStatus": _term("threatStatus", "Categoría de amenaza según la IUCN.", "VU"),
                "establishmentMeans": _term("establishmentMeans", "Medio de establecimiento (native, introduced).", "native"),
                "locationID": _term("locationID", "Identificador de la unidad geográfica de la distribución.", "TDWG:ESP-SPC"),
                "degreeOfEstablishment": _term("degreeOfEstablishment", "Grado de establecimiento de la población (native, established...).", "established"),
                "pathway": _term("pathway", "Vía de introducción según el vocabulario CBD.", "pet"),
                "appendixCITES": _term("appendixCITES", "Apéndice CITES del taxón, si aplica.", "II"),
                "lifeStage": _term("lifeStage", "Estadio de vida al que aplica la distribución.", "Adult"),
                "countryCode": _term("countryCode", "Código ISO 3166-1 alpha-2 del país.", "ES"),
            },
        },
        "VernacularName": {
            "description": "Nombres comunes o vernáculos asociados a los taxones en diferentes idiomas.",
            "fk_column_default": "coreID",
            "self_id_default": "",
            "self_parent_default": "",
            "terms": {
                "coreID": _term("coreID", "Clave foránea hacia el taxón Core.", "taxon-456", True),
                "vernacularName": _term("vernacularName", "Nombre común de la especie.", "Roble común", True),
                "language": _term("language", "Idioma del nombre común (ISO 639-1).", "es"),
                "isPreferredName": _term("isPreferredName", "Indica si es el nombre común principal.", "true"),
                "sex": _term("sex", "Sexo al que aplica el nombre común, si aplica.", "both"),
                "countryCode": _term("countryCode", "País donde se usa el nombre común.", "ES"),
                "locality": _term("locality", "Localidad de uso del nombre común.", "Baleares"),
                "lifeStage": _term("lifeStage", "Estadio de vida al que aplica el nombre.", "larva"),
                "femaleName": _term("femaleName", "Nombre común específico para hembras.", "rana hembra"),
                "maleName": _term("maleName", "Nombre común específico para machos.", "rana macho"),
                "isPlural": _term("isPlural", "Indica si el nombre es plural.", "false"),
                "temporal": _term("temporal", "Periodo temporal de uso del nombre.", "siglo XX"),
                "source": _term("source", "Fuente del nombre común.", "Salvador 1997"),
                "vernacularRemarks": _term("vernacularRemarks", "Comentarios sobre el nombre común.", "Uso local en Menorca"),
            },
        },
        "Identification": {
            "description": "Historial de determinaciones e identificaciones taxonómicas de los especímenes.",
            "fk_column_default": "coreID",
            "self_id_default": "identificationID",
            "self_parent_default": "",
            "terms": {
                "identificationID": _term("identificationID", "ID único de la determinación.", "ident-01", True),
                "coreID": _term("coreID", "Clave foránea hacia la ocurrencia Core.", "occ-123", True),
                "identifiedBy": _term("identifiedBy", "Persona que realizó la identificación.", "Dr. Botanist"),
                "dateIdentified": _term("dateIdentified", "Fecha en que se realizó la identificación.", "2024-11-20"),
                "identificationQualifier": _term("identificationQualifier", "Calificador taxonómico (ej. cf., aff.).", "cf."),
                "typeStatus": _term("typeStatus", "Estatus de tipo nomenclatural (ej. Holotype).", "Holotype"),
                "identificationReferences": _term("identificationReferences", "Referencias usadas en la determinación.", "Salvador 1997"),
                "identificationVerificationStatus": _term("identificationVerificationStatus", "Indica si la determinación ha sido verificada.", "verified"),
                "identificationRemarks": _term("identificationRemarks", "Comentarios sobre la determinación.", "Por genética"),
                "scientificName": _term("scientificName", "Nombre científico determinado.", "Alytes obstetricans"),
                "acceptedNameUsage": _term("acceptedNameUsage", "Nombre aceptado si este registro es sinónimo.", "Alytes almogavarii"),
                "taxonRank": _term("taxonRank", "Rango del nombre determinado.", "species"),
            },
        },
        "Multimedia": {
            "description": "Simple Multimedia: Enlaces a recursos digitales (fotografías, audios, vídeos).",
            "fk_column_default": "coreID",
            "self_id_default": "identifier",
            "self_parent_default": "",
            "terms": {
                "identifier": _term("identifier", "URI o URL del archivo multimedia.", "https://images.org/img1.jpg", True),
                "coreID": _term("coreID", "Clave foránea hacia el Core.", "occ-123", True),
                "type": _term("type", "Tipo de recurso (StillImage, Sound, MovingImage).", "StillImage"),
                "format": _term("format", "Formato MIME del archivo.", "image/jpeg"),
                "title": _term("title", "Título o descripción corta de la obra.", "Macho cantando"),
                "creator": _term("creator", "Autor, fotógrafo o creador del recurso.", "Javier Estrada"),
                "license": _term("license", "Enlace a la licencia de uso.", "http://creativecommons.org/licenses/by/4.0/"),
                "description": _term("description", "Descripción detallada del recurso.", "Canto de reclamo en charca"),
                "rightsHolder": _term("rightsHolder", "Titular de los derechos del recurso.", "BOS"),
                "publisher": _term("publisher", "Editor o publicador del recurso.", "BOS"),
                "references": _term("references", "Enlace a la página del registro relacionado.", "https://bos.gbif.es/occ/123"),
                "created": _term("created", "Fecha de creación del recurso.", "2024-05-17"),
                "spatial": _term("spatial", "Cobertura espacial del recurso.", "Banyoles"),
                "contributor": _term("contributor", "Colaboradores del recurso.", "T. Garriga"),
                "webStatement": _term("webStatement", "Declaración web de derechos.", "CC BY 4.0"),
                "furtherInformationURL": _term("furtherInformationURL", "URL con más información del recurso.", "https://bos.gbif.es/img/123"),
            },
        },
        "ResourceRelationship": {
            "description": "Relaciones lógicas o ecológicas entre diferentes registros o recursos del dataset.",
            "fk_column_default": "coreID",
            "self_id_default": "resourceRelationshipID",
            "self_parent_default": "",
            "terms": {
                "resourceRelationshipID": _term("resourceRelationshipID", "ID único de la relación.", "rel-01", True),
                "coreID": _term("coreID", "Clave foránea al registro origen.", "occ-123", True),
                "resourceRelationship": _term("resourceRelationship", "Tipo de relación (ej. parasiteOf, pollinatedBy).", "parasiteOf"),
                "relatedResourceID": _term("relatedResourceID", "ID del recurso relacionado.", "occ-999", True),
                "resourceID": _term("resourceID", "Identificador del recurso origen de la relación.", "occ-123"),
                "relationshipOfResource": _term("relationshipOfResource", "Tipo de relación (parasiteOf, pollinatedBy...).", "parasiteOf"),
                "relationshipAccordingTo": _term("relationshipAccordingTo", "Fuente que establece la relación.", "Smith 2020"),
                "relationshipEstablishedDate": _term("relationshipEstablishedDate", "Fecha en que se estableció la relación.", "2024-06-01"),
                "relationshipEstablishedBy": _term("relationshipEstablishedBy", "Persona que estableció la relación.", "J. Estrada"),
                "relationshipRemarks": _term("relationshipRemarks", "Comentarios sobre la relación.", "Observado en la misma charca"),
            },
        },
    },
}


def is_term_required(term_name, meta=None, category=None, component_type=None):
    """Determina si un término es mandatorio ('required') en el componente dado."""
    if isinstance(meta, dict) and "required" in meta:
        val = meta.get("required")
        if isinstance(val, bool):
            return val
        if isinstance(val, (int, float)):
            return bool(val)
        if str(val).strip().lower() in ("true", "1", "yes", "sí", "si", "required", "mandatory"):
            return True
        if str(val).strip().lower() in ("false", "0", "no", "optional", ""):
            return False

    if category and component_type:
        req_set = _DEFAULT_REQUIRED_TERMS.get((category, component_type), set())
        if term_name in req_set:
            return True

    if isinstance(meta, dict):
        comp_id = str(meta.get("id_column_default") or meta.get("fk_column_default") or "").strip()
        if comp_id and term_name == comp_id:
            return True

    return False


def get_dictionary_path():
    current_dir = os.path.dirname(os.path.abspath(__file__))
    return os.path.join(current_dir, DICTIONARY_FILENAME)


def verify_and_initialize_dictionary(parent_window=None):
    """Inicializa si falta; informa de errores sin reemplazar un JSON dañado."""
    path = get_dictionary_path()
    if not os.path.exists(path):
        save_dictionary(DEFAULT_DWC_DATABASE)
    try:
        return load_dwc_database()
    except ValueError as exc:
        if parent_window:
            messagebox.showerror("Diccionario no válido", str(exc), parent=parent_window)
        raise


def save_dictionary(data):
    validate_dictionary(data)
    path = get_dictionary_path()
    temp_path = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", dir=os.path.dirname(path),
            suffix=".tmp", delete=False
        ) as f:
            temp_path = f.name
            json.dump(data, f, indent=2, ensure_ascii=False)
        os.replace(temp_path, path)
        _DB_CACHE["data"] = None
        _DB_CACHE["mtime"] = None
    finally:
        if temp_path and os.path.exists(temp_path):
            os.unlink(temp_path)


def validate_dictionary(data):
    if not isinstance(data, dict):
        raise ValueError("El diccionario debe ser un objeto JSON.")
    for category in ("Cores", "Extensions"):
        if not isinstance(data.get(category), dict) or not data[category]:
            raise ValueError(f"Falta la categoría '{category}'.")
        for name, component in data[category].items():
            if not isinstance(component, dict) or not isinstance(component.get("terms"), dict):
                raise ValueError(f"Componente no válido: {name}.")
            if not component["terms"] or any(
                not isinstance(term, str) or not isinstance(meta, dict)
                for term, meta in component["terms"].items()
            ):
                raise ValueError(f"Términos no válidos en {name}.")
    return data


def update_dictionary_from_source(parent_window=None):
    """Compatibilidad: no simula una sincronización ni sobrescribe datos locales."""
    if parent_window:
        messagebox.showinfo(
            "Diccionario local",
            "La sincronización automática no está implementada. "
            "Use update_dictionary.py para validar e importar un JSON compatible. "
            "El diccionario existente no se ha modificado.",
            parent=parent_window,
        )
    return False


def load_dwc_database():
    path = get_dictionary_path()
    if not os.path.exists(path):
        save_dictionary(DEFAULT_DWC_DATABASE)
    try:
        mtime = os.path.getmtime(path)
    except OSError:
        mtime = None
    if _DB_CACHE["data"] is not None and _DB_CACHE["mtime"] == mtime:
        return _DB_CACHE["data"]
    try:
        with open(path, "r", encoding="utf-8-sig") as f:
            data = validate_dictionary(json.load(f))
    except (OSError, ValueError, TypeError) as exc:
        raise ValueError(f"No se puede cargar el diccionario '{path}': {exc}") from exc
    _DB_CACHE["data"] = data
    _DB_CACHE["mtime"] = mtime
    return data


def _component(db, component_type, is_core):
    components = db.get("Cores" if is_core else "Extensions", {})
    key = str(component_type).strip().casefold()
    for name, data in components.items():
        if name.casefold() == key:
            return data
    if ":" in key:
        key = key.split(":", 1)[1].strip()
        for name, data in components.items():
            if name.casefold() == key:
                return data
    return {}


def get_core_types():
    db = load_dwc_database()
    return list(db.get("Cores", {}).keys())


def get_extension_types():
    db = load_dwc_database()
    return list(db.get("Extensions", {}).keys())


def get_terms_for_type(component_type, is_core=True):
    db = load_dwc_database()
    matched_data = _component(db, component_type, is_core)
    terms_dict = matched_data.get("terms", {})
    return list(terms_dict.keys())


def get_term_metadata(component_type, term_name, is_core=True):
    db = load_dwc_database()
    matched_data = _component(db, component_type, is_core)
    terms_dict = matched_data.get("terms", {})
    return terms_dict.get(
        term_name,
        {
            "label": term_name,
            "definition": "Sin metadatos en el diccionario local.",
            "example": "N/A",
            "required": False,
        },
    )


def get_term_locations(term_name, db=None):
    """Devuelve lista de ubicaciones [(categoria, componente, meta)] donde aparece el término."""
    database = db if db is not None else load_dwc_database()
    locations = []
    for category in ("Cores", "Extensions"):
        components = database.get(category, {})
        if not isinstance(components, dict):
            continue
        for comp_name, comp_data in components.items():
            if not isinstance(comp_data, dict):
                continue
            terms = comp_data.get("terms", {})
            if term_name in terms and isinstance(terms[term_name], dict):
                locations.append((category, comp_name, terms[term_name]))
    return locations


def get_term_style_spec(term_name, meta=None, category=None, component_type=None, db=None):
    """Devuelve la especificación visual de un término según obligatoriedad y presencia múltiple:
    - weight: "bold" si mandatorio, "normal" si opcional.
    - slant: "italic" si opcional, "roman" si mandatorio.
    - fg: "#1b7f3b" (verde) si aparece en >= 2 Cores/Extensiones; si no, None (color por defecto).
    - multi_location: bool indicando si está en varios Cores y/o Extensiones.
    - required: bool indicando si es mandatorio en este componente.
    - locations: lista de (categoria, componente) donde existe el término.
    """
    locs = get_term_locations(term_name, db=db)
    loc_pairs = [(cat, comp) for cat, comp, _ in locs]
    multi_location = len(loc_pairs) >= 2

    target_meta = meta
    if target_meta is None and category and component_type:
        for cat, comp, m in locs:
            if cat == category and comp == component_type:
                target_meta = m
                break

    required = is_term_required(
        term_name,
        meta=target_meta,
        category=category,
        component_type=component_type,
    )

    return {
        "required": required,
        "multi_location": multi_location,
        "locations": loc_pairs,
        "weight": "bold" if required else "normal",
        "slant": "italic" if not required else "roman",
        "fg": "#1b7f3b" if multi_location else None,
    }