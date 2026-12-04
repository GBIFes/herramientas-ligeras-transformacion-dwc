# Conversor GBIF — revisión técnica

## Archivos
Mantén los seis módulos Python en la misma carpeta. El punto de entrada es `georreferencer.py`.

## Dependencias
- Python 3.9 o posterior
- `pyproj` para reproyección entre sistemas de referencia
- `mgrs` para convertir coordenadas MGRS
- Tkinter (incluido normalmente en la instalación de Python)

Instalación recomendada:

```bash
python -m pip install pyproj mgrs
```

Ejecución:

```bash
python georreferencer.py
```

## Cambios realizados
- Evita recortar polígonos eliminando vértices o inventar rectángulos a partir de texto de rumbo/distancia. Se conserva el polígono del gacetero y se informa de que la restricción no se ha aplicado geométricamente.
- No presenta como reproyección válida una transformación ED50/ETRS89 cuando falta `pyproj`; devuelve un estado explícito.
- Corrige la exportación con `Tiene cabecera` desactivado: las columnas originales reciben nombres `sourceColumn_N`.
- Omite líneas CSV completamente vacías y captura errores de procesamiento para mostrarlos en la interfaz.
- Escapa los datos del CSV en las ventanas emergentes Leaflet y evita que `</script>` cierre el bloque JavaScript.

## Limitaciones que requieren decisión funcional
- La restricción de una localidad mediante `X km al norte de Y` no puede calcularse con rigor sin identificar Y como punto de referencia.
- La detección automática de columnas no sustituye la comprobación visual de las columnas X/Y, datum, huso y precisión.
- Las capas cartográficas necesitan conexión a Internet.
