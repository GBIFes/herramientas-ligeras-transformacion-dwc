from models import Address

from .base_repository import BaseRepository


class AddressRepository(BaseRepository):

    def insert(
        self,
        address: Address
    ):

        with self.connection() as conn:

            conn.execute(
                """
                INSERT INTO address (
                    address_id,
                    institution_id,
                    street,
                    city,
                    province,
                    postal_code,
                    country,
                    latitude,
                    longitude
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    address.address_id,
                    address.institution_id,
                    address.street,
                    address.city,
                    address.province,
                    address.postal_code,
                    address.country,
                    address.latitude,
                    address.longitude
                )
            )

            conn.commit()

    def get_by_institution(
        self,
        institution_id: str
    ):

        with self.connection() as conn:

            row = conn.execute(
                """
                SELECT *
                FROM address
                WHERE institution_id = ?
                """,
                (institution_id,)
            ).fetchone()

            if row is None:
                return None

            return Address(
                address_id=row["address_id"],
                institution_id=row["institution_id"],
                street=row["street"],
                city=row["city"],
                province=row["province"],
                postal_code=row["postal_code"],
                country=row["country"],
                latitude=row["latitude"],
                longitude=row["longitude"]
            )