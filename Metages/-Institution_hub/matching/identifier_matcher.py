from models import Identifier


class IdentifierMatcher:

    @staticmethod
    def match(
        left: Identifier,
        right: Identifier
    ) -> bool:

        if (
            left.identifier_type
            != right.identifier_type
        ):
            return False

        return (
            left.identifier_value
            ==
            right.identifier_value
        )