import json


class JsonExporter:

    @staticmethod
    def export(
        institutions,
        output_file
    ):

        data = []

        for institution in institutions:

            data.append(
                {
                    "institution_id":
                    institution.institution_id,

                    "name":
                    institution.name,

                    "website":
                    institution.website
                }
            )

        with open(
            output_file,
            "w",
            encoding="utf-8"
        ) as f:

            json.dump(
                data,
                f,
                indent=4,
                ensure_ascii=False
            )
