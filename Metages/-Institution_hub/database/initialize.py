from pathlib import Path

from .database import Database


def initialize_database(db_path: str):

    database = Database(db_path)

    with database.connect() as conn:

        schema_file = (
            Path(__file__).parent
            / "schema.sql"
        )

        sql = schema_file.read_text(
            encoding="utf-8"
        )

        conn.executescript(sql)

        conn.commit()