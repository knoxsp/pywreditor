from PySide6.QtCore import Qt
from PySide6.QtGui import QAccessible, QAccessibleEvent
from PySide6.QtWidgets import (
    QAbstractItemView,
    QAbstractSpinBox,
    QComboBox,
    QLineEdit,
    QWidget,
)

from pywr_editor.widgets.toggle_switch_widget import ToggleSwitchWidget


def is_inner_widget(widget: QWidget) -> bool:
    """
    Checks if a widget is a part of another widget, and is named by it: the line edit
    of a spin box or of an editable combo box, and the pop-up list of a combo box.
    :param widget: The widget to check.
    :return: True if the widget is named by its owner.
    """
    owner = widget.parentWidget()
    if isinstance(widget, QLineEdit) and isinstance(
        owner, (QComboBox, QAbstractSpinBox)
    ):
        return True
    if isinstance(widget, QAbstractItemView):
        # the pop-up list is in a container whose parent is the combo box
        while owner is not None:
            if isinstance(owner, QComboBox):
                return True
            owner = owner.parentWidget()
    return False


def focusable_widgets(root: QWidget) -> list[QWidget]:
    """
    Returns the widgets inside root that take the keyboard focus, except the ones that
    are a part of another widget (see is_inner_widget()).
    :param root: The widget to search.
    :return: The widgets, in creation order.
    """
    return [
        widget
        for widget in root.findChildren(QWidget)
        if widget.focusPolicy() != Qt.FocusPolicy.NoFocus
        and not is_inner_widget(widget)
    ]


def effective_name(widget: QWidget) -> str:
    """
    Returns the name assistive technology reads for a widget: its accessible name or,
    when Qt derives it, the text of a button or the label set as its buddy.
    :param widget: The widget.
    :return: The name, an empty string if the widget has none.
    """
    if isinstance(widget, ToggleSwitchWidget):
        # its text is the state ("Yes" or "No"), not the name of the field
        return widget.accessibleName()
    interface = QAccessible.queryAccessibleInterface(widget)
    if interface is None:
        return widget.accessibleName()
    return interface.text(QAccessible.Text.Name).strip()


def part_name(widget: QWidget) -> str:
    """
    Returns a word that tells a widget apart from the others of the same field. This is
    the placeholder text, the tooltip, the object name or the kind of widget.
    :param widget: The widget.
    :return: The name of the part.
    """
    placeholder = getattr(widget, "placeholderText", None)
    if callable(placeholder) and placeholder():
        return placeholder()
    if widget.toolTip():
        return widget.toolTip()
    if widget.objectName() and not widget.objectName().startswith("qt_"):
        return widget.objectName().replace("_", " ")
    if isinstance(widget, QComboBox):
        return "choice"
    if isinstance(widget, QLineEdit):
        return "text"
    return type(widget).__name__.removeprefix("Q").lower()


def name_widgets(root: QWidget, label: str, description: str | None = None) -> None:
    """
    Gives an accessible name to the focusable widgets inside root that have none, so
    that a screen reader announces the field they belong to. The only widget of a field
    takes the field label; if there are several, each is named after the label and a word
    that tells them apart. Names that are already set are kept.
    :param root: The widget of the form field.
    :param label: The field label.
    :param description: The accessible description, for example the help text.
    :return: None
    """
    if not root.accessibleName():
        root.setAccessibleName(label)
    if description and not root.accessibleDescription():
        root.setAccessibleDescription(description)

    unnamed = [w for w in focusable_widgets(root) if not effective_name(w)]
    used = {effective_name(w) for w in focusable_widgets(root) if effective_name(w)}
    for widget in unnamed:
        name = label if len(unnamed) == 1 and label not in used else None
        if name is None:
            name = f"{label}, {part_name(widget)}"
            position = 2
            base = name
            while name in used:
                name = f"{base} {position}"
                position += 1
        used.add(name)
        widget.setAccessibleName(name)
        if description and not widget.accessibleDescription():
            widget.setAccessibleDescription(description)

    # the inner line edit of a combo box or spin box has the name of its owner
    for owner in root.findChildren(QWidget):
        if isinstance(owner, (QComboBox, QAbstractSpinBox)) and owner.accessibleName():
            inner = owner.lineEdit()
            if inner is not None and not inner.accessibleName():
                inner.setAccessibleName(owner.accessibleName())


def announce(widget: QWidget) -> None:
    """
    Tells assistive technology that an alert (a validation error) was shown.
    :param widget: The widget showing the alert.
    :return: None
    """
    if QAccessible.isActive():
        QAccessible.updateAccessibility(
            QAccessibleEvent(widget, QAccessible.Event.Alert)
        )
