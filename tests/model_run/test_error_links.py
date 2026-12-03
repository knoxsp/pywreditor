import pytest
from PySide6.QtWidgets import QLabel, QPushButton

from pywr_editor import MainWindow
from pywr_editor.model import ModelConfig
from pywr_editor.model.error_links import (
    error_hints,
    error_lines,
    find_components,
    find_local_parameters,
    local_parameters,
    model_components,
    virtual_nodes,
)
from pywr_editor.toolbar.run_controls.run_widget import RunWidget
from tests.utils import resolve_model_path

COMPONENTS = [
    ("node", "Reservoir"),
    ("node", "Link"),
    ("parameter", "demand"),
    ("recorder", "demand"),
    ("node", "A"),
]

TRACEBACK = """Traceback (most recent call last):
  File "/usr/lib/python3/site-packages/Reservoir/model.py", line 10, in run
    self.Reservoir.step()
RuntimeError: The node "Link" failed
"""


class TestFindComponents:
    def test_a_quoted_name_is_found(self):
        assert find_components('node "Reservoir" has no max_flow', COMPONENTS) == [
            ("node", "Reservoir")
        ]

    @pytest.mark.parametrize("quote", ["'", '"', "`"])
    def test_quotes(self, quote):
        text = f"missing parameter {quote}demand{quote}"
        assert find_components(text, COMPONENTS) == [
            ("parameter", "demand"),
            ("recorder", "demand"),
        ]

    def test_a_whole_unquoted_word_is_found(self):
        assert find_components("The node Reservoir is full", COMPONENTS) == [
            ("node", "Reservoir")
        ]

    def test_part_of_a_word_is_not_found(self):
        assert find_components("Reservoirs and LinkedList", COMPONENTS) == []

    def test_a_short_unquoted_name_is_not_found(self):
        assert find_components("A solver failed", COMPONENTS) == []
        assert find_components("The node 'A' failed", COMPONENTS) == [("node", "A")]

    def test_a_name_that_is_not_in_the_model_is_not_linked(self):
        assert find_components('node "Missing" has no max_flow', COMPONENTS) == []

    def test_no_name(self):
        text = "extra_slots must be at least 1."
        assert find_components(text, COMPONENTS) == []

    def test_the_order_is_the_order_in_the_message(self):
        found = find_components('"Link" feeds "Reservoir"', COMPONENTS)
        assert found == [("node", "Link"), ("node", "Reservoir")]

    def test_a_name_with_special_characters(self):
        found = find_components("The node 'Res (1)+' failed", [("node", "Res (1)+")])
        assert found == [("node", "Res (1)+")]

    def test_traceback_frames_are_ignored(self):
        assert error_lines(TRACEBACK) == [
            "Traceback (most recent call last):",
            'RuntimeError: The node "Link" failed',
        ]
        assert find_components(TRACEBACK, COMPONENTS) == [("node", "Link")]

    def test_the_causes_of_a_pywr_v2_error_are_read(self):
        text = (
            "Failed to build the model\n"
            '  caused by: node "Reservoir" attribute max_flow: parameter "demand" '
            "not found\n\nStage: build\nTimestep: 2020-01-02"
        )
        assert find_components(text, COMPONENTS) == [
            ("node", "Reservoir"),
            ("parameter", "demand"),
            ("recorder", "demand"),
        ]


class TestErrorHints:
    def test_infeasible_v1_model(self):
        text = 'Simplex solver failed, status: "no feasible solution exists".'
        assert "no feasible solution" in error_hints(text, "v1")[0]

    def test_unpack_error_of_an_edge(self):
        for text in (
            "ValueError: not enough values to unpack (expected 2, got 0)",
            "ValueError: need more than 1 value to unpack",
        ):
            assert "edge may have the wrong number" in error_hints(text, "v1")[0]

    def test_the_hint_names_the_three_item_edge(self):
        hint = error_hints("not enough values to unpack (expected 4, got 3)", "v1")[0]
        assert "three items" in hint

    def test_split_node(self):
        assert "two factors" in error_hints("extra_slots must be at least 1.", "v1")[0]

    def test_hints_are_for_their_dialect(self):
        assert error_hints("no feasible solution exists", "next") == []

    def test_an_unknown_error_has_no_hint(self):
        assert error_hints("something else", "v1") == []


class TestErrorDialog:
    @staticmethod
    def window(qtbot):
        window = MainWindow(resolve_model_path("model_1.json"))
        window.hide()
        return window, window.findChild(RunWidget)

    def test_an_error_without_a_component_is_shown_as_before(self, qtbot):
        window, run_widget = self.window(qtbot)
        dialog = run_widget.build_error_dialog("RuntimeError: boom")
        texts = [b.text() for b in dialog.findChildren(QPushButton)]
        assert not any("(node)" in t for t in texts)
        assert "Go to:" not in [l.text() for l in dialog.findChildren(QLabel)]

    def test_a_named_component_gets_a_button_that_shows_it(self, qtbot, monkeypatch):
        window, run_widget = self.window(qtbot)
        shown = []
        monkeypatch.setattr(window, "show_component", lambda k, n: shown.append((k, n)))
        dialog = run_widget.build_error_dialog('The node "Reservoir" failed')
        buttons = [b for b in dialog.findChildren(QPushButton) if "(node)" in b.text()]
        assert [b.text() for b in buttons] == ["Reservoir (node)"]
        buttons[0].click()
        assert shown == [("node", "Reservoir")]

    def test_a_name_that_is_not_in_the_model_gets_no_button(self, qtbot):
        window, run_widget = self.window(qtbot)
        dialog = run_widget.build_error_dialog('The node "Nowhere" failed')
        assert "Go to:" not in [l.text() for l in dialog.findChildren(QLabel)]

    def test_hints_are_shown(self, qtbot):
        window, run_widget = self.window(qtbot)
        dialog = run_widget.build_error_dialog("extra_slots must be at least 1.")
        assert any("two factors" in l.text() for l in dialog.findChildren(QLabel))


