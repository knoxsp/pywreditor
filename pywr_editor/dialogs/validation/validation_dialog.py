import copy
from typing import TYPE_CHECKING, Callable

from PySide6.QtCore import QObject, Qt, QThread, Signal, Slot
from PySide6.QtGui import QCloseEvent
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QDialog,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
)

from pywr_editor.model import Diagnostic, PreflightWorker
from pywr_editor.model.repairs import (
    CREATABLE_KINDS,
    CreateComponentCommand,
    SetReferenceCommand,
    component_names,
    owner_name,
    similar_name,
    value_at,
)
from pywr_editor.utils import Logging

if TYPE_CHECKING:
    from pywr_editor import MainWindow

"""
 Dialog listing the problems found by the model validation and running the
 preflight check, which loads the model using pywr.
"""

SEVERITY_LABELS = {"error": "Error", "warning": "Warning"}


class SchemaWorker(QObject):
    finished = Signal(list)
    """ Signal emitted with the schema diagnostics """

    def __init__(self, model_dict: dict, validate: Callable[[dict], list]):
        """
        Initialises the worker. Validating the schema takes a few seconds with a
        large model.
        :param model_dict: A copy of the model dictionary.
        :param validate: The schema validation of the model dialect.
        """
        super().__init__()
        self.model_dict = model_dict
        self.validate = validate

    @Slot()
    def run(self) -> None:
        # noinspection PyUnresolvedReferences
        self.finished.emit(self.validate(self.model_dict))


