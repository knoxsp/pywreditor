import copy

import pytest
from PySide6.QtWidgets import QMessageBox

from pywr_editor.dialogs import ParametersDialog
from pywr_editor.model import ModelConfig
from pywr_editor.model.promote import unique_parameter_name
from tests.utils import resolve_model_path

NESTED = {"type": "monthlyprofile", "values": list(range(1, 13))}
NESTED_WITH_CHILD = {
    "type": "aggregated",
    "agg_func": "sum",
    "parameters": ["constant_param", {"type": "constant", "value": 3}],
}


class TestUniqueName:
    @pytest.fixture()
    def model_config(self):
        return ModelConfig(
            resolve_model_path("model_dialog_parameter_line_edit_widget.json")
        )

    def test_a_free_name_is_used_as_it_is(self, model_config):
        assert unique_parameter_name(model_config, "Free") == "Free"

    def test_a_taken_name_gets_a_number(self, model_config):
        assert unique_parameter_name(model_config, "constant_param") == (
            "constant_param 2"
        )

    def test_the_number_skips_taken_names(self, model_config):
        model_config.parameters.update(
            "constant_param 2", {"type": "constant", "value": 1}
        )
        assert unique_parameter_name(model_config, "constant_param") == (
            "constant_param 3"
        )

    def test_reserved_names_are_avoided(self, model_config):
        assert unique_parameter_name(model_config, "x", reserved=["x"]) == "x 2"

    def test_an_empty_base(self, model_config):
        assert unique_parameter_name(model_config, "  ") == "Parameter"


class TestPromoteInTheForm:
    model_file = resolve_model_path("model_dialog_parameter_line_edit_widget.json")

    @pytest.fixture()
    def model_config(self):
        model_config = ModelConfig(self.model_file)
        # the forms of the fixture parameters lack the storage node, so they would
        # not validate when saved
        for name in model_config.parameters.names:
            config = model_config.parameters.config(name)
            if config.get("type") == "StorageThreshold":
                config["storage_node"] = "Reservoir"
                model_config.parameters.update(name, config)
        return model_config

    @staticmethod
    def open(model_config, name):
        dialog = ParametersDialog(model_config, name)
        dialog.hide()
        page = dialog.pages.currentWidget()
        widget = page.form.find_field("threshold").widget
        return dialog, page, widget

    def test_the_button_is_shown_for_a_definition_in_place_only(
        self, qtbot, model_config
    ):
        for name, visible in [
            ("valid_dict", True),
            ("valid_number", True),
            ("valid_model_param_constant", False),
            ("valid_empty", False),
        ]:
            dialog, page, widget = self.open(model_config, name)
            assert widget.promote_button.isHidden() is not visible, name

    def test_the_new_parameter_is_identical_to_the_nested_one(
        self, qtbot, model_config
    ):
        dialog, page, widget = self.open(model_config, "valid_dict")
        widget.promote_button.click()
        name = widget.pending_name
        assert name == "valid_dict Threshold" or name.startswith("valid_dict")
        assert widget.line_edit.text() == name
        assert widget.promote_button.isHidden()
        # nothing is created until the form is saved
        assert name not in model_config.parameters.names
        page.on_save_parameter()
        assert model_config.parameters.config(name) == NESTED
        assert model_config.parameters.config("valid_dict")["threshold"] == name

    def test_a_number_becomes_a_constant_parameter(self, qtbot, model_config):
        dialog, page, widget = self.open(model_config, "valid_number")
        widget.promote_button.click()
        name = widget.pending_name
        page.on_save_parameter()
        assert model_config.parameters.config(name) == {"type": "constant", "value": 10}
        assert model_config.parameters.config("valid_number")["threshold"] == name

    def test_definitions_nested_in_it_move_with_it(self, qtbot, model_config):
        model_config.parameters.update(
            "outer",
            {
                "type": "StorageThreshold",
                "storage_node": "Reservoir",
                "values": [20, 10],
                "threshold": copy.deepcopy(NESTED_WITH_CHILD),
            },
        )
        dialog = ParametersDialog(model_config, "outer")
        dialog.hide()
        page = dialog.pages.currentWidget()
        widget = page.form.find_field("threshold").widget
        widget.promote_button.click()
        name = widget.pending_name
        page.on_save_parameter()
        assert model_config.parameters.config(name) == NESTED_WITH_CHILD

    def test_the_name_is_unique(self, qtbot, model_config):
        model_config.parameters.update(
            "valid_dict Threshold", {"type": "constant", "value": 1}
        )
        dialog, page, widget = self.open(model_config, "valid_dict")
        widget.promote_button.click()
        assert widget.pending_name not in (
            set(model_config.parameters.names) - {widget.pending_name}
        )
        assert widget.pending_name != "valid_dict Threshold"

    def test_the_dialog_list_shows_the_new_parameter(self, qtbot, model_config):
        dialog, page, widget = self.open(model_config, "valid_dict")
        widget.promote_button.click()
        name = widget.pending_name
        page.on_save_parameter()
        assert name in dialog.list_model.parameter_names

    def test_clearing_the_field_discards_the_promotion(
        self, qtbot, model_config, monkeypatch
    ):
        monkeypatch.setattr(QMessageBox, "critical", lambda *a, **k: None)
        dialog, page, widget = self.open(model_config, "valid_dict")
        widget.promote_button.click()
        name = widget.pending_name
        widget.clear_button.click()
        assert widget.pending_name is None
        # the field is empty, so the form does not validate and nothing is created
        assert page.form.save() is False
        assert name not in model_config.parameters.names

    def test_a_form_that_is_not_saved_creates_nothing(self, qtbot, model_config):
        dialog, page, widget = self.open(model_config, "valid_dict")
        before = list(model_config.parameters.names)
        widget.promote_button.click()
        assert widget.get_value() == widget.pending_name
        dialog.close()
        assert list(model_config.parameters.names) == before

    def test_a_name_that_exists_when_saving_is_not_overwritten(
        self, qtbot, model_config
    ):
        dialog, page, widget = self.open(model_config, "valid_dict")
        widget.promote_button.click()
        name = widget.pending_name
        model_config.parameters.update(name, {"type": "constant", "value": 99})
        assert widget.commit_pending() is None
        assert model_config.parameters.config(name) == {"type": "constant", "value": 99}
