import sqlite3


class IHSearch:

    def __init__(
        self,
        database="ih.db"
    ):

        self.database = database

    def search(
        self,
        text
    ):

        text = f"%{text}%"

        conn = sqlite3.connect(
            self.database
        )

        rows = conn.execute(
            """
            SELECT

                irn,

                code,

                organization,

                herbarium_name,

                country,

                state,

                city,

                institution_type,

                current_status

            FROM institutions

            WHERE

                code LIKE ?

                OR organization LIKE ?

                OR herbarium_name LIKE ?

                OR country LIKE ?

                OR state LIKE ?

                OR city LIKE ?

                OR institution_type LIKE ?

                OR current_status LIKE ?

            ORDER BY organization
            """,
            (
                text,
                text,
                text,
                text,
                text,
                text,
                text,
                text
            )
        ).fetchall()

        conn.close()

        return rows