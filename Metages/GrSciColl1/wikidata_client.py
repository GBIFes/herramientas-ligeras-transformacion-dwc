import requests


class WikidataClient:

    SEARCH_URL = (
        "https://www.wikidata.org/w/api.php"
    )

    HEADERS = {
        "User-Agent": (
            "InstitutionExplorer/1.0"
        )
    }

    def search(
        self,
        text,
        language="es",
        limit=50
    ):

        response = requests.get(
            self.SEARCH_URL,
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

    def search_records(
        self,
        text,
        language="es",
        limit=50
    ):

        result = self.search(
            text,
            language,
            limit
        )

        records = []

        for item in result.get(
            "search",
            []
        ):

            records.append(
                {
                    "id":
                        item.get(
                            "id",
                            ""
                        ),

                    "label":
                        item.get(
                            "label",
                            ""
                        ),

                    "description":
                        item.get(
                            "description",
                            ""
                        ),

                    "url":
                        (
                            "https://www.wikidata.org/wiki/"
                            f"{item.get('id', '')}"
                        )
                }
            )

        return records

    def get_entity(
        self,
        qid
    ):

        response = requests.get(
            self.SEARCH_URL,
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

    def get_label(
        self,
        qid,
        language="es"
    ):

        data = self.get_entity(
            qid
        )

        entity = (
            data.get(
                "entities",
                {}
            )
            .get(
                qid,
                {}
            )
        )

        labels = entity.get(
            "labels",
            {}
        )

        if language in labels:

            return labels[
                language
            ].get(
                "value",
                ""
            )

        if "en" in labels:

            return labels[
                "en"
            ].get(
                "value",
                ""
            )

        return ""

    def get_description(
        self,
        qid,
        language="es"
    ):

        data = self.get_entity(
            qid
        )

        entity = (
            data.get(
                "entities",
                {}
            )
            .get(
                qid,
                {}
            )
        )

        descriptions = entity.get(
            "descriptions",
            {}
        )

        if language in descriptions:

            return descriptions[
                language
            ].get(
                "value",
                ""
            )

        if "en" in descriptions:

            return descriptions[
                "en"
            ].get(
                "value",
                ""
            )

        return ""


def main():

    client = WikidataClient()

    results = client.search(
        "Real Jardín Botánico"
    )

    print(
        f"Resultados encontrados: "
        f"{len(results.get('search', []))}"
    )

    if results.get("search"):

        qid = results[
            "search"
        ][0]["id"]

        print(
            f"\nEntidad: {qid}"
        )

        entity = (
            client.get_entity(
                qid
            )
        )

        print(
            "Etiqueta:"
        )

        print(
            client.get_label(
                qid
            )
        )

        print(
            "\nDescripción:"
        )

        print(
            client.get_description(
                qid
            )
        )

        print(
            "\nJSON descargado correctamente"
        )


if __name__ == "__main__":
    main()