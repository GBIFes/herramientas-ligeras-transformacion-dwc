from dataclasses import dataclass


@dataclass
class SourceRecord:

    source_record_id: str

    institution_id: str

    source: str

    source_key: str

    json_document: str