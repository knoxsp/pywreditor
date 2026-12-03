import pytest
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QApplication

from pywr_editor import MainWindow
from pywr_editor.dialogs import StartScreen
from pywr_editor.utils import help_links as module
from pywr_editor.utils.help_links import HELP_LINKS, build_help_menu, help_links
from tests.utils import resolve_model_path


@pytest.fixture
def opened_urls(monkeypatch):
    urls = []
    monkeypatch.setattr(
        QDesktopServices, "openUrl", lambda url: urls.append(url.toString()) or True
    )
    return urls


class TestHelpLinks:
    def test_the_three_pages_exist(self):
        assert {link.key for link in HELP_LINKS} == {"v1", "next", "editor"}
        assert all(link.url.startswith("https://") for link in HELP_LINKS)

    @pytest.mark.parametrize("current", ["v1", "next"])
    def test_the_current_format_is_first(self, current):
        links = help_links(current)
        assert links[0].key == current
        assert {link.key for link in links} == {"v1", "next", "editor"}

    def test_the_other_pages_keep_their_order(self):
        assert [link.key for link in help_links("next")] == ["next", "v1", "editor"]
        assert [link.key for link in help_links("v1")] == ["v1", "next", "editor"]

    @pytest.mark.parametrize("current", [None, "unknown"])
    def test_default_order(self, current):
        assert help_links(current) == list(HELP_LINKS)


class TestHelpMenu:
    def test_entries_open_their_page_in_the_browser(self, qtbot, opened_urls):
        menu = build_help_menu(None, "next")
        actions = menu.actions()
        assert [a.text() for a in actions][0] == "pywr v2 documentation"
        for action, link in zip(actions, help_links("next")):
            action.trigger()
            assert opened_urls[-1] == link.url
        assert len(opened_urls) == 3

    def test_the_menu_works_without_a_model(self, qtbot, opened_urls):
        menu = build_help_menu(None)
        assert [a.text() for a in menu.actions()] == [l.label for l in HELP_LINKS]


class TestMainWindowHelpMenu:
    @pytest.mark.parametrize(
        ("model", "first"),
        [
            ("model_1.json", "pywr v1 documentation"),
        ],
    )
    def test_v1_model(self, qtbot, opened_urls, model, first):
        window = MainWindow(resolve_model_path(model))
        window.hide()
        menu_titles = [a.text() for a in window.menuBar().actions()]
        assert menu_titles == ["Help"]
        assert window.help_menu.actions()[0].text() == first
        window.help_menu.actions()[0].trigger()
        assert opened_urls == [help_links("v1")[0].url]
        window.prompt_unsaved_changes = False
        window.close()

    def test_new_next_model_lists_v2_first(self, qtbot):
        window = MainWindow(new_dialect="next")
        window.hide()
        assert window.help_menu.actions()[0].text() == "pywr v2 documentation"
        window.prompt_unsaved_changes = False
        window.close()


class TestStartScreenHelp:
    def test_the_start_screen_opens_the_menu_without_a_model(self, qtbot, monkeypatch):
        from pywr_editor.dialogs.start_screen.right_widget import (
            StartScreenRightWidget,
        )

        screen = StartScreen()
        qtbot.addWidget(screen)
        right = screen.findChild(StartScreenRightWidget)
        shown = []
        monkeypatch.setattr(
            "PySide6.QtWidgets.QMenu.popup", lambda self, pos: shown.append(self)
        )
        right.show_help_menu()
        assert [a.text() for a in shown[0].actions()] == [l.label for l in HELP_LINKS]
