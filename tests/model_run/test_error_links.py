import pytest
from PySide6.QtWidgets import QLabel, QPushButton

from pywr_editor import MainWindow
from pywr_editor.model.error_links import (
    error_hints,
    error_lines,
    find_components,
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
            assert "edge has the wrong number" in error_hints(text, "v1")[0]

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
