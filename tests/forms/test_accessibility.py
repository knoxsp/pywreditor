import json
import shutil

import pytest
from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QLineEdit,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from pywr_editor.dialogs import NodeDialog, ParametersDialog, RecordersDialog
from pywr_editor.dialogs.next_components.components_dialog import (
    NextMetricSetsDialog,
    NextOutputsDialog,
    NextParametersDialog,
    NextTablesDialog,
    NextTimeSeriesDialog,
)
from pywr_editor.dialogs.next_domain.scenarios_dialog import NextScenariosDialog
from pywr_editor.dialogs.next_domain.time_dialog import NextTimeDialog
from pywr_editor.dialogs.node.next_node_dialog import NextNodeDialog
from pywr_editor.dialects.next.schema import bundled_schema
from pywr_editor.form import BooleanWidget, FieldConfig, Form
from pywr_editor.form.accessibility import effective_name, focusable_widgets
from pywr_editor.model import ModelConfig
from pywr_editor.style import AppStylesheet, Color, Theme
from pywr_editor.style.color import contrast_ratio
from pywr_editor.widgets import ComboBox, PushIconButton, SpinBox
from pywr_editor.widgets.toggle_switch_widget import ToggleSwitchWidget
from tests.utils import model_path, resolve_model_path

NEXT_MODELS = model_path() / "pywr_next"
FOCUS_CONTRAST = 3
""" The minimum contrast of a focus indicator (WCAG 1.4.11, non-text contrast) """


@pytest.fixture(autouse=True)
def no_modal_boxes(monkeypatch):
    # a form that does not validate shows a modal message box
    monkeypatch.setattr(
        "pywr_editor.form.form.QMessageBox.critical", staticmethod(lambda *args: None)
    )
    monkeypatch.setattr(
        "pywr_editor.dialogs.next_components.components_dialog.QMessageBox.question",
        staticmethod(lambda *args: QMessageBox.StandardButton.Yes),
    )


def unnamed(root: QWidget) -> list[str]:
    """
    Lists the widgets that take the focus and have no accessible name.
    :param root: The widget to check. Pending events are processed first because
    the widgets that a field creates later are named when the event loop runs.
    :return: A description of each widget, empty if all are named.
    """
    QApplication.processEvents()
    return [
        f"{type(widget).__name__}({widget.objectName()!r})"
        for widget in focusable_widgets(root)
        if not effective_name(widget)
    ]


@pytest.fixture
def next_model(tmp_path) -> ModelConfig:
    model_file = tmp_path / "model.json"
    shutil.copy(NEXT_MODELS / "time-series.json", model_file)
    return ModelConfig(str(model_file))


def one_node_of_each_type() -> list:
    """
    Returns the first node of each type found in the pywr-next test models.
    """
    nodes = {}
    for file in sorted(NEXT_MODELS.glob("*.json")):
        network = json.loads(file.read_text()).get("network")
        if not isinstance(network, dict):
            continue
        for node in network["nodes"]:
            nodes.setdefault(node["type"], (file, node["meta"]["name"]))
    return [pytest.param(*value, id=key) for key, value in sorted(nodes.items())]


class TestFieldsAreNamed:
    def test_the_check_reports_a_widget_without_a_name(self, qtbot):
        """
        A test that detects the missing names must fail when a widget has none.
        """
        parent = QWidget()
        qtbot.addWidget(parent)
        layout = QVBoxLayout(parent)
        named = QLineEdit()
        named.setAccessibleName("Name")
        layout.addWidget(named)
        layout.addWidget(QLineEdit())
        layout.addWidget(QPlainTextEdit())
        layout.addWidget(QPushButton("Save"))
        layout.addWidget(QPushButton())
        assert unnamed(parent) == [
            "QLineEdit('')",
            "QPlainTextEdit('')",
            "QPushButton('')",
        ]

    def test_a_field_takes_the_name_of_its_label(self, qtbot):
        form = Form(
            {
                "Section": [
                    FieldConfig(name="fruit", label="Fruit", value="Apple"),
                    FieldConfig(
                        name="note", label="Note", value="", help_text="Free text"
                    ),
                ]
            }
        )
        qtbot.addWidget(form)
        form.load_fields()
        assert unnamed(form) == []

        field = form.find_field("fruit")
        line_edit = field.widget.findChild(QLineEdit)
        assert effective_name(line_edit) == "Fruit"
        assert form.find_field("note").widget.accessibleDescription() == "Free text"

    def test_widgets_added_after_the_field_is_created_are_named(self, qtbot):
        form = Form({"Section": [FieldConfig(name="fruit", label="Fruit", value="x")]})
        qtbot.addWidget(form)
        form.load_fields()
        field = form.find_field("fruit")

        extra = QLineEdit(field.widget)
        extra.setPlaceholderText("Second value")
        extra.show()
        qtbot.waitUntil(lambda: effective_name(extra) != "")
        assert effective_name(extra) == "Fruit, Second value"
        assert unnamed(form) == []

    def test_several_widgets_of_a_field_have_different_names(self, qtbot):
        form = Form({"Section": [FieldConfig(name="fruit", label="Fruit", value="x")]})
        qtbot.addWidget(form)
        form.load_fields()
        field = form.find_field("fruit")
        for _ in range(3):
            QLineEdit(field.widget)
        field.name_widgets()
        names = [effective_name(w) for w in focusable_widgets(field.widget)]
        assert len(names) == 4
        assert len(set(names)) == 4

    def test_toggle_switch_is_named_after_the_field(self, qtbot):
        """The text of a toggle switch is "Yes" or "No", which is not a name."""
        form = Form(
            {
                "Section": [
                    FieldConfig(
                        name="flag",
                        label="Is objective",
                        value=True,
                        field_type=BooleanWidget,
                    )
                ]
            }
        )
        qtbot.addWidget(form)
        form.load_fields()
        toggle = form.find_field("flag").widget.findChild(ToggleSwitchWidget)
        assert toggle.text() in ("Yes", "No")
        assert effective_name(toggle) == "Is objective"


