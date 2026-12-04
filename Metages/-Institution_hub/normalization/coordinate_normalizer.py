class CoordinateNormalizer:

    @staticmethod
    def normalize_latitude(
        latitude: float | None
    ) -> float | None:

        if latitude is None:
            return None

        return round(latitude, 6)

    @staticmethod
    def normalize_longitude(
        longitude: float | None
    ) -> float | None:

        if longitude is None:
            return None

        return round(longitude, 6)