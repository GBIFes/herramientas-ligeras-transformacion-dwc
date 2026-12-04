from pathlib import Path


class Settings:

    PROJECT_ROOT = (
        Path(__file__)
        .parent.parent
    )

    DATABASE_PATH = (
        PROJECT_ROOT
        / "data"
        / "metages_institutions.db"
    )

    EXPORT_PATH = (
        PROJECT_ROOT
        / "exports"
    )

    LOG_PATH = (
        PROJECT_ROOT
        / "logs"
    )