class TestErrorsAreExposed:
    @pytest.fixture
    def field(self, qtbot):
        form = Form(
            {
                "Section": [
                    FieldConfig(
                        name="fruit", label="Fruit", value="x", help_text="Pick one"
                    )
                ]
            }
        )
        qtbot.addWidget(form)
        form.load_fields()
        return form.find_field("fruit")

    def test_error_is_in_the_name_of_the_message_and_description(self, field):
        field.set_error("The name is required")
        assert field.message.accessibleName() == "Error: The name is required"
        description = field.widget.accessibleDescription()
        assert "Pick one" in description
        assert "Error: The name is required" in description
        inner = field.widget.findChild(QLineEdit)
        assert "Error: The name is required" in inner.accessibleDescription()

    def test_warning_is_labelled_as_a_warning(self, field):
        field.set_warning("Looks odd")
        assert field.message.accessibleName() == "Warning: Looks odd"

    def test_clearing_removes_the_message_from_the_description(self, field):
        field.set_error("The name is required")
        field.clear_message()
        assert field.message.accessibleName() == ""
        assert field.widget.accessibleDescription() == "Pick one"

    def test_a_failed_validation_exposes_the_error(self, qtbot):
        form = Form(
            {
                "Section": [
                    FieldConfig(
                        name="fruit", label="Fruit", value="", allow_empty=False
                    )
                ]
            }
        )
        qtbot.addWidget(form)
        form.load_fields()
        assert form.validate() is False
        field = form.find_field("fruit")
        assert field.message.accessibleName().startswith("Error: ")
        assert field.message.accessibleName() in field.widget.accessibleDescription()


class TestNextDialects:
    @pytest.mark.parametrize(
        "parameter_type",
        bundled_schema().types("Parameter"),
    )
    def test_parameter_forms(self, qtbot, next_model, parameter_type):
        dialog = NextParametersDialog(model=next_model)
        qtbot.addWidget(dialog)
        name = f"new {parameter_type}"
        component = dialog.new_component(parameter_type, name)
        next_model.parameters.add(component)
        dialog.reload_list(name)
        dialog.show_component(name)
        assert dialog.form is not None
        assert unnamed(dialog) == []

    @pytest.mark.parametrize(
        "dialog_class",
        [
            NextParametersDialog,
            NextTablesDialog,
            NextTimeSeriesDialog,
            NextMetricSetsDialog,
            NextOutputsDialog,
        ],
    )
    def test_component_dialogs(self, qtbot, dialog_class):
        for file in ("time-series.json", "reservoir_with_evaporation1.json"):
            model = ModelConfig(str(NEXT_MODELS / file))
            dialog = dialog_class(model=model)
            qtbot.addWidget(dialog)
            for name in dialog.components.names:
                dialog.show_component(name)
                assert unnamed(dialog) == [], f"{file}:{name}"
            if not dialog.components.names:
                assert unnamed(dialog) == []

    def test_python_parameter_panel(self, qtbot, tmp_path):
        model_file = tmp_path / "model.json"
        shutil.copy(NEXT_MODELS / "python-parameter1.json", model_file)
        model = ModelConfig(str(model_file))
        dialog = NextParametersDialog(model=model)
        qtbot.addWidget(dialog)
        dialog.show_component("my-float-parameter")
        assert dialog.panel is not None
        assert unnamed(dialog) == []

    @pytest.mark.parametrize("dialog_class", [NextScenariosDialog, NextTimeDialog])
    def test_domain_dialogs(self, qtbot, next_model, dialog_class):
        dialog = dialog_class(model=next_model)
        qtbot.addWidget(dialog)
        assert unnamed(dialog) == []

    @pytest.mark.parametrize("file, name", one_node_of_each_type())
    def test_node_dialogs(self, qtbot, tmp_path, file, name):
        model_file = tmp_path / "model.json"
        shutil.copy(file, model_file)
        dialog = NextNodeDialog(
            node_name=name, model_config=ModelConfig(str(model_file))
        )
        qtbot.addWidget(dialog)
        assert unnamed(dialog) == []


