from datetime import datetime

import numpy as np
import pandas as pd
import pytest

from pywr_editor.dialogs import ResultsDialog
from pywr_editor.model.results import compare_runs, export_results
from tests.test_results import make_model


def frame(columns, dates, offset=0.0):
    index = pd.date_range("2020-01-01", periods=dates)
    return pd.DataFrame(
        {c: np.arange(dates, dtype=float) + offset for c in columns}, index=index
    )


class TestCompareRuns:
    def test_the_common_dates_are_kept(self):
        first = frame(["a"], 5)
        second = frame(["a"], 3)
        result = compare_runs(first, second)
        assert list(result.first.index) == list(second.index)
        assert list(result.second.index) == list(second.index)

    def test_dates_that_only_overlap(self):
        first = frame(["a"], 5)
        second = frame(["a"], 5)
        second.index = second.index + pd.Timedelta(days=3)
        result = compare_runs(first, second)
        assert list(result.first.index) == list(pd.date_range("2020-01-04", periods=2))
        assert result.first["a"].tolist() == [3, 4]
        assert result.second["a"].tolist() == [0, 1]

    def test_traces_in_one_run_only_are_identified(self):
        result = compare_runs(frame(["a", "b"], 3), frame(["b", "c"], 3))
        assert result.common_labels == ["b"]
        assert result.only_first == ["a"]
        assert result.only_second == ["c"]

    def test_the_difference_is_second_minus_first(self):
        result = compare_runs(frame(["a"], 3), frame(["a"], 3, offset=2.5))
        assert result.difference["a"].tolist() == [2.5, 2.5, 2.5]

    def test_no_common_date(self):
        second = frame(["a"], 3)
        second.index = second.index + pd.Timedelta(days=30)
        result = compare_runs(frame(["a"], 3), second)
        assert result.first.empty and result.difference.empty

    def test_an_empty_second_run(self):
        result = compare_runs(frame(["a"], 3), pd.DataFrame())
        assert result.only_first == ["a"]
        assert result.common_labels == []

    def test_the_inputs_are_not_changed(self):
        first, second = frame(["a"], 5), frame(["a"], 3)
        before = first.copy()
        compare_runs(first, second)
        pd.testing.assert_frame_equal(first, before)


class TestDialogComparison:
    @staticmethod
    def two_runs(tmp_path, size_a=3, size_b=3, end_a="2020-01-05", end_b="2020-01-05"):
        first = export_results(
            make_model(size_a, 3, end_a), tmp_path, timestamp=datetime(2020, 1, 1)
        )
        second = export_results(
            make_model(size_b, 3, end_b), tmp_path, timestamp=datetime(2020, 1, 2)
        )
        return first, second

    @staticmethod
    def dialog(qtbot, tmp_path, first):
        dialog = ResultsDialog(output_dir=tmp_path, select_run=first)
        qtbot.addWidget(dialog)
        dialog.recorder_list.selectAll()
        dialog.update_selection()
        return dialog

    @staticmethod
    def compare(dialog, run):
        dialog.compare_combo.setCurrentIndex(dialog.compare_combo.findData(str(run)))

    @staticmethod
    def lines(dialog):
        return dialog.plot.listDataItems()

    def test_a_single_run_is_the_default(self, qtbot, tmp_path):
        first, second = self.two_runs(tmp_path)
        dialog = self.dialog(qtbot, tmp_path, first)
        assert dialog.run_b is None and dialog.comparison is None
        assert not dialog.show_difference.isEnabled()
        assert len(self.lines(dialog)) == len(dialog.ticked_traces())

    def test_traces_of_both_runs_are_drawn_together(self, qtbot, tmp_path):
        first, second = self.two_runs(tmp_path)
        dialog = self.dialog(qtbot, tmp_path, first)
        ticked = dialog.ticked_traces()
        self.compare(dialog, second)
        assert dialog.run_b is not None
        lines = self.lines(dialog)
        assert len(lines) == 2 * len(ticked)
        assert "first run" in lines[0].name() and "second run" in lines[1].name()
        assert "traces in both runs" in dialog.compare_info.text()

    def test_the_difference_can_be_shown(self, qtbot, tmp_path):
        first, second = self.two_runs(tmp_path)
        dialog = self.dialog(qtbot, tmp_path, first)
        self.compare(dialog, second)
        dialog.show_difference.setChecked(True)
        lines = self.lines(dialog)
        assert len(lines) == len(dialog.ticked_traces())
        for line in lines:
            # the two runs are identical
            assert np.allclose(line.getData()[1], 0)

    def test_runs_with_different_date_ranges_are_aligned(self, qtbot, tmp_path):
        first, second = self.two_runs(tmp_path, end_a="2020-01-05", end_b="2020-01-03")
        dialog = self.dialog(qtbot, tmp_path, first)
        self.compare(dialog, second)
        assert len(dialog.comparison.first) == 3
        assert list(dialog.comparison.first.index) == list(
            dialog.comparison.second.index
        )
        assert len(self.lines(dialog)[0].getData()[0]) == 3

    def test_traces_in_one_run_only_are_identified(self, qtbot, tmp_path):
        first, second = self.two_runs(tmp_path, size_a=3, size_b=2)
        dialog = self.dialog(qtbot, tmp_path, first)
        self.compare(dialog, second)
        assert dialog.comparison.only_first
        assert not dialog.comparison.only_second
        assert "only in the first run" in dialog.compare_info.text()
        assert dialog.comparison.only_first[0] in dialog.compare_info.toolTip()

    def test_traces_only_in_the_second_run(self, qtbot, tmp_path):
        first, second = self.two_runs(tmp_path, size_a=2, size_b=3)
        dialog = self.dialog(qtbot, tmp_path, first)
        self.compare(dialog, second)
        assert dialog.comparison.only_second
        assert "only in the second run" in dialog.compare_info.text()

    def test_closing_the_second_run_returns_to_a_single_run(self, qtbot, tmp_path):
        first, second = self.two_runs(tmp_path)
        dialog = self.dialog(qtbot, tmp_path, first)
        self.compare(dialog, second)
        dialog.compare_combo.setCurrentIndex(0)
        assert dialog.run_b is None and dialog.comparison is None
        assert dialog.compare_info.text() == ""
        assert not dialog.show_difference.isEnabled()
        assert len(self.lines(dialog)) == len(dialog.ticked_traces())

    def test_the_selection_applies_to_both_runs(self, qtbot, tmp_path):
        first, second = self.two_runs(tmp_path)
        dialog = self.dialog(qtbot, tmp_path, first)
        self.compare(dialog, second)
        dialog.recorder_list.clearSelection()
        dialog.recorder_list.item(0).setSelected(True)
        dialog.update_selection()
        names = {t.recorder for t in dialog.traces}
        assert len(names) == 1
        assert set(dialog.comparison.first.columns) <= {t.label for t in dialog.traces}

    def test_a_recorder_missing_from_the_second_run_is_reported(self, qtbot, tmp_path):
        first, second = self.two_runs(tmp_path)
        index = pd.read_csv(second / "index.csv", keep_default_na=False)
        index[index["name"] != "flow"].to_csv(second / "index.csv", index=False)
        dialog = self.dialog(qtbot, tmp_path, first)
        self.compare(dialog, second)
        assert "recorders not in the second run" in dialog.compare_info.text()
