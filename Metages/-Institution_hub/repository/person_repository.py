from models import Person

from .base_repository import BaseRepository


class PersonRepository(BaseRepository):

    def insert(
        self,
        person: Person
    ):

        with self.connection() as conn:

            conn.execute(
                """
                INSERT INTO person (
                    person_id,
                    institution_id,
                    first_name,
                    last_name,
                    email,
                    role
                )
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    person.person_id,
                    person.institution_id,
                    person.first_name,
                    person.last_name,
                    person.email,
                    person.role
                )
            )

            conn.commit()

    def get_by_institution(
        self,
        institution_id: str
    ):

        with self.connection() as conn:

            rows = conn.execute(
                """
                SELECT *
                FROM person
                WHERE institution_id = ?
                ORDER BY last_name, first_name
                """,
                (institution_id,)
            ).fetchall()

            return [
                Person(
                    person_id=row["person_id"],
                    institution_id=row["institution_id"],
                    first_name=row["first_name"],
                    last_name=row["last_name"],
                    email=row["email"],
                    role=row["role"]
                )
                for row in rows
            ]