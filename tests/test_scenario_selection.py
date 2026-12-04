import copy
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace

import pytest
from PySide6.QtCore import Qt

from pywr_editor import MainWindow
from pywr_editor.dialogs.run_scenarios.run_scenarios_dialog import RunScenariosDialog
from pywr_editor.model import scenario_selection as ss
from pywr_editor.utils.pywr_version import is_pywr_v1_installed
from tests.utils import model_path

V1_MODEL = {
    "metadata": {"title": "v1"},
    "timestepper": {"start": "2015-01-01", "end": "2015-01-05", "timestep": 1},
    "scenarios": [
        {"name": "a", "size": 3},
        {"name": "b", "size": 4, "ensemble_names": ["w", "x", "y", "z"]},
    ],
    "nodes": [
        {"name": "in", "type": "input", "max_flow": 5},
        {"name": "out", "type": "output", "max_flow": 5, "cost": -1},
    ],
    "edges": [["in", "out"]],
}

NEXT_DOMAIN = {
    "groups": [
        {"name": "a", "size": 3},
        {"name": "b", "size": 4, "labels": ["w", "x", "y", "z"]},
    ]
}


def config(dialect: str, model: dict) -> SimpleNamespace:
    """A stand-in for the model configuration, with what the module reads."""
    return SimpleNamespace(
        dialect=SimpleNamespace(key=dialect),
        json=copy.deepcopy(model),
        clean_json=copy.deepcopy(model),
    )


def next_model(**domain) -> dict:
    return {"scenarios": {**copy.deepcopy(NEXT_DOMAIN), **domain}}


class TestAvailable:
    def test_v1(self):
        found = ss.available_scenarios(config("v1", V1_MODEL))
        assert [s.name for s in found] == ["a", "b"]
        assert found[0].indices == [0, 1, 2]
        assert found[1].label(1) == "x"
        assert found[0].label(1) == "1"

    def test_v1_slice(self):
        model = copy.deepcopy(V1_MODEL)
        model["scenarios"][0]["slice"] = [1, None]
        found = ss.available_scenarios(config("v1", model))
        assert found[0].indices == [1, 2]
        assert found[0].size == 3

    def test_v1_invalid_entries_are_left_out(self):
        model = {"scenarios": [{"name": "a", "size": 0}, "x", {"size": 2}]}
        assert ss.available_scenarios(config("v1", model)) == []
        assert ss.available_scenarios(config("v1", {})) == []

    def test_next(self):
        found = ss.available_scenarios(config("next", next_model()))
        assert [s.name for s in found] == ["a", "b"]
        assert found[1].label(3) == "z"

    def test_next_subset(self):
        model = next_model()
        model["scenarios"]["groups"][0]["subset"] = {
            "type": "Indices",
            "indices": [2, 0],
        }
        found = ss.available_scenarios(config("next", model))
        assert found[0].indices == [2, 0]


class TestPrune:
    def available(self):
        return ss.available_scenarios(config("v1", V1_MODEL))

    def test_keeps_a_restriction(self):
        assert ss.prune({"a": [2, 0]}, self.available()) == {"a": [0, 2]}

    def test_drops_what_restricts_nothing(self):
        assert ss.prune({"a": [0, 1, 2]}, self.available()) == {}

    def test_drops_unknown_scenarios_and_indices(self):
        assert ss.prune({"zzz": [0], "a": [1, 7]}, self.available()) == {"a": [1]}

    def test_drops_empty_choices_and_bad_values(self):
        available = self.available()
        assert ss.prune({"a": []}, available) == {}
        assert ss.prune({"a": "x", "b": [True]}, available) == {}
        assert ss.prune(None, available) == {}
        assert ss.prune([1], available) == {}

    def test_choice_is_limited_to_the_scenarios_the_model_runs(self):
        model = copy.deepcopy(V1_MODEL)
        model["scenarios"][0]["slice"] = [0, 2]
        available = ss.available_scenarios(config("v1", model))
        assert ss.prune({"a": [0, 1, 2]}, available) == {}
        assert ss.prune({"a": [1, 2]}, available) == {"a": [1]}


