import getpass
import json
import socket
from pathlib import Path

import pytest
from PySide6.QtCore import QUrl
from PySide6.QtGui import QDesktopServices, QGuiApplication, QImage, QPixmap
from PySide6.QtWidgets import QDockWidget

from pywr_editor import MainWindow
from pywr_editor.bug_report import (
    BUG_REPORT_REPOSITORY,
    build_report,
    build_snapshot,
    cleanup_temp_files,
    get_last_error,
    grab_window,
    issue_url,
    record_error,
    report,
    save_temp_screenshot,
)
from pywr_editor.bug_report import screenshot as screenshot_module
from pywr_editor.bug_report.dialog import BugReportDialog
from pywr_editor.bug_report.report import (
    empty_issue_url,
    reduce_path,
    sanitise_error,
    sanitise_message,
)
from pywr_editor.model import ModelConfig
from tests.utils import resolve_model_path

USER = "tester_jdoe_xx"
HOST = "hostname-zz-99"
NAMES = [
    "ZebraQuaggaNode",
    "XylophoneParam",
    "OkapiTable",
    "NarwhalRecorder",
    "Gnu scenario",
]
FOLDER = "PlatypusFolder"
FILE_STEM = "modelPineappleFile"
DATA_FILE = "walrus_secret_data.csv"


@pytest.fixture(autouse=True)
def identity(monkeypatch, tmp_path):
    monkeypatch.setattr(getpass, "getuser", lambda: USER)
    monkeypatch.setattr(socket, "gethostname", lambda: HOST)
    monkeypatch.setattr(Path, "home", staticmethod(lambda: tmp_path / "homeqq_dir"))
    record_error("")


def v1_model(tmp_path) -> ModelConfig:
    folder = tmp_path / FOLDER
    folder.mkdir()
    model = {
        "metadata": {"title": "t", "minimum_version": "0.1"},
        "timestepper": {"start": "2020-01-01", "end": "2020-01-10", "timestep": 1},
        "scenarios": [{"name": NAMES[4], "size": 2}],
        "tables": {NAMES[2]: {"url": f"/data/{DATA_FILE}"}},
        "nodes": [
            {
                "name": NAMES[0],
                "type": "Link",
                "max_flow": NAMES[1],
                "position": {"schematic": [0, 0]},
            },
            {
                "name": "Output node",
                "type": "MyCustomNodeType",
                "position": {"schematic": [1, 1]},
            },
        ],
        "edges": [],
        "parameters": {
            NAMES[1]: {"type": "constant", "value": 12345.678},
            "p2": {"type": "MyCustomParameterClass", "value": 1},
        },
        "recorders": {NAMES[3]: {"type": "numpyarraynode", "node": NAMES[0]}},
    }
    path = folder / f"{FILE_STEM}.json"
    path.write_text(json.dumps(model))
    return ModelConfig(str(path))


def leaks(text: str, tmp_path) -> list[str]:
    forbidden = [
        *NAMES,
        USER,
        HOST,
        FOLDER,
        FILE_STEM,
        DATA_FILE,
        str(tmp_path),
        str(Path.home()),
        "12345.678",
    ]
    return [item for item in forbidden if item in text]


ERROR = f"""Traceback (most recent call last):
  File "{Path.home()}/code/{FOLDER}/script.py", line 3, in run
    value = model["{NAMES[0]}"]["secret"]
  File "/venv/lib/python3.12/site-packages/pywr/model.py", line 10, in load
    raise KeyError(name)
  File "/opt/editor/pywr_editor/main_window.py", line 99, in go
    pass
KeyError: '{NAMES[0]}'
ValueError: cannot read /data/{DATA_FILE} for {USER} on {HOST}: value 12345.678
"""


class TestSanitising:
    def test_a_message_loses_names_paths_and_numbers(self):
        text = sanitise_message(
            "The node \"Foo bar\" refers to 'baz' in /a/b/c.csv with value 12.5e3 and 7"
        )
        assert "Foo" not in text and "baz" not in text and "c.csv" not in text
        assert "12.5" not in text and "7" not in text
        assert "<name>" in text and "<path>" in text and "<n>" in text

    def test_paths_are_reduced_to_the_editor_and_packages(self):
        assert reduce_path("/venv/lib/site-packages/pywr/model.py") == "pywr/model.py"
        assert reduce_path("C:\\x\\pywr_editor\\main_window.py") == (
            "pywr_editor/main_window.py"
        )
        assert reduce_path("/home/user/mycode/script.py") == "<path>"

    def test_the_stack_trace_is_cleaned(self, tmp_path):
        cleaned = sanitise_error(ERROR, report.secrets_of(None))
        assert 'File "pywr/model.py", line 10, in load' in cleaned
        assert 'File "pywr_editor/main_window.py", line 99, in go' in cleaned
        assert 'File "<path>", line 3, in run' in cleaned
        # the source lines are dropped
        assert "raise KeyError" not in cleaned and 'model["' not in cleaned
        assert leaks(cleaned, tmp_path) == []
        assert "KeyError:" in cleaned


