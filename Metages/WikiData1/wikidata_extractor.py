from wikidata_resolver import (
    WikidataResolver
)


class WikidataExtractor:

    def __init__(
        self,
        entity_json
    ):

        self.entity_json = entity_json

        self.resolver = (
            WikidataResolver()
        )

        self.entity = (
            self._get_entity()
        )

    # ------------------------------------------------
    # Entity
    # ------------------------------------------------

    def _get_entity(self):

        entities = (
            self.entity_json.get(
                "entities",
                {}
            )
        )

        if not entities:

            return {}

        return next(
            iter(
                entities.values()
            )
        )

    # ------------------------------------------------
    # Labels
    # ------------------------------------------------

    def get_qid(self):

        return self.entity.get(
            "id",
            ""
        )

    def get_label(
        self,
        language="es"
    ):

        labels = self.entity.get(
            "labels",
            {}
        )

        if language in labels:

            return labels[
                language
            ].get(
                "value",
                ""
            )

        if "en" in labels:

            return labels[
                "en"
            ].get(
                "value",
                ""
            )

        return ""

    def get_description(
        self,
        language="es"
    ):

        descriptions = (
            self.entity.get(
                "descriptions",
                {}
            )
        )

        if language in descriptions:

            return descriptions[
                language
            ].get(
                "value",
                ""
            )

        if "en" in descriptions:

            return descriptions[
                "en"
            ].get(
                "value",
                ""
            )

        return ""

    # ------------------------------------------------
    # Claims
    # ------------------------------------------------

    def _claims(
        self,
        pid
    ):

        return (
            self.entity
            .get(
                "claims",
                {}
            )
            .get(
                pid,
                []
            )
        )

    def _first_claim(
        self,
        pid
    ):

        claims = self._claims(
            pid
        )

        if not claims:
            return None

        return claims[0]

    def _entity_id_claim(
        self,
        pid
    ):

        claim = (
            self._first_claim(
                pid
            )
        )

        if claim is None:
            return None

        try:

            return (
                claim
                ["mainsnak"]
                ["datavalue"]
                ["value"]
                ["id"]
            )

        except Exception:

            return None

    def _string_claim(
        self,
        pid
    ):

        claim = (
            self._first_claim(
                pid
            )
        )

        if claim is None:
            return None

        try:

            return (
                claim
                ["mainsnak"]
                ["datavalue"]
                ["value"]
            )

        except Exception:

            return None

    # ------------------------------------------------
    # P17 Country
    # ------------------------------------------------

    def get_country_qid(self):

        return self._entity_id_claim(
            "P17"
        )

    def get_country(self):

        qid = (
            self.get_country_qid()
        )

        return (
            self.resolver.resolve(
                qid
            )
            if qid
            else ""
        )

    # ------------------------------------------------
    # P131 Administrative Entity
    # ------------------------------------------------

    def get_admin_entity_qid(self):

        return self._entity_id_claim(
            "P131"
        )

    def get_admin_entity(self):

        qid = (
            self.get_admin_entity_qid()
        )

        return (
            self.resolver.resolve(
                qid
            )
            if qid
            else ""
        )

    # ------------------------------------------------
    # P625 Coordinates
    # ------------------------------------------------

    def get_coordinates(self):

        value = (
            self._string_claim(
                "P625"
            )
        )

        if not value:
            return (
                None,
                None
            )

        latitude = value.get(
            "latitude"
        )

        longitude = value.get(
            "longitude"
        )

        return (
            latitude,
            longitude
        )

    # ------------------------------------------------
    # P856 Website
    # ------------------------------------------------

    def get_website(self):

        value = (
            self._string_claim(
                "P856"
            )
        )

        return value or ""

    # ------------------------------------------------
    # P6782 ROR
    # ------------------------------------------------

    def get_ror_id(self):

        value = (
            self._string_claim(
                "P6782"
            )
        )

        return value or ""

    # ------------------------------------------------
    # P669 OSM Way
    # ------------------------------------------------

    def get_osm_way_id(self):

        value = (
            self._string_claim(
                "P669"
            )
        )

        if value is None:
            return ""

        return str(value)

    # ------------------------------------------------
    # P1566 GeoNames
    # ------------------------------------------------

    def get_geonames_id(self):

        value = (
            self._string_claim(
                "P1566"
            )
        )

        if value is None:
            return ""

        return str(value)

    # ------------------------------------------------
    # P749 Parent Organization
    # ------------------------------------------------

    def get_parent_qid(self):

        return (
            self._entity_id_claim(
                "P749"
            )
        )

    def get_parent_organization(self):

        qid = (
            self.get_parent_qid()
        )

        return (
            self.resolver.resolve(
                qid
            )
            if qid
            else ""
        )

    # ------------------------------------------------
    # P355 Child Organizations
    # ------------------------------------------------

    def get_children_qids(self):

        result = []

        for claim in self._claims(
            "P355"
        ):

            try:

                qid = (
                    claim
                    ["mainsnak"]
                    ["datavalue"]
                    ["value"]
                    ["id"]
                )

                result.append(
                    qid
                )

            except Exception:

                pass

        return result

    def get_child_organizations(self):

        result = []

        for qid in (
            self.get_children_qids()
        ):

            result.append(
                self.resolver.resolve(
                    qid
                )
            )

        return result

    # ------------------------------------------------
    # Export
    # ------------------------------------------------

    def to_dict(self):

        lat, lon = (
            self.get_coordinates()
        )

        return {

            "qid":
                self.get_qid(),

            "label":
                self.get_label(),

            "description":
                self.get_description(),

            "country":
                self.get_country(),

            "administrative_entity":
                self.get_admin_entity(),

            "latitude":
                lat,

            "longitude":
                lon,

            "website":
                self.get_website(),

            "ror":
                self.get_ror_id(),

            "osm_way":
                self.get_osm_way_id(),

            "geonames":
                self.get_geonames_id(),

            "parent_organization":
                (
                    self
                    .get_parent_organization()
                ),

            "child_organizations":
                (
                    self
                    .get_child_organizations()
                )
        }