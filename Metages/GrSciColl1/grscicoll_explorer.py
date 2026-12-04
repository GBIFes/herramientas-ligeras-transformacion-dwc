import tkinter as tk

from tkinter import ttk
from tkinter import messagebox

from grscicoll_client import (
    GRSciCollClient
)

from json_relational_viewer import (
    JsonRelationalViewer
)


class GRSciCollExplorer:

    def __init__(self, root):

        self.root = root

        self.root.title(
            "GRSciColl Explorer"
        )

        self.root.geometry(
            "1600x900"
        )

        self.client = (
            GRSciCollClient()
        )

        self.records = {}

        self.build_ui()

    def build_ui(self):

        top = ttk.Frame(
            self.root
        )

        top.pack(
            fill="x",
            padx=5,
            pady=5
        )

        ttk.Label(
            top,
            text="Buscar:"
        ).pack(
            side="left"
        )

        self.entry = ttk.Entry(
            top,
            width=60
        )

        self.entry.pack(
            side="left",
            padx=5
        )

        self.entry.bind(
            "<Return>",
            lambda e:
            self.search()
        )

        ttk.Button(
            top,
            text="Buscar",
            command=self.search
        ).pack(
            side="left"
        )

        main = ttk.PanedWindow(
            self.root,
            orient=tk.HORIZONTAL
        )

        main.pack(
            fill="both",
            expand=True
        )

        left = ttk.Frame(main)
        right = ttk.Frame(main)

        main.add(
            left,
            weight=1
        )

        main.add(
            right,
            weight=3
        )

        self.table = ttk.Treeview(
            left,
            columns=(
                "key",
                "name",
                "country"
            ),
            show="headings"
        )

        self.table.heading(
            "key",
            text="Key"
        )

        self.table.heading(
            "name",
            text="Name"
        )

        self.table.heading(
            "country",
            text="Country"
        )

        self.table.pack(
            fill="both",
            expand=True
        )

        self.table.bind(
            "<<TreeviewSelect>>",
            self.show_record
        )

        self.viewer = (
            JsonRelationalViewer(
                right
            )
        )

    def search(self):

        text = (
            self.entry.get()
            .strip()
        )

        if not text:
            return

        try:

            data = (
                self.client.search(
                    text
                )
            )

        except Exception as e:

            messagebox.showerror(
                "Error",
                str(e)
            )

            return

        for row in self.table.get_children():

            self.table.delete(row)

        self.records.clear()

        for record in data.get(
            "results",
            []
        ):

            key = str(
                record.get(
                    "key",
                    ""
                )
            )

            self.records[key] = (
                record
            )

            self.table.insert(
                "",
                "end",
                iid=key,
                values=(
                    key,
                    record.get(
                        "name",
                        ""
                    ),
                    record.get(
                        "country",
                        ""
                    )
                )
            )

    def show_record(
        self,
        event
    ):

        selected = (
            self.table.selection()
        )

        if not selected:
            return

        key = selected[0]

        record = (
            self.records[key]
        )

        self.viewer.load(
            record
        )


def main():

    root = tk.Tk()

    app = (
        GRSciCollExplorer(
            root
        )
    )

    root.mainloop()


if __name__ == "__main__":
    main()