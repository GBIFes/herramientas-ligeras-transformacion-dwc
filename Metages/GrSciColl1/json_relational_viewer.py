import json
import tkinter as tk
from tkinter import ttk


class JsonRelationalViewer:

    def __init__(self, parent):

        self.parent = parent

        self.notebook = ttk.Notebook(
            parent
        )

        self.notebook.pack(
            fill="both",
            expand=True
        )

    # --------------------------------------------------
    # API Pública
    # --------------------------------------------------

    def load(self, data):

        self.clear()

        self._create_tab(
            self.notebook,
            "Root",
            data
        )

    def clear(self):

        for tab in self.notebook.tabs():

            self.notebook.forget(tab)

    # --------------------------------------------------
    # Construcción dinámica
    # --------------------------------------------------

    def _create_tab(
        self,
        notebook,
        title,
        data
    ):

        frame = ttk.Frame(
            notebook
        )

        notebook.add(
            frame,
            text=title
        )

        if isinstance(data, dict):

            self._build_dict_view(
                frame,
                data
            )

        elif isinstance(data, list):

            self._build_list_view(
                frame,
                data
            )

        else:

            txt = tk.Text(
                frame,
                wrap="word"
            )

            txt.pack(
                fill="both",
                expand=True
            )

            txt.insert(
                "1.0",
                str(data)
            )

    # --------------------------------------------------
    # Diccionario -> formulario
    # --------------------------------------------------

    def _build_dict_view(
        self,
        parent,
        record
    ):

        notebook = ttk.Notebook(
            parent
        )

        notebook.pack(
            fill="both",
            expand=True
        )

        fields_tab = ttk.Frame(
            notebook
        )

        notebook.add(
            fields_tab,
            text="Fields"
        )

        tree = ttk.Treeview(
            fields_tab,
            columns=(
                "field",
                "value"
            ),
            show="headings"
        )

        tree.heading(
            "field",
            text="Field"
        )

        tree.heading(
            "value",
            text="Value"
        )

        tree.column(
            "field",
            width=250
        )

        tree.column(
            "value",
            width=900
        )

        tree.pack(
            fill="both",
            expand=True
        )

        for key, value in record.items():

            if isinstance(
                value,
                (dict, list)
            ):
                continue

            tree.insert(
                "",
                "end",
                values=(
                    key,
                    str(value)
                )
            )

        for key, value in record.items():

            if isinstance(
                value,
                dict
            ):

                self._create_tab(
                    notebook,
                    key,
                    value
                )

            elif isinstance(
                value,
                list
            ):

                title = (
                    f"{key} "
                    f"({len(value)})"
                )

                self._create_tab(
                    notebook,
                    title,
                    value
                )

    # --------------------------------------------------
    # Lista -> tabla
    # --------------------------------------------------

    def _build_list_view(
        self,
        parent,
        rows
    ):

        if not rows:

            ttk.Label(
                parent,
                text="Empty list"
            ).pack()

            return

        if not isinstance(
            rows[0],
            dict
        ):

            txt = tk.Text(
                parent
            )

            txt.pack(
                fill="both",
                expand=True
            )

            txt.insert(
                "1.0",
                json.dumps(
                    rows,
                    indent=4,
                    ensure_ascii=False
                )
            )

            return

        columns = set()

        for row in rows:

            columns.update(
                row.keys()
            )

        columns = sorted(
            list(columns)
        )

        table = ttk.Treeview(
            parent,
            columns=columns,
            show="headings"
        )

        for col in columns:

            table.heading(
                col,
                text=col
            )

            table.column(
                col,
                width=180
            )

        table.pack(
            fill="both",
            expand=True
        )

        for i, row in enumerate(rows):

            values = []

            for col in columns:

                value = row.get(
                    col,
                    ""
                )

                if isinstance(
                    value,
                    (dict, list)
                ):
                    value = "[...]"

                values.append(
                    str(value)
                )

            table.insert(
                "",
                "end",
                iid=str(i),
                values=values
            )

        def open_row(event):

            selected = (
                table.selection()
            )

            if not selected:
                return

            idx = int(
                selected[0]
            )

            self._open_record(
                rows[idx],
                f"Record {idx + 1}"
            )

        table.bind(
            "<Double-1>",
            open_row
        )

    # --------------------------------------------------
    # Ventana de detalle
    # --------------------------------------------------

    def _open_record(
        self,
        record,
        title
    ):

        window = tk.Toplevel()

        window.title(
            title
        )

        window.geometry(
            "1300x900"
        )

        viewer = (
            JsonRelationalViewer(
                window
            )
        )

        viewer.load(
            record
        )


# ------------------------------------------------------
# Prueba independiente
# ------------------------------------------------------

if __name__ == "__main__":

    sample = {

        "id": 1,

        "name": "Museum",

        "address": {

            "city": "Madrid",

            "country": "Spain"
        },

        "contacts": [

            {
                "name": "Juan",
                "email": "a@test.es"
            },

            {
                "name": "Ana",
                "email": "b@test.es"
            }
        ]
    }

    root = tk.Tk()

    root.geometry(
        "1200x800"
    )

    viewer = JsonRelationalViewer(
        root
    )

    viewer.load(
        sample
    )

    root.mainloop()