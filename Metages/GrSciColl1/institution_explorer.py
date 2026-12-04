import tkinter as tk
from tkinter import ttk
from tkinter import messagebox

from grscicoll_client import GRSciCollClient
from wikidata_client import WikidataClient
from json_relational_viewer import JsonRelationalViewer


class InstitutionExplorer:

    def __init__(self, root):

        self.root = root

        self.root.title(
            "Institution Explorer"
        )

        self.root.geometry(
            "1800x1000"
        )

        self.grscicoll = GRSciCollClient()
        self.wikidata = WikidataClient()

        self.records = {}

        self.provider_var = tk.StringVar(
            value="GRSciColl"
        )

        self.build_ui()

        self.configure_table()

    # --------------------------------------------------
    # UI
    # --------------------------------------------------

    def build_ui(self):

        top = ttk.Frame(self.root)

        top.pack(
            fill="x",
            padx=10,
            pady=10
        )

        ttk.Label(
            top,
            text="Proveedor:"
        ).pack(
            side="left"
        )

        ttk.Radiobutton(
            top,
            text="GRSciColl",
            variable=self.provider_var,
            value="GRSciColl",
            command=self.configure_table
        ).pack(
            side="left",
            padx=5
        )

        ttk.Radiobutton(
            top,
            text="Wikidata",
            variable=self.provider_var,
            value="Wikidata",
            command=self.configure_table
        ).pack(
            side="left",
            padx=5
        )

        ttk.Label(
            top,
            text="Buscar:"
        ).pack(
            side="left",
            padx=(20, 5)
        )

        self.search_entry = ttk.Entry(
            top,
            width=60
        )

        self.search_entry.pack(
            side="left",
            padx=5
        )

        self.search_entry.bind(
            "<Return>",
            lambda e: self.search()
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
            weight=4
        )

        self.table = ttk.Treeview(
            left,
            show="headings"
        )

        self.table.pack(
            fill="both",
            expand=True
        )

        self.table.bind(
            "<<TreeviewSelect>>",
            self.show_record
        )

        self.viewer = JsonRelationalViewer(
            right
        )

    # --------------------------------------------------
    # TABLA
    # --------------------------------------------------

    def configure_table(self):

        for item in self.table.get_children():

            self.table.delete(item)

        self.records.clear()

        self.viewer.clear()

        provider = self.provider_var.get()

        if provider == "GRSciColl":

            columns = (
                "key",
                "name",
                "country"
            )

        else:

            columns = (
                "id",
                "label",
                "description"
            )

        self.table["columns"] = columns

        for col in columns:

            self.table.heading(
                col,
                text=col.upper()
            )

            self.table.column(
                col,
                width=250,
                anchor="w"
            )

    # --------------------------------------------------
    # BUSCAR
    # --------------------------------------------------

    def search(self):

        text = (
            self.search_entry
            .get()
            .strip()
        )

        if not text:
            return

        try:

            if (
                self.provider_var.get()
                == "GRSciColl"
            ):

                self.search_grscicoll(
                    text
                )

            else:

                self.search_wikidata(
                    text
                )

        except Exception as exc:

            messagebox.showerror(
                "Error",
                str(exc)
            )

    # --------------------------------------------------
    # GRSCICOLL
    # --------------------------------------------------

    def search_grscicoll(
        self,
        text
    ):

        self.clear_results()

        result = (
            self.grscicoll.search(
                text
            )
        )

        for record in result.get(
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

    # --------------------------------------------------
    # WIKIDATA
    # --------------------------------------------------

    def search_wikidata(
        self,
        text
    ):

        self.clear_results()

        result = (
            self.wikidata.search(
                text
            )
        )

        for item in result.get(
            "search",
            []
        ):

            qid = item.get(
                "id",
                ""
            )

            self.records[qid] = (
                item
            )

            self.table.insert(
                "",
                "end",
                iid=qid,
                values=(
                    qid,
                    item.get(
                        "label",
                        ""
                    ),
                    item.get(
                        "description",
                        ""
                    )
                )
            )

    # --------------------------------------------------
    # SELECCIÓN
    # --------------------------------------------------

    def show_record(
        self,
        event=None
    ):

        selected = (
            self.table.selection()
        )

        if not selected:
            return

        key = selected[0]

        try:

            if (
                self.provider_var.get()
                == "GRSciColl"
            ):

                self.viewer.load(
                    self.records[key]
                )

            else:

                entity = (
                    self.wikidata
                    .get_entity(
                        key
                    )
                )

                self.viewer.load(
                    entity
                )

        except Exception as exc:

            messagebox.showerror(
                "Error",
                str(exc)
            )

    # --------------------------------------------------
    # LIMPIEZA
    # --------------------------------------------------

    def clear_results(self):

        for item in self.table.get_children():

            self.table.delete(item)

        self.records.clear()

        self.viewer.clear()


# ------------------------------------------------------
# MAIN
# ------------------------------------------------------

def main():

    root = tk.Tk()

    InstitutionExplorer(
        root
    )

    root.mainloop()


if __name__ == "__main__":
    main()