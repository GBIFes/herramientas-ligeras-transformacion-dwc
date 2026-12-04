from dataclasses import dataclass


@dataclass
class MatchResult:

    matched: bool

    score: float

    reason: str