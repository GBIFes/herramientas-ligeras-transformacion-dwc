from enum import Enum


class IdentifierType(str, Enum):

    ROR = "ROR"

    WIKIDATA = "WIKIDATA"

    IH = "IH"

    GRSCICOLL = "GRSCICOLL"

    DOI = "DOI"


class RelationshipType(str, Enum):

    SAME_AS = "sameAs"

    OWNS = "owns"

    PUBLISHES = "publishes"

    EMPLOYS = "employs"

    HAS_ADDRESS = "hasAddress"

    HAS_IDENTIFIER = "hasIdentifier"

    HAS_SOURCE_RECORD = "hasSourceRecord"

    PART_OF = "partOf"

    AFFILIATED_WITH = "affiliatedWith"