from .id_generator import IdGenerator


class MetagesIdService:

    INSTITUTION_PREFIX = "META-INST"

    COLLECTION_PREFIX = "META-COLL"

    DATASET_PREFIX = "META-DATA"

    PERSON_PREFIX = "META-PERS"

    ADDRESS_PREFIX = "META-ADDR"

    IDENTIFIER_PREFIX = "META-ID"

    SOURCE_RECORD_PREFIX = "META-SRC"

    RELATIONSHIP_PREFIX = "META-REL"

    @classmethod
    def institution_id(
        cls,
        sequence: int
    ):

        return IdGenerator.generate(
            cls.INSTITUTION_PREFIX,
            sequence
        )

    @classmethod
    def collection_id(
        cls,
        sequence: int
    ):

        return IdGenerator.generate(
            cls.COLLECTION_PREFIX,
            sequence
        )

    @classmethod
    def dataset_id(
        cls,
        sequence: int
    ):

        return IdGenerator.generate(
            cls.DATASET_PREFIX,
            sequence
        )

    @classmethod
    def person_id(
        cls,
        sequence: int
    ):

        return IdGenerator.generate(
            cls.PERSON_PREFIX,
            sequence
        )