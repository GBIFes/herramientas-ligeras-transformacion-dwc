from PySide6.QtWidgets import (
    QWidget,
    QVBoxLayout,
    QPushButton,
    QTableView
)

from .institution_table_model import (
    InstitutionTableModel
)


class InstitutionTab(QWidget):

    def __init__(
        self,
        parent=None
    ):

        super().__init__(parent)

        layout = QVBoxLayout()

        self.table = QTableView()

        self.model = (
            InstitutionTableModel()
        )

        self.table.setModel(
            self.model
        )

        layout.addWidget(
            self.table
        )

        self.refresh_button = (
            QPushButton(
                "Refresh"
            )
        )

        layout.addWidget(
            self.refresh_button
        )

        self.setLayout(layout)