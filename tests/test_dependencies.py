import json

import pytest
from PySide6.QtWidgets import QMessageBox

from pywr_editor import MainWindow
from pywr_editor.dialogs.dependencies import DependenciesDialog
from pywr_editor.model import ModelConfig
from pywr_editor.model.dependencies import (
    Dependencies,
    dependencies,
    describe,
    used_by,
)
from pywr_editor.utils import maybe_delete_component
from tests.utils import resolve_model_path

V1 = {
    "metadata": {"title": "t", "minimum_version": "0.1"},
    "timestepper": {"start": "2020-01-01", "end": "2020-01-10", "timestep": 1},
    "scenarios": [{"name": "dry", "size": 2}],
    "tables": {"flows": {"url": "flows.csv"}},
    "nodes": [
        {
            "name": "Reservoir",
            "type": "Storage",
            "max_volume": 10,
            "position": {"schematic": [0, 0]},
        },
        {
            "name": "Demand",
            "type": "Output",
            "max_flow": "demand",
            "position": {"schematic": [100, 0]},
        },
        {"name": "Spare", "type": "Link", "position": {"schematic": [200, 0]}},
    ],
    "edges": [["Reservoir", "Demand"]],
    "parameters": {
        "demand": {
            "type": "aggregated",
            "agg_func": "sum",
            "parameters": [
                "base",
                {"type": "constantscenario", "scenario": "dry", "values": [1, 2]},
                {"type": "dataframe", "table": "flows"},
            ],
        },
        "base": {"type": "constant", "value": 3},
        "level": {
            "type": "interpolatedvolume",
            "node": "Reservoir",
            "volumes": [0, 1],
            "values": [0, 1],
        },
        "unused": {"type": "constant", "value": 1},
        "sum": {"type": "constant", "value": 9},
    },
    "recorders": {
        "demand flow": {"type": "numpyarraynode", "node": "Demand"},
        "total": {
            "type": "aggregated",
            "agg_func": "sum",
            "recorders": ["demand flow"],
        },
    },
}


@pytest.fixture
def model(tmp_path):
    path = tmp_path / "model.json"
    path.write_text(json.dumps(V1))
    return ModelConfig(str(path))


class TestV1Dependencies:
    def test_parameter_uses_and_is_used_by(self, model):
        found = dependencies(model, "parameter", "demand")
        assert ("parameter", "base") in found.uses
        assert found.used_by == [("node", "Demand")]

    def test_references_in_nested_definitions_are_included(self, model):
        found = dependencies(model, "parameter", "demand")
        assert ("scenario", "dry") in found.uses
        assert ("table", "flows") in found.uses

    def test_a_scenario_and_a_table_are_used_by_the_parameter_that_nests_them(
        self, model
    ):
        assert dependencies(model, "scenario", "dry").used_by == [
            ("parameter", "demand")
        ]
        assert dependencies(model, "table", "flows").used_by == [
            ("parameter", "demand")
        ]

    def test_a_node_is_used_by_parameters_and_recorders(self, model):
        found = dependencies(model, "node", "Reservoir")
        assert found.used_by == [("parameter", "level")]
        found = dependencies(model, "node", "Demand")
        assert ("recorder", "demand flow") in found.used_by

    def test_recorders(self, model):
        found = dependencies(model, "recorder", "demand flow")
        assert found.used_by == [("recorder", "total")]
        assert dependencies(model, "recorder", "total").uses == [
            ("recorder", "demand flow")
        ]
        assert ("node", "Demand") in dependencies(model, "recorder", "demand flow").uses

    def test_a_component_used_by_nothing_is_identified(self, model):
        found = dependencies(model, "parameter", "unused")
        assert found.is_unused
        assert found.used_by == []
        assert dependencies(model, "node", "Spare").is_unused

    def test_the_type_value_is_not_a_reference(self, model):
        # a parameter named like a type or a function is not referenced by it
        assert dependencies(model, "parameter", "sum").is_unused

    def test_a_component_is_not_its_own_dependency(self, model):
        model.json["parameters"]["base"]["comment"] = "base"
        found = dependencies(model, "parameter", "base")
        assert ("parameter", "base") not in found.uses + found.used_by

    def test_an_unknown_component_has_none(self, model):
        found = dependencies(model, "parameter", "missing")
        assert found.uses == [] and found.used_by == []

    def test_used_by_helper(self, model):
        assert used_by(model, "parameter", "base") == [("parameter", "demand")]


class TestNextDependencies:
    def test_references(self):
        model = ModelConfig(resolve_model_path("pywr_next/agg-storage1.json"))
        found = dependencies(model, "parameter", "demand")
        assert ("node", "demand1") in found.used_by
        assert dependencies(model, "node", "demand1").uses == [("parameter", "demand")]
        assert dependencies(model, "node", "supply1").is_unused


class TestDescribe:
    def test_list(self):
        assert (
            describe([("node", "a"), ("parameter", "b")]) == 'node "a", parameter "b"'
        )

    def test_limit(self):
        components = [("node", str(i)) for i in range(10)]
        assert describe(components, limit=2) == 'node "0", node "1" and 8 more'


class TestDeletePrompt:
    def test_the_users_are_listed(self, qtbot, monkeypatch):
        shown = []
        monkeypatch.setattr(
            QMessageBox,
            "warning",
            lambda parent, title, text, *a: shown.append(text)
            or QMessageBox.StandardButton.No,
        )
        assert (
            maybe_delete_component("base", 1, None, used_by=[("parameter", "demand")])
            is False
        )
        assert 'Used by: parameter "demand"' in shown[0]

    def test_without_users_the_message_is_unchanged(self, qtbot, monkeypatch):
        shown = []
        monkeypatch.setattr(
            QMessageBox,
            "warning",
            lambda parent, title, text, *a: shown.append(text)
            or QMessageBox.StandardButton.No,
        )
        maybe_delete_component("base", 1, None)
        assert "Used by" not in shown[0]
        maybe_delete_component("base", 0, None)
        assert shown[1] == "Do you want to delete the selected item?"


class TestDialog:
    def test_lists_and_shows_components(self, qtbot, model):
        shown = []

        dialog = DependenciesDialog(model, "parameter", "demand")
        qtbot.addWidget(dialog)
        assert dialog.used_by_list.count() == 1
        assert dialog.uses_list.count() == 3
        assert "used by 1" in dialog.summary.text()
        dialog.component_requested.disconnect()
        dialog.component_requested.connect(lambda k, n: shown.append((k, n)))
        dialog.on_item_activated(dialog.used_by_list.item(0))
        assert shown == [("node", "Demand")]

    def test_an_unused_component(self, qtbot, model):
        dialog = DependenciesDialog(model, "parameter", "unused")
        qtbot.addWidget(dialog)
        assert dialog.used_by_list.count() == 0
        assert "not used by any component" in dialog.summary.text()


class TestInTheEditor:
    def test_the_window_opens_the_dialog(self, qtbot):
        window = MainWindow(resolve_model_path("model_1.json"))
        window.hide()
        dialog = window.show_dependencies("node", "Reservoir")
        assert isinstance(dialog, DependenciesDialog)
        assert dialog.windowTitle() == 'Dependencies of node "Reservoir"'
        dialog.close()
        window.prompt_unsaved_changes = False
        window.close()
