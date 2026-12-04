from .string_normalizer import StringNormalizer


class AddressNormalizer:

    @staticmethod
    def normalize_country(
        country: str | None
    ) -> str:

        return StringNormalizer.normalize(
            country
        )

    @staticmethod
    def normalize_city(
        city: str | None
    ) -> str:

        return StringNormalizer.normalize(
            city
        )

    @staticmethod
    def normalize_province(
        province: str | None
    ) -> str:

        return StringNormalizer.normalize(
            province
        )