from PySide6.QtWidgets import (
    QDialog,
    QVBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton
)


class InstitutionDialog(QDialog):

    def __init__(
        self,
        parent=None
    ):

        super().__init__(parent)

        self.setWindowTitle(
            "Institution"
        )

        layout = QVBoxLayout()

        layout.addWidget(
            QLabel("Name")
        )

        self.name_edit = QLineEdit()

        layout.addWidget(
            self.name_edit
        )

        layout.addWidget(
            QLabel("Website")
        )

        self.website_edit = QLineEdit()

        layout.addWidget(
            self.website_edit
        )

        save_button = QPushButton(
            "Save"
        )

        save_button.clicked.connect(
            self.accept
        )

        layout.addWidget(
            save_button
        )

        self.setLayout(layout)