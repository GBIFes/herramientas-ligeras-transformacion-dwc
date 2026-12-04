import json
import uuid

from models import (
    Institution,
    Address,
    Identifier,
    SourceRecord
)


class GRSciCollTransformer:

    SOURCE_NAME = "GRSciColl"

    @classmethod
    def transform(
        cls,
        record: dict,
        institution_id: str
    ) -> dict:

        institution = Institution(
            institution_id=institution_id,
            name=record.get("name", ""),
            description=record.get("description"),
            website=record.get("homepage")
        )

        address = Address(
            address_id=str(uuid.uuid4()),
            institution_id=institution_id,

            street=record.get("address"),

            city=record.get("city"),

            province=record.get("stateProvince"),

            postal_code=record.get("postalCode"),

            country=record.get("country"),

            latitude=record.get("latitude"),

            longitude=record.get("longitude")
        )

        identifiers = []

        if record.get("key"):

            identifiers.append(
                Identifier(
                    identifier_id=str(uuid.uuid4()),
                    institution_id=institution_id,

                    identifier_type="GRSCICOLL",

                    identifier_value=str(
                        record["key"]
                    ),

                    uri=(
                        "https://scientific-collections.gbif.org/"
                        f"institution/{record['key']}"
                    )
                )
            )

        source_record = SourceRecord(
            source_record_id=str(
                uuid.uuid4()
            ),

            institution_id=institution_id,

            source=cls.SOURCE_NAME,

            source_key=str(
                record.get("key", "")
            ),

            json_document=json.dumps(
                record,
                ensure_ascii=False
            )
        )

        return {
            "institution": institution,
            "address": address,
            "identifiers": identifiers,
            "source_record": source_record
        }