class TestApply:
    def test_no_selection_does_not_change_the_model(self):
        for dialect, model in (("v1", V1_MODEL), ("next", next_model())):
            assert ss.apply_selection(dialect, model, {}) == model

    def test_the_model_is_not_changed(self):
        model = copy.deepcopy(V1_MODEL)
        ss.apply_selection("v1", model, {"a": [0]})
        assert model == V1_MODEL

    def test_v1_product(self):
        model = ss.apply_selection("v1", V1_MODEL, {"a": [0, 2], "b": [1]})
        assert model["scenario_combinations"] == [[0, 1], [2, 1]]

    def test_v1_other_scenarios_use_all_that_ran(self):
        model = ss.apply_selection("v1", V1_MODEL, {"a": [1]})
        assert model["scenario_combinations"] == [[1, 0], [1, 1], [1, 2], [1, 3]]

    def test_v1_existing_combinations_are_filtered(self):
        source = copy.deepcopy(V1_MODEL)
        source["scenario_combinations"] = [[0, 0], [1, 1], [2, 2], [2, 3]]
        model = ss.apply_selection("v1", source, {"a": [2]})
        assert model["scenario_combinations"] == [[2, 2], [2, 3]]

    def test_next_subset(self):
        model = ss.apply_selection("next", next_model(), {"b": [1, 3]})
        groups = model["scenarios"]["groups"]
        assert "subset" not in groups[0]
        assert groups[1]["subset"] == {"type": "Indices", "indices": [1, 3]}

    def test_next_combinations_are_filtered(self):
        source = next_model(
            combinations=[[0, "w"], [1, "x"], [2, "x"], [2, 3]],
        )
        model = ss.apply_selection("next", source, {"b": [1, 3], "a": [2]})
        assert model["scenarios"]["combinations"] == [[2, "x"], [2, 3]]

    def test_next_without_domain(self):
        assert ss.apply_selection("next", {"nodes": []}, {"a": [0]}) == {"nodes": []}


class TestCount:
    def test_v1(self):
        assert ss.count_combinations(config("v1", V1_MODEL), {}) == 12
        assert ss.count_combinations(config("v1", V1_MODEL), {"a": [0, 2]}) == 8
        assert (
            ss.count_combinations(config("v1", V1_MODEL), {"a": [0, 2], "b": [1]}) == 2
        )

    def test_v1_with_combinations(self):
        model = copy.deepcopy(V1_MODEL)
        model["scenario_combinations"] = [[0, 0], [1, 1], [2, 2]]
        assert ss.count_combinations(config("v1", model), {}) == 3
        assert ss.count_combinations(config("v1", model), {"a": [1, 2]}) == 2

    def test_next(self):
        assert ss.count_combinations(config("next", next_model()), {}) == 12
        assert ss.count_combinations(config("next", next_model()), {"b": [0, 1]}) == 6


class TestSaved:
    def test_load(self):
        assert ss.load_selection('{"a": [1]}') == {"a": [1]}
        for bad in ("", "{", "[1]", "null"):
            assert ss.load_selection(bad) == {}

    def test_run_model(self):
        model, selection = ss.run_model(config("v1", V1_MODEL), '{"a": [1], "q": [0]}')
        assert selection == {"a": [1]}
        assert len(model["scenario_combinations"]) == 4

    def test_run_model_without_a_choice(self):
        model, selection = ss.run_model(config("v1", V1_MODEL), "")
        assert selection == {}
        assert model == V1_MODEL

    def test_describe(self):
        available = ss.available_scenarios(config("v1", V1_MODEL))
        text = ss.describe({"b": [1, 2]}, available)
        assert text == "a: all 3; b: 2 of 4 (x, y)"
        text = ss.describe({"b": [0, 1, 2, 3, 3][:4]}, available)
        assert text == "a: all 3; b: 4 of 4 (w, x, y, z)"
        text = ss.describe({"a": [0]}, ss.available_scenarios(config("v1", V1_MODEL)))
        assert text.startswith("a: 1 of 3 (0)")


@pytest.mark.skipif(not is_pywr_v1_installed(), reason="pywr v1 is not installed")
def test_v1_model_runs_the_chosen_scenarios(tmp_path):
    """Tests that pywr v1 loads the combinations that the module sets."""
    from pywr.model import Model

    model, _ = ss.run_model(config("v1", V1_MODEL), '{"a": [0, 2], "b": [1]}')
    loaded = Model.load(model)
    loaded.setup()
    assert len(loaded.scenarios.combinations) == 2
    assert [list(c.indices) for c in loaded.scenarios.combinations] == [[0, 1], [2, 1]]
    loaded.run()

    # the model as it is runs every combination
    everything = Model.load(copy.deepcopy(V1_MODEL))
    everything.setup()
    assert len(everything.scenarios.combinations) == 12


PYWR_NEXT_PYTHON = os.environ.get("PYWR_NEXT_PYTHON")


@pytest.mark.skipif(not PYWR_NEXT_PYTHON, reason="PYWR_NEXT_PYTHON is not set")
def test_next_model_runs_the_chosen_scenarios(tmp_path):
    """Tests that pywr-next builds and runs a model with the subsets that the module
    sets."""
    base = json.loads(
        (model_path() / "pywr_next" / "simple1.json").read_text(encoding="utf-8")
    )
    base["scenarios"] = copy.deepcopy(NEXT_DOMAIN)
    model, _ = ss.run_model(config("next", base), '{"a": [0, 2], "b": [1]}')
    assert model["scenarios"]["groups"][0]["subset"]["indices"] == [0, 2]

    script = (
        "import json, sys, pywr\n"
        "d = json.load(open(sys.argv[1]))\n"
        "m = pywr.ModelSchema.from_json_string(json.dumps(d)).build(sys.argv[2], None)\n"
        "m.run('clp')\n"
        "print('ok')\n"
    )
    with tempfile.TemporaryDirectory() as folder:
        file = Path(folder) / "model.json"
        file.write_text(json.dumps(model), encoding="utf-8")
        shutil.copytree(
            model_path() / "pywr_next", Path(folder) / "data", dirs_exist_ok=True
        )
        result = subprocess.run(
            [
                PYWR_NEXT_PYTHON,
                "-I",
                "-c",
                script,
                str(file),
                str(model_path() / "pywr_next"),
            ],
            capture_output=True,
            text=True,
            timeout=120,
        )
    assert result.returncode == 0, result.stderr
    assert "ok" in result.stdout


