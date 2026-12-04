from PySide6.QtCore import (
    Qt,
    QAbstractTableModel
)


class InstitutionTableModel(
    QAbstractTableModel
):

    HEADERS = [
        "ID",
        "Name",
        "Website"
    ]

    def __init__(
        self,
        institutions=None
    ):

        super().__init__()

        self.institutions = (
            institutions or []
        )

    def rowCount(
        self,
        parent=None
    ):

        return len(
            self.institutions
        )

    def columnCount(
        self,
        parent=None
    ):

        return 3

    def data(
        self,
        index,
        role
    ):

        if not index.isValid():

            return None

        if role != Qt.DisplayRole:

            return None

        institution = (
            self.institutions[
                index.row()
            ]
        )

        column = index.column()

        if column == 0:
            return institution.institution_id

        if column == 1:
            return institution.name

        if column == 2:
            return institution.website

        return None

    def headerData(
        self,
        section,
        orientation,
        role
    ):

        if (
            role == Qt.DisplayRole
            and orientation == Qt.Horizontal
        ):
            return self.HEADERS[
                section
            ]

        return None

    def update_data(
        self,
        institutions
    ):

        self.beginResetModel()

        self.institutions = institutions

        self.endResetModel()