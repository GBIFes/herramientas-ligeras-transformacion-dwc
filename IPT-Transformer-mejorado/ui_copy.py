"""
ui_copy.py
==========
Utilidades para copiar al portapapeles lo presentado en las ventanas.

- enable_tree_copy(tree): añade a un ttk.Treeview Ctrl+C (y Ctrl+Mayús+C para
  la tabla completa) y un menú contextual con clic derecho para copiar la
  celda bajo el cursor, la fila, la selección, la columna o la tabla entera
  (con cabeceras), lista para pegar en Excel.
- enable_list_copy(listbox): Ctrl+C y clic derecho sobre un tk.Listbox; copia
  los elementos seleccionados o, si no hay ninguno, todos.
- enable_label_copy(label): doble clic copia el texto de una etiqueta.
"""

import tkinter as tk


def _al_portapapeles(widget, texto):
    widget.clipboard_clear()
    widget.clipboard_append(str(texto))
    # Sin este update el contenido puede perderse al cerrar la ventana.
    widget.update_idletasks()


def _tiene_columna_arbol(tree):
    """True si el Treeview muestra la columna jerárquica (#0)."""
    return "tree" in str(tree.cget("show")).split()


def _recorrer_en_orden(tree, parent="", profundidad=0):
    """Genera (item, profundidad) en el orden visual, incluidas las ramas."""
    for item in tree.get_children(parent):
        yield item, profundidad
        yield from _recorrer_en_orden(tree, item, profundidad + 1)


def _valores_fila(tree, item, indentar=0):
    """Valores de una fila como texto; incluye la columna #0 si existe."""
    prefijo = "\t" * indentar if indentar else ""
    celdas = []
    if _tiene_columna_arbol(tree):
        texto = str(tree.item(item, "text"))
        celdas.append(texto)
    celdas.extend(str(v) for v in tree.item(item, "values"))
    if not any(c.strip() for c in celdas) and prefijo:
        return ""
    return prefijo + "\t".join(celdas)


def _cabeceras(tree):
    cols = []
    if _tiene_columna_arbol(tree):
        cols.append("Árbol")
    cols.extend(str(tree.heading(c, "text")) for c in tree["columns"])
    return cols


def copiar_seleccion(tree):
    """Copia las filas seleccionadas, una por línea y con tabuladores."""
    items = tree.selection()
    if not items:
        return False
    lineas = [_valores_fila(tree, i) for i in items]
    _al_portapapeles(tree, "\n".join(l for l in lineas if l != ""))
    return True


def copiar_tabla(tree):
    """Copia la tabla completa con cabeceras (respeta el orden visual)."""
    lineas = ["\t".join(_cabeceras(tree))]
    for item, _ in _recorrer_en_orden(tree):
        fila = _valores_fila(tree, item)
        if fila != "":
            lineas.append(fila)
    _al_portapapeles(tree, "\n".join(lineas))
    return True


def copiar_celda(tree, event):
    """Copia la celda situada bajo el cursor (o la fila si no hay columna)."""
    item = tree.identify_row(event.y)
    if not item:
        return False
    columna = tree.identify_column(event.x)
    if columna in ("", "#0"):
        if columna == "#0" or not tree.item(item, "values"):
            _al_portapapeles(tree, tree.item(item, "text") or "")
            return True
    if columna and columna.startswith("#"):
        try:
            idx = int(columna[1:]) - 1
            valores = tree.item(item, "values")
            if 0 <= idx < len(valores):
                _al_portapapeles(tree, valores[idx])
                return True
        except ValueError:
            pass
    return False


def copiar_columna(tree, event):
    """Copia la columna bajo el cursor (cabecera + todas las filas)."""
    columna = tree.identify_column(event.x)
    cols = list(tree["columns"])
    if columna == "#0":
        if not _tiene_columna_arbol(tree):
            return False
        valores = ["Árbol"] + [
            str(tree.item(i, "text")) for i, _ in _recorrer_en_orden(tree)
        ]
        _al_portapapeles(tree, "\n".join(valores))
        return True
    if not columna or not columna.startswith("#"):
        return False
    try:
        idx = int(columna[1:]) - 1
    except ValueError:
        return False
    if not (0 <= idx < len(cols)):
        return False
    valores = [str(tree.heading(cols[idx], "text"))]
    for item, _ in _recorrer_en_orden(tree):
        v = tree.item(item, "values")
        if idx < len(v):
            valores.append(str(v[idx]))
    _al_portapapeles(tree, "\n".join(valores))
    return True


def _copiar_seleccion_o_todo(listbox):
    sel = listbox.curselection()
    lineas = [listbox.get(i) for i in sel] if sel else [
        listbox.get(i) for i in range(listbox.size())
    ]
    if lineas:
        _al_portapapeles(listbox, "\n".join(lineas))


def enable_tree_copy(tree):
    """Activa la copia con Ctrl+C y el menú contextual de clic derecho."""
    tree.bind("<Control-c>", lambda e: copiar_seleccion(tree))
    tree.bind("<Control-C>", lambda e: copiar_seleccion(tree))
    tree.bind("<Control-Shift-c>", lambda e: copiar_tabla(tree))
    tree.bind("<Control-Shift-C>", lambda e: copiar_tabla(tree))

    menu = tk.Menu(tree, tearoff=0)

    def refrescar_menu(event):
        menu.delete(0, tk.END)
        menu.add_command(label="Copiar celda",
                         command=lambda: copiar_celda(tree, event))
        menu.add_command(label="Copiar columna",
                         command=lambda: copiar_columna(tree, event))
        menu.add_command(label="Copiar fila",
                         command=lambda: copiar_seleccion(tree))
        menu.add_command(label="Copiar tabla completa",
                         command=lambda: copiar_tabla(tree))
        try:
            menu.tk_popup(event.x_root, event.y_root)
        finally:
            menu.grab_release()
        return "break"

    tree.bind("<Button-3>", refrescar_menu)
    return tree


def enable_list_copy(listbox):
    """Activa Ctrl+C y el menú contextual de clic derecho en un Listbox."""
    listbox.bind("<Control-c>", lambda e: (_copiar_seleccion_o_todo(listbox), "break")[1])
    listbox.bind("<Control-C>", lambda e: (_copiar_seleccion_o_todo(listbox), "break")[1])

    menu = tk.Menu(listbox, tearoff=0)

    def abrir_menu(event):
        menu.delete(0, tk.END)
        menu.add_command(label="Copiar selección",
                         command=lambda: _copiar_seleccion_o_todo(listbox))
        menu.add_command(label="Copiar todo",
                         command=lambda: _al_portapapeles(
                             listbox, "\n".join(
                                 listbox.get(i) for i in range(listbox.size()))))
        try:
            menu.tk_popup(event.x_root, event.y_root)
        finally:
            menu.grab_release()
        return "break"

    listbox.bind("<Button-3>", abrir_menu)
    return listbox


def enable_label_copy(label):
    """Doble clic sobre una etiqueta copia su texto al portapapeles."""
    def copiar(event=None):
        _al_portapapeles(label, label.cget("text"))
        return "break"

    label.bind("<Double-Button-1>", copiar)
    label.configure(cursor="hand2")
    return label
