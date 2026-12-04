import re
import unicodedata


class StringNormalizer:

    @staticmethod
    def normalize(text: str | None) -> str:

        if not text:
            return ""

        text = text.strip()

        text = unicodedata.normalize(
            "NFKD",
            text
        )

        text = "".join(
            c
            for c in text
            if not unicodedata.combining(c)
        )

        text = text.lower()

        text = re.sub(
            r"\s+",
            " ",
            text
        )

        return text