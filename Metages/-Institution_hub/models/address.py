from dataclasses import dataclass
from typing import Optional


@dataclass
class Address:

    address_id: str

    institution_id: str

    street: Optional[str] = None

    city: Optional[str] = None

    province: Optional[str] = None

    postal_code: Optional[str] = None

    country: Optional[str] = None

    latitude: Optional[float] = None

    longitude: Optional[float] = None