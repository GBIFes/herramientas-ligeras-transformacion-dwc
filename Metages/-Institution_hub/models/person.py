from dataclasses import dataclass
from typing import Optional


@dataclass
class Person:

    person_id: str

    institution_id: str

    first_name: str

    last_name: str

    email: Optional[str] = None

    role: Optional[str] = None