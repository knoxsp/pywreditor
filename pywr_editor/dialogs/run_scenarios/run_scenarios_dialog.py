from typing import TYPE_CHECKING

from PySide6.QtCore import Qt, Slot
from PySide6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from pywr_editor.model.scenario_selection import (
    ScenarioInfo,
    available_scenarios,
    count_combinations,
    load_selection,
    prune,
)
from pywr_editor.widgets import PushIconButton

if TYPE_CHECKING:
    from pywr_editor import MainWindow

"""
 The dialog to choose the scenarios the next runs use, without changing the model file
 (see model/scenario_selection.py). The choice is kept in the settings of the model.
"""


class RunScenariosDialog(QDialog):
    def __init__(self, app: "MainWindow", parent: QWidget | None = None):
        """
        Initialises the dialog.
        :param app: The main window.
        :param parent: The parent widget. Defaults to the main window.
        """
        super().__init__(parent or app)
        self.app = app
        self.model_config = app.model_config
        self.settings = app.editor_settings
        self.available: list[ScenarioInfo] = available_scenarios(self.model_config)
        self.setWindowTitle("Scenarios of the run")
        self.setMinimumSize(520, 460)

        saved = prune(load_selection(self.settings.run_scenarios), self.available)
        intro = QLabel(
            "Tick the scenarios the next runs use. This does not change the model "
            "file. Scenarios of the model that are not ticked are not run, and the "
            "run records the scenarios it used."
        )
        intro.setWordWrap(True)

        self.lists: dict[str, QListWidget] = {}
        layout = QVBoxLayout(self)
        layout.addWidget(intro)
        for info in self.available:
            title = QLabel(f"{info.name} ({len(info.indices)} scenarios)")
            title.setObjectName(f"title_{info.name}")
            chosen = saved.get(info.name, info.indices)
            widget = QListWidget()
            widget.setObjectName(f"list_{info.name}")
            for index in info.indices:
                item = QListWidgetItem(
                    f"{index}: {info.labels[index]}"
                    if index in info.labels
                    else str(index)
                )
                item.setData(Qt.ItemDataRole.UserRole, index)
                item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
                item.setCheckState(
                    Qt.CheckState.Checked
                    if index in chosen
                    else Qt.CheckState.Unchecked
                )
                widget.addItem(item)
            widget.itemChanged.connect(self.on_changed)
            self.lists[info.name] = widget
            all_button = QPushButton("All")
            none_button = QPushButton("None")
            all_button.clicked.connect(
                lambda _=False, n=info.name: self.set_all(n, True)
            )
            none_button.clicked.connect(
                lambda _=False, n=info.name: self.set_all(n, False)
            )
            row = QHBoxLayout()
            row.addWidget(title, 1)
            row.addWidget(all_button)
            row.addWidget(none_button)
            layout.addLayout(row)
            layout.addWidget(widget, 1)
        if not self.available:
            layout.addWidget(QLabel("The model has no scenarios to choose from."))

        self.summary = QLabel()
        self.summary.setObjectName("summary")
        self.summary.setWordWrap(True)
        self.message = QLabel()
        self.message.setObjectName("message")
        self.message.setWordWrap(True)
        self.message.setStyleSheet("color: #d13438")
        layout.addWidget(self.summary)
        layout.addWidget(self.message)

        self.reset_button = PushIconButton(icon="msc.refresh", label="Use all")
        self.reset_button.setObjectName("reset_button")
        self.save_button = PushIconButton(icon="msc.save", label="Save", accent=True)
        self.save_button.setObjectName("save_button")
        cancel = PushIconButton(icon="msc.close", label="Cancel")
        self.reset_button.clicked.connect(self.on_reset)
        self.save_button.clicked.connect(self.on_save)
        cancel.clicked.connect(self.close)
        buttons = QHBoxLayout()
        buttons.addWidget(self.reset_button)
        buttons.addStretch()
        buttons.addWidget(self.save_button)
        buttons.addWidget(cancel)
        layout.addLayout(buttons)
        self.update_summary()

    def chosen(self) -> dict[str, list[int]]:
        """The indexes that are ticked, for each scenario."""
        found = {}
        for name, widget in self.lists.items():
            found[name] = [
                widget.item(row).data(Qt.ItemDataRole.UserRole)
                for row in range(widget.count())
                if widget.item(row).checkState() == Qt.CheckState.Checked
            ]
        return found

    def selection(self) -> dict[str, list[int]]:
        """The choice that restricts the run: only the scenarios that are not all
        ticked."""
        return prune(self.chosen(), self.available)

    def empty_scenarios(self) -> list[str]:
        """The scenarios that have none ticked."""
        return [name for name, indices in self.chosen().items() if not indices]

    @Slot()
    def on_changed(self, *_) -> None:
        self.update_summary()

    def set_all(self, name: str, checked: bool) -> None:
        state = Qt.CheckState.Checked if checked else Qt.CheckState.Unchecked
        widget = self.lists[name]
        widget.blockSignals(True)
        for row in range(widget.count()):
            widget.item(row).setCheckState(state)
        widget.blockSignals(False)
        self.update_summary()

    @Slot()
    def on_reset(self) -> None:
        for name in self.lists:
            self.set_all(name, True)

    def update_summary(self) -> None:
        empty = self.empty_scenarios()
        self.save_button.setEnabled(not empty)
        if empty:
            self.message.setText(
                "Tick at least one scenario of " + ", ".join(f'"{n}"' for n in empty)
            )
            self.summary.setText("")
            return
        self.message.setText("")
        count = count_combinations(self.model_config, self.selection())
        self.summary.setText(
            f"{count} combination{'s' if count != 1 else ''} of scenarios will run."
        )

    @Slot()
    def on_save(self) -> None:
        if self.empty_scenarios():
            return
        self.settings.save_run_scenarios(self.selection())
        self.app.update_run_scenarios_action()
        self.close()
