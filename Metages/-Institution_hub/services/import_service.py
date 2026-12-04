from repository import (
    SourceRecordRepository
)

from models import SourceRecord


class ImportService:

    def __init__(
        self,
        source_record_repository:
        SourceRecordRepository
    ):

        self.source_record_repository = (
            source_record_repository
        )

    def store_source_record(
        self,
        source_record: SourceRecord
    ):

        self.source_record_repository.insert(
            source_record
        )