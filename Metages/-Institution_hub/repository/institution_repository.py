def count(self):

    with self.connection() as conn:

        row = conn.execute(
            """
            SELECT COUNT(*)
            FROM institution
            """
        ).fetchone()

        return row[0]