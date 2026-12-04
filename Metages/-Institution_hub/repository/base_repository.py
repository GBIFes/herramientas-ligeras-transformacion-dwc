from database import Database


class BaseRepository:

    def __init__(self, database: Database):

        self.database = database

    def connection(self):

        return self.database.connect()