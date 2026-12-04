from models import Institution

from normalization import (
    InstitutionAliasNormalizer
)

from .match_result import MatchResult
from .scoring import Scoring


class InstitutionMatcher:

    @staticmethod
    def match(
        left: Institution,
        right: Institution
    ) -> MatchResult:

        if not left.name:
            return MatchResult(
                False,
                0,
                "Missing left name"
            )

        if not right.name:
            return MatchResult(
                False,
                0,
                "Missing right name"
            )

        left_name = (
            InstitutionAliasNormalizer.normalize(
                left.name
            )
        )

        right_name = (
            InstitutionAliasNormalizer.normalize(
                right.name
            )
        )

        if left_name == right_name:

            return MatchResult(
                True,
                Scoring.NORMALIZED_NAME_MATCH,
                "Normalized name match"
            )

        return MatchResult(
            False,
            Scoring.NO_MATCH,
            "No match"
        )