def next_model() -> ModelConfig:
    model = ModelConfig(resolve_model_path("pywr_next/agg-storage1.json"))
    assert model.is_valid(), model.load_error
    nodes = model.json["network"]["nodes"]
    # the same local parameter name in two nodes
    for node in nodes:
        if node["meta"]["name"] in ("supply1", "supply2"):
            node["parameters"] = [{"meta": {"name": "factor"}, "type": "Constant"}]
    return model


class TestModelComponents:
    def test_a_pywr_model_lists_its_nodes_and_global_components(self, qtbot):
        model = ModelConfig(resolve_model_path("model_1.json"))
        components = model_components(model)
        assert ("node", model.nodes.names[0]) in components
        assert all(("parameter", n) in components for n in model.parameters.names)
        assert all(("recorder", n) in components for n in model.recorders.names)
        assert all(("table", n) in components for n in model.tables.names)
        assert local_parameters(model) == [] and virtual_nodes(model) == []

    def test_a_pywr_next_model_lists_the_lists_of_its_network(self):
        model = next_model()
        components = model_components(model)
        assert ("node", "storage1") in components
        # the virtual node is not on the schematic
        assert ("node", "total-storage") not in components
        assert virtual_nodes(model) == ["total-storage"]

    def test_local_parameters_belong_to_their_node(self):
        assert local_parameters(next_model()) == [
            ("supply1", "factor"),
            ("supply2", "factor"),
        ]


class TestLocalParameters:
    LOCAL = [("supply1", "factor"), ("supply2", "factor")]

    def test_a_local_parameter_needs_its_node_to_be_named(self):
        text = "Parameter 'factor' failed"
        assert find_local_parameters(text, self.LOCAL, []) == []
        assert find_local_parameters(text, self.LOCAL, ["supply2"]) == [
            ("supply2", "factor")
        ]

    def test_the_same_name_in_two_nodes(self):
        text = "'supply1' and 'supply2': 'factor' failed"
        found = find_local_parameters(text, self.LOCAL, ["supply1", "supply2"])
        assert found == self.LOCAL


class TestErrorDialogNext:
    @staticmethod
    def window(qtbot):
        window = MainWindow(resolve_model_path("pywr_next/agg-storage1.json"))
        window.hide()
        return window, window.findChild(RunWidget)

    def test_a_virtual_node_is_listed_without_a_button(self, qtbot):
        window, run_widget = self.window(qtbot)
        dialog = run_widget.build_error_dialog("The node 'total-storage' failed")
        texts = [b.text() for b in dialog.findChildren(QPushButton)]
        assert not any("total-storage" in t for t in texts)
        labels = [l.text() for l in dialog.findChildren(QLabel)]
        assert any("total-storage" in l and "virtual" in l for l in labels)

    def test_a_local_parameter_button_opens_the_local_parameters(
        self, qtbot, monkeypatch
    ):
        window, run_widget = self.window(qtbot)
        for node in window.model_config.json["network"]["nodes"]:
            if node["meta"]["name"] == "supply1":
                node["parameters"] = [{"meta": {"name": "factor"}, "type": "Constant"}]
        opened = []
        monkeypatch.setattr(window, "show_local_parameters", opened.append)
        dialog = run_widget.build_error_dialog("node 'supply1': parameter 'factor'")
        buttons = [b for b in dialog.findChildren(QPushButton) if "local" in b.text()]
        assert [b.text() for b in buttons] == ["factor (local parameter of supply1)"]
        buttons[0].click()
        assert opened == ["supply1"]


class TestShowNode:
    def test_the_node_is_selected_and_brought_into_view(self, qtbot):
        window = MainWindow(resolve_model_path("model_1.json"))
        window.show()
        qtbot.addWidget(window)
        schematic = window.schematic
        scene = schematic.scene
        name = window.model_config.nodes.names[-1]
        item = next(i for i in scene.items() if getattr(i, "name", None) == name)
        # look at a place far from the node
        far = item.sceneBoundingRect().center()
        schematic.centerOn(far.x() + 50000, far.y() + 50000)
        view_rect = schematic.mapToScene(schematic.viewport().rect()).boundingRect()
        assert not view_rect.contains(item.sceneBoundingRect().center())
        window.show_component("node", name)
        assert item.isSelected()
        view_rect = schematic.mapToScene(schematic.viewport().rect()).boundingRect()
        assert view_rect.contains(item.sceneBoundingRect().center())
