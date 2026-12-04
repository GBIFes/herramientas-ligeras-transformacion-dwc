import requests

from .base_adapter import BaseAdapter


class WikidataAdapter(BaseAdapter):

    ENTITY_URL = (
        "https://www.wikidata.org/wiki/Special:EntityData"
    )

    def get_record(
        self,
        external_id: str
    ):

        response = requests.get(
            f"{self.ENTITY_URL}/{external_id}.json",
            timeout=30
        )

        response.raise_for_status()

        return response.json()

    def search(
        self,
        text: str
    ):

        response = requests.get(
            "https://www.wikidata.org/w/api.php",
            params={
                "action": "wbsearchentities",
                "language": "en",
                "format": "json",
                "search": text
            },
            timeout=30
        )

        response.raise_for_status()

        return response.json()