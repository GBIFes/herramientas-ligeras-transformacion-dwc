from .string_normalizer import StringNormalizer


class InstitutionNormalizer:

    @staticmethod
    def normalize_name(
        name: str | None
    ) -> str:

        return StringNormalizer.normalize(
            name
        )