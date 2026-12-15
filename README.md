# Herramientas Ligeras
Herramientas para la visualización, modificación y preparación de archivos para su publicación en el IPT GBIF.ES
Programas desarrollados en Python o módulos escritos en VBA y convertidos a Python para ejecutarse sobre archivos .csv que producen como resultado archivos .csv con una o varias columnas con los datos convertidos, transformados, estandarizados o con el resultado de la búsqueda específica.

Para obtener un ejecutable en windows ejecutar en Visual Studio Code:

	pyinstaller --onefile --windowed "C:\[path del directorio]\[nombre del programa].py

El resultado es un archivo ejecutable (.exe) que contiene el código precompilado, las bibliotecas y el motor Python y un interfaz Tkinter que permite navegar en los directorios del sistema para escoger los archivos, definir parámetros y opciones, visualizar los datos en ventanas estándares de Windows. De esta manera el usuario no necesita tener instalado Python en su máquina ni conocer el lenguaje de programación.

## Índice de programas:

**API_GBIF:** Aplicación para explorar GBIF.es con filtros completos (Geo + ejes B, C, D, E), wrap inteligente, colores diferenciados (negro, verde oscuro, azul oscuro), árbol sumatorio IN -> CO -> DR y ventana secundaria interactiva de evolución anual (publicación de datasets, descargas, registros bajados y citas científicas) con ventana de ayuda integrada («Help»).

**Busca_GBIF:** Búsqueda masiva de nombres científicos en GBIF. Lee un CSV/TSV con columnas de taxonID y scientificName, consulta la API de GBIF (endpoint /species/match + /species/{key}) y genera un TSV de salida con el nombre aceptado, una comparación (IGUAL/DIFERENTE/NO_ENCONTRADO/ERROR) y todos los campos JSON devueltos por GBIF, con prefijos match_ y species_

**ComparaZip:** Comparador visual de archivos ZIP: Muestra dos ZIP en árboles independientes y compara entre si los archivos por nombre base, sin tener en cuenta sus carpetas, comprueba tamaño, fecha/hora de modificación guardada en el ZIP y SHA-256.

**DwCA_UUID:** Generador de UUIDs para Darwin Core Archive. Al elegir un DwC-a produce una copia en la que sustituye los identificadores de las tablas por UUIDs agnósticos conservando las columnas de los identificadores previos para permitir su conexión con los registros originales de la base de datos.

**EditaXML:** permite abrir, visualizar y editar cualquier archivo XML, incluyendo EML complejos. Ofrece:
	- Árbol XML con colores por profundidad
	- Edición de etiquetas, texto y atributos
	- Añadir y eliminar nodos
	- Mover nodos arriba/abajo
	- Guardar con pretty-print
	- Buscar texto en todo el XML
	- Reemplazar uno o todos
	- Subventana con lista de coincidencias navegables
	- Selección automática del nodo encontrado.

**Georreferencer:** Georreferenciador de localidades Está en periodo de desarrollo.

**IPT-Transformer:** Editor de tablas de datos para arreglarlas a los formatos DwC-A con herramientas para partir tablas y dividir campos (Rangos altitudinales y Fechas) Está en periodo de desarrollo.

**Metages:** varios programas para buscar instituciones en diversas bases de datos:
	DiSSCo
	GrSciColl
	IndexHerbariorum
	LifeWatch
	OBIS
	OpenAlex
	ROR
	WikiData

**ParserScientificNames:** Toma un archivo de texto o csv que tenga una columna con nombres científico y los divide en sus partes constitutivas salvándolo en oreo archivo csv con columnas con nombres que comienzan con P- indicando que son resultado de la división por algoritmo y otras que comienzan con gbif que indican el contenido buscado en gbif.org. Permite validad la atomización de los nombres sin pérdida de información. 

**RegistroDelIPT:** Consulta los datasets publicados en el IPT GEBIF.ES y permite salvar los eml de los dataset seleccionados en un archivo ZIP. Se emplea para suministrar a Digital.CSIC los dataset publicados por los Institutos del CSIC.

**ScrapEIDOS:** Partiendo de una tabla que contenga una columna de nombres científicos o una columna con identificadores de taxones EIDOS el programa visita EIDOS y obtiene todos los datos asociados a dichos nombre o identificadores (Nombres vernáculos, Estatus legal, Información taxonómica, etc.).

**ScrapNombreComunes:** usa un fichero de entrada con un campo con nombres comunes separados por comas ",", puntos y comas ";" o tabulador y crea una tabla con los nombres en líneas diferentes ligados a las líneas del archivo original mediante una columna identificadora común (Tabla de entrada.id).

**VisorDataSetsEIDOS:** Se conecta con el sitio del MITECO donde reside la data de especies silvestres, exóticas e invasoras en España y extrae la lista de datasets disponibles en el servidor. Al navegar por sus pestañas podemos ver y guardar localmente los datos de los distintos datasets seleccionados para su posterior uso.

**visor_eidos:** Se conecta con el sitio del MITECO donde reside la data de especies y presenta el listado se las especies registradas.

**VisorDwCa:** Permite seleccionar un archivo DarwinCore y visualizar la metadata y los demás archivos de datos, salvarlos en Excel o en Access de Microsoft.

**VisorJSON:**  Abre cualquier archivo JSON y lo visualiza como un conjunto de tablas relacionadas (claves primarias y foráneas) al estilo de un lector de base de datos relacional, con filtros, ordenación, navegación entre tablas y exportación a CSV o SQLite.

**VisorRelacionalCSV:**  Visor Relacional de tablas en formato CSV u hojas de Excel (directos o en archivos ZIP) vinculadas mediante claves foráneas.

**UUIsCSV:** Generador de UUIDs oara archivos de datos delimitados. Esta utilidad crea una copia de un archivo CSV o TSV añadiendo una nueva columna con identificadores UUID únicos. Características:
	- Detecta delimitadores: coma, punto y coma y tabulador.
	- Detecta varias codificaciones habituales automáticamente.
	- Mantiene el formato original del archivo.
	- Genera una columna UUID.
		- Si UUID ya existe, genera G_UUID.
		- Si G_UUID también existe, genera G_UUID_2, G_UUID_3, etc.
	- No modifica el archivo original.
	- Salida: archivo.csv  -> archivo_UUID.csv y  archivo.tsv  -> archivo_UUID


¡¡En continuo desarrollo!!, se gradecen comentarios, correcciones y sugerencias de nuevas funcionalidades.

