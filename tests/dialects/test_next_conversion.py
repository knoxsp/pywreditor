import json
import os
import shutil
from pathlib import Path

import pytest
from PySide6.QtWidgets import QMessageBox

from pywr_editor import MainWindow
from pywr_editor.dialects.next import conversion
from pywr_editor.dialogs.convert.convert_dialog import ConvertDialog
from pywr_editor.model import ModelConfig
from tests.utils import model_path

V1_MODEL = model_path() / "model_1.json"
REAL = pytest.mark.skipif(
    not os.environ.get("PYWR_NEXT_PYTHON"),
    reason="PYWR_NEXT_PYTHON is not set to a Python with pywr-next",
)


def test_humanise_error():
    assert conversion.humanise_error("MissingAttribute") == "Missing attribute"
    assert conversion.humanise_error("UnrecognisedType") == "Unrecognised type"
    assert conversion.humanise_error(None) == "Not converted"


def test_default_file(tmp_path):
    assert (
        conversion.default_file(tmp_path / "model.json") == tmp_path / "model_next.json"
    )
    assert conversion.default_file(None) is None


def test_count_components():
    model = {"network": {"nodes": [1, 2], "edges": [1], "parameters": []}}
    assert conversion.count_components(model) == {
        "nodes": 2,
        "edges": 1,
        "parameters": 0,
        "tables": 0,
    }
    assert conversion.count_components({})["nodes"] == 0


@pytest.fixture
def v1_file(tmp_path) -> Path:
    file = tmp_path / "model.json"
    shutil.copy(V1_MODEL, file)
    return file


@REAL
def test_convert_a_real_model(v1_file):
    model = ModelConfig(str(v1_file))
    v1_nodes = {n["name"]: n for n in model.json["nodes"]}
    result = conversion.convert_model(os.environ["PYWR_NEXT_PYTHON"], model.json)
    network = result.model["network"]
    names = {n["meta"]["name"] for n in network["nodes"]}
    assert names == set(v1_nodes)
    assert len(network["edges"]) == len(model.json["edges"])
    # the schematic positions are kept
    for node in network["nodes"]:
        name = node["meta"]["name"]
        expected = v1_nodes[name]["position"]["schematic"]
        assert node["meta"]["position"]["schematic"] == expected
    # the custom parameters cannot be converted
    problems = {(e.component, e.name) for e in result.errors}
    assert ("parameter", "custom_param") in problems
    assert all(e.error for e in result.errors)


@REAL
def test_positions_and_styles_survive_the_conversion(tmp_path, v1_file):
    """
    Tests that every kind of position of a pywr v1 node reaches the pywr-next model,
    with the footprint of the node in the sidecar and its style in its tags: the
    editor splits the v1 model as a v1 model and merges the editor data into the
    converted model as a pywr-next model.
    """
    footprint = {
        "type": "Polygon",
        "coordinates": [[[0, 0], [4, 0], [4, 4], [0, 4], [0, 0]]],
    }
    model = ModelConfig(str(v1_file))
    model.json["nodes"].append({"name": "Without position", "type": "Link"})
    first, second, third = (n["name"] for n in model.json["nodes"][-3:])
    model.json["nodes"][-3]["position"] = {
        "schematic": [10, 20],
        "geographic": footprint,
        "node_color": "red",
    }
    model.json["nodes"][-2]["position"] = {"geographic": [-1.5, 52.0]}
    model.json["nodes"][-1].pop("position", None)

    result = conversion.convert_model(os.environ["PYWR_NEXT_PYTHON"], model.json)
    nodes = {n["meta"]["name"]: n["meta"] for n in result.model["network"]["nodes"]}
    assert nodes[first]["position"]["schematic"] == [10, 20]
    assert nodes[first]["position"]["geographic"] == footprint
    assert nodes[first]["tags"]["editor:node_color"] == "red"
    assert nodes[second]["position"] == {"geographic": [-1.5, 52.0]}
    assert "position" not in nodes[third]

    target = tmp_path / "model_next.json"
    conversion.save_converted_model(result.model, target)
    saved = json.loads(target.read_text())
    saved_nodes = {n["meta"]["name"]: n["meta"] for n in saved["network"]["nodes"]}
    # pywr-next only reads a point in the position of a node
    assert saved_nodes[first]["position"]["geographic"] == pytest.approx([2.0, 2.0])

    reopened = ModelConfig(str(target))
    assert reopened.load_error is None
    reopened_nodes = {
        n["meta"]["name"]: n["meta"] for n in reopened.json["network"]["nodes"]
    }
    assert reopened_nodes[first]["position"]["geographic"] == footprint
    assert reopened_nodes[first]["position"]["schematic"] == [10, 20]


