from dataclasses import dataclass
from typing import Optional


@dataclass
class Institution:

    institution_id: str

    name: str

    description: Optional[str] = None

    website: Optional[str] = None