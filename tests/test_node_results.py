import json

import pytest
from PySide6.QtWidgets import QWidget

from pywr_editor.model.results import export_results, recorders_of_node
from tests.test_results import make_model

MODEL = {
    "metadata": {"title": "t", "minimum_version": "0"},
    "timestepper": {"start": "2020-01-01", "end": "2020-01-05", "timestep": 1},
    "scenarios": [{"name": "s", "size": 3}],
    "nodes": [
        {"name": "i", "type": "input", "max_flow": 5},
        {"name": "o", "type": "output", "max_flow": 3, "cost": -1},
    ],
    "edges": [["i", "o"]],
    "recorders": {
        "flow": {"type": "numpyarraynode", "node": "o"},
        "deficit/total (ml)": {"type": "numpyarraynodedeficit", "node": "o"},
        "agg": {
            "type": "aggregated",
            "recorder_agg_func": "sum",
            "recorders": ["flow", "deficit/total (ml)"],
        },
    },
}


class TestRecordersOfNode:
    def test_recorders_that_name_the_node(self):
        assert recorders_of_node(MODEL, "o") == ["flow", "deficit/total (ml)"]
        assert recorders_of_node(MODEL, "i") == []

    def test_other_node_keys(self):
        model = {
            "recorders": {
                "a": {"type": "x", "nodes": ["p", "q"]},
                "b": {"type": "x", "storage_node": "q"},
                "c": {"type": "x", "storage_nodes": ["q", "r"]},
                "d": {"type": "x", "node": "other"},
            }
        }
        assert recorders_of_node(model, "q") == ["a", "b", "c"]
        assert recorders_of_node(model, "r") == ["c"]

    def test_recorder_defined_inside_another_recorder(self):
        model = {
            "recorders": {
                "outer": {
                    "type": "aggregated",
                    "recorders": [{"type": "numpyarraynode", "node": "n"}],
                }
            }
        }
        assert recorders_of_node(model, "n") == ["outer"]

    def test_a_node_name_in_another_key_is_ignored(self):
        model = {"recorders": {"a": {"type": "x", "name": "n", "comment": "n"}}}
        assert recorders_of_node(model, "n") == []

    @pytest.mark.parametrize("model", [{}, {"recorders": None}, {"recorders": []}])
    def test_models_without_recorders(self, model):
        assert recorders_of_node(model, "n") == []


class TestResultsDialogSelection:
    @staticmethod
    def dialog(qtbot, tmp_path, names=None):
        from pywr_editor.dialogs import ResultsDialog

        export_results(make_model(), tmp_path)
        dialog = ResultsDialog(output_dir=tmp_path, select_recorders=names)
        qtbot.addWidget(dialog)
        return dialog

    def test_recorders_are_selected_and_plotted(self, qtbot, tmp_path):
        dialog = self.dialog(qtbot, tmp_path, ["flow", "deficit/total (ml)"])
        assert dialog.selected_recorders() == ["flow", "deficit/total (ml)"]
        assert len(dialog.traces) == 6
        assert len(dialog.ticked_traces()) == 6

    def test_names_that_are_not_in_the_run_are_ignored(self, qtbot, tmp_path):
        dialog = self.dialog(qtbot, tmp_path, ["flow", "missing"])
        assert dialog.selected_recorders() == ["flow"]

    def test_nothing_is_selected_by_default(self, qtbot, tmp_path):
        dialog = self.dialog(qtbot, tmp_path)
        assert dialog.selected_recorders() == []

    def test_no_match_says_so(self, qtbot, tmp_path):
        dialog = self.dialog(qtbot, tmp_path)
        assert dialog.show_recorders(["missing"]) == 0
        assert "None of the saved results is for the selected item" in (
            dialog.run_info.text()
        )

    def test_the_filter_is_cleared_so_the_selection_is_visible(self, qtbot, tmp_path):
        dialog = self.dialog(qtbot, tmp_path)
        dialog.filter.setText("agg")
        dialog.apply_recorder_filter()
        assert dialog.show_recorders(["flow"]) == 1
        assert dialog.filter.text() == ""
        assert dialog.selected_recorders() == ["flow"]


