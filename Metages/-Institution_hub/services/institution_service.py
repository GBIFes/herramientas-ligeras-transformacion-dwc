from repository import InstitutionRepository


class InstitutionService:

    def __init__(
        self,
        institution_repository: InstitutionRepository
    ):

        self.institution_repository = (
            institution_repository
        )

    def create(
        self,
        institution
    ):

        self.institution_repository.insert(
            institution
        )

    def get(
        self,
        institution_id: str
    ):

        return (
            self.institution_repository
            .get_by_id(institution_id)
        )

    def list_all(self):

        return (
            self.institution_repository
            .get_all()
        )