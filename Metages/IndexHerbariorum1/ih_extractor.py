class IHExtractor:

    def __init__(
        self,
        data
    ):

        self.data = data

    # ----------------------------------

    def institution(self):

        fields = [

            "irn",

            "organization",

            "code",

            "division",

            "department",

            "herbariumName",

            "institutionType",

            "otherInstitutionNames",

            "cites",

            "specimenTotal",

            "totalUnaccessioned",

            "typeSpecimensTotal",

            "currentStatus",

            "dateFounded",

            "dateClosed",

            "taxonomicCoverage",

            "geography",

            "exchangeAvailable",

            "exchangeWanted",

            "quarantineRequirements",

            "specimenCatalog",

            "dataPortals",

            "associatedHerbaria",

            "notes",

            "dateModified"
        ]

        result = {}

        for field in fields:

            result[field] = (
                self.data.get(
                    field,
                    ""
                )
            )

        return result

    # ----------------------------------

    def address(self):

        return self.data.get(
            "address",
            {}
        )

    # ----------------------------------

    def contact(self):

        return self.data.get(
            "contact",
            {}
        )

    # ----------------------------------

    def location(self):

        return self.data.get(
            "location",
            {}
        )

    # ----------------------------------

    def collections(self):

        return self.data.get(
            "collectionsSummary",
            {}
        )

    # ----------------------------------

    def collectors(self):

        return self.data.get(
            "importantCollectors",
            []
        )

    # ----------------------------------

    def incorporated_herbaria(self):

        return self.data.get(
            "incorporatedHerbaria",
            []
        )

    # ----------------------------------

    def raw(self):

        return self.data