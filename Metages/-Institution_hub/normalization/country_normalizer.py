from .string_normalizer import StringNormalizer


class CountryNormalizer:

    COUNTRY_MAP = {

        "espana": "Spain",
        "españa": "Spain",
        "spain": "Spain",

        "france": "France",
        "francia": "France",

        "portugal": "Portugal",

        "united kingdom": "United Kingdom",
        "uk": "United Kingdom",
        "reino unido": "United Kingdom"
    }

    @classmethod
    def normalize(
        cls,
        value: str | None
    ) -> str:

        key = StringNormalizer.normalize(
            value
        )

        return cls.COUNTRY_MAP.get(
            key,
            value or ""
        )