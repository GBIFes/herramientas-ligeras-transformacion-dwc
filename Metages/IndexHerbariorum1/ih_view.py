import json
import tkinter as tk

from tkinter import ttk


class IHView(ttk.Frame):

    def __init__(
        self,
        parent
    ):

        super().__init__(parent)

        self.pack(
            fill="both",
            expand=True
        )

        self.table = ttk.Treeview(
            self,
            columns=(
                "field",
                "value"
            ),
            show="headings"
        )

        self.table.heading(
            "field",
            text="Field"
        )

        self.table.heading(
            "value",
            text="Value"
        )

        self.table.column(
            "field",
            width=300
        )

        self.table.column(
            "value",
            width=1200
        )

        self.table.pack(
            fill="both",
            expand=True
        )

    def load(
        self,
        data
    ):

        self.table.delete(
            *self.table.get_children()
        )

        for key, value in data.items():

            if isinstance(
                value,
                (dict, list)
            ):

                value = json.dumps(
                    value,
                    ensure_ascii=False
                )

            self.table.insert(
                "",
                "end",
                values=(
                    key,
                    value
                )
            )