@REAL
def test_save_and_open_the_converted_model(tmp_path, v1_file):
    model = ModelConfig(str(v1_file))
    result = conversion.convert_model(os.environ["PYWR_NEXT_PYTHON"], model.json)
    target = tmp_path / "model_next.json"
    conversion.save_converted_model(result.model, target)

    converted = ModelConfig(str(target))
    assert converted.dialect.key == "next"
    assert converted.load_error is None
    assert set(converted.nodes.names) == set(model.nodes.names)
    # the original model is not touched
    assert json.loads(v1_file.read_text())["nodes"]


def test_the_editor_data_goes_to_the_new_model(tmp_path, v1_file, monkeypatch):
    """
    Tests that the shapes and the style of the nodes of the pywr v1 model are in the
    new model, with the style in the tags.
    """
    model = ModelConfig(str(v1_file))
    name = model.nodes.names[0]
    model.json["pywr_editor"] = {
        "shapes": [{"type": "text", "text": "Hello"}],
    }
    for node in model.json["nodes"]:
        if node["name"] == name:
            node.setdefault("position", {})["node_color"] = "red"

    converted = {
        "metadata": {"title": "t"},
        "time": {
            "start": "2000-01-01",
            "end": "2000-01-02",
            "timestep": {"type": "Days", "days": 1},
        },
        "network": {
            "nodes": [
                {"type": "Link", "meta": {"name": n, "position": {"schematic": [1, 2]}}}
                for n in model.nodes.names
            ],
            "edges": [],
        },
    }
    reply = {"model": converted, "errors": []}

    class Process:
        returncode = 0
        stdout = "\n" + json.dumps(reply)
        stderr = ""

    monkeypatch.setattr(conversion.subprocess, "run", lambda *a, **k: Process())
    result = conversion.convert_model("python", model.json)
    editor = result.model["pywr_editor"]
    assert editor["shapes"] == [{"type": "text", "text": "Hello"}]
    first = next(
        n for n in result.model["network"]["nodes"] if n["meta"]["name"] == name
    )
    assert first["meta"]["tags"]["editor:node_color"] == "red"

    target = tmp_path / "out" / "model_next.json"
    target.parent.mkdir()
    conversion.save_converted_model(result.model, target)
    saved = json.loads(target.read_text())
    assert "pywr_editor" not in saved
    sidecar = json.loads(
        (target.parent / ".pywr-editor" / "model_next.json.json").read_text()
    )
    assert sidecar["shapes"] == [{"type": "text", "text": "Hello"}]
    reloaded = ModelConfig(str(target))
    assert reloaded.dialect.key == "next"
    assert reloaded.json["pywr_editor"]["shapes"] == [{"type": "text", "text": "Hello"}]


def test_a_failing_conversion_raises(monkeypatch, v1_file):
    class Process:
        returncode = 1
        stdout = ""
        stderr = "ModuleNotFoundError: No module named 'pywr'"

    monkeypatch.setattr(conversion.subprocess, "run", lambda *a, **k: Process())
    with pytest.raises(RuntimeError, match="No module named"):
        conversion.convert_model("python", ModelConfig(str(v1_file)).json)

    class Garbage:
        returncode = 0
        stdout = "not json"
        stderr = ""

    monkeypatch.setattr(conversion.subprocess, "run", lambda *a, **k: Garbage())
    with pytest.raises(RuntimeError, match="did not return"):
        conversion.convert_model("python", ModelConfig(str(v1_file)).json)

    def missing(*args, **kwargs):
        raise FileNotFoundError("no python")

    monkeypatch.setattr(conversion.subprocess, "run", missing)
    with pytest.raises(RuntimeError, match="could not be started"):
        conversion.convert_model("python", ModelConfig(str(v1_file)).json)


