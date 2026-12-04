import requests

from .base_adapter import BaseAdapter


class GRSciCollAdapter(BaseAdapter):

    BASE_URL = (
        "https://api.gbif.org/v1/grscicoll"
    )

    def get_record(
        self,
        external_id: str
    ):

        url = (
            f"{self.BASE_URL}/institution/"
            f"{external_id}"
        )

        response = requests.get(
            url,
            timeout=30
        )

        response.raise_for_status()

        return response.json()

    def search(
        self,
        text: str
    ):

        response = requests.get(
            f"{self.BASE_URL}/institution",
            params={
                "q": text
            },
            timeout=30
        )

        response.raise_for_status()

        return response.json()