# Conversor Darwin Core / GBIF — versión revisada

## Cambios principales

- Detección inicial de codificación (`UTF-8`, `UTF-8 BOM`, `Windows-1252`, `ISO-8859-1`) y delimitador (`;`, `,`, tabulador, `|`). Se informa del número de columnas, presencia probable de cabecera y consistencia de las primeras filas. La detección es una propuesta revisable, no una garantía matemática.
- Secuencia geográfica de búsqueda: `verbatimLocality`, `locality`, `municipality`, `county`, `stateProvince`, `island`, `islandGroup`, `waterBody`, `higherGeography` y, opcionalmente, país/continente.
- Las observaciones, altitudes y profundidades no se añaden a la consulta del topónimo.
- Los nombres cortos (por ejemplo, Tamón, Tanes o Noreña) ya no se clasifican automáticamente como genéricos por tener pocas palabras.
- Las coordenadas de origen se conservan en `decimalLatitude` y `decimalLongitude`. El centroide del polígono se escribe en `centroidLatitude` y `centroidLongitude`.
- Se añaden `gazetteerPolygonWKT`, `gazetteerPolygonAreaM2` y `georeferenceRadiusInMeters`. El radio es la máxima distancia desde el centroide hasta los vértices del anillo disponible; es una medida de extensión de la geometría, no una precisión de la observación.

## Fuentes geográficas

La fuente local configurada mediante `GBIF_LOCAL_GAZETTEER_CSV` se consulta primero. Es un CSV UTF-8 normalizado con columnas `name,lat,lon,polygon_wkt,source` y, opcionalmente, `municipality,county,stateProvince,province,country`. Si un nombre aparece varias veces, el contexto administrativo debe permitir distinguirlo; si no, no se elige arbitrariamente.

Después se consultan GeoNames (punto, requiere `GEONAMES_USERNAME`) y, si se activa `GBIF_ENABLE_GETTY_TGN=1`, Getty TGN mediante SPARQL (punto/autoridad). Finalmente, Nominatim/OpenStreetMap intenta obtener la geometría poligonal. Configure un identificador de aplicación y contacto real mediante `GBIF_GEOCODER_USER_AGENT`; respete su política de uso y no lo utilice para geocodificación masiva indiscriminada.

Para España, el Nomenclátor Geográfico Básico de España del IGN/CNIG ofrece topónimos y coordenadas oficiales en descargas CSV/GML/MDB. Debe descargarse desde el CNIG y normalizarse al formato CSV local indicado para incorporarlo; esta versión no descarga ni transforma automáticamente el fichero oficial. Getty TGN sirve como autoridad y variantes históricas, pero no se presupone que proporcione polígonos. OpenAddresses, Overture Maps y Natural Earth no se consultan automáticamente en esta versión; son posibles fuentes complementarias, no equivalentes a un nomenclátor de localidades.

## Ejecución

```bash
python georreferencer.py
```

Dependencias opcionales existentes: `pyproj` para transformaciones de coordenadas y `mgrs` para MGRS. La aplicación Tkinter utiliza la biblioteca estándar.

## Configuración desde la interfaz (v4)

La ventana principal incluye los campos **Usuario GeoNames** y **User-Agent/contacto**. Introduzca el nombre de usuario de GeoNames y pulse **Aplicar** antes de procesar. La API de búsqueda de GeoNames empleada aquí utiliza nombre de usuario, no una contraseña. La configuración se aplica a la sesión actual; no se guarda en un fichero de credenciales.

La vista previa se lee en un hilo de trabajo separado para que la interfaz siga respondiendo. El procesamiento muestra una ventana de avance con registros procesados y una estimación de tiempo restante calculada a partir del ritmo observado. La estimación puede variar por la latencia de red y las esperas impuestas por los servicios externos.

El botón **Ayuda** abre la guía integrada, con descripción del flujo, requisitos de entrada, opciones y columnas de salida.


## Cambios de la versión 5: mapas comparativos y procesamiento paralelo

- El mapa individual y el mapa de todos los registros dibujan dos capas independientes: coordenadas originales (azul) y coordenadas nuevas/georreferenciadas (rojo). Se pueden activar o desactivar desde el control de capas.
- Cada punto abre una ficha con identificador, latitud/longitud, incertidumbre en metros (si está informada), fuente, protocolo, nivel/topónimo coincidente y los campos originales de la fila.
- Las incertidumbres de la serie original y de la nueva se representan como círculos de radio en metros; los polígonos se muestran en una capa independiente. Una incertidumbre ausente se indica como «No informada», no se inventa.
- El procesamiento de registros usa un grupo de trabajadores concurrentes configurable (1 a 8; valor inicial 4). La interfaz sigue respondiendo y presenta avance y tiempo restante estimado. Los resultados se vuelcan en el mismo orden del archivo de entrada.
- Las consultas a GeoNames y el cálculo de registros se ejecutan concurrentemente. La llamada al servicio público Nominatim se serializa y limita a una petición por segundo para respetar su política de uso; por ello aumentar los hilos no multiplica la velocidad de Nominatim.
- Si Leaflet no puede descargarse desde su CDN, el mapa muestra un mensaje de error explícito en lugar de una página aparentemente vacía.