class TestV1Dialogs:
    MODELS = [
        "model_1.json",
        "model_dialog_parameters.json",
        "model_dialog_parameter_control_curves_sections.json",
        "model_dialog_parameter_custom_parameter_section.json",
        "model_dialog_parameter_flow_delay_section.json",
        "model_dialog_node.json",
    ]

    @pytest.mark.parametrize("file", MODELS)
    def test_dialogs(self, qtbot, file):
        model = ModelConfig(resolve_model_path(file))
        for name in model.parameters.names:
            dialog = ParametersDialog(model, name)
            qtbot.addWidget(dialog)
            assert unnamed(dialog) == [], f"parameter {name}"
        for name in model.recorders.names:
            dialog = RecordersDialog(model, name)
            qtbot.addWidget(dialog)
            assert unnamed(dialog) == [], f"recorder {name}"
        for node in model.nodes.get_all():
            dialog = NodeDialog(node["name"], model)
            qtbot.addWidget(dialog)
            assert unnamed(dialog) == [], f"node {node['name']}"


class TestFocusIndicator:
    @pytest.fixture(autouse=True)
    def restore_theme(self):
        yield
        Theme.set_mode("light")
        QApplication.instance().setStyleSheet("")

    @staticmethod
    def indicator_contrast(widget: QWidget, background: str) -> tuple[int, float]:
        """
        Renders a widget with and without the keyboard focus.
        :param widget: A widget in a visible parent window.
        :param background: The colour behind the widget.
        :return: The number of pixels the focus changes and the highest contrast of
        a changed pixel with the background.
        """
        other = widget.window().findChild(QLineEdit, "other")
        other.setFocus()
        QApplication.processEvents()
        without = widget.grab().toImage()
        widget.setFocus(Qt.FocusReason.TabFocusReason)
        QApplication.processEvents()
        with_focus = widget.grab().toImage()

        changed = [
            (x, y)
            for x in range(without.width())
            for y in range(without.height())
            if without.pixel(x, y) != with_focus.pixel(x, y)
        ]
        best = max(
            (
                contrast_ratio(QColor(with_focus.pixel(x, y)).name(), background)
                for x, y in changed
            ),
            default=0,
        )
        return len(changed), best

    @pytest.mark.parametrize("mode", ["light", "dark"])
    @pytest.mark.parametrize(
        "make_widget",
        [
            QLineEdit,
            QPlainTextEdit,
            ComboBox,
            SpinBox,
            lambda: QPushButton("Button"),
            lambda: PushIconButton("msc.save", label="Save"),
            lambda: QCheckBox("Option"),
            ToggleSwitchWidget,
        ],
        ids=[
            "line-edit",
            "plain-text-edit",
            "combo-box",
            "spin-box",
            "push-button",
            "icon-button",
            "check-box",
            "toggle-switch",
        ],
    )
    def test_the_indicator_has_enough_contrast(self, qtbot, mode, make_widget):
        Theme.set_mode(mode)
        QApplication.instance().setStyleSheet(AppStylesheet().get())
        background = Theme.color("window")

        host = QWidget()
        qtbot.addWidget(host)
        host.setStyleSheet(f"background: {background}")
        layout = QVBoxLayout(host)
        other = QLineEdit()
        other.setObjectName("other")
        widget = make_widget()
        layout.addWidget(other)
        layout.addWidget(widget)
        host.show()
        qtbot.waitExposed(host)

        changed, best = self.indicator_contrast(widget, background)
        assert changed > 0, "the focus does not change how the widget looks"
        assert best >= FOCUS_CONTRAST, f"contrast {best:.2f} in the {mode} theme"

    @pytest.mark.parametrize("mode", ["light", "dark"])
    def test_the_blue_shades_used_for_focus(self, mode):
        Theme.set_mode(mode)
        for name in ("window", "base"):
            for shade in (500, 600):
                ratio = contrast_ratio(Color("blue", shade).hex, Theme.color(name))
                assert ratio >= FOCUS_CONTRAST, (mode, name, shade, ratio)

    def test_contrast_ratio(self):
        assert contrast_ratio("#000000", "#FFFFFF") == pytest.approx(21)
        assert contrast_ratio("#777", "#777") == pytest.approx(1)
