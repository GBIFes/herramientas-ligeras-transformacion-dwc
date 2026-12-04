import tkinter as tk

from tkinter import ttk
from tkinter import messagebox

from wikidata_client import (
    WikidataClient
)

from wikidata_extractor import (
    WikidataExtractor
)

from institution_view import (
    InstitutionView
)


class WikidataInstitutionExplorer:

    def __init__(self, root):

        self.root = root

        self.root.title(
            "Wikidata Institution Explorer"
        )

        self.root.geometry(
            "1800x1000"
        )

        self.client = (
            WikidataClient()
        )

        self.results = {}

        self.build_ui()

    # ------------------------------------------------

    def build_ui(self):

        top = ttk.Frame(
            self.root
        )

        top.pack(
            fill="x",
            padx=10,
            pady=10
        )

        ttk.Label(
            top,
            text="Buscar institución:"
        ).pack(
            side="left"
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
            lambda event: self.search()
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

        # -----------------------------------------

        self.results_table = ttk.Treeview(
            left,
            columns=(
                "id",
                "label",
                "description"
            ),
            show="headings"
        )

        self.results_table.heading(
            "id",
            text="QID"
        )

        self.results_table.heading(
            "label",
            text="Nombre"
        )

        self.results_table.heading(
            "description",
            text="Descripción"
        )

        self.results_table.column(
            "id",
            width=120
        )

        self.results_table.column(
            "label",
            width=250
        )

        self.results_table.column(
            "description",
            width=500
        )

        self.results_table.pack(
            fill="both",
            expand=True
        )

        self.results_table.bind(
            "<<TreeviewSelect>>",
            self.on_select
        )

        # -----------------------------------------

        self.institution_view = (
            InstitutionView(
                right
            )
        )

    # ------------------------------------------------

    def search(self):

        text = (
            self.search_entry
            .get()
            .strip()
        )

        if not text:

            return

        try:

            result = (
                self.client.search(
                    text
                )
            )

        except Exception as exc:

            messagebox.showerror(
                "Error",
                str(exc)
            )

            return

        self.clear_results()

        for item in result.get(
            "search",
            []
        ):

            qid = item.get(
                "id",
                ""
            )

            self.results[qid] = (
                item
            )

            self.results_table.insert(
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

    # ------------------------------------------------

    def on_select(
        self,
        event=None
    ):

        selected = (
            self.results_table
            .selection()
        )

        if not selected:

            return

        qid = selected[0]

        try:

            entity = (
                self.client
                .get_entity(
                    qid
                )
            )

            extractor = (
                WikidataExtractor(
                    entity
                )
            )

            institution = {

                "qid":
                    extractor.get_qid(),

                "label":
                    extractor.get_label(),

                "description":
                    extractor.get_description(),

                "country":
                    extractor.get_country(),

                "administrative_entity":
                    extractor.get_admin_entity(),

                "website":
                    extractor.get_website(),

                "ror":
                    extractor.get_ror_id(),

                "geonames":
                    extractor.get_geonames_id(),

                "osm_way":
                    extractor.get_osm_way_id(),

                "parent_organization":
                    (
                        extractor
                        .get_parent_organization()
                    ),

                "child_organizations":
                    (
                        extractor
                        .get_child_organizations()
                    )
            }

            lat, lon = (
                extractor
                .get_coordinates()
            )

            institution[
                "latitude"
            ] = lat

            institution[
                "longitude"
            ] = lon

            self.institution_view.load(
                institution
            )

        except Exception as exc:

            messagebox.showerror(
                "Error",
                str(exc)
            )

    # ------------------------------------------------

    def clear_results(self):

        for item in (
            self.results_table
            .get_children()
        ):

            self.results_table.delete(
                item
            )

        self.results.clear()


# ----------------------------------------------------
# MAIN
# ----------------------------------------------------

def main():

    root = tk.Tk()

    app = (
        WikidataInstitutionExplorer(
            root
        )
    )

    root.mainloop()


if __name__ == "__main__":

    main()