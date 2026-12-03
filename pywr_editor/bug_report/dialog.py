from typing import TYPE_CHECKING

from PySide6.QtCore import QUrl, Qt, Slot
from PySide6.QtGui import QDesktopServices, QGuiApplication, QPixmap
from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from .report import (
    build_report,
    build_snapshot,
    empty_issue_url,
    issue_url,
    secrets_of,
)
from .screenshot import grab_window, save_temp_screenshot

if TYPE_CHECKING:
    from pywr_editor import MainWindow
    from pywr_editor.model import ModelConfig

"""
 Dialog to prepare a bug report. It shows the whole report and the screenshot, and
 nothing leaves the editor until the user confirms: the confirmation opens the new
 issue page of the project in the browser, where the user signs in to GitHub and
 submits. The editor does not call the GitHub API and stores no credentials.
"""


class BugReportDialog(QDialog):
    def __init__(
        self,
        parent: "MainWindow | None",
        model_config: "ModelConfig | None",
        last_error: str | None = None,
    ):
        """
        Initialises the dialog and builds the snapshot and the screenshot.
        :param parent: The main window, which is also the one captured.
        :param model_config: The model configuration, or None if no model is open.
        :param last_error: The last error of the editor, if any.
        """
        super().__init__(parent)
        self.main_window = parent
        self.model_config = model_config
        self.secrets = secrets_of(model_config)
        self.snapshot = build_snapshot(model_config, last_error)
        self.pixmap: QPixmap | None = None
        self.setWindowTitle("Report a bug")
        self.resize(900, 700)

        intro = QLabel(
            "Describe the problem. This is everything that will be in the report: "
            "no model, names, values or file paths are included. Nothing is sent "
            "from here. The button below opens a new GitHub issue in your browser, "
            "where you sign in and submit it."
        )
        intro.setWordWrap(True)
        self.title_edit = QLineEdit()
        self.title_edit.setPlaceholderText("Short title")
        self.description_edit = QPlainTextEdit()
        self.description_edit.setPlaceholderText(
            "What did you do, what did you expect and what happened?"
        )
        self.description_edit.setMaximumHeight(120)
        # noinspection PyUnresolvedReferences
        self.description_edit.textChanged.connect(self.update_preview)
        self.report_preview = QPlainTextEdit()
        self.report_preview.setReadOnly(True)

        self.include_screenshot = QCheckBox("Include a screenshot")
        self.include_screenshot.setChecked(parent is not None)
        self.include_screenshot.setEnabled(parent is not None)
        self.hide_names = QCheckBox("Hide the names and values in the screenshot")
        self.hide_names.setChecked(True)
        # noinspection PyUnresolvedReferences
        self.include_screenshot.toggled.connect(self.update_screenshot)
        # noinspection PyUnresolvedReferences
        self.hide_names.toggled.connect(self.update_screenshot)
        self.screenshot_label = QLabel()
        self.screenshot_label.setAlignment(Qt.AlignmentFlag.AlignTop)
        scroll = QScrollArea()
        scroll.setWidget(self.screenshot_label)
        scroll.setWidgetResizable(False)
        screenshot_page = QWidget()
        screenshot_layout = QVBoxLayout(screenshot_page)
        screenshot_layout.addWidget(self.include_screenshot)
        screenshot_layout.addWidget(self.hide_names)
        screenshot_layout.addWidget(scroll, 1)
        note = QLabel(
            "A screenshot cannot be attached through the address of the issue page. "
            "It is copied to the clipboard: paste it into the issue before you submit."
        )
        note.setWordWrap(True)
        screenshot_layout.addWidget(note)

        self.tabs = QTabWidget()
        self.tabs.addTab(self.report_preview, "Report")
        self.tabs.addTab(screenshot_page, "Screenshot")

        self.submit_button = QPushButton("Open GitHub to submit...")
        # noinspection PyUnresolvedReferences
        self.submit_button.clicked.connect(self.on_submit)
        cancel = QPushButton("Cancel")
        # noinspection PyUnresolvedReferences
        cancel.clicked.connect(self.reject)
        buttons = QHBoxLayout()
        buttons.addStretch()
        buttons.addWidget(self.submit_button)
        buttons.addWidget(cancel)

        layout = QVBoxLayout(self)
        layout.addWidget(intro)
        layout.addWidget(QLabel("Title"))
        layout.addWidget(self.title_edit)
        layout.addWidget(QLabel("Description"))
        layout.addWidget(self.description_edit)
        layout.addWidget(self.tabs, 1)
        layout.addLayout(buttons)

        self.update_preview()
        self.update_screenshot()

    # report ---------------------------------------------------------------------
    def report_text(self) -> str:
        """The text of the report, with the description of the user."""
        return build_report(
            self.snapshot, self.description_edit.toPlainText(), self.secrets
        )

    @Slot()
    def update_preview(self) -> None:
        self.report_preview.setPlainText(self.report_text())

    @Slot()
    def update_screenshot(self) -> None:
        """Takes the screenshot again, with the options chosen."""
        self.pixmap = None
        self.screenshot_label.clear()
        self.hide_names.setEnabled(self.include_screenshot.isChecked())
        if self.main_window is None or not self.include_screenshot.isChecked():
            self.screenshot_label.setText("No screenshot will be included.")
            self.screenshot_label.adjustSize()
            return
        self.pixmap = grab_window(self.main_window, self.hide_names.isChecked())
        self.screenshot_label.setPixmap(self.pixmap)
        self.screenshot_label.adjustSize()

    # confirmation ---------------------------------------------------------------
    def notify(self, text: str) -> None:
        """Tells the user what to do in the browser."""
        QMessageBox.information(self, "Report a bug", text)

    def open_url(self, url: str) -> bool:
        """Opens an address in the default browser."""
        return QDesktopServices.openUrl(QUrl(url))

    @Slot()
    def on_submit(self) -> None:
        """
        Opens the new issue page with the report. This is the only place where a
        browser is opened, and it only runs after the user clicked the button.
        """
        title = self.title_edit.text().strip() or "Bug report"
        body = self.report_text()
        clipboard = QGuiApplication.clipboard()
        steps = []

        url = issue_url(title, body)
        if url is None:
            # the report does not fit in an address: the user pastes it
            clipboard.setText(body)
            url = empty_issue_url(title)
            steps.append(
                "The report is too long for the address of the page. It was "
                "copied to the clipboard: paste it into the issue."
            )
            if self.pixmap is not None:
                path = save_temp_screenshot(self.pixmap)
                if path is not None:
                    steps.append(
                        f"The screenshot is saved in {path}: attach it to the " "issue."
                    )
        elif self.pixmap is not None:
            clipboard.setPixmap(self.pixmap)
            save_temp_screenshot(self.pixmap)
            steps.append(
                "The screenshot was copied to the clipboard: paste it into "
                "the issue before you submit."
            )
        steps.append("You need to sign in to GitHub to submit the issue.")
        self.notify("\n\n".join(steps))
        self.open_url(url)
        self.accept()
