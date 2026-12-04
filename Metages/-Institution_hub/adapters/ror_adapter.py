import requests

from .base_adapter import BaseAdapter


class RORAdapter(BaseAdapter):

    BASE_URL = (
        "https://api.ror.org/organizations"
    )

    def get_record(
        self,
        external_id: str
    ):

        response = requests.get(
            f"{self.BASE_URL}/{external_id}",
            timeout=30
        )

        response.raise_for_status()

        return response.json()

    def search(
        self,
        text: str
    ):

        response = requests.get(
            self.BASE_URL,
            params={
                "query": text
            },
            timeout=30
        )

        response.raise_for_status()

        return response.json()