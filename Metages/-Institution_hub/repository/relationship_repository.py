from models import Relationship

from .base_repository import BaseRepository


class RelationshipRepository(BaseRepository):

    def insert(
        self,
        relationship: Relationship
    ):

        with self.connection() as conn:

            conn.execute(
                """
                INSERT INTO relationship (
                    relationship_id,
                    source_entity_type,
                    source_entity_id,
                    relationship_type,
                    target_entity_type,
                    target_entity_id
                )
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    relationship.relationship_id,
                    relationship.source_entity_type,
                    relationship.source_entity_id,
                    relationship.relationship_type,
                    relationship.target_entity_type,
                    relationship.target_entity_id
                )
            )

            conn.commit()

    def get_by_source(
        self,
        source_entity_type: str,
        source_entity_id: str
    ):

        with self.connection() as conn:

            rows = conn.execute(
                """
                SELECT *
                FROM relationship
                WHERE source_entity_type = ?
                AND source_entity_id = ?
                """,
                (
                    source_entity_type,
                    source_entity_id
                )
            ).fetchall()

            return [
                Relationship(
                    relationship_id=row["relationship_id"],
                    source_entity_type=row["source_entity_type"],
                    source_entity_id=row["source_entity_id"],
                    relationship_type=row["relationship_type"],
                    target_entity_type=row["target_entity_type"],
                    target_entity_id=row["target_entity_id"]
                )
                for row in rows
            ]