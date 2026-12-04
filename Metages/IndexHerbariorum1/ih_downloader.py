import json
from pathlib import Path

from ih_client import IHClient


class IHDownloader:

    def __init__(
        self,
        output_dir="data"
    ):

        self.client = IHClient()

        self.output_dir = Path(
            output_dir
        )

        self.output_dir.mkdir(
            exist_ok=True
        )

    def download_catalog(self):

        catalog = (
            self.client
            .get_all_institutions()
        )

        target = (
            self.output_dir /
            "all_institutions.json"
        )

        with open(
            target,
            "w",
            encoding="utf-8"
        ) as fh:

            json.dump(
                catalog,
                fh,
                indent=4,
                ensure_ascii=False
            )

        return len(
            catalog["data"]
        )

    def download_one(
        self,
        code
    ):

        record = (
            self.client
            .get_institution(
                code
            )
        )

        filename = (
            self.output_dir /
            f"{code}.json"
        )

        with open(
            filename,
            "w",
            encoding="utf-8"
        ) as fh:

            json.dump(
                record,
                fh,
                indent=4,
                ensure_ascii=False
            )

        return filename


if __name__ == "__main__":

    downloader = (
        IHDownloader()
    )

    total = (
        downloader
        .download_catalog()
    )

    print(
        f"Downloaded {total}"
    )