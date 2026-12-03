import pytest
from PySide6.QtCore import Qt

from pywr_editor.main_window import MainWindow
from pywr_editor.model.repairs import (
    CreateComponentCommand,
    SetReferenceCommand,
    new_component,
    similar_name,
    value_at,
)
from pywr_editor.model.validation import validate_model
from tests.utils import resolve_model_path


class TestSimilarName:
    names = ["param1", "param2", "Reservoir", "scenario A"]

    def test_a_typo(self):
        assert similar_name("parm1", self.names) == "param1"

    def test_a_different_case_is_preferred(self):
        assert similar_name("reservoir", self.names) == "Reservoir"

    def test_a_different_case_wins_over_a_closer_spelling(self):
        assert similar_name("Param2", ["param1", "param2"]) == "param2"

    def test_nothing_similar(self):
        assert similar_name("zzzzzz", self.names) is None

    def test_the_name_itself_is_not_proposed(self):
        assert similar_name("param1", ["param1"]) is None

    def test_no_candidate(self):
        assert similar_name("a", []) is None


class TestNewComponent:
    def test_parameter(self):
        assert new_component("parameter", "x") == {"type": "constant", "value": 0}

    def test_scenario(self):
        assert new_component("scenario", "x") == {"name": "x", "size": 1}

    @pytest.mark.parametrize("kind", ["node", "table"])
    def test_others_cannot_be_created(self, kind):
        with pytest.raises(ValueError):
            new_component(kind, "x")


@pytest.fixture
def window(qtbot):
    window = MainWindow(resolve_model_path("model_1.json"))
    window.hide()
    yield window
    window.prompt_unsaved_changes = False
    window.close()


def references(window):
    return [
        d.reference
        for d in validate_model(window.model_config, include_orphans=False)
        if d.reference
    ]


class TestDiagnosticReference:
    def test_a_missing_node_parameter(self, window):
        window.model_config.json["nodes"][1]["max_flow"] = "parm1"
        diagnostics = [
            d
            for d in validate_model(window.model_config, include_orphans=False)
            if d.reference
        ]
        assert [d.reference for d in diagnostics] == [("parameter", "parm1")]
        assert diagnostics[0].path == ("nodes", 1, "max_flow")

    def test_a_missing_scenario_in_a_parameter(self, window):
        window.model_config.json["parameters"]["param3"]["scenario"] = "scenarioA"
        found = [
            d
            for d in validate_model(window.model_config, include_orphans=False)
            if d.reference
        ]
        assert [d.reference for d in found] == [("scenario", "scenarioA")]
        assert found[0].path == ("parameters", "param3", "scenario")

    def test_other_diagnostics_have_no_reference(self, window):
        window.model_config.json["edges"].append(["Reservoir", "Missing"])
        diagnostics = validate_model(window.model_config, include_orphans=False)
        assert diagnostics and not any(d.reference for d in diagnostics)


class TestCommands:
    def test_set_reference_and_undo(self, window):
        model = window.model_config
        model.json["nodes"][1]["max_flow"] = "parm1"
        command = SetReferenceCommand(
            model, ("nodes", 1, "max_flow"), "parameter", "param1"
        )
        window.undo_stack.push(command)
        assert model.json["nodes"][1]["max_flow"] == "param1"
        assert references(window) == []
        window.undo_stack.undo()
        assert model.json["nodes"][1]["max_flow"] == "parm1"
        window.undo_stack.redo()
        assert model.json["nodes"][1]["max_flow"] == "param1"

    def test_create_a_parameter_and_undo(self, window):
        model = window.model_config
        model.json["nodes"][1]["max_flow"] = "demand"
        window.undo_stack.push(CreateComponentCommand(model, "parameter", "demand"))
        assert model.json["parameters"]["demand"] == {"type": "constant", "value": 0}
        assert references(window) == []
        window.undo_stack.undo()
        assert "demand" not in model.json["parameters"]
        assert references(window) == [("parameter", "demand")]

    def test_create_a_scenario_and_undo(self, window):
        model = window.model_config
        model.json["parameters"]["param3"]["scenario"] = "scenario C"
        window.undo_stack.push(CreateComponentCommand(model, "scenario", "scenario C"))
        assert {"name": "scenario C", "size": 1} in model.json["scenarios"]
        assert references(window) == []
        window.undo_stack.undo()
        assert "scenario C" not in [s["name"] for s in model.json["scenarios"]]

    def test_the_model_is_marked_as_changed(self, window):
        model = window.model_config
        model.json["nodes"][1]["max_flow"] = "parm1"
        model.reset_change_flag()
        window.undo_stack.push(
            SetReferenceCommand(model, ("nodes", 1, "max_flow"), "parameter", "param1")
        )
        assert model.has_changes