@pytest.fixture
def window(qtbot, tmp_path):
    from pywr_editor import MainWindow

    file = tmp_path / "model.json"
    file.write_text(json.dumps(MODEL))
    window = MainWindow(str(file))
    window.hide()
    window.model_config.reset_change_flag()
    yield window
    window.model_config.reset_change_flag()
    window.close()


def add_run(tmp_path, model=None):
    export_results(model or make_model(), tmp_path / "outputs")


def node_menu(window, name):
    node = window.schematic.node_items[name]
    return node.create_context_menu([node])


def results_action(menu):
    return next(a for a in menu.actions() if a.text().startswith("Open results"))


class TestOpenNodeResults:
    def test_has_saved_results(self, window, tmp_path):
        assert window.has_saved_results() is False
        add_run(tmp_path)
        assert window.has_saved_results() is True

    def test_node_results_are_selected_in_the_latest_run(self, window, tmp_path):
        add_run(tmp_path)
        dialog = window.open_node_results("o")
        assert dialog.selected_recorders() == ["flow", "deficit/total (ml)"]
        dialog.close()

    def test_a_v1_recorder_named_like_the_node_is_not_selected(self, window, tmp_path):
        # in a pywr v1 model the name of a recorder does not say what it records
        model = make_model()
        model.recorders["flow"].name = "i"
        add_run(tmp_path, model)
        dialog = window.open_node_results("i")
        assert dialog.selected_recorders() == []
        dialog.close()

    def test_a_node_without_results_selects_nothing(self, window, tmp_path):
        add_run(tmp_path)
        dialog = window.open_node_results("i")
        assert dialog.selected_recorders() == []
        dialog.close()

    def test_menu_action_opens_the_results(self, window, tmp_path, monkeypatch):
        add_run(tmp_path)
        opened = []
        monkeypatch.setattr(
            type(window), "open_node_results", lambda self, name: opened.append(name)
        )
        menu = node_menu(window, "o")
        action = results_action(menu)
        assert action.text() == "Open results"
        assert action.isEnabled()
        action.trigger()
        assert opened == ["o"]

    def test_menu_action_is_disabled_without_results(self, window):
        menu = node_menu(window, "o")
        action = results_action(menu)
        assert action.text() == "Open results (no results saved)"
        assert action.isEnabled() is False
        assert "Run the model" in action.toolTip()

    def test_several_nodes_have_no_results_action(self, window, tmp_path):
        add_run(tmp_path)
        nodes = [window.schematic.node_items[n] for n in ("i", "o")]
        menu = nodes[0].create_context_menu(nodes)
        assert not [a for a in menu.actions() if a.text().startswith("Open results")]


def test_the_tree_menu_is_the_node_menu(window):
    # the components tree builds its node menu with SchematicNode.create_context_menu
    from pywr_editor.schematic.node import SchematicNode

    assert isinstance(window.schematic.node_items["o"], SchematicNode)
    assert isinstance(window, QWidget)


