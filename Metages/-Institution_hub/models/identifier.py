from dataclasses import dataclass
from typing import Optional


@dataclass
class Identifier:

    identifier_id: str

    institution_id: str

    identifier_type: str

    identifier_value: str

    uri: Optional[str] = None