class TestRepairInTheDialog:
    @staticmethod
    def open_dialog(qtbot, window):
        window.app_actions.get("validate-model").trigger()
        dialog = window.validation_dialog
        qtbot.waitUntil(lambda: not dialog.is_validating, timeout=30000)
        return dialog

    @staticmethod
    def select(dialog, text):
        row = next(
            r
            for r in range(dialog.table.rowCount())
            if text in dialog.table.item(r, 1).text()
        )
        dialog.table.selectRow(row)
        return row

    def test_the_button_is_enabled_for_a_missing_reference_only(self, qtbot, window):
        window.model_config.json["nodes"][1]["max_flow"] = "parm1"
        window.model_config.json["edges"].append(["Reservoir", "Missing"])
        dialog = self.open_dialog(qtbot, window)
        assert not dialog.repair_button.isEnabled()
        self.select(dialog, "parm1")
        assert dialog.repair_button.isEnabled()
        self.select(dialog, "Missing")
        assert not dialog.repair_button.isEnabled()
        dialog.close()

    def test_the_proposal_is_shown_before_it_is_applied(
        self, qtbot, window, monkeypatch
    ):
        window.model_config.json["nodes"][1]["max_flow"] = "parm1"
        dialog = self.open_dialog(qtbot, window)
        self.select(dialog, "parm1")
        seen = []

        def ask(diagnostic, proposal, can_create):
            # nothing is applied while the user is asked
            seen.append(
                (proposal, can_create, window.model_config.json["nodes"][1]["max_flow"])
            )
            return None

        monkeypatch.setattr(dialog, "ask_repair", ask)
        dialog.on_repair()
        assert seen == [("param1", True, "parm1")]
        assert window.model_config.json["nodes"][1]["max_flow"] == "parm1"
        assert window.undo_stack.count() == 0
        dialog.close()

    def test_pointing_at_the_similar_name_is_one_undo_step_and_refreshes(
        self, qtbot, window, monkeypatch
    ):
        window.model_config.json["nodes"][1]["max_flow"] = "parm1"
        dialog = self.open_dialog(qtbot, window)
        self.select(dialog, "parm1")
        monkeypatch.setattr(dialog, "ask_repair", lambda *a: "point")
        dialog.on_repair()
        assert window.model_config.json["nodes"][1]["max_flow"] == "param1"
        assert window.undo_stack.count() == 1
        qtbot.waitUntil(lambda: not dialog.is_validating, timeout=30000)
        assert not any(
            "parm1" in dialog.table.item(r, 1).text()
            for r in range(dialog.table.rowCount())
        )
        window.undo_stack.undo()
        assert window.model_config.json["nodes"][1]["max_flow"] == "parm1"
        dialog.close()

    def test_creating_the_component_is_one_undo_step(self, qtbot, window, monkeypatch):
        window.model_config.json["nodes"][1]["max_flow"] = "zzzzzz"
        dialog = self.open_dialog(qtbot, window)
        self.select(dialog, "zzzzzz")
        proposals = []

        def ask(diagnostic, proposal, can_create):
            proposals.append(proposal)
            return "create"

        monkeypatch.setattr(dialog, "ask_repair", ask)
        dialog.on_repair()
        assert proposals == [None]
        assert "zzzzzz" in window.model_config.json["parameters"]
        assert window.undo_stack.count() == 1
        qtbot.waitUntil(lambda: not dialog.is_validating, timeout=30000)
        window.undo_stack.undo()
        assert "zzzzzz" not in window.model_config.json["parameters"]
        dialog.close()

    def test_a_stale_diagnostic_is_not_repaired(self, qtbot, window, monkeypatch):
        window.model_config.json["nodes"][1]["max_flow"] = "parm1"
        dialog = self.open_dialog(qtbot, window)
        self.select(dialog, "parm1")
        window.model_config.json["nodes"][1]["max_flow"] = "param2"
        monkeypatch.setattr(dialog, "ask_repair", lambda *a: pytest.fail("asked"))
        dialog.on_repair()
        assert window.model_config.json["nodes"][1]["max_flow"] == "param2"
        assert window.undo_stack.count() == 0
        qtbot.waitUntil(lambda: not dialog.is_validating, timeout=30000)
        dialog.close()
