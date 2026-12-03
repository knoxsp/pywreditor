from typing import TYPE_CHECKING

from PySide6.QtCore import Qt, Signal, Slot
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

from pywr_editor.model.dependencies import Component, dependencies

if TYPE_CHECKING:
    from pywr_editor import MainWindow
    from pywr_editor.model import ModelConfig

"""
 Dialog listing the components a component refers to and the components that refer to
 it. A double click on a component shows it in the editor.
"""


class DependenciesDialog(QDialog):
    component_requested = Signal(str, str)
    """ Signal emitted with the kind and name of the component to show """

    def __init__(
        self,
        model_config: "ModelConfig",
        kind: str,
        name: str,
        parent: "MainWindow | QWidget | None" = None,
    ):
        """
        Initialises the dialog.
        :param model_config: The model configuration.
        :param kind: The kind of the component.
        :param name: The name of the component.
        :param parent: The parent, usually the main window.
        """
        super().__init__(parent)
        self.model_config = model_config
        self.kind = kind
        self.name = name
        self.setWindowTitle(f'Dependencies of {kind} "{name}"')
        self.setMinimumSize(560, 360)

        found = dependencies(model_config, kind, name)
        self.uses_list = self._list(found.uses)
        self.used_by_list = self._list(found.used_by)
        self.summary = QLabel(
            f'The {kind} "{name}" is not used by any component.'
            if found.is_unused
            else f'The {kind} "{name}" is used by {len(found.used_by)} component(s).'
        )
        self.summary.setWordWrap(True)

        columns = QHBoxLayout()
        columns.addLayout(
            self._column("Uses", "It does not use any component.", self.uses_list)
        )
        columns.addLayout(
            self._column("Used by", "No component uses it.", self.used_by_list)
        )
        close = QPushButton("Close")
        # noinspection PyUnresolvedReferences
        close.clicked.connect(self.close)
        buttons = QHBoxLayout()
        buttons.addStretch()
        buttons.addWidget(close)

        layout = QVBoxLayout(self)
        layout.addWidget(self.summary)
        layout.addLayout(columns, 1)
        layout.addWidget(
            QLabel("Double-click a component to go to it."),
            0,
            Qt.AlignmentFlag.AlignLeft,
        )
        layout.addLayout(buttons)
        # noinspection PyUnresolvedReferences
        self.component_requested.connect(self._show_component)

    def _list(self, components: list[Component]) -> QListWidget:
        widget = QListWidget()
        for kind, name in components:
            item = QListWidgetItem(f"{name} ({kind})")
            item.setData(Qt.ItemDataRole.UserRole, (kind, name))
            widget.addItem(item)
        # noinspection PyUnresolvedReferences
        widget.itemActivated.connect(self.on_item_activated)
        # noinspection PyUnresolvedReferences
        widget.itemDoubleClicked.connect(self.on_item_activated)
        return widget

    @staticmethod
    def _column(title: str, empty: str, widget: QListWidget) -> QVBoxLayout:
        column = QVBoxLayout()
        column.addWidget(QLabel(f"<b>{title}</b>"))
        column.addWidget(widget, 1)
        if widget.count() == 0:
            note = QLabel(empty)
            note.setEnabled(False)
            column.addWidget(note)
        return column

    @Slot(QListWidgetItem)
    def on_item_activated(self, item: QListWidgetItem) -> None:
        """Asks to show the component of an item."""
        component = item.data(Qt.ItemDataRole.UserRole)
        if component:
            # noinspection PyUnresolvedReferences
            self.component_requested.emit(*component)

    @Slot(str, str)
    def _show_component(self, kind: str, name: str) -> None:
        app = self.parent()
        if app is not None and hasattr(app, "show_component"):
            app.show_component(kind, name)
