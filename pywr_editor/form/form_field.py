from typing import TYPE_CHECKING, Any, Type

import shiboken6
from PySide6.QtCore import QEvent, QObject, Qt, QTimer
from PySide6.QtWidgets import QLabel, QVBoxLayout, QWidget

from pywr_editor.form.widgets.text_widget import TextWidget
from pywr_editor.style import Color, Theme
from pywr_editor.utils import Logging

from .accessibility import announce, name_widgets
from .form_widget import FormWidget

if TYPE_CHECKING:
    from pywr_editor.form import Form


class FormField(QWidget):
    def __init__(
        self,
        form: "Form",
        name: str,
        label: str,
        field_type: Type[FormWidget] = TextWidget,
        field_args: dict[str, Any] = None,
        value: Any | None = None,
        default_value=None,
        help_text: str | None = None,
    ):
        """
        Initialises a form field.
        :param form: The form instance.
        :param name: The field name.
        :param label: The field label.
        :param value: The field value. Default to TextWidget.
        :param help_text: The help text to add below the field. Default to None.
        :param field_type: A FormCustomWidget type. Default to TextWidget.
        :param field_args: Additional arguments to pass to custom widgets as dictionary.
        Optional.
        """
        super().__init__()
        self.name = name
        self.label = label
        self.form = form
        self.field_type = field_type
        self.default_value = default_value
        self.field_args = field_args

        if field_type is None:
            self.field_type = TextWidget
        if field_args is None:
            self.field_args = {}

        self.logger = Logging().logger(self.__class__.__name__)
        if isinstance(self.field_type, str):
            log_type = self.field_type
        else:
            log_type = self.field_type.__name__
        self.logger.debug(f"Loading field {log_type}({name})")

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 2, 0, 0)
        layout.setSpacing(3)
        self.setObjectName(name)

        # message and help text (set before the widget, which can show a message)
        self.help_text = None
        self.message = QLabel()
        self.message.setWordWrap(True)
        self.message.base_style = "font-size:12px;"
        self.message.message_color = None
        Theme.bind(self.message, self.get_message_style)
        self.message.hide()

        # field
        self.widget = self.field_type(
            name=name, value=value, parent=self, **self.field_args
        )
        # store the default value in the form
        self.form.defaults[name] = self.widget.get_default_value()

        # set properties
        if default_value is None:
            # prioritise value in dict than custom widget
            default_value = self.widget.get_default_value()
        # noinspection PyTypeChecker
        self.widget.setProperty("default_value", default_value)
        self.widget.setObjectName(name)

        # help text
        if help_text is not None:
            self.help_text = QLabel(help_text)
            self.help_text.setWordWrap(True)
            Theme.bind(
                self.help_text,
                lambda w: f"font-size:12px;color: {Color('gray', 500).hex}",
            )

        # accessible names for assistive technology; the widgets that are created
        # after the field is rendered are named when the field is shown
        self.setAccessibleName(label)
        self.name_widgets()
        self.naming_scheduled = False
        self.widget.installEventFilter(self)

        # populate the layout
        layout.addWidget(self.widget)
        layout.setAlignment(self.widget, Qt.AlignTop)
        layout.addWidget(self.message)

        if self.help_text is not None:
            layout.addWidget(self.help_text)

    def name_widgets(self) -> None:
        """
        Gives an accessible name and description to the widgets of the field. The
        description is the help text and the message currently shown, if any.
        :return: None
        """
        parts = []
        if self.help_text is not None:
            parts.append(self.help_text.text())
        if self.message.text():
            parts.append(self.message.accessibleName())
        name_widgets(self.widget, self.label, " ".join(parts) or None)

    def showEvent(self, event) -> None:
        self.name_widgets()
        super().showEvent(event)

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        """
        Names the widgets that the custom widget adds after the field is created (for
        example when it rebuilds its widgets after another field changes). The naming
        runs once its children are complete.
        """
        if (
            watched is self.widget
            and event.type() == QEvent.Type.ChildAdded
            and not self.naming_scheduled
        ):
            self.naming_scheduled = True
            QTimer.singleShot(0, self.run_scheduled_naming)
        return False

    def run_scheduled_naming(self) -> None:
        self.naming_scheduled = False
        # the field can be deleted before the timer fires
        if all(
            shiboken6.isValid(obj)
            for obj in (self, self.widget, self.message, self.help_text or self)
        ):
            self.name_widgets()

    @staticmethod
    def get_message_style(message: QLabel) -> str:
        """
        Returns the stylesheet of the message label. The colour depends on the type of
        message currently displayed.
        :param message: The message label.
        :return: The stylesheet.
        """
        style = message.base_style
        if message.message_color is not None:
            # Color is resolved at creation, so create it again for the active theme
            color = Color(message.message_color.name, message.message_color.shade)
            style += f"; color: {color.hex};"
        return style

    def clear_message(self, message_type: str | None = None) -> None:
        """
        Clears any error or warning messages set on the form field.
        :param message_type: Clear the message only if of the given type.
        :return: None
        """
        self.logger.debug(
            f"Clearing message for {self.name}; filtering type {message_type}"
        )
        # noinspection PyTypeChecker
        if (
            message_type is None
            or self.message.property("message_type") == message_type
        ):
            self.message.setText("")
            self.message.hide()
            self.describe_message(None)

    def _set_message(
        self, message: str | None, color: Color, message_type: str
    ) -> None:
        """
        Displays a warning message underneath the field and help text.
        :param message: The message to display.
        :param color: The message color to use for the text and icon.
        :param message_type: A string indicating the type of message.
        :return: None
        """
        if message == "" or message is None:
            return
        self.message.setText(message)
        # noinspection PyTypeChecker
        self.message.setProperty("message_type", message_type)
        self.message.message_color = color
        Theme.bind(self.message, self.get_message_style)
        # if a message is set before the field is assigned to a parent,
        # do not show the message otherwise a floating window will apper
        # temporarily
        if self.parent():
            self.message.show()
        self.describe_message(message_type, message)
        if message_type == "error":
            announce(self.message)

    def describe_message(
        self, message_type: str | None, message: str | None = None
    ) -> None:
        """
        Exposes the message to assistive technology: the message label is named after
        its type, and the message is added to the description of the field widgets.
        :param message_type: The type of message ("error" or "warning"), or None to
        remove the message.
        :param message: The message.
        :return: None
        """
        if message_type is None:
            self.message.setAccessibleName("")
        else:
            self.message.setAccessibleName(f"{message_type.capitalize()}: {message}")
        description = [self.message.accessibleName()] if message_type else []
        if self.help_text is not None:
            description.insert(0, self.help_text.text())
        text = " ".join(description)
        if not hasattr(self, "widget"):
            # a message set while the widget is created: it is described later
            return
        self.widget.setAccessibleDescription(text)
        for child in self.widget.findChildren(QWidget):
            if child.accessibleName():
                child.setAccessibleDescription(text)

    def set_warning(self, message: str) -> None:
        """
        Displays a warning message underneath the field and help text.
        :param message: The message to display.
        :return: None
        """
        self.logger.debug(f"WARNING for {self.name}: {message}")
        self._set_message(message, Color("amber", 600), "warning")

    def set_error(self, message: str) -> None:
        """
        Displays am error message underneath the field and help text.
        :param message: The message to display.
        :return: None
        """
        self.logger.debug(f"ERROR for {self.name}: {message}")
        self._set_message(message, Color("red", 700), "error")

    def value(self) -> Any:
        """
        Returns the field value. Widgets must implement the get_value() method.
        :return: The value.
        """
        return self.widget.get_value()
