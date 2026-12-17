"""
ui_copy.py
==========
Qué hace:
    Proporciona utilidades de copiado al portapapeles (Ctrl+C, Ctrl+Mayús+C y
    menú contextual de clic derecho) para widgets ttk.Treeview, tk.Listbox y
    tk.Label dentro de la interfaz gráfica.

Quién lo llama:
    - ipt_dictionary_dialog.py, ipt_vocabularies_dialog.py, ipt_main_viewer.py,
      ipt_dialogs.py e ipt_derived_columns.py.
"""

import tkinter as tk


def _copy_to_clipboard(widget, text):
    if text is None:
        return
    try:
        widget.clipboard_clear()
        widget.clipboard_append(str(text))
        widget.update_idletasks()
    except tk.TclError:
        pass


def enable_label_copy(label):
    """Permite copiar el texto de una etiqueta con doble clic o clic derecho."""
    def copy_text(_event=None):
        _copy_to_clipboard(label, label.cget("text"))
        return "break"

    menu = tk.Menu(label, tearoff=0)
    menu.add_command(label="Copiar texto", command=copy_text)

    def show_menu(event):
        try:
            menu.tk_popup(event.x_root, event.y_root)
        finally:
            menu.grab_release()

    label.bind("<Double-Button-1>", copy_text, add="+")
    label.bind("<Button-3>", show_menu, add="+")
    label.bind("<Button-2>", show_menu, add="+")


def enable_list_copy(listbox):
    """Permite copiar los elementos seleccionados o todos con Ctrl+C o menú contextual."""
    def copy_selected(_event=None):
        indices = listbox.curselection()
        if not indices:
            indices = tuple(range(listbox.size()))
        lines = [str(listbox.get(i)) for i in indices]
        _copy_to_clipboard(listbox, "\n".join(lines))
        return "break"

    menu = tk.Menu(listbox, tearoff=0)
    menu.add_command(label="Copiar selección", command=copy_selected)

    def show_menu(event):
        try:
            menu.tk_popup(event.x_root, event.y_root)
        finally:
            menu.grab_release()

    listbox.bind("<Control-c>", copy_selected, add="+")
    listbox.bind("<Control-C>", copy_selected, add="+")
    listbox.bind("<Button-3>", show_menu, add="+")
    listbox.bind("<Button-2>", show_menu, add="+")


def enable_tree_copy(tree):
    """Permite copiar celda, fila, selección o tabla completa en un ttk.Treeview."""
    last_clicked = {"row": None, "col": None}

    def track_click(event):
        row_id = tree.identify_row(event.y)
        col_id = tree.identify_column(event.x)
        if row_id:
            last_clicked["row"] = row_id
        if col_id:
            last_clicked["col"] = col_id

    def _row_to_tsv(row_id):
        vals = tree.item(row_id, "values") or ()
        return "\t".join(str(v) for v in vals)

    def copy_selection(_event=None):
        sel = tree.selection()
        if not sel and last_clicked["row"]:
            sel = (last_clicked["row"],)
        if not sel:
            return "break"
        lines = [_row_to_tsv(rid) for rid in sel]
        _copy_to_clipboard(tree, "\n".join(lines))
        return "break"

    def copy_all_table(_event=None):
        cols = tree["columns"]
        lines = []
        if cols:
            headers = [tree.heading(c, "text") or str(c) for c in cols]
            lines.append("\t".join(str(h) for h in headers))
        for rid in tree.get_children():
            lines.append(_row_to_tsv(rid))
        _copy_to_clipboard(tree, "\n".join(lines))
        return "break"

    def copy_cell(_event=None):
        rid = last_clicked["row"] or (tree.selection()[0] if tree.selection() else None)
        cid = last_clicked["col"] or "#1"
        if not rid:
            return
        try:
            idx = int(str(cid).replace("#", "")) - 1
        except ValueError:
            idx = 0
        vals = tree.item(rid, "values") or ()
        if 0 <= idx < len(vals):
            _copy_to_clipboard(tree, str(vals[idx]))

    def copy_column(_event=None):
        cid = last_clicked["col"] or "#1"
        try:
            idx = int(str(cid).replace("#", "")) - 1
        except ValueError:
            idx = 0
        col_vals = []
        for rid in tree.get_children():
            vals = tree.item(rid, "values") or ()
            if 0 <= idx < len(vals):
                col_vals.append(str(vals[idx]))
        _copy_to_clipboard(tree, "\n".join(col_vals))

    menu = tk.Menu(tree, tearoff=0)
    menu.add_command(label="Copiar celda", command=copy_cell)
    menu.add_command(label="Copiar fila(s) seleccionada(s)", command=copy_selection)
    menu.add_command(label="Copiar columna", command=copy_column)
    menu.add_separator()
    menu.add_command(label="Copiar tabla completa", command=copy_all_table)

    def show_menu(event):
        track_click(event)
        try:
            menu.tk_popup(event.x_root, event.y_root)
        finally:
            menu.grab_release()

    tree.bind("<Button-1>", track_click, add="+")
    tree.bind("<Control-c>", copy_selection, add="+")
    tree.bind("<Control-C>", copy_selection, add="+")
    tree.bind("<Control-Shift-C>", copy_all_table, add="+")
    tree.bind("<Button-3>", show_menu, add="+")
    tree.bind("<Button-2>", show_menu, add="+")