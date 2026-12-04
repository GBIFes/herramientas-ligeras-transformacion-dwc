from models import Collection

from .base_repository import BaseRepository


class CollectionRepository(BaseRepository):

    def insert(
        self,
        collection: Collection
    ):

        with self.connection() as conn:

            conn.execute(
                """
                INSERT INTO collection (
                    collection_id,
                    institution_id,
                    name,
                    description,
                    collection_code
                )
                VALUES (?, ?, ?, ?, ?)
                """,
                (
                    collection.collection_id,
                    collection.institution_id,
                    collection.name,
                    collection.description,
                    collection.collection_code
                )
            )

            conn.commit()

    def get_by_id(
        self,
        collection_id: str
    ):

        with self.connection() as conn:

            row = conn.execute(
                """
                SELECT *
                FROM collection
                WHERE collection_id = ?
                """,
                (collection_id,)
            ).fetchone()

            if row is None:
                return None

            return Collection(
                collection_id=row["collection_id"],
                institution_id=row["institution_id"],
                name=row["name"],
                description=row["description"],
                collection_code=row["collection_code"]
            )

    def get_by_institution(
        self,
        institution_id: str
    ):

        with self.connection() as conn:

            rows = conn.execute(
                """
                SELECT *
                FROM collection
                WHERE institution_id = ?
                ORDER BY name
                """,
                (institution_id,)
            ).fetchall()

            return [
                Collection(
                    collection_id=row["collection_id"],
                    institution_id=row["institution_id"],
                    name=row["name"],
                    description=row["description"],
                    collection_code=row["collection_code"]
                )
                for row in rows
            ]