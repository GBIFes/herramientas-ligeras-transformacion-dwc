class IdGenerator:

    @staticmethod
    def generate(
        prefix: str,
        sequence: int
    ) -> str:

        return (
            f"{prefix}-"
            f"{sequence:06d}"
        )