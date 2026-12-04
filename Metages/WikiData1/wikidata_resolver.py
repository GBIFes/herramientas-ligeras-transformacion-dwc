import time
import requests


class WikidataResolver:

    API_URL = (
        "https://www.wikidata.org/w/api.php"
    )

    HEADERS = {
        "User-Agent":
            "WikidataInstitutionExplorer/1.0"
    }

    def __init__(self):

        self.cache = {}

    # ------------------------------------------------
    # Resolve one
    # ------------------------------------------------

    def resolve(
        self,
        qid,
        language="es"
    ):

        if not qid:
            return ""

        if qid in self.cache:

            return self.cache[qid]

        result = self.resolve_many(
            [qid],
            language
        )

        return result.get(
            qid,
            qid
        )

    # ------------------------------------------------
    # Resolve many
    # ------------------------------------------------

    def resolve_many(
        self,
        qids,
        language="es"
    ):

        unresolved = []

        result = {}

        for qid in qids:

            if not qid:
                continue

            if qid in self.cache:

                result[qid] = (
                    self.cache[qid]
                )

            else:

                unresolved.append(
                    qid
                )

        if not unresolved:

            return result

        batch_size = 50

        for start in range(
            0,
            len(unresolved),
            batch_size
        ):

            batch = unresolved[
                start:start + batch_size
            ]

            labels = (
                self._fetch_batch(
                    batch,
                    language
                )
            )

            result.update(
                labels
            )

        return result

    # ------------------------------------------------
    # Batch request
    # ------------------------------------------------

    def _fetch_batch(
        self,
        qids,
        language
    ):

        ids = "|".join(
            qids
        )

        retries = 3

        for attempt in range(
            retries
        ):

            try:

                response = requests.get(
                    self.API_URL,
                    headers=self.HEADERS,
                    params={
                        "action":
                            "wbgetentities",

                        "ids":
                            ids,

                        "languages":
                            language,

                        "props":
                            "labels",

                        "format":
                            "json"
                    },
                    timeout=30
                )

                if response.status_code == 429:

                    wait = (
                        2
                        * (attempt + 1)
                    )

                    time.sleep(wait)

                    continue

                response.raise_for_status()

                data = (
                    response.json()
                )

                return self._extract_labels(
                    data,
                    language
                )

            except Exception:

                if (
                    attempt
                    ==
                    retries - 1
                ):
                    break

                time.sleep(
                    2
                )

        result = {}

        for qid in qids:

            result[qid] = qid

        return result

    # ------------------------------------------------
    # Parse labels
    # ------------------------------------------------

    def _extract_labels(
        self,
        data,
        language
    ):

        result = {}

        entities = data.get(
            "entities",
            {}
        )

        for qid, entity in (
            entities.items()
        ):

            labels = entity.get(
                "labels",
                {}
            )

            label = None

            if language in labels:

                label = labels[
                    language
                ].get(
                    "value"
                )

            elif "en" in labels:

                label = labels[
                    "en"
                ].get(
                    "value"
                )

            else:

                label = qid

            self.cache[qid] = (
                label
            )

            result[qid] = label

        return result

    # ------------------------------------------------
    # Cache stats
    # ------------------------------------------------

    def cache_size(
        self
    ):

        return len(
            self.cache
        )


if __name__ == "__main__":

    resolver = (
        WikidataResolver()
    )

    qids = [

        "Q29",       # España

        "Q2807",     # Madrid

        "Q42",       # Douglas Adams

        "Q937857"    # CSIC
    ]

    result = (
        resolver.resolve_many(
            qids
        )
    )

    for qid, label in (
        result.items()
    ):

        print(
            qid,
            "->",
            label
        )

    print(
        "\nCache:",
        resolver.cache_size()
    )