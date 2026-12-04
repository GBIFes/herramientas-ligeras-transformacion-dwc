from models import Identifier

from .base_repository import BaseRepository


class IdentifierRepository(BaseRepository):

    def insert(
        self,
        identifier: Identifier
    ):

        with self.connection() as conn:

            conn.execute(
                """
                INSERT INTO identifier (
                    identifier_id,
                    institution_id,
                    identifier_type,
                    identifier_value,
                    uri
                )
                VALUES (?, ?, ?, ?, ?)
                """,
                (
                    identifier.identifier_id,
                    identifier.institution_id,
                    identifier.identifier_type,
                    identifier.identifier_value,
                    identifier.uri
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
                FROM identifier
                WHERE institution_id = ?
                ORDER BY identifier_type
                """,
                (institution_id,)
            ).fetchall()

            return [
                Identifier(
                    identifier_id=row["identifier_id"],
                    institution_id=row["institution_id"],
                    identifier_type=row["identifier_type"],
                    identifier_value=row["identifier_value"],
                    uri=row["uri"]
                )
                for row in rows
            ]