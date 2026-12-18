import json
import os
import subprocess

import pytest

from pywr_editor import MainWindow
from pywr_editor.main_window import EMPTY_MODEL_LABEL, ask_new_model
from pywr_editor.model import ModelConfig
from pywr_editor.model.examples import EXAMPLES, example_model, examples

CASES = [(dialect, e.key) for dialect, items in EXAMPLES.items() for e in items]


def config(dialect: str, key: str) -> ModelConfig:
    return ModelConfig(new_dialect=dialect, template=example_model(dialect, key))


class TestExampleList:
    @pytest.mark.parametrize("dialect", ["v1", "next"])
    def test_each_format_has_examples(self, dialect):
        assert len(examples(dialect)) >= 3

    def test_an_unknown_format_has_none(self):
        assert examples("other") == []

    @pytest.mark.parametrize("dialect", ["v1", "next"])
    def test_keys_and_titles_are_unique(self, dialect):
        items = examples(dialect)
        assert len({e.key for e in items}) == len(items)
        assert len({e.title for e in items}) == len(items)

    def test_an_unknown_example_is_refused(self):
        with pytest.raises(KeyError):
            example_model("v1", "missing")

    def test_each_call_returns_a_new_copy(self):
        first = example_model("v1", "single-reservoir")
        first["nodes"].clear()
        assert example_model("v1", "single-reservoir")["nodes"]


@pytest.mark.parametrize(("dialect", "key"), CASES)
class TestEveryExample:
    def test_it_loads_in_the_editor_in_its_format(self, dialect, key):
        model = config(dialect, key)
        assert model.is_valid()
        assert model.dialect.key == dialect
        assert model.nodes.names

    def test_it_validates_without_diagnostics(self, dialect, key):
        model = config(dialect, key)
        diagnostics = model.dialect.validate_schema(
            model.clean_json
        ) + model.dialect.validate_model(model)
        assert [d.message for d in diagnostics] == []

    def test_the_nodes_are_placed(self, dialect, key):
        model = config(dialect, key)
        positions = [model.nodes.node(node).position for node in model.nodes.get_all()]
        assert all(p is not None for p in positions)
        assert len(set(map(tuple, positions))) == len(positions)

    def test_it_is_not_an_empty_model(self, dialect, key):
        model = config(dialect, key)
        assert model.edges.count > 0


@pytest.mark.parametrize("key", [e.key for e in EXAMPLES["v1"]])
def test_v1_examples_run_with_pywr(key):
    pywr_model = pytest.importorskip("pywr.model")
    model = example_model("v1", key)
    loaded = pywr_model.Model.load(model)
    loaded.run()
    assert loaded.recorders
    assert all(
        recorder.data.shape[0] > 0
        for recorder in loaded.recorders
        if hasattr(recorder, "data")
    )


@pytest.mark.skipif(
    not os.environ.get("PYWR_NEXT_PYTHON"),
    reason="PYWR_NEXT_PYTHON is not set to a Python with pywr-next",
)
@pytest.mark.parametrize("key", [e.key for e in EXAMPLES["next"]])
def test_v2_examples_run_with_pywr(key, tmp_path):
    (tmp_path / "m.json").write_text(json.dumps(example_model("next", key)))
    process = subprocess.run(
        [os.environ["PYWR_NEXT_PYTHON"], "-m", "pywr", "run", "m.json", "-d", "."],
        cwd=tmp_path,
        capture_output=True,
        text=True,
    )
    assert process.returncode == 0, process.stderr


class TestNewModelChoice:
    @staticmethod
    def v1_label() -> str:
        from pywr_editor.dialects import DIALECTS

        return f"{next(d for d in DIALECTS if d.key == 'v1').label} model"

    @staticmethod
    def answers(monkeypatch, *answers):
        remaining = list(answers)
        asked = []

        def get_item(parent, title, label, items, *args):
            asked.append(list(items))
            return remaining.pop(0)

        monkeypatch.setattr(
            "PySide6.QtWidgets.QInputDialog.getItem", staticmethod(get_item)
        )
        return asked

    def test_an_example_is_chosen(self, monkeypatch):
        second = examples("v1")[1]
        label = f"{second.title} - {second.description}"
        asked = self.answers(monkeypatch, (self.v1_label(), True), (label, True))
        dialect, template = ask_new_model()
        assert dialect == "v1"
        assert template == example_model("v1", second.key)
        # the empty model is the first choice
        assert asked[1][0] == EMPTY_MODEL_LABEL
        assert len(asked[1]) == 1 + len(examples("v1"))

    def test_the_empty_model_keeps_the_current_behaviour(self, monkeypatch):
        self.answers(monkeypatch, (self.v1_label(), True), (EMPTY_MODEL_LABEL, True))
        assert ask_new_model() == ("v1", None)

    def test_cancelling_the_example_choice_cancels_the_new_model(self, monkeypatch):
        self.answers(monkeypatch, (self.v1_label(), True), ("", False))
        assert ask_new_model() is None

    def test_cancelling_the_format_cancels_the_new_model(self, monkeypatch):
        monkeypatch.setattr(
            "PySide6.QtWidgets.QInputDialog.getItem",
            staticmethod(lambda *a: ("", False)),
        )
        assert ask_new_model() is None


@pytest.mark.parametrize(("dialect", "key"), CASES)
def test_the_window_opens_an_example(qtbot, dialect, key):
    window = MainWindow(new_dialect=dialect, template=example_model(dialect, key))
    window.hide()
    assert window.empty_model
    model = example_model(dialect, key)
    expected = model["nodes"] if dialect == "v1" else model["network"]["nodes"]
    assert window.model_config.nodes.count == len(expected)
    assert len(window.schematic.node_items) == window.model_config.nodes.count
    # the example is not saved: it can be saved and closing asks about it
    assert window.model_config.has_changes
    assert window.app_actions.get("save-model").isEnabled()
    window.model_config.reset_change_flag()
    window.prompt_unsaved_changes = False
    window.close()


def test_an_empty_window_has_no_nodes(qtbot):
    window = MainWindow(new_dialect="v1")
    window.hide()
    assert window.model_config.nodes.names == []
    window.model_config.reset_change_flag()
    window.prompt_unsaved_changes = False
    window.close()


@pytest.mark.parametrize("dialect", ["v1", "next"])
def test_the_two_reservoir_description_matches_the_costs(dialect):
    """The reservoir with the lower (more negative) storage cost keeps its water."""
    model = example_model(dialect, "two-reservoirs")
    if dialect == "v1":
        nodes = {n["name"]: n for n in model["nodes"]}
        cost = {name: nodes[name]["cost"] for name in ("Reservoir 1", "Reservoir 2")}
    else:
        nodes = {n["meta"]["name"]: n for n in model["network"]["nodes"]}
        cost = {
            name: nodes[name]["cost"]["value"]
            for name in ("Reservoir 1", "Reservoir 2")
        }
    assert cost["Reservoir 1"] < cost["Reservoir 2"]
    description = model["metadata"]["description"]
    assert "second one is drawn down first" in description
