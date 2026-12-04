import json

from pathlib import Path

from ih_repository import IHRepository

from ih_database_manager import (
    APP_DIR,
    DB_FILE
)


class IHCarga:

    def __init__(
        self,
        filename=None
    ):

        if filename is None:

            filename = (
                APP_DIR / "data" /
                "all_institutions.json"
            )

        self.filename = Path(
            filename
        )

        self.repo = IHRepository(
            str(DB_FILE)
        )

    def cargar(self):

        with open(
            self.filename,
            encoding="utf-8"
        ) as fh:

            catalog = (
                json.load(fh)
            )

        total = (
            self.repo.save_many(
                catalog["data"]
            )
        )

        return total


if __name__ == "__main__":

    carga = IHCarga()

    total = carga.cargar()

    print(
        f"{total} loaded"
    )
