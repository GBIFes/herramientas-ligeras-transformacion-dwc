import tkinter as tk
from tkinter import ttk


class InstitutionView(ttk.Frame):

    FIELDS = [

        ("qid", "QID"),

        ("label", "Nombre"),

        ("description", "Descripción"),

        ("country", "País"),

        (
            "administrative_entity",
            "Entidad administrativa"
        ),

        ("latitude", "Latitud"),

        ("longitude", "Longitud"),

        ("website", "Sitio web"),

        ("ror", "ROR"),

        ("geonames", "GeoNames"),

        (
            "osm_way",
            "OpenStreetMap Way"
        ),

        (
            "parent_organization",
            "Organización superior"
        )
    ]

    def __init__(
        self,
        parent
    ):

        super().__init__(parent)

        self.pack(
            fill="both",
            expand=True
        )

        self.build()

    def build(self):

        self.tree = ttk.Treeview(
            self,
            columns=(
                "field",
                "value"
            ),
            show="headings"
        )

        self.tree.heading(
            "field",
            text="Campo"
        )

        self.tree.heading(
            "value",
            text="Valor"
        )

        self.tree.column(
            "field",
            width=250
        )

        self.tree.column(
            "value",
            width=900
        )

        self.tree.pack(
            fill="both",
            expand=True
        )

    def load(
        self,
        institution
    ):

        for item in (
            self.tree.get_children()
        ):
            self.tree.delete(item)

        for key, label in self.FIELDS:

            value = institution.get(
                key,
                ""
            )

            self.tree.insert(
                "",
                "end",
                values=(
                    label,
                    value
                )
            )

        children = institution.get(
            "child_organizations",
            []
        )

        if children:

            self.tree.insert(
                "",
                "end",
                values=("", "")
            )

            self.tree.insert(
                "",
                "end",
                values=(
                    "Organizaciones hijas",
                    ""
                )
            )

            for child in children:

                self.tree.insert(
                    "",
                    "end",
                    values=(
                        "↳",
                        child
                    )
                )