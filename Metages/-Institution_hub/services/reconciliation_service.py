from matching import (
    InstitutionMatcher
)

from models import Institution


class ReconciliationService:

    def __init__(
        self,
        institution_repository
    ):

        self.institution_repository = (
            institution_repository
        )

    def find_match(
        self,
        candidate: Institution
    ):

        institutions = (
            self.institution_repository
            .get_all()
        )

        for institution in institutions:

            result = (
                InstitutionMatcher.match(
                    candidate,
                    institution
                )
            )

            if result.matched:

                return institution

        return None