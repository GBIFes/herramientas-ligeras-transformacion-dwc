import requests

from requests.adapters import HTTPAdapter, Retry


class IHClient:

    BASE_URL = (
        "https://sweetgum.nybg.org/science/api/v1"
    )

    HEADERS = {
        "User-Agent":
        "IndexHerbariorumExplorer/1.0"
    }

    def __init__(self):

        self.session = requests.Session()

        self.session.headers.update(
            self.HEADERS
        )

        retries = Retry(

            total=3,

            backoff_factor=1,

            status_forcelist=(
                429, 500, 502, 503, 504
            )
        )

        self.session.mount(
            "https://",
            HTTPAdapter(
                max_retries=retries
            )
        )

    def get_institution(
        self,
        code
    ):

        code = (
            str(code)
            .strip()
            .upper()
        )

        response = self.session.get(
            f"{self.BASE_URL}/institutions/{code}",
            timeout=30
        )

        response.raise_for_status()

        return response.json()

    def get_all_institutions(self):

        response = self.session.get(
            f"{self.BASE_URL}/institutions",
            timeout=300
        )

        response.raise_for_status()

        return response.json()


if __name__ == "__main__":

    client = IHClient()

    catalog = (
        client.get_all_institutions()
    )

    print(
        len(
            catalog["data"]
        )
    )
