import json

from pathlib import Path

from ih_client import IHClient

from ih_repository import IHRepository


APP_DIR = Path(__file__).parent

DB_FILE = (
    APP_DIR / "ih.db"
)

CATALOG_FILE = (
    APP_DIR / "data" /
    "all_institutions.json"
)


class IHDatabaseManager:

    def __init__(self):

        self.db_file = DB_FILE

        self.catalog_file = CATALOG_FILE

        self.client = IHClient()

        self.downloader = None

        self.repo = IHRepository(
            str(DB_FILE)
        )

    # ----------------------------------

    def database_exists(self):

        return (
            self.db_file.exists()
        )

    # ----------------------------------

    def catalog_exists(self):

        return (
            self.catalog_file.exists()
        )

    # ----------------------------------

    def catalog_count(self):

        if not (
            self.catalog_exists()
        ):

            return 0

        with open(
            self.catalog_file,
            encoding="utf-8"
        ) as fh:

            catalog = (
                json.load(fh)
            )

        return len(
            catalog["data"]
        )

    # ----------------------------------

    def database_count(self):

        if not (
            self.database_exists()
        ):

            return 0

        return (
            self.repo.count()
        )

    # ----------------------------------

    def catalog_statistics(self):

        return {
            "institutions":
                self.database_count()
        }

    # ----------------------------------

    def load_catalog(self):

        if not (
            self.catalog_exists()
        ):

            raise FileNotFoundError(
                "No existe el catalogo: "
                f"{self.catalog_file}"
            )

        with open(
            self.catalog_file,
            encoding="utf-8"
        ) as fh:

            catalog = (
                json.load(fh)
            )

        loaded = (
            self.repo.save_many(
                catalog["data"]
            )
        )

        return loaded

    # ----------------------------------

    def rebuild(self):

        if self.downloader is None:

            from ih_downloader import (
                IHDownloader
            )

            self.downloader = IHDownloader(
                output_dir=str(
                    CATALOG_FILE.parent
                )
            )

        downloaded = (
            self.downloader
            .download_catalog()
        )

        loaded = (
            self.load_catalog()
        )

        return {
            "downloaded":
                downloaded,

            "loaded":
                loaded
        }

    # Compatibilidad con ih_startup
    # ----------------------------------

    def rebuild_database(self):

        result = (
            self.rebuild()
        )

        return result["loaded"]

    # ----------------------------------

    def status(self):

        return {
            "database_exists":
                self.database_exists(),

            "catalog_exists":
                self.catalog_exists(),

            "catalog_records":
                self.catalog_count(),

            "database_records":
                self.database_count()
        }


if __name__ == "__main__":

    manager = (
        IHDatabaseManager()
    )

    print(
        manager.status()
    )
