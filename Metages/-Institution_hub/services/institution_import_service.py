from adapters import GRSciCollAdapter

from transformers import GRSciCollTransformer

from services import (
    ReconciliationService
)

from repository import (
    InstitutionRepository,
    IdentifierRepository,
    AddressRepository,
    SourceRecordRepository
)

from services.metages_id_service import (
    MetagesIdService
)


class InstitutionImportService:

    def __init__(
        self,
        institution_repository: InstitutionRepository,
        identifier_repository: IdentifierRepository,
        address_repository: AddressRepository,
        source_record_repository: SourceRecordRepository,
        reconciliation_service: ReconciliationService
    ):

        self.institution_repository = (
            institution_repository
        )

        self.identifier_repository = (
            identifier_repository
        )

        self.address_repository = (
            address_repository
        )

        self.source_record_repository = (
            source_record_repository
        )

        self.reconciliation_service = (
            reconciliation_service
        )

        self.adapter = (
            GRSciCollAdapter()
        )

    def import_from_grscicoll(
        self,
        grscicoll_id: str
    ):

        record = (
            self.adapter.get_record(
                grscicoll_id
            )
        )

        institution_id = (
            self._generate_institution_id()
        )

        transformed = (
            GRSciCollTransformer.transform(
                record,
                institution_id
            )
        )

        institution = (
            transformed["institution"]
        )

        existing = (
            self.reconciliation_service
            .find_match(
                institution
            )
        )

        if existing:

            return existing

        self.institution_repository.insert(
            institution
        )

        self.address_repository.insert(
            transformed["address"]
        )

        self.source_record_repository.insert(
            transformed["source_record"]
        )

        for identifier in (
            transformed["identifiers"]
        ):

            self.identifier_repository.insert(
                identifier
            )

        return institution

    def _generate_institution_id(
        self
    ):

        count = len(
            self.institution_repository
            .get_all()
        )

        return (
            MetagesIdService
            .institution_id(
                count + 1
            )
        )