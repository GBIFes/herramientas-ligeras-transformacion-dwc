from PySide6.QtWidgets import (
    QMainWindow,
    QTabWidget
)

from .institution_tab import (
    InstitutionTab
)


class MainWindow(QMainWindow):

    def __init__(self):

        super().__init__()

        self.setWindowTitle(
            "METAGES Institution Hub"
        )

        self.resize(
            1400,
            900
        )

        tabs = QTabWidget()

        tabs.addTab(
            InstitutionTab(),
            "Institutions"
        )

        self.setCentralWidget(
            tabs
        )
