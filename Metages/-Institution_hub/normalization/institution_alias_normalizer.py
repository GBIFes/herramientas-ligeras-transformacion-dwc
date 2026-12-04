import re

from .string_normalizer import StringNormalizer


class InstitutionAliasNormalizer:

    STOP_WORDS = {

        "the",
        "de",
        "del",
        "la",
        "el",
        "los",
        "las"
    }

    @classmethod
    def normalize(
        cls,
        value: str | None
    ) -> str:

        text = StringNormalizer.normalize(
            value
        )

        words = []

        for word in text.split():

            if word in cls.STOP_WORDS:
                continue

            words.append(word)

        text = " ".join(words)

        text = re.sub(
            r"\s+",
            " ",
            text
        )

        return text.strip()