class ValidationDialog(QDialog):
    component_requested = Signal(str, str)
    """ Signal emitted with the component kind and name when a row is activated """

    def __init__(self, parent: "MainWindow"):
        """
        Initialises the dialog.
        :param parent: The main window.
        """
        super().__init__(parent)
        self.app = parent
        self.model_config = parent.model_config
        self.logger = Logging().logger(self.__class__.__name__)
        self.model_diagnostics: list[Diagnostic] = []
        self.schema_diagnostics: list[Diagnostic] = []
        self.thread: QThread | None = None
        self.worker: PreflightWorker | None = None
        self.schema_thread: QThread | None = None
        self.schema_worker: SchemaWorker | None = None

        self.setWindowTitle("Model validation")
        self.setMinimumSize(760, 480)

        self.summary = QLabel()
        self.summary.setWordWrap(True)

        self.show_warnings = QCheckBox("Show warnings")
        self.show_warnings.setChecked(True)
        self.show_warnings.toggled.connect(self.populate)

        self.table = QTableWidget(0, 3)
        self.table.setHorizontalHeaderLabels(["Severity", "Message", "Location"])
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setWordWrap(True)
        self.table.verticalHeader().hide()
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        self.table.cellActivated.connect(self.on_row_activated)
        self.table.cellDoubleClicked.connect(self.on_row_activated)

        note = QLabel(
            f"{self.model_config.dialect.validation_note()} These checks do not "
            "guarantee that the model solves at every time-step. Double-click a row "
            "to go to the component."
        )
        note.setWordWrap(True)
        note.setEnabled(False)

        self.preflight_output = QPlainTextEdit()
        self.preflight_output.setReadOnly(True)
        self.preflight_output.setMaximumHeight(160)
        self.preflight_output.hide()

        self.validate_button = QPushButton("Validate again")
        self.validate_button.clicked.connect(self.validate)
        self.preflight_button = QPushButton("Check with Pywr")
        self.preflight_button.setToolTip(
            "Load and set up the model with pywr, using the Python paths, imports\n"
            "and solver of a run, without stepping it"
        )
        self.preflight_button.clicked.connect(self.run_preflight)
        # the check loads the model with pywr v1
        self.preflight_button.setVisible(
            self.model_config.dialect.supports("preflight")
        )
        self.repair_button = QPushButton("Repair...")
        self.repair_button.setToolTip(
            "Point the selected reference at the most similar existing component, "
            "or create the missing component"
        )
        self.repair_button.setEnabled(False)
        self.repair_button.clicked.connect(self.on_repair)
        self.table.itemSelectionChanged.connect(self.update_repair_button)
        self.close_button = QPushButton("Close")
        self.close_button.clicked.connect(self.close)

        buttons = QHBoxLayout()
        buttons.addWidget(self.show_warnings)
        buttons.addStretch()
        buttons.addWidget(self.repair_button)
        buttons.addWidget(self.validate_button)
        buttons.addWidget(self.preflight_button)
        buttons.addWidget(self.close_button)

        layout = QVBoxLayout(self)
        layout.addWidget(self.summary)
        layout.addWidget(self.table, 1)
        layout.addWidget(self.preflight_output)
        layout.addWidget(note)
        layout.addLayout(buttons)

        self.validate()

    @property
    def diagnostics(self) -> list[Diagnostic]:
        """
        The schema and model diagnostics, with the errors first.
        """
        return sorted(
            self.schema_diagnostics + self.model_diagnostics,
            key=lambda d: d.severity != "error",
        )

    @property
    def is_validating(self) -> bool:
        return self.schema_thread is not None

    @Slot()
    def validate(self) -> None:
        """
        Runs the validation and shows the diagnostics. The editor checks are shown
        straight away and the schema ones when the worker is done.
        :return: None
        """
        if self.is_validating:
            return
        self.model_diagnostics = self.model_config.dialect.validate_model(
            self.model_config
        )
        self.schema_diagnostics = []
        self.populate()

        self.schema_worker = SchemaWorker(
            copy.deepcopy(self.model_config.clean_json),
            self.model_config.dialect.validate_schema,
        )
        self.schema_thread = QThread(self)
        self.schema_worker.moveToThread(self.schema_thread)
        # noinspection PyUnresolvedReferences
        self.schema_thread.started.connect(self.schema_worker.run)
        self.schema_worker.finished.connect(self.on_schema_validated)
        self.validate_button.setDisabled(True)
        self.summary.setText("Checking the model against the schema...")
        self.schema_thread.start()

    @Slot(list)
    def on_schema_validated(self, diagnostics: list[Diagnostic]) -> None:
        """
        Adds the schema diagnostics.
        :param diagnostics: The schema diagnostics.
        :return: None
        """
        self.schema_thread.quit()
        self.schema_thread.wait()
        self.schema_thread = None
        self.schema_worker = None
        self.schema_diagnostics = diagnostics
        self.validate_button.setDisabled(False)
        self.populate()

    @property
    def error_count(self) -> int:
        return sum(d.severity == "error" for d in self.diagnostics)

    @property
    def warning_count(self) -> int:
        return len(self.diagnostics) - self.error_count

    @Slot()
    def populate(self) -> None:
        """
        Fills the table and the summary.
        :return: None
        """
        if self.is_validating:
            # the summary is updated when the schema diagnostics are available
            pass
        elif not self.diagnostics:
            self.summary.setText("No problems were found.")
        else:
            self.summary.setText(
                f"{self.error_count} error(s) and {self.warning_count} warning(s) "
                "were found."
            )

        shown = [
            d
            for d in self.diagnostics
            if d.severity == "error" or self.show_warnings.isChecked()
        ]
        self.table.setRowCount(len(shown))
        for row, diagnostic in enumerate(shown):
            severity = QTableWidgetItem(SEVERITY_LABELS[diagnostic.severity])
            # keep the diagnostic with the row, which changes with the filter
            severity.setData(Qt.ItemDataRole.UserRole, diagnostic.component)
            severity.setData(Qt.ItemDataRole.UserRole + 1, diagnostic)
            self.table.setItem(row, 0, severity)
            self.table.setItem(row, 1, QTableWidgetItem(diagnostic.message))
            self.table.setItem(row, 2, QTableWidgetItem(diagnostic.path_str))
        self.table.resizeRowsToContents()

    @Slot(int, int)
    def on_row_activated(self, row: int, column: int) -> None:
        """
        Asks to show the component of the diagnostic.
        :param row: The row.
        :param column: The column.
        :return: None
        """
        component = self.table.item(row, 0).data(Qt.ItemDataRole.UserRole)
        if component:
            # noinspection PyUnresolvedReferences
            self.component_requested.emit(*component)

    def selected_diagnostic(self) -> Diagnostic | None:
        """The diagnostic of the selected row, if any."""
        rows = self.table.selectionModel().selectedRows()
        if not rows:
            return None
        return self.table.item(rows[0].row(), 0).data(Qt.ItemDataRole.UserRole + 1)

    @Slot()
    def update_repair_button(self) -> None:
        """Enables the repair button when the selected row is a missing reference."""
        diagnostic = self.selected_diagnostic()
        self.repair_button.setEnabled(
            diagnostic is not None
            and diagnostic.reference is not None
            and not self.is_validating
        )

    def ask_repair(
        self, diagnostic: Diagnostic, proposal: str | None, can_create: bool
    ) -> str | None:
        """
        Shows the repair that would be applied, and asks the user to choose.
        :param diagnostic: The diagnostic with the missing reference.
        :param proposal: The most similar existing name, if any.
        :param can_create: Whether the missing component can be created.
        :return: "point" to use the similar name, "create" to create the component,
        or None to cancel.
        """
        kind, name = diagnostic.reference
        box = QMessageBox(self)
        box.setWindowTitle("Repair the reference")
        box.setIcon(QMessageBox.Icon.Question)
        text = f'The {kind} "{name}" does not exist.'
        if proposal is not None:
            text += f'\nThe most similar {kind} is "{proposal}".'
        else:
            text += f"\nNo existing {kind} has a similar name."
        text += f"\nLocation: {diagnostic.path_str}"
        box.setText(text)
        point = create = None
        if proposal is not None:
            point = box.addButton(
                f'Use "{proposal}"', QMessageBox.ButtonRole.AcceptRole
            )
        if can_create:
            create = box.addButton(
                f'Create the {kind} "{name}"', QMessageBox.ButtonRole.ActionRole
            )
        box.addButton(QMessageBox.StandardButton.Cancel)
        box.exec()
        if point is not None and box.clickedButton() is point:
            return "point"
        if create is not None and box.clickedButton() is create:
            return "create"
        return None

    @Slot()
    def on_repair(self) -> None:
        """
        Repairs the selected reference after the user has seen the change. This is one
        undo step. The validation is run again afterwards.
        :return: None
        """
        diagnostic = self.selected_diagnostic()
        if diagnostic is None or diagnostic.reference is None:
            return
        if self.app.editing_locked:
            QMessageBox.information(
                self,
                "Repair the reference",
                "The model cannot be changed while it is running.",
            )
            return
        kind, name = diagnostic.reference
        model = self.model_config.json
        try:
            current = value_at(model, diagnostic.path)
        except (KeyError, IndexError, TypeError):
            current = None
        owner = owner_name(model, diagnostic.path)
        component = diagnostic.component
        owner_changed = (
            owner is not None
            and component is not None
            and component[0] in ("node", "scenario")
            and component[1] != owner
        )
        names = component_names(self.model_config, kind)
        if current != name or owner_changed or name in names:
            # the model changed since the validation: the reference is not where it
            # was, belongs to another component, or its target exists now
            self.validate()
            return
        proposal = similar_name(name, names)
        choice = self.ask_repair(diagnostic, proposal, kind in CREATABLE_KINDS)
        refresh = self.app.components_tree.reload
        if choice == "point" and proposal is not None:
            command = SetReferenceCommand(
                self.model_config, diagnostic.path, kind, proposal, refresh
            )
        elif choice == "create":
            command = CreateComponentCommand(self.model_config, kind, name, refresh)
        else:
            return
        self.app.undo_stack.push(command)
        self.validate()

    @property
    def is_checking(self) -> bool:
        return self.thread is not None

    @Slot()
    def run_preflight(self) -> None:
        """
        Loads and sets up the model with pywr in a thread.
        :return: None
        """
        if self.is_checking:
            return
        settings = self.app.editor_settings
        self.worker = PreflightWorker(
            model_dict=self.model_config.clean_json,
            model_file=self.model_config.json_file,
            python_paths=settings.python_paths,
            python_modules=settings.python_modules,
            solver=settings.solver,
        )
        self.thread = QThread(self)
        self.worker.moveToThread(self.thread)
        # noinspection PyUnresolvedReferences
        self.thread.started.connect(self.worker.run)
        self.worker.finished.connect(self.on_preflight_finished)

        self.preflight_button.setDisabled(True)
        self.close_button.setDisabled(True)
        self.preflight_output.show()
        self.preflight_output.setPlainText("Loading the model with pywr...")
        self.thread.start()

    @Slot(object, float)
    def on_preflight_finished(self, error: str | None, elapsed: float) -> None:
        """
        Shows the result of the check.
        :param error: The traceback or None if the model loaded.
        :param elapsed: The elapsed seconds.
        :return: None
        """
        self.thread.quit()
        self.thread.wait()
        self.thread = None
        self.worker = None
        self.preflight_button.setDisabled(False)
        self.close_button.setDisabled(False)

        if error is None:
            self.preflight_output.setPlainText(
                f"Pywr loaded and set up the model in {elapsed:.1f} s. This does not "
                "guarantee that every time-step solves."
            )
        else:
            self.preflight_output.setPlainText(error)

    def closeEvent(self, event: QCloseEvent) -> None:
        """
        Prevents closing while pywr is loading the model.
        :param event: The event.
        :return: None
        """
        if self.is_checking or self.is_validating:
            event.ignore()
            return
        super().closeEvent(event)

    def reject(self) -> None:
        if not (self.is_checking or self.is_validating):
            super().reject()