@pytest.fixture
def window(qtbot, tmp_path) -> MainWindow:
    model_file = tmp_path / "model.json"
    model_file.write_text(json.dumps(V1_MODEL), encoding="utf-8")
    window = MainWindow(str(model_file))
    window.hide()
    window.editor_settings.save_run_scenarios({})
    yield window
    window.editor_settings.save_run_scenarios({})
    window.model_config.reset_change_flag()
    window.close()


class TestSettings:
    def test_round_trip(self, window):
        settings = window.editor_settings
        assert settings.run_scenarios == ""
        settings.save_run_scenarios({"a": [0, 2]})
        assert json.loads(settings.run_scenarios) == {"a": [0, 2]}
        settings.save_run_scenarios({})
        assert settings.run_scenarios == ""


class TestDialog:
    def test_lists_the_scenarios(self, window):
        dialog = RunScenariosDialog(window)
        assert set(dialog.lists) == {"a", "b"}
        assert dialog.lists["a"].count() == 3
        assert dialog.lists["b"].item(1).text() == "1: x"
        assert dialog.selection() == {}
        assert "12 combinations" in dialog.summary.text()
        assert dialog.save_button.isEnabled()

    def test_choose_and_save(self, window):
        dialog = RunScenariosDialog(window)
        dialog.lists["a"].item(1).setCheckState(Qt.CheckState.Unchecked)
        dialog.lists["b"].item(0).setCheckState(Qt.CheckState.Unchecked)
        assert dialog.selection() == {"a": [0, 2], "b": [1, 2, 3]}
        assert "6 combinations" in dialog.summary.text()
        dialog.on_save()
        assert json.loads(window.editor_settings.run_scenarios) == {
            "a": [0, 2],
            "b": [1, 2, 3],
        }
        assert "a: 2 of 3" in window.app_actions.get("run-scenarios").toolTip()

        # the choice is shown again
        again = RunScenariosDialog(window)
        assert again.selection() == {"a": [0, 2], "b": [1, 2, 3]}
        again.on_reset()
        assert again.selection() == {}

    def test_one_scenario_is_needed(self, window):
        dialog = RunScenariosDialog(window)
        dialog.set_all("a", False)
        assert not dialog.save_button.isEnabled()
        assert '"a"' in dialog.message.text()
        dialog.on_save()
        assert window.editor_settings.run_scenarios == ""
        dialog.set_all("a", True)
        assert dialog.save_button.isEnabled()
        assert dialog.message.text() == ""

    def test_everything_ticked_restricts_nothing(self, window):
        window.editor_settings.save_run_scenarios({"a": [1]})
        dialog = RunScenariosDialog(window)
        dialog.on_reset()
        dialog.on_save()
        assert window.editor_settings.run_scenarios == ""


class TestWindow:
    def test_action(self, window):
        action = window.app_actions.get("run-scenarios")
        assert action.isEnabled()
        assert "all" in action.toolTip()

    def test_action_is_disabled_without_scenarios(self, qtbot, tmp_path):
        model_file = tmp_path / "model.json"
        model = copy.deepcopy(V1_MODEL)
        del model["scenarios"]
        model_file.write_text(json.dumps(model), encoding="utf-8")
        window = MainWindow(str(model_file))
        window.hide()
        action = window.app_actions.get("run-scenarios")
        assert not action.isEnabled()
        assert "no scenarios" in action.toolTip()
        window.model_config.reset_change_flag()
        window.close()

    def test_action_is_disabled_during_a_run(self, window):
        window.is_model_running = True
        window.update_run_scenarios_action()
        assert not window.app_actions.get("run-scenarios").isEnabled()
        window.is_model_running = False
        window.update_run_scenarios_action()
        assert window.app_actions.get("run-scenarios").isEnabled()

    def test_the_run_gets_the_choice(self, window):
        window.editor_settings.save_run_scenarios({"a": [0], "b": [3]})
        worker = window.model_config.dialect.create_run_worker(
            window.run_widget, end_date=None, run_to_date=None
        )
        assert worker.scenario_selection == {"a": [0], "b": [3]}
        assert worker.model_config["scenario_combinations"] == [[0, 3]]
        # the model of the editor is unchanged
        assert "scenario_combinations" not in window.model_config.json