class TestSnapshot:
    def test_nothing_private_is_in_the_report_of_a_v1_model(self, tmp_path):
        model = v1_model(tmp_path)
        snapshot = build_snapshot(model, ERROR)
        text = build_report(
            snapshot,
            f"It fails on {NAMES[0]} for {USER}@{HOST} in {tmp_path}",
            report.secrets_of(model),
        )
        assert leaks(text, tmp_path) == []
        assert "## Description" in text and "<removed>" in text

    def test_the_structure_is_counts_by_core_type(self, tmp_path):
        model = v1_model(tmp_path)
        structure = build_snapshot(model).structure
        assert structure["Format"] == model.dialect.label
        assert structure["Nodes"] == "2"
        assert "'Link': 1" in structure["Nodes by type"]
        assert "'custom': 1" in structure["Nodes by type"]
        assert "MyCustomNodeType" not in str(structure)
        assert "MyCustomParameterClass" not in str(structure)
        assert structure["Tables"] == "1" and structure["Recorders"] == "1"

    def test_the_environment(self):
        environment = build_snapshot(None).environment
        for key in ("Editor version", "Build", "Operating system", "Python", "Qt"):
            assert environment[key]
        assert environment["Build"] in ("source", "frozen")

    def test_a_pywr_v2_model(self, tmp_path):
        model = ModelConfig(resolve_model_path("pywr_next/agg-storage1.json"))
        snapshot = build_snapshot(model, "RuntimeError: node 'supply1' failed")
        text = build_report(snapshot, "", report.secrets_of(model))
        for name in ("supply1", "storage1", "demand1", "agg-storage1"):
            assert name not in text
        assert snapshot.structure["Nodes"] == "6"

    def test_no_model(self, tmp_path):
        snapshot = build_snapshot(None, None)
        assert snapshot.structure == {"Model": "none open"}
        text = build_report(snapshot, "")
        assert "None" in text and "_Not provided_" in text

    def test_the_diagnostics_have_no_names(self, tmp_path):
        model = v1_model(tmp_path)
        model.json["nodes"][0]["max_flow"] = "MissingParameterName"
        lines = build_snapshot(model).diagnostics
        assert any("does not exist" in line for line in lines)
        assert not any("MissingParameterName" in line for line in lines)


class TestIssueUrl:
    def test_the_repository_is_one_constant(self, monkeypatch):
        assert issue_url("t", "b").startswith(
            f"https://github.com/{BUG_REPORT_REPOSITORY}/issues/new?title=t&body=b"
        )
        monkeypatch.setattr(report, "BUG_REPORT_REPOSITORY", "someone/else")
        assert "github.com/someone/else/issues/new" in issue_url("t", "b")

    def test_the_text_is_encoded(self):
        url = issue_url("a b", "line 1\n## x & y")
        assert "title=a%20b" in url and "%0A%23%23%20x%20%26%20y" in url

    def test_a_long_report_has_no_url(self):
        assert issue_url("t", "x" * 10000) is None

    def test_the_empty_form(self):
        assert empty_issue_url().endswith("/issues/new")
        assert empty_issue_url("a b").endswith("/issues/new?title=a%20b")


