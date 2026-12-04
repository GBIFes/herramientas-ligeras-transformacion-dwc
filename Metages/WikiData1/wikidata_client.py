import requests


class WikidataClient:

    API_URL = "https://www.wikidata.org/w/api.php"

    HEADERS = {
        "User-Agent": "WikidataInstitutionExplorer/1.0"
    }

    def search(
        self,
        text,
        language="es",
        limit=50
    ):

        response = requests.get(
            self.API_URL,
            headers=self.HEADERS,
            params={
                "action": "wbsearchentities",
                "search": text,
                "language": language,
                "format": "json",
                "limit": limit
            },
            timeout=30
        )

        response.raise_for_status()

        return response.json()

    def get_entity(
        self,
        qid
    ):

        response = requests.get(
            self.API_URL,
            headers=self.HEADERS,
            params={
                "action": "wbgetentities",
                "ids": qid,
                "format": "json"
            },
            timeout=30
        )

        response.raise_for_status()

        return response.json()


if __name__ == "__main__":

    client = WikidataClient()

    result = client.search(
        "Real Jardín Botánico"
    )

    print(
        f"Resultados encontrados: "
        f"{len(result.get('search', []))}"
    )

    for item in result.get(
        "search",
        []
    )[:5]:

        print(
            item.get("id"),
            item.get("label"),
            item.get("description")
        )