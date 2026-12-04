from abc import ABC
from abc import abstractmethod


class BaseAdapter(ABC):

    @abstractmethod
    def get_record(
        self,
        external_id: str
    ):
        pass

    @abstractmethod
    def search(
        self,
        text: str
    ):
        pass