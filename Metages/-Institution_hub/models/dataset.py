from dataclasses import dataclass
from typing import Optional


@dataclass
class Dataset:

    dataset_id: str

    collection_id: Optional[str]

    name: str

    dataset_type: Optional[str] = None

    gbif_dataset_key: Optional[str] = None

    homepage: Optional[str] = None