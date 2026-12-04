from models import Dataset

from .base_repository import BaseRepository


class DatasetRepository(BaseRepository):

    def insert(
        self,
        dataset: Dataset
    ):

        with self.connection() as conn:

            conn.execute(
                """
                INSERT INTO dataset (
                    dataset_id,
                    collection_id,
                    name,
                    dataset_type,
                    gbif_dataset_key,
                    homepage
                )
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    dataset.dataset_id,
                    dataset.collection_id,
                    dataset.name,
                    dataset.dataset_type,
                    dataset.gbif_dataset_key,
                    dataset.homepage
                )
            )

            conn.commit()

    def get_by_collection(
        self,
        collection_id: str
    ):

        with self.connection() as conn:

            rows = conn.execute(
                """
                SELECT *
                FROM dataset
                WHERE collection_id = ?
                ORDER BY name
                """,
                (collection_id,)
            ).fetchall()

            return [
                Dataset(
                    dataset_id=row["dataset_id"],
                    collection_id=row["collection_id"],
                    name=row["name"],
                    dataset_type=row["dataset_type"],
                    gbif_dataset_key=row["gbif_dataset_key"],
                    homepage=row["homepage"]
                )
                for row in rows
            ]