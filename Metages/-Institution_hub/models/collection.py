from dataclasses import dataclass
from typing import Optional


@dataclass
class Collection:

    collection_id: str

    institution_id: str

    name: str

    description: Optional[str] = None

    collection_code: Optional[str] = None