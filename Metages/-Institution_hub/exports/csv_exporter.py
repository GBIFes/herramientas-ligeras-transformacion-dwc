import csv


class CsvExporter:

    @staticmethod
    def export(
        institutions,
        output_file
    ):

        with open(
            output_file,
            "w",
            newline="",
            encoding="utf-8"
        ) as f:

            writer = csv.writer(f)

            writer.writerow(
                [
                    "institution_id",
                    "name",
                    "website"
                ]
            )

            for institution in institutions:

                writer.writerow(
                    [
                        institution.institution_id,
                        institution.name,
                        institution.website
                    ]
                )