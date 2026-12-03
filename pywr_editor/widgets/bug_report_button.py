from typing import TYPE_CHECKING

import qtawesome as qta
from PySide6.QtCore import Slot
from PySide6.QtWidgets import QPushButton, QSizePolicy

from pywr_editor.style import Color

if TYPE_CHECKING:
    from pywr_editor import MainWindow


class BugReportButton(QPushButton):
    def __init__(self, window: "MainWindow"):
        """
        Initialises the button that opens the bug report dialog. It stays enabled
        while a model runs and while editing is locked.
        :param window: The main window.
        """
        super().__init__()
        self.window_ = window
        self.setIcon(qta.icon("msc.bug", color=Color("gray", 500).qcolor))
        self.setText("")
        self.setSizePolicy(QSizePolicy.Minimum, QSizePolicy.Minimum)
        self.setToolTip("Report a bug")
        self.setStyleSheet(
            "BugReportButton{ background: none; border: 0; padding: 0 6px; }"
        )
        # noinspection PyUnresolvedReferences
        self.clicked.connect(self.open_dialog)

    @Slot()
    def open_dialog(self):
        """Opens the dialog, with the model of the window."""
        return self.window_.open_bug_report()
