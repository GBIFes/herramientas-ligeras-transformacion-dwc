from dataclasses import dataclass


@dataclass
class Relationship:

    relationship_id: str

    source_entity_type: str

    source_entity_id: str

    relationship_type: str

    target_entity_type: str

    target_entity_id: str