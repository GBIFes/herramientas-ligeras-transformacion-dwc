import json
import sqlite3

from pathlib import Path


SCHEMA_FILE = (
    Path(__file__).parent /
    "ih_sqLite.sql"
)


class IHRepository:

    def __init__(
        self,
        database="ih.db"
    ):

        self.database = database

        self.initialize()

    def initialize(self):

        conn = sqlite3.connect(
            self.database
        )

        try:

            conn.executescript(
                SCHEMA_FILE.read_text(
                    encoding="utf-8"
                )
            )

            conn.execute("""
            CREATE INDEX IF NOT EXISTS idx_institutions_organization
            ON institutions (organization)
            """)

            conn.execute("""
            CREATE INDEX IF NOT EXISTS idx_institutions_country
            ON institutions (country)
            """)

            conn.execute("""
            CREATE INDEX IF NOT EXISTS idx_institutions_herbarium
            ON institutions (herbarium_name)
            """)

            conn.commit()

        finally:

            conn.close()

    @staticmethod
    def _row(data):

        address = data.get(
            "address",
            {}
        )

        return (

            data.get("irn"),

            data.get("code"),

            data.get(
                "organization"
            ),

            data.get(
                "herbariumName"
            ),

            data.get(
                "institutionType"
            ),

            address.get(
                "physicalCountry"
            ),

            address.get(
                "physicalState"
            ),

            address.get(
                "physicalCity"
            ),

            data.get(
                "specimenTotal"
            ),

            data.get(
                "currentStatus"
            ),

            json.dumps(
                data,
                ensure_ascii=False
            )
        )

    _INSERT = """
        INSERT OR REPLACE INTO institutions
        (
            irn,
            code,
            organization,
            herbarium_name,
            institution_type,
            country,
            state,
            city,
            specimen_total,
            current_status,
            json_data
        )
        VALUES
        (?,?,?,?,?,?,?,?,?,?,?)
    """

    def save(
        self,
        data
    ):

        self.save_many([data])

    def save_many(
        self,
        records
    ):

        if not records:

            return 0

        conn = sqlite3.connect(
            self.database
        )

        try:

            conn.executemany(
                self._INSERT,
                [
                    self._row(data)
                    for data in records
                ]
            )

            conn.commit()

        finally:

            conn.close()

        return len(records)

    def get_by_irn(
        self,
        irn
    ):

        conn = sqlite3.connect(
            self.database
        )

        try:

            row = conn.execute(
                """
                SELECT json_data
                FROM institutions
                WHERE irn=?
                """,
                (int(irn),)
            ).fetchone()

        finally:

            conn.close()

        if row is None:

            return None

        return json.loads(
            row[0]
        )

    def get_by_code(
        self,
        code
    ):

        conn = sqlite3.connect(
            self.database
        )

        try:

            row = conn.execute(
                """
                SELECT json_data
                FROM institutions
                WHERE code=?
                """,
                (str(code).upper(),)
            ).fetchone()

        finally:

            conn.close()

        if row is None:

            return None

        return json.loads(
            row[0]
        )

    def get(
        self,
        identifier
    ):

        text = (
            str(identifier)
            .strip()
        )

        if text.isdigit():

            return (
                self.get_by_irn(text)
            )

        return (
            self.get_by_code(text)
        )

    def count(self):

        conn = sqlite3.connect(
            self.database
        )

        try:

            value = conn.execute(
                """
                SELECT COUNT(*)
                FROM institutions
                """
            ).fetchone()[0]

        finally:

            conn.close()

        return value
