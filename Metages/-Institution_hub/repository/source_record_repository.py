from models import SourceRecord

from .base_repository import BaseRepository


class SourceRecordRepository(BaseRepository):

    def insert(
        self,
        source_record: SourceRecord
    ):

        with self.connection() as conn:

            conn.execute(
                """
                INSERT INTO source_record (
                    source_record_id,
                    institution_id,
                    source,
                    source_key,
                    json_document
                )
                VALUES (?, ?, ?, ?, ?)
                """,
                (
                    source_record.source_record_id,
                    source_record.institution_id,
                    source_record.source,
                    source_record.source_key,
                    source_record.json_document
                )
            )

            conn.commit()

    def get_by_institution(
        self,
        institution_id: str
    ):

        with self.connection() as conn:

            rows = conn.execute(
                """
                SELECT *
                FROM source_record
                WHERE institution_id = ?
                ORDER BY source
                """
                ,
                (institution_id,)
            ).fetchall()

            return [
                SourceRecord(
                    source_record_id=row["source_record_id"],
                    institution_id=row["institution_id"],
                    source=row["source"],
                    source_key=row["source_key"],
                    json_document=row["json_document"]
                )
                for row in rows
            ]