class TestDialog:
    @pytest.fixture
    def opened(self, monkeypatch):
        urls = []
        monkeypatch.setattr(
            QDesktopServices,
            "openUrl",
            lambda url: urls.append(bytes(url.toEncoded()).decode()) or True,
        )
        return urls

    @pytest.fixture
    def window(self, qtbot):
        window = MainWindow(resolve_model_path("model_1.json"))
        window.show()
        yield window
        window.model_config.reset_change_flag()
        window.prompt_unsaved_changes = False
        window.close()

    def test_nothing_is_opened_until_the_user_confirms(
        self, qtbot, window, opened, monkeypatch
    ):
        dialog = window.open_bug_report()
        assert opened == []
        monkeypatch.setattr(dialog, "notify", lambda text: None)
        dialog.title_edit.setText("Crash on save")
        dialog.description_edit.setPlainText("I clicked save")
        assert opened == []
        assert "I clicked save" in dialog.report_preview.toPlainText()
        dialog.submit_button.click()
        assert len(opened) == 1
        assert opened[0].startswith(
            f"https://github.com/{BUG_REPORT_REPOSITORY}/issues/new"
        )
        assert "Crash%20on%20save" in opened[0]
        assert "I%20clicked%20save" in opened[0]

    def test_cancelling_opens_nothing(self, qtbot, window, opened):
        dialog = window.open_bug_report()
        dialog.reject()
        assert opened == []

    def test_the_screenshot_is_copied_for_pasting(
        self, qtbot, window, opened, monkeypatch
    ):
        dialog = window.open_bug_report()
        messages = []
        monkeypatch.setattr(dialog, "notify", messages.append)
        dialog.submit_button.click()
        assert "clipboard" in messages[0] and "sign in to GitHub" in messages[0]
        assert not QGuiApplication.clipboard().image().isNull()

    def test_the_screenshot_can_be_left_out(self, qtbot, window, opened, monkeypatch):
        dialog = window.open_bug_report()
        dialog.include_screenshot.setChecked(False)
        assert dialog.pixmap is None
        messages = []
        monkeypatch.setattr(dialog, "notify", messages.append)
        dialog.submit_button.click()
        assert "screenshot" not in messages[0]

    def test_a_long_report_is_copied_and_an_empty_form_is_opened(
        self, qtbot, window, opened, monkeypatch
    ):
        dialog = window.open_bug_report()
        monkeypatch.setattr(dialog, "notify", lambda text: None)
        dialog.description_edit.setPlainText("x" * 9000)
        dialog.title_edit.setText("Long")
        dialog.submit_button.click()
        assert opened == [empty_issue_url("Long")]
        assert QGuiApplication.clipboard().text().startswith("## Description")
        assert "x" * 9000 in QGuiApplication.clipboard().text()

    def test_the_dialog_works_without_a_model(self, qtbot, opened, monkeypatch):
        dialog = BugReportDialog(None, None)
        qtbot.addWidget(dialog)
        assert "none open" in dialog.report_preview.toPlainText()
        assert dialog.pixmap is None and not dialog.include_screenshot.isEnabled()
        monkeypatch.setattr(dialog, "notify", lambda text: None)
        dialog.submit_button.click()
        assert len(opened) == 1

    def test_the_dialog_works_with_a_pywr_v2_model(self, qtbot, opened):
        window = MainWindow(resolve_model_path("pywr_next/agg-storage1.json"))
        window.hide()
        dialog = window.open_bug_report()
        assert (
            "pywr-next" in dialog.report_preview.toPlainText().lower()
            or "v2" in dialog.report_preview.toPlainText().lower()
        )
        window.model_config.reset_change_flag()
        window.prompt_unsaved_changes = False
        window.close()

    def test_the_last_error_is_in_the_preview_cleaned(self, qtbot, window):
        record_error(ERROR)
        assert get_last_error() == ERROR
        dialog = window.open_bug_report()
        text = dialog.report_preview.toPlainText()
        assert "KeyError" in text
        assert NAMES[0] not in text and USER not in text and HOST not in text


class TestButton:
    def test_the_button_is_available_while_running_and_locked(self, qtbot):
        window = MainWindow(resolve_model_path("model_1.json"))
        window.hide()
        button = window.bug_report_button
        assert button.isEnabled()
        window.undo_stack.locked = True
        window.on_model_run(True)
        assert button.isEnabled()
        window.on_model_run(False)
        window.undo_stack.locked = False
        window.model_config.reset_change_flag()
        window.prompt_unsaved_changes = False
        window.close()

    def test_clicking_opens_the_dialog(self, qtbot):
        window = MainWindow(resolve_model_path("model_1.json"))
        window.hide()
        dialog = window.bug_report_button.open_dialog()
        assert isinstance(dialog, BugReportDialog)
        dialog.reject()
        window.model_config.reset_change_flag()
        window.prompt_unsaved_changes = False
        window.close()


class TestScreenshot:
    def test_the_screenshot_files_are_deleted(self):
        pixmap = QPixmap(10, 10)
        pixmap.fill()
        path = save_temp_screenshot(pixmap)
        assert path is not None and path.is_file()
        assert path.parent.name.startswith("pywr-editor-report-")
        cleanup_temp_files()
        assert not path.exists() and not path.parent.exists()
        # a new folder is created when needed
        again = save_temp_screenshot(pixmap)
        assert again.is_file()
        cleanup_temp_files()

    def test_cleanup_is_registered_for_the_end_of_the_editor(self):
        import inspect

        import sys

        import pywr_editor.app  # noqa: F401

        module = sys.modules["pywr_editor.app"]
        assert "aboutToQuit.connect(cleanup_temp_files)" in inspect.getsource(module)

    def test_names_are_hidden_and_the_schematic_is_restored(self, qtbot):
        window = MainWindow(resolve_model_path("model_1.json"))
        window.show()
        qtbot.waitExposed(window)
        items = screenshot_module.text_items(window)
        visible_before = [i.isVisible() for i in items]
        pixmap = grab_window(window, hide_names=True)
        assert [i.isVisible() for i in items] == visible_before
        assert not pixmap.isNull()
        # the docks are covered
        image = pixmap.toImage()
        docks = [d for d in window.findChildren(QDockWidget) if d.isVisible()]
        assert docks
        dock = docks[0]
        centre = dock.mapTo(window, dock.rect().center())
        assert image.pixelColor(centre) == screenshot_module.COVER_COLOUR
        window.model_config.reset_change_flag()
        window.prompt_unsaved_changes = False
        window.close()

    def test_without_hiding_nothing_is_covered(self, qtbot):
        window = MainWindow(resolve_model_path("model_1.json"))
        window.show()
        qtbot.waitExposed(window)
        pixmap = grab_window(window, hide_names=False)
        assert pixmap.size() == window.grab().size()
        window.model_config.reset_change_flag()
        window.prompt_unsaved_changes = False
        window.close()