def make_result() -> conversion.ConversionResult:
    return conversion.ConversionResult(
        model={
            "metadata": {"title": "t"},
            "time": {
                "start": "2000-01-01",
                "end": "2000-01-02",
                "timestep": {"type": "Days", "days": 1},
            },
            "network": {
                "nodes": [{"type": "Link", "meta": {"name": "a"}}],
                "edges": [],
            },
        },
        errors=[
            conversion.ConversionError("parameter", "p", "table", "Missing attribute"),
            conversion.ConversionError("node", "n", None, "Unrecognised type"),
        ],
    )


class TestDialog:
    def test_shows_the_problems(self, qtbot, v1_file):
        dialog = ConvertDialog(make_result(), ModelConfig(str(v1_file)))
        qtbot.addWidget(dialog)
        assert dialog.table.rowCount() == 2
        assert dialog.table.item(0, 1).text() == "p"
        assert dialog.table.item(0, 2).text() == "table"
        assert dialog.table.item(1, 3).text() == "Unrecognised type"
        assert "2 components could not be converted" in dialog.errors_label.text()
        assert dialog.path.text().endswith("model_next.json")

    def test_no_problems(self, qtbot, v1_file):
        result = make_result()
        result.errors = []
        dialog = ConvertDialog(result, ModelConfig(str(v1_file)))
        qtbot.addWidget(dialog)
        assert dialog.errors_label.text() == "Everything was converted."
        assert not dialog.table.isVisibleTo(dialog)

    def test_save(self, qtbot, v1_file, tmp_path):
        dialog = ConvertDialog(make_result(), ModelConfig(str(v1_file)))
        qtbot.addWidget(dialog)
        assert dialog.save()
        assert dialog.saved_file == tmp_path / "model_next.json"
        assert json.loads(dialog.saved_file.read_text())["network"]["nodes"]

    def test_refuses_the_original_file_and_an_empty_path(self, qtbot, v1_file):
        original = v1_file.read_text()
        dialog = ConvertDialog(make_result(), ModelConfig(str(v1_file)))
        qtbot.addWidget(dialog)
        dialog.path.setText(str(v1_file))
        assert not dialog.save()
        assert "original" in dialog.message.text()
        assert v1_file.read_text() == original
        dialog.path.setText("")
        assert not dialog.save()
        assert "Enter where" in dialog.message.text()

    def test_asks_before_replacing(self, qtbot, v1_file, tmp_path, monkeypatch):
        target = tmp_path / "model_next.json"
        target.write_text("old")
        dialog = ConvertDialog(make_result(), ModelConfig(str(v1_file)))
        qtbot.addWidget(dialog)
        monkeypatch.setattr(
            "pywr_editor.dialogs.convert.convert_dialog.QMessageBox.question",
            staticmethod(lambda *args: QMessageBox.StandardButton.No),
        )
        assert not dialog.save()
        assert target.read_text() == "old"
        monkeypatch.setattr(
            "pywr_editor.dialogs.convert.convert_dialog.QMessageBox.question",
            staticmethod(lambda *args: QMessageBox.StandardButton.Yes),
        )
        assert dialog.save()
        assert target.read_text() != "old"


def test_the_button_is_for_v1_models_only(qtbot, v1_file, tmp_path):
    window = MainWindow(str(v1_file))
    window.hide()
    assert window.app_actions.get("convert-model").isVisible()
    window.model_config.reset_change_flag()
    window.close()

    next_file = tmp_path / "next.json"
    shutil.copy(model_path() / "pywr_next" / "time-series.json", next_file)
    window = MainWindow(str(next_file))
    window.hide()
    assert not window.app_actions.get("convert-model").isVisible()
    assert not window.app_actions.get("convert-model").isEnabled()
    window.model_config.reset_change_flag()
    window.close()


class Completed:
    def __init__(self, returncode=0, stdout="", stderr="", model=None, errors=None):
        self.returncode = returncode
        self.stderr = stderr
        self.stdout = stdout or "\n" + json.dumps(
            {"model": model or {"network": {"nodes": []}}, "errors": errors or []}
        )


ROW = {"component": "Parameter", "name": "p", "attribute": None, "error": "Missing"}