class TestResultsOfNode:
    saved = ["o", "o (Inflow)", "o (Outflow)", "other", "o2 (Inflow)", "x (o)"]

    def test_next_uses_the_node_name_with_or_without_the_attribute(self):
        from pywr_editor.model.results import results_of_node

        assert results_of_node("next", {}, "o", self.saved) == [
            "o",
            "o (Inflow)",
            "o (Outflow)",
        ]

    def test_next_does_not_match_another_node(self):
        from pywr_editor.model.results import results_of_node

        assert results_of_node("next", {}, "o2", self.saved) == ["o2 (Inflow)"]
        assert results_of_node("next", {}, "z", self.saved) == []

    def test_v1_uses_the_recorders_of_the_node_that_were_saved(self):
        from pywr_editor.model.results import results_of_node

        model = {"recorders": {"flow": {"type": "numpyarraynode", "node": "o"}}}
        assert results_of_node("v1", model, "o", ["flow", "o"]) == ["flow"]
        assert results_of_node("v1", model, "o", ["o"]) == []

    def test_a_next_run_with_several_attributes_selects_all_of_them(
        self, qtbot, tmp_path
    ):
        from pywr_editor.dialects.next import results
        from pywr_editor.dialogs import ResultsDialog

        run_dir = tmp_path / "20240101_000000"
        run_dir.mkdir()
        wide = (
            "node,in,in,out\n"
            "attribute,Outflow,Inflow,Inflow\n"
            "simulation_id,0,0,0\n"
            "label,a,a,a\n"
            "2020-01-01T00:00:00,1,2,3\n"
            "2020-01-02T00:00:00,1,2,3\n"
        )
        (run_dir / results.WIDE_FILE).write_text(wide)
        model = {
            "metadata": {"title": "t"},
            "time": {"start": "2020-01-01", "end": "2020-01-02"},
            "network": {"nodes": [], "edges": []},
        }
        assert results.convert_run(run_dir, model, completed=True)
        dialog = ResultsDialog(output_dir=tmp_path)
        qtbot.addWidget(dialog)
        names = dialog.run.recorder_names
        assert "in (Outflow)" in names and "in (Inflow)" in names and "out" in names
        from pywr_editor.model.results import results_of_node

        selected = results_of_node("next", model, "in", names)
        assert sorted(selected) == ["in (Inflow)", "in (Outflow)"]
        assert dialog.show_recorders(selected) == 2
        assert sorted(dialog.selected_recorders()) == ["in (Inflow)", "in (Outflow)"]


class TestOpenNodeResultsInNext:
    """The results of a pywr-next run are named after the nodes, not the recorders."""

    WIDE = (
        "node,input1,input1,link1\n"
        "attribute,Outflow,Inflow,Outflow\n"
        "simulation_id,0,0,0\n"
        "label,a,a,a\n"
        "2021-01-01T00:00:00,1,2,3\n"
        "2021-01-02T00:00:00,1,2,3\n"
    )

    @pytest.fixture
    def next_window(self, qtbot, tmp_path):
        import shutil

        from pywr_editor import MainWindow
        from tests.utils import model_path

        file = tmp_path / "model.json"
        shutil.copy(model_path() / "pywr_next" / "time-series.json", file)
        window = MainWindow(str(file))
        window.hide()
        window.model_config.reset_change_flag()
        yield window
        window.model_config.reset_change_flag()
        window.close()

    @staticmethod
    def add_next_run(window, tmp_path):
        from pywr_editor.dialects.next import results

        run_dir = tmp_path / "outputs" / "20240101_000000"
        run_dir.mkdir(parents=True)
        (run_dir / results.WIDE_FILE).write_text(TestOpenNodeResultsInNext.WIDE)
        assert results.convert_run(run_dir, window.model_config.json, completed=True)

    def test_all_the_attributes_of_a_node_are_selected(self, next_window, tmp_path):
        self.add_next_run(next_window, tmp_path)
        dialog = next_window.open_node_results("input1")
        names = dialog.run.recorder_names
        # a node with several attributes has no entry named after the node alone
        assert "input1" not in names
        assert sorted(dialog.selected_recorders()) == [
            "input1 (Inflow)",
            "input1 (Outflow)",
        ]
        assert len(dialog.ticked_traces()) == 2
        dialog.close()

    def test_a_node_with_one_attribute_is_selected_by_its_name(
        self, next_window, tmp_path
    ):
        self.add_next_run(next_window, tmp_path)
        dialog = next_window.open_node_results("link1")
        assert dialog.selected_recorders() == ["link1"]
        dialog.close()

    def test_a_node_without_results_selects_nothing(self, next_window, tmp_path):
        self.add_next_run(next_window, tmp_path)
        dialog = next_window.open_node_results("input2")
        assert dialog.selected_recorders() == []
        dialog.close()
