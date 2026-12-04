from .base_adapter import BaseAdapter


class IndexHerbariorumAdapter(BaseAdapter):

    def get_record(
        self,
        external_id: str
    ):

        raise NotImplementedError

    def search(
        self,
        text: str
    ):

        raise NotImplementedError