class TestResolved:
    ERRORS = [
        conversion.ConversionError("parameter", "p", None, "Unrecognised type"),
        conversion.ConversionError("parameter", "q", "table", "Missing attribute"),
        conversion.ConversionError("node", "n", None, "Unrecognised type"),
        conversion.ConversionError("table", "t", None, "Unrecognised type"),
        conversion.ConversionError("edge", "e", None, "Unrecognised type"),
        conversion.ConversionError("scenarios", None, None, "Unrecognised type"),
    ]

    @staticmethod
    def model(**lists) -> dict:
        return {
            "network": {
                key: [{"meta": {"name": n}} for n in names]
                for key, names in lists.items()
            }
        }

    def test_a_component_the_script_added_is_resolved(self):
        model = self.model(parameters=["p"], nodes=["n"], tables=["t"])
        remaining, resolved = conversion.unresolved(self.ERRORS, model)
        assert [e.name for e in resolved] == ["p", "n", "t"]
        # an attribute error, an edge and the scenarios cannot be resolved by name
        assert [e.component for e in remaining] == ["parameter", "edge", "scenarios"]

    def test_a_virtual_node_resolves_a_node_and_an_output_a_recorder(self):
        errors = [
            conversion.ConversionError("node", "v", None, "x"),
            conversion.ConversionError("recorder", "r", None, "x"),
        ]
        model = self.model(virtual_nodes=["v"], outputs=["r"])
        assert conversion.unresolved(errors, model) == ([], errors)

    def test_nothing_is_resolved_when_the_model_lacks_them(self):
        remaining, resolved = conversion.unresolved(self.ERRORS, {})
        assert remaining == self.ERRORS and resolved == []

    def test_a_name_of_another_kind_does_not_resolve(self):
        remaining, _ = conversion.unresolved(
            [conversion.ConversionError("parameter", "p", None, "x")],
            self.model(nodes=["p"]),
        )
        assert len(remaining) == 1


class TestScript:
    def test_without_a_script_nothing_changes(self, monkeypatch, v1_file):
        calls = []

        def run(command, **kwargs):
            calls.append((command, kwargs))
            return Completed(errors=[ROW])

        monkeypatch.setattr(conversion.subprocess, "run", run)
        result = conversion.convert_model("python", ModelConfig(str(v1_file)).json)
        command, kwargs = calls[0]
        assert command == ["python", "-c", conversion.CONVERT_PROGRAM]
        assert kwargs["cwd"] is None
        assert result.script is None and result.resolved == []
        assert [e.name for e in result.errors] == ["p"]

    def test_the_script_runs_in_the_model_folder(self, monkeypatch, v1_file, tmp_path):
        script = tmp_path / "adjust.py"
        script.write_text("def adjust(model, errors):\n    pass\n")
        calls = []

        def run(command, **kwargs):
            calls.append((command, kwargs))
            return Completed(
                model={"network": {"parameters": [{"meta": {"name": "p"}}]}},
                errors=[ROW, {**ROW, "name": "other"}],
            )

        monkeypatch.setattr(conversion.subprocess, "run", run)
        result = conversion.convert_model(
            "python",
            ModelConfig(str(v1_file)).json,
            script=script,
            cwd=v1_file.parent,
        )
        command, kwargs = calls[0]
        assert command[-1] == str(script.resolve())
        assert kwargs["cwd"] == str(v1_file.parent)
        assert result.script == str(script)
        assert [e.name for e in result.resolved] == ["p"]
        assert [e.name for e in result.errors] == ["other"]

    def test_a_missing_script_stops_before_the_conversion(self, monkeypatch, v1_file):
        monkeypatch.setattr(
            conversion.subprocess,
            "run",
            lambda *a, **k: pytest.fail("the conversion ran"),
        )
        with pytest.raises(conversion.ConversionScriptError, match="does not exist"):
            conversion.convert_model(
                "python", ModelConfig(str(v1_file)).json, script="/nowhere/a.py"
            )

    def test_a_failing_script_aborts_with_its_traceback(
        self, monkeypatch, v1_file, tmp_path
    ):
        script = tmp_path / "adjust.py"
        script.write_text("")
        trace = (
            'Traceback (most recent call last):\n  File "adjust.py"\nValueError: bad'
        )
        monkeypatch.setattr(
            conversion.subprocess,
            "run",
            lambda *a, **k: Completed(
                returncode=conversion.SCRIPT_FAILED, stderr=trace
            ),
        )
        with pytest.raises(conversion.ConversionScriptError) as caught:
            conversion.convert_model(
                "python", ModelConfig(str(v1_file)).json, script=script
            )
        message = str(caught.value)
        assert "adjust.py failed" in message and "ValueError: bad" in message
        assert isinstance(caught.value, RuntimeError)

    def test_another_failure_with_a_script_is_not_blamed_on_it(
        self, monkeypatch, v1_file, tmp_path
    ):
        script = tmp_path / "adjust.py"
        script.write_text("")
        monkeypatch.setattr(
            conversion.subprocess,
            "run",
            lambda *a, **k: Completed(returncode=1, stderr="No module named pywr"),
        )
        with pytest.raises(RuntimeError, match="No module named") as caught:
            conversion.convert_model(
                "python", ModelConfig(str(v1_file)).json, script=script
            )
        assert not isinstance(caught.value, conversion.ConversionScriptError)

    def test_the_program_and_the_exit_code_agree(self):
        assert f"sys.exit({conversion.SCRIPT_FAILED})" in conversion.CONVERT_PROGRAM


def write(tmp_path, text: str) -> Path:
    script = tmp_path / "adjust.py"
    script.write_text(text)
    return script


@REAL
class TestRealScript:
    @staticmethod
    def v1(extra: dict | None = None) -> dict:
        model = json.loads(json.dumps(ModelConfig(str(V1_MODEL)).json))
        model["parameters"]["mystery"] = {"type": "someunknownparametertype"}
        model["parameters"].update(extra or {})
        return model

    def convert(self, script=None):
        return conversion.convert_model(
            os.environ["PYWR_NEXT_PYTHON"], self.v1(), script=script
        )

    def test_without_a_script_the_parameter_is_not_converted(self):
        result = self.convert()
        assert "mystery" in [e.name for e in result.errors]
        assert result.resolved == []

    def test_a_script_adds_what_was_not_converted(self, tmp_path):
        script = write(
            tmp_path,
            "def adjust(model, errors):\n"
            "    names = [e['name'] for e in errors if e['component'] == 'Parameter']\n"
            "    assert 'mystery' in names\n"
            "    model['network']['parameters'].append(\n"
            "        {'meta': {'name': 'mystery'}, 'type': 'Constant',\n"
            "         'value': {'type': 'Literal', 'value': 1.0}}\n"
            "    )\n",
        )
        result = self.convert(script)
        assert "mystery" in [e.name for e in result.resolved]
        assert "mystery" not in [e.name for e in result.errors]
        # the other components that did not convert are still reported
        assert result.errors
        names = [p["meta"]["name"] for p in result.model["network"]["parameters"]]
        assert "mystery" in names

    def test_a_script_can_return_the_model(self, tmp_path):
        script = write(
            tmp_path,
            "def adjust(model, errors):\n"
            "    model = dict(model)\n"
            "    model['metadata'] = {**model['metadata'], 'title': 'Adjusted'}\n"
            "    return model\n",
        )
        assert self.convert(script).model["metadata"]["title"] == "Adjusted"

    def test_a_failing_script_shows_its_traceback(self, tmp_path):
        script = write(tmp_path, "def adjust(model, errors):\n    return 1 / 0\n")
        with pytest.raises(conversion.ConversionScriptError) as caught:
            self.convert(script)
        assert "ZeroDivisionError" in str(caught.value)
        assert "adjust.py" in str(caught.value)

    def test_a_script_without_the_function_is_refused(self, tmp_path):
        script = write(tmp_path, "x = 1\n")
        with pytest.raises(conversion.ConversionScriptError, match="adjust"):
            self.convert(script)

    def test_a_script_returning_something_else_is_refused(self, tmp_path):
        script = write(tmp_path, "def adjust(model, errors):\n    return [1]\n")
        with pytest.raises(
            conversion.ConversionScriptError, match="dictionary or None"
        ):
            self.convert(script)

    def test_a_script_that_prints_does_not_break_the_conversion(self, tmp_path):
        script = write(
            tmp_path, "print('hello')\ndef adjust(model, errors):\n    print('x')\n"
        )
        assert self.convert(script).model["network"]["nodes"]

    def test_the_script_runs_in_the_folder_given_and_finds_its_modules(self, tmp_path):
        (tmp_path / "helper.py").write_text("TITLE = 'From the helper'\n")
        (tmp_path / "data.txt").write_text("Read from the folder")
        script = write(
            tmp_path,
            "import helper\n"
            "def adjust(model, errors):\n"
            "    model['metadata']['title'] = helper.TITLE + ': ' + open('data.txt').read()\n",
        )
        result = conversion.convert_model(
            os.environ["PYWR_NEXT_PYTHON"], self.v1(), script=script, cwd=tmp_path
        )
        assert (
            result.model["metadata"]["title"] == "From the helper: Read from the folder"
        )


def convert_window(qtbot, v1_file, monkeypatch, result_or_error):
    from pywr_editor.dialogs.convert import convert_dialog

    window = MainWindow(str(v1_file))
    window.hide()
    seen = []

    class Environment:
        python = "python"

    monkeypatch.setattr(
        "pywr_editor.dialogs.environments.install_dialog.ensure_pywr_next",
        lambda *a, **k: Environment(),
    )

    def convert(python, model, **kwargs):
        seen.append(kwargs)
        if isinstance(result_or_error, Exception):
            raise result_or_error
        return result_or_error

    monkeypatch.setattr(convert_dialog.conversion, "convert_model", convert)
    return window, convert_dialog, seen


class TestDialogScript:
    def test_the_dialog_reports_what_the_script_resolved(self, qtbot, v1_file):
        result = make_result()
        result.script = "/x/adjust.py"
        result.resolved = [conversion.ConversionError("parameter", "z", None, "x")]
        dialog = ConvertDialog(result, ModelConfig(str(v1_file)))
        qtbot.addWidget(dialog)
        text = dialog.errors_label.text()
        assert "The script adjust.py ran" in text
        assert "1 of the 3 components" in text
        assert "2 components still not converted" in text
        assert dialog.table.rowCount() == 2
        assert dialog.script_path.text() == "/x/adjust.py"

    def test_everything_converted_by_the_script(self, qtbot, v1_file):
        result = make_result()
        result.script = "/x/adjust.py"
        result.resolved, result.errors = result.errors, []
        dialog = ConvertDialog(result, ModelConfig(str(v1_file)))
        qtbot.addWidget(dialog)
        assert "2 of the 2" in dialog.errors_label.text()
        assert not dialog.table.isVisibleTo(dialog)

    def test_without_a_script_the_label_is_unchanged(self, qtbot, v1_file):
        dialog = ConvertDialog(make_result(), ModelConfig(str(v1_file)))
        qtbot.addWidget(dialog)
        assert "2 components could not be converted" in dialog.errors_label.text()
        assert dialog.script_path.text() == ""

    def test_convert_to_next_passes_the_script_and_remembers_it(
        self, qtbot, v1_file, monkeypatch
    ):
        window, module, seen = convert_window(
            qtbot, v1_file, monkeypatch, make_result()
        )
        dialog = module.convert_to_next(window, script="/x/adjust.py")
        qtbot.addWidget(dialog)
        assert seen[0]["script"] == "/x/adjust.py"
        assert seen[0]["cwd"] == v1_file.parent
        assert window.editor_settings.conversion_script == "/x/adjust.py"
        # the saved script is used the next time
        module.convert_to_next(window).close()
        assert seen[1]["script"] == "/x/adjust.py"
        # an empty path means no script, and forgets the saved one
        module.convert_to_next(window, script="").close()
        assert seen[2]["script"] is None
        assert window.editor_settings.conversion_script == ""
        dialog.close()
        window.model_config.reset_change_flag()
        window.close()

    def test_a_failing_script_shows_the_traceback_and_converts_nothing(
        self, qtbot, v1_file, monkeypatch
    ):
        error = conversion.ConversionScriptError(
            "The script a.py failed:\nValueError: x"
        )
        window, module, seen = convert_window(qtbot, v1_file, monkeypatch, error)
        assert module.convert_to_next(window, script="/x/a.py") is None
        box = window.conversion_error_box
        assert "script that adjusts the model failed" in box.text()
        assert "ValueError: x" in box.detailedText()
        # the failed script is not remembered
        assert window.editor_settings.conversion_script == ""
        box.close()
        window.model_config.reset_change_flag()
        window.close()

    def test_convert_again_replaces_the_dialog(self, qtbot, v1_file, monkeypatch):
        window, module, seen = convert_window(
            qtbot, v1_file, monkeypatch, make_result()
        )
        first = module.convert_to_next(window)
        first.script_path.setText("/x/adjust.py")
        first.convert_again()
        assert seen[-1]["script"] == "/x/adjust.py"
        assert not first.isVisible()
        window.model_config.reset_change_flag()
        window.close()
