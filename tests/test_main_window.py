import json

from functools import partial

import pytest
from PySide6.QtCore import QTimer
from PySide6.QtTest import QSignalSpy

from pywr_editor import MainWindow
from pywr_editor.toolbar.node_library.library_item import LibraryItem
from pywr_editor.toolbar.node_library.library_item_label import LibraryItemLabel
from pywr_editor.toolbar.node_library.schematic_items_library import LibraryPanel
from tests.utils import check_msg, resolve_model_path


class TestMainWindow:
    def test_file_not_found(self, qtbot):
        """
        Tests that the window shows a warning message if the JSON file does not exists.
        """
        with pytest.raises(SystemExit) as e:
            QTimer.singleShot(
                100,
                partial(check_msg, "Cannot open the file 'non_existing_file.json'"),
            )
            window = MainWindow("non_existing_file.json")
            window.close()
            assert e.type == SystemExit
            assert e.value.code == 1

    def test_load_model(self, qtbot):
        """
        Tests the MainWindow class when a new model loaded.
        """
        window = MainWindow(resolve_model_path("model_1.json"))
        assert window.empty_model is False
        window.close()

    def test_on_model_change(self, qtbot):
        """
        Tests the on_model_change Slot. The "Save" button is enabled when a new
        change is made; the user is prompted to save the model if there are
        unsaved changes.
        """
        window = MainWindow(resolve_model_path("model_1.json"))
        spy = QSignalSpy(window.model_config.model_changed)
        save_button = window.app_actions.get("save-model")
        assert save_button.isEnabled() is False

        # make a change, the save button is not enabled
        window.model_config.has_changed()
        assert spy.count() == 1
        assert save_button.isEnabled() is True

        # with changes the prompt is shown
        QTimer.singleShot(
            600,
            partial(check_msg, "The model has been modified"),
        )
        window.close()

    def test_node_library(self, qtbot):
        """
        Check that the shape for the custom nodes are included in the
        node library.
        """
        window = MainWindow(resolve_model_path("model_1.json"))
        window.hide()

        # check that the imported node is in the panel
        panel: LibraryPanel = window.toolbar.findChild(LibraryPanel)
        found_imported = False
        found_generic_custom = False
        for item in panel.items():
            if isinstance(item, LibraryItemLabel):
                if item.text() == "LeakyPipe":
                    found_imported = True
                elif item.text() == LibraryItem.not_import_custom_node_name:
                    found_generic_custom = True
        assert found_imported is True
        assert found_generic_custom is True


class TestLoadAdjustmentsButton:
    @staticmethod
    def button(window):
        from pywr_editor.widgets.load_adjustments_button import LoadAdjustmentsButton

        return window.statusBar().findChild(LoadAdjustmentsButton)

    def test_no_button_for_a_model_that_needs_no_adjustment(self, qtbot, tmp_path):
        from tests.model.test_load_adjustments import full_model

        file = tmp_path / "model.json"
        file.write_text(json.dumps(full_model()))
        window = MainWindow(str(file))
        assert self.button(window) is None
        # the editor data is added to every model: do not ask to save it
        window.model_config.reset_change_flag()
        window.close()

    def test_button_lists_the_adjustments(self, qtbot, tmp_path, monkeypatch):
        file = tmp_path / "model.json"
        file.write_text(json.dumps({"nodes": [], "edges": []}))
        window = MainWindow(str(file))
        button = self.button(window)
        assert button is not None
        assert button.text() == f"Adjusted on opening ({len(button.adjustments)})"
        assert "Added the empty sections" in button.toolTip()
        assert "The file has not been changed" in button.toolTip()

        shown = []
        from PySide6.QtWidgets import QMessageBox

        monkeypatch.setattr(
            QMessageBox,
            "information",
            lambda parent, title, text: shown.append((title, text)),
        )
        button.click()
        assert shown == [("Model adjusted on opening", button.message())]
        # closing without saving leaves the file as it was
        text = file.read_text()
        window.model_config.reset_change_flag()
        window.close()
        assert file.read_text() == text

    def test_the_notice_says_the_file_was_changed_after_a_save(
        self, qtbot, tmp_path, monkeypatch
    ):
        file = tmp_path / "model.json"
        file.write_text(json.dumps({"nodes": [], "edges": []}))
        window = MainWindow(str(file))
        button = self.button(window)
        assert button.saved is False
        window.save_model()
        assert button.saved is True
        assert button.text().endswith("saved)")
        assert "have not" not in button.toolTip()
        assert "not been changed" not in button.message()
        assert "written to the file when it was saved" in button.message()
        window.close()
