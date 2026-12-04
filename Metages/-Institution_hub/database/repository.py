from models.institution import Institution


class InstitutionRepository:

    def __init__(self, db):

        self.db = db


    def save(self, institution):

        query = """
        INSERT OR REPLACE INTO institution(
            institution_id,
            name,
            acronym,
            country,
            city,
            website
        )
        VALUES (?,?,?,?,?,?)
        """

        self.db.execute(
            query,
            (
                institution.institution_id,
                institution.name,
                institution.acronym,
                institution.country,
                institution.city,
                institution.website
            )
        )


    def get_all(self):

        query = """
        SELECT * FROM institution
        """

        rows = self.db.execute(query).fetchall()

        return rows