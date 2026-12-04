from .csv_exporter import CsvExporter
from .json_exporter import JsonExporter


class InstitutionExporter:

    @staticmethod
    def export_csv(
        institutions,
        output_file
    ):

        CsvExporter.export(
            institutions,
            output_file
        )

    @staticmethod
    def export_json(
        institutions,
        output_file
    ):

        JsonExporter.export(
            institutions,
            output_file
        )