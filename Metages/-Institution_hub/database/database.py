import sqlite3
from pathlib import Path


class Database:

    def __init__(self, db_path: str):

        self.db_path = db_path

    def connect(self):

        conn = sqlite3.connect(self.db_path)

        conn.row_factory = sqlite3.Row

        return conn