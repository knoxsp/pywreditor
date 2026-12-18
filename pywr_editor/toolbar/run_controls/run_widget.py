from datetime import datetime
from typing import TYPE_CHECKING

import pandas as pd
from PySide6.QtCore import QThread, Signal, Slot
from PySide6.QtGui import QAction, QIcon, Qt
from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from pywr_editor.dialogs import InspectorDialog
from pywr_editor.model import PywrProgress, PywrWorker
from pywr_editor.model.error_links import (
    error_hints,
    find_components,
    find_local_parameters,
    local_parameters,
    model_components,
    virtual_nodes,
)
from pywr_editor.style import Color, Theme, stylesheet_dict_to_str
from pywr_editor.toolbar.small_button import ToolbarSmallButton
from pywr_editor.utils import Logging
from pywr_editor.widgets import DateEdit

if TYPE_CHECKING:
    from pywr_editor import MainWindow

"""
 Widget used to control a model
 run using pywr.
"""


class RunWidget(QWidget):
    run_status_changed = Signal(bool)
    """ Signal emitted when the run status changes. It returns True when
    the model is running, False otherwise """

    def __init__(self, parent: "MainWindow"):
        """
        Initialises the widget.
        :param parent: The parent widget.
        """
        super().__init__()
        self.app = parent
        self.logger = Logging().logger(self.__class__.__name__)
        self.model_config = parent.model_config
        self.inspector_action = parent.app_actions.get("run-inspector")
        self.inspector_action.triggered.connect(self.open_inspector)
        # noinspection PyTypeChecker
        self.run_to_widget: DateEdit = self.app.findChild(DateEdit, "run_to_date")

        # Worker
        self.worker: PywrWorker | None = None
        self.thread: QThread | None = None
        self.is_running = False
        self.last_results_dir: str | None = None
        self.is_past_run_to_date = False
        self.is_end_date_reached = False

        # Control buttons
        action_obj = QAction(icon=QIcon(":toolbar/run"), text="Run", parent=parent)
        # noinspection PyUnresolvedReferences
        action_obj.triggered.connect(self.full_run)
        action_obj.setToolTip("Run the model until the end date")
        self.run_button = ToolbarSmallButton(action=action_obj, parent=self)

        action_obj = QAction(
            icon=QIcon(":toolbar/run-to"), text="Run to", parent=parent
        )
        # noinspection PyUnresolvedReferences
        action_obj.triggered.connect(self.run_to)
        action_obj.setToolTip("Run the model to the 'Run to' date")
        self.run_to_button = ToolbarSmallButton(action=action_obj, parent=self)

        action_obj = QAction(icon=QIcon(":toolbar/step"), text="Step", parent=parent)
        # noinspection PyUnresolvedReferences
        action_obj.triggered.connect(self.step)
        action_obj.setToolTip("Run the model by one timestep")
        self.step_button = ToolbarSmallButton(action=action_obj, parent=self)

        action_obj = QAction(icon=QIcon(":toolbar/stop"), text="Stop", parent=parent)
        # noinspection PyUnresolvedReferences
        action_obj.triggered.connect(self.stop)
        action_obj.setToolTip("Stop the model run")
        self.stop_button = ToolbarSmallButton(action=action_obj, parent=self)
        self.stop_button.setEnabled(False)

        button_layout = QHBoxLayout()
        button_layout.setContentsMargins(0, 0, 0, 0)
        button_layout.addWidget(self.run_button)
        button_layout.addWidget(self.run_to_button)
        button_layout.addWidget(self.step_button)
        button_layout.addWidget(self.stop_button)

        # Progress
        self.progress_bar = QProgressBar()
        self.progress_bar.setMinimum(0)
        self.progress_bar.setMaximum(100)
        self.progress_bar.setFixedWidth(200)
        self.progress_bar.setSizePolicy(
            QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed
        )
        Theme.bind(self.progress_bar, lambda w: RunWidget.progress_bar_style())
        self.progress_status = QLabel("Ready to run")
        self.progress_status.setMinimumWidth(70)

        progress_layout = QHBoxLayout()
        progress_layout.setContentsMargins(0, 0, 0, 0)
        progress_layout.addWidget(self.progress_bar)
        progress_layout.addWidget(self.progress_status)

        main_layout = QVBoxLayout()
        main_layout.addLayout(button_layout)
        main_layout.addSpacing(50)
        main_layout.addLayout(progress_layout)

        self.setLayout(main_layout)

    @staticmethod
    def progress_bar_style() -> str:
        """
        Returns the progress bar style.
        :return: The style as string.
        """
        return stylesheet_dict_to_str(
            {
                "QProgressBar": {
                    "background": Theme.color("base"),
                    "border": f"1px solid {Color('gray', 400).hex}",
                    "border-radius": "5px",
                    "height": "10px",
                    "text-align": "center",
                    "::chunk": {"background-color": Color("blue", 400).hex},
                }
            }
        )

    def run_worker(self) -> bool | None:
        """
        Starts the worker and thread process.
        :return: Whether the worker was started or None if the worker is already
        running.
        """
        if self.is_running:
            self.logger.debug("Worker is already running")
            return

        if not self.validate_timestepper():
            return False

        if not self.confirm_validation():
            return False

        self.logger.debug("Starting a new worker")
        # noinspection PyUnresolvedReferences
        end_date: datetime = self.app.findChild(DateEdit, "end_date").date().toPython()
        # noinspection PyUnresolvedReferences
        run_to_date: datetime = (
            self.app.findChild(DateEdit, "run_to_date").date().toPython()
        )
        worker = self.model_config.dialect.create_run_worker(
            self, pd.Timestamp(end_date), pd.Timestamp(run_to_date)
        )
        if worker is None:
            return False
        self.worker = worker
        self.thread = QThread(self)
        # the thread is deleted when it has really ended, not when the worker reports
        # it finished: the worker can still be in the thread, and Qt aborts the
        # application if a running thread is deleted
        self.thread.finished.connect(self.thread.deleteLater)
        self.worker.moveToThread(self.thread)

        # noinspection PyUnresolvedReferences
        self.thread.started.connect(self.worker.run)
        self.worker.finished.connect(self.worker_has_finished)

        self.worker.before_step.connect(self.before_step)
        self.worker.step_done.connect(self.step_done)
        self.worker.before_run_to.connect(self.before_run_to)
        self.worker.run_to_done.connect(self.run_to_done)
        self.worker.before_run.connect(self.before_full_run)
        self.worker.run_done.connect(self.full_run_done)

        self.worker.run_to_date_reached.connect(self.run_to_date_reached)
        self.worker.end_date_reached.connect(self.end_date_reached)

        self.worker.progress_update.connect(self.update_progress)
        self.worker.status_update.connect(self.update_status)

        self.worker.model_error.connect(self.on_model_error)
        self.worker.results_saved.connect(self.on_results_saved)
        self.worker.results_error.connect(self.on_results_error)

        self.thread.start()
        self.is_running = True
        self.is_past_run_to_date = False
        self.is_end_date_reached = False

        return True

    def wait_for_thread(self, timeout_ms: int = 10000) -> bool:
        """
        Waits until the worker thread has ended. The window must not be destroyed
        before: Qt aborts the application if a running thread is deleted. The worker
        has to be told to stop first (kill() or shutdown()).
        :param timeout_ms: The longest time to wait, in milliseconds.
        :return: True if there is no running thread any more, False if the thread did
        not end in time.
        """
        try:
            if self.thread is None or not self.thread.isRunning():
                return True
            self.thread.quit()
            return self.thread.wait(timeout_ms)
        except RuntimeError:
            # the thread has ended and Qt has deleted it
            return True

    @Slot()
    def worker_has_finished(self) -> None:
        """
        Slot called when the run is completed (i.e. the thread is killed
        or the run completes when the thread exits normally).
        :return: None
        """
        self.logger.debug("Run done")
        self.is_running = False
        self.run_status_changed.emit(False)

        self.thread.quit()

        self.run_button.setEnabled(True)
        self.run_to_button.setEnabled(True)
        self.step_button.setEnabled(True)
        self.stop_button.setEnabled(False)
        self.inspector_action.setEnabled(False)

    @Slot()
    def before_step(self) -> None:
        """
        Handles the button status when the step button is clicked.
        :return: None
        """
        self.run_button.setEnabled(False)
        self.run_to_button.setEnabled(False)
        self.step_button.setEnabled(False)
        self.stop_button.setEnabled(False)
        self.inspector_action.setEnabled(False)

    @Slot()
    def step_done(self) -> None:
        """
        Handles the button status when the timestep is advanced.
        :return: None
        """
        self.step_button.setEnabled(not self.is_end_date_reached)
        self.run_button.setEnabled(not self.is_end_date_reached)
        self.stop_button.setEnabled(True)
        self.inspector_action.setEnabled(True)
        self.run_status_changed.emit(True)

        # enable run to button only if current timestep is before the run-to date
        self.run_to_button.setDisabled(self.is_past_run_to_date)

    @Slot()
    def before_run_to(self) -> None:
        """
        Handles the button status when the Run to button is clicked.
        :return: None
        """
        self.run_button.setEnabled(False)
        self.run_to_button.setEnabled(False)
        self.step_button.setEnabled(False)
        self.stop_button.setEnabled(False)
        self.inspector_action.setEnabled(False)

    @Slot()
    def run_to_done(self) -> None:
        """
        Handles the button status when the model is run until the Run to date.
        :return: None
        """
        self.step_button.setEnabled(not self.is_end_date_reached)
        self.run_button.setEnabled(not self.is_end_date_reached)
        self.stop_button.setEnabled(True)
        self.run_to_button.setEnabled(False)
        self.inspector_action.setEnabled(True)

        self.run_status_changed.emit(True)

    @Slot()
    def before_full_run(self) -> None:
        """
        Handles the button status when the Run button is clicked.
        :return: None
        """
        self.run_button.setEnabled(False)
        self.run_to_button.setEnabled(False)
        self.step_button.setEnabled(False)
        self.stop_button.setEnabled(False)
        self.inspector_action.setEnabled(False)

    @Slot()
    def full_run_done(self) -> None:
        """
        Handles the button status when the model is run to the end date.
        :return: None
        """
        self.run_button.setEnabled(True)
        self.step_button.setEnabled(True)
        self.stop_button.setEnabled(False)
        self.run_to_button.setEnabled(True)
        self.inspector_action.setEnabled(False)

        self.reset_progress()
        self.app.statusBar().showMessage("Run has ended")

    @Slot()
    def step(self) -> None:
        """
        Increase the timestep.
        :return: None
        """
        if self.run_worker() is False:
            return
        self.worker.step()

    @Slot()
    def run_to(self) -> None:
        """
        Runs the model until the Run to date.
        :return: None
        """
        if self.run_worker() is False:
            return

        self.worker.run_to()

    @Slot()
    def full_run(self) -> None:
        """
        Runs the model to the end date.
        :return: None
        """
        if self.run_worker() is False:
            return

        self.worker.full_run()

    @Slot()
    def stop(self) -> None:
        """
        Kills the thread.
        :return: None
        """
        self.logger.debug("Stopping thread")
        self.reset_progress()
        self.worker.kill()

    def reset_progress(self) -> None:
        """
        Resets the progress bar and status.
        :return: None
        """
        self.progress_bar.reset()
        self.progress_status.setText("Ready to run")

    @Slot(PywrProgress)
    def update_progress(self, progress_data: PywrProgress) -> None:
        """
        Updates the progress bar and label.
        :param progress_data: The progress data from the thread.
        :return: None
        """
        self.progress_bar.setValue(
            progress_data["current_index"] / progress_data["last_index"] * 100
        )
        self.progress_status.setText(
            progress_data["current_timestamp"].strftime("%d/%m/%Y")
        )

    @Slot(str)
    def update_status(self, message: str) -> None:
        """
        Updates the run status.
        :param message: The status description.
        :return: None
        """
        self.progress_status.setText(message)

    @Slot(str)
    def on_results_saved(self, run_dir: str) -> None:
        """
        Tells the user where the results were saved.
        :param run_dir: The folder of the run.
        :return: None
        """
        self.app.statusBar().showMessage(f"Results saved to {run_dir}")
        self.last_results_dir = run_dir

        box = QMessageBox(self.app)
        box.setWindowTitle("Results saved")
        box.setIcon(QMessageBox.Icon.Information)
        box.setText(f"The recorder results were saved to:\n{run_dir}")
        view = box.addButton("View results", QMessageBox.ButtonRole.AcceptRole)
        box.addButton(QMessageBox.StandardButton.Close)
        box.setWindowModality(Qt.WindowModality.NonModal)
        # noinspection PyUnresolvedReferences
        view.clicked.connect(lambda: self.app.open_results_dialog(run_dir))
        box.show()
        self._results_box = box

    @Slot(str)
    def on_results_error(self, exception: str) -> None:
        """
        Shows the error that stopped the results from being saved.
        :param exception: The exception message.
        :return: None
        """
        message = QMessageBox(self.app)
        message.setWindowTitle("Results not saved")
        message.setIcon(QMessageBox.Icon.Warning)
        message.setText("The recorder results could not be saved.")
        message.setDetailedText(exception)
        message.show()
        self._results_box = message

    @Slot(str)
    def on_model_error(self, exception: str) -> None:
        """
        Shows an error dialog with the exception if the model fails to load.
        :param exception: The exception message.
        :return: None
        """
        self.reset_progress()
        self.build_error_dialog(exception).exec()

    def build_error_dialog(self, exception: str) -> QDialog:
        """
        Builds the dialog with the error of the run.
        :param exception: The exception message.
        :return: The dialog.
        """
        # a resizable dialog is used instead of a QMessageBox, which cannot be resized
        dialog = QDialog(self.app)
        dialog.setWindowTitle("Model error")
        dialog.setSizeGripEnabled(True)
        dialog.resize(900, 600)

        label = QLabel(
            "An exception occurred while running the pywr model. "
            + "The complete stack trace has been reported below."
        )
        label.setWordWrap(True)

        trace = QPlainTextEdit(exception)
        trace.setReadOnly(True)
        trace.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        font = trace.font()
        font.setFamily("monospace")
        font.setStyleHint(font.StyleHint.Monospace)
        trace.setFont(font)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok)
        buttons.accepted.connect(dialog.accept)

        layout = QVBoxLayout(dialog)
        layout.addWidget(label)
        layout.addWidget(trace, 1)

        # guidance for the frequent causes, and the components the error names
        hints = error_hints(exception, self.app.model_config.dialect.key)
        if hints:
            hint_label = QLabel("\n".join(hints))
            hint_label.setWordWrap(True)
            layout.addWidget(hint_label)
        model_config = self.app.model_config
        components = find_components(exception, model_components(model_config))
        named_nodes = [name for kind, name in components if kind == "node"]
        local = find_local_parameters(
            exception, local_parameters(model_config), named_nodes
        )
        virtual = find_components(
            exception, [("virtual node", n) for n in virtual_nodes(model_config)]
        )
        if components or local:
            links = QHBoxLayout()
            links.addWidget(QLabel("Go to:"))
            for kind, name in components:
                button = QPushButton(f"{name} ({kind})")
                button.setToolTip(f"Show the {kind} {name} in the editor")
                # noinspection PyUnresolvedReferences
                button.clicked.connect(
                    lambda _checked=False, k=kind, n=name: (
                        dialog.accept(),
                        self.app.show_component(k, n),
                    )
                )
                links.addWidget(button)
            for node, name in local:
                button = QPushButton(f"{name} (local parameter of {node})")
                button.setToolTip(f"Show the local parameters of the node {node}")
                # noinspection PyUnresolvedReferences
                button.clicked.connect(
                    lambda _checked=False, n=node: (
                        dialog.accept(),
                        self.app.show_local_parameters(n),
                    )
                )
                links.addWidget(button)
            links.addStretch(1)
            layout.addLayout(links)
        if virtual:
            names = ", ".join(name for _, name in virtual)
            note = QLabel(f"Also named, not shown on the schematic: {names} (virtual)")
            note.setWordWrap(True)
            layout.addWidget(note)
        layout.addWidget(buttons)
        return dialog

    @Slot()
    def run_to_date_reached(self) -> None:
        """
        Updates the button status and the flag when the run-to date is reached. The
        model is paused.
        :return: None
        """
        self.logger.debug("Run-to date is reached")
        self.run_to_button.setEnabled(False)

        self.is_past_run_to_date = True

    @Slot()
    def end_date_reached(self) -> None:
        """
        Updates the button status and the flag when the end date is reached. The model
        is paused.
        :return: None
        """
        self.logger.debug("End date is reached")
        self.run_button.setEnabled(False)
        self.run_to_button.setEnabled(False)
        self.step_button.setEnabled(False)

        self.is_end_date_reached = True

    @Slot()
    def open_inspector(self) -> None:
        """
        Opens the run inspector dialog.
        :return: None
        """
        dialog = InspectorDialog(
            model_config=self.model_config, pywr_model=self.worker.pywr_model
        )
        dialog.show()

    def confirm_validation(self) -> bool:
        """
        Checks the model before it is run. Only the editor checks run here, as the
        schema validation is slow on large models and does not tell if pywr can load
        the model. Warnings do not stop the run. The errors are references to missing
        components, which pywr fails to load.
        :return: Whether the run can start.
        """
        errors = [
            d
            for d in self.model_config.dialect.validate_model(
                self.model_config, include_orphans=False
            )
            if d.severity == "error"
        ]
        if not errors:
            return True

        self.logger.debug(f"Validation found {len(errors)} error(s)")
        box = QMessageBox(self.app)
        box.setWindowTitle("Model validation")
        box.setIcon(QMessageBox.Icon.Warning)
        box.setText(f"The model cannot be run because it has {len(errors)} error(s).")
        shown = "\n".join(f"- {d.message}" for d in errors[:5])
        more = f"\n... and {len(errors) - 5} more" if len(errors) > 5 else ""
        box.setInformativeText(shown + more)
        show = box.addButton("Show problems", QMessageBox.ButtonRole.AcceptRole)
        box.addButton(QMessageBox.StandardButton.Cancel)
        box.setDefaultButton(show)
        box.exec()

        if box.clickedButton() is show:
            self.app.open_validation_dialog()
        return False

    def validate_timestepper(self) -> bool:
        """
        Checks that the timestep dates are properly configured and valid.
        :return: True if the timestepper dates are valid, False otherwise.
        # noinspection PyUnresolvedReferences
        """
        # noinspection PyUnresolvedReferences
        start_date: datetime = (
            self.app.findChild(DateEdit, "start_date").date().toPython()
        )
        # noinspection PyUnresolvedReferences
        end_date: datetime = self.app.findChild(DateEdit, "end_date").date().toPython()
        # noinspection PyUnresolvedReferences
        run_to_date: datetime = (
            self.app.findChild(DateEdit, "run_to_date").date().toPython()
        )

        title = "Cannot run the model"
        suffix_msg = "Please make sure that the date fields are properly configured"
        date_fmt = "%d/%m/%Y"

        # the toolbar only shows the dates of a model that has a time of day: check
        # the start and the end of the model, not the dates, which can be the same
        # (a model of hours in one day). Run-to is a date, which can be any day of
        # the run, including the first and the last
        time = self.model_config.timestepper
        dialect = self.model_config.dialect
        bounds = None if dialect.simple_time(time) else dialect.time_bounds(time)
        if bounds is not None:
            start, end = bounds
            time_fmt = "%d/%m/%Y %H:%M"
            if start >= end:
                self.app.on_error_message(
                    f"The start ({start.strftime(time_fmt)}) must be earlier than the "
                    + f"end ({end.strftime(time_fmt)}) of the model. "
                    + "Change them with the Time button of the Model tab.",
                    False,
                    title,
                )
                return False
            if not start.date() <= run_to_date <= end.date():
                self.app.on_error_message(
                    f"The run-to date ({run_to_date.strftime(date_fmt)}) must be "
                    + f"between the start ({start.strftime(date_fmt)}) and the end "
                    + f"({end.strftime(date_fmt)}) of the model. "
                    + suffix_msg,
                    False,
                    title,
                )
                return False
            return True

        if start_date >= end_date:
            self.app.on_error_message(
                f"The start date ({start_date.strftime(date_fmt)}) must be smaller "
                + f"than the end date ({end_date.strftime(date_fmt)}). "
                + suffix_msg,
                False,
                title,
            )
            return False
        if start_date >= run_to_date:
            self.app.on_error_message(
                f"The start date ({start_date.strftime(date_fmt)}) must be smaller "
                + f"than the run-to date ({run_to_date.strftime(date_fmt)}). "
                + suffix_msg,
                False,
                title,
            )
            return False

        if run_to_date > end_date:
            self.app.on_error_message(
                f"The run-to date ({run_to_date.strftime(date_fmt)}) must be "
                + f"smaller than the end date ({end_date.strftime(date_fmt)}). "
                + suffix_msg,
                False,
                title,
            )
            return False

        return True
