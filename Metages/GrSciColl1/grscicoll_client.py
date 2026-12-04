import requests


class GRSciCollClient:

    API_URL = (
        "https://api.gbif.org/v1/grscicoll/institution"
    )

    def search(self, text):

        response = requests.get(
            self.API_URL,
            params={"q": text},
            timeout=30
        )

        response.raise_for_status()

        return response.json()