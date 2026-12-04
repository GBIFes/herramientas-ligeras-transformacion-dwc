from urllib.parse import urlparse


class UrlNormalizer:

    @staticmethod
    def normalize(url: str | None) -> str:

        if not url:
            return ""

        url = url.strip().lower()

        parsed = urlparse(url)

        hostname = parsed.netloc

        hostname = hostname.replace("www.", "")

        return hostname