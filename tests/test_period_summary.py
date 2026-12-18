import numpy as np
import pandas as pd
import pytest

from pywr_editor.dialogs import ResultsDialog
from pywr_editor.model.results import (
    SUMMARY_STATISTICS,
    export_results,
    summarise_periods,
)
from tests.test_results import make_model


@pytest.fixture
def frame():
    rng = np.random.default_rng(3)
    index = pd.date_range("2019-11-15", "2021-02-10", freq="D")
    return pd.DataFrame(
        {"a": rng.normal(size=len(index)), "b": rng.uniform(size=len(index))},
        index=index,
    )


class TestSummarisePeriods:
    @pytest.mark.parametrize("statistic", SUMMARY_STATISTICS)
    def test_year_equals_a_groupby_reference(self, frame, statistic):
        expected = getattr(frame.groupby(frame.index.year), statistic)()
        result = summarise_periods(frame, "year", statistic)
        assert result.index.tolist() == [
            pd.Timestamp(f"{y}-01-01") for y in expected.index
        ]
        assert np.allclose(result.to_numpy(), expected.to_numpy())

    @pytest.mark.parametrize("statistic", SUMMARY_STATISTICS)
    def test_month_equals_a_groupby_reference(self, frame, statistic):
        keys = [frame.index.year, frame.index.month]
        expected = getattr(frame.groupby(keys), statistic)()
        result = summarise_periods(frame, "month", statistic)
        assert len(result) == len(expected) == 16
        assert np.allclose(result.to_numpy(), expected.to_numpy())
        assert result.index[0] == pd.Timestamp("2019-11-01")

    def test_quarter(self, frame):
        keys = [frame.index.year, frame.index.quarter]
        expected = frame.groupby(keys).sum()
        result = summarise_periods(frame, "quarter", "sum")
        assert np.allclose(result.to_numpy(), expected.to_numpy())
        assert result.index[0] == pd.Timestamp("2019-10-01")

    def test_no_period_returns_the_table_unchanged(self, frame):
        assert summarise_periods(frame, None, "sum") is frame

    def test_the_input_is_not_changed(self, frame):
        before = frame.copy()
        summarise_periods(frame, "year", "sum")
        pd.testing.assert_frame_equal(frame, before)

    def test_missing_values_are_ignored(self):
        index = pd.date_range("2020-01-01", periods=60)
        data = pd.DataFrame({"a": np.arange(60, dtype=float)}, index=index)
        data.loc["2020-01-10":"2020-01-20", "a"] = np.nan
        result = summarise_periods(data, "month", "mean")
        assert result["a"].iloc[0] == pytest.approx(
            data.loc["2020-01", "a"].dropna().mean()
        )

    @pytest.mark.parametrize("statistic", SUMMARY_STATISTICS)
    def test_a_period_without_values_is_missing_without_error(self, statistic):
        index = pd.date_range("2020-01-01", periods=60)
        data = pd.DataFrame({"a": np.arange(60, dtype=float)}, index=index)
        data.loc["2020-01", "a"] = np.nan
        result = summarise_periods(data, "month", statistic)
        assert np.isnan(result["a"].iloc[0])
        assert not np.isnan(result["a"].iloc[1])

    def test_empty_table(self):
        empty = pd.DataFrame()
        assert summarise_periods(empty, "month", "sum") is empty

    def test_unknown_values_are_refused(self, frame):
        with pytest.raises(ValueError, match="period"):
            summarise_periods(frame, "decade", "sum")
        with pytest.raises(ValueError, match="statistic"):
            summarise_periods(frame, "year", "mode")


class TestResultsDialogSummary:
    @staticmethod
    def dialog(qtbot, tmp_path):
        export_results(make_model(scenario_size=3), tmp_path)
        dialog = ResultsDialog(output_dir=tmp_path)
        qtbot.addWidget(dialog)
        dialog.recorder_list.selectAll()
        dialog.update_selection()
        return dialog

    @staticmethod
    def pick(combo, data):
        combo.setCurrentIndex(combo.findData(data))

    def test_the_original_resolution_is_the_default(self, qtbot, tmp_path):
        dialog = self.dialog(qtbot, tmp_path)
        assert dialog.period_combo.currentData() is None
        assert not dialog.statistic_combo.isEnabled()
        pd.testing.assert_frame_equal(dialog.frame, dialog.raw_frame)

    def test_the_plot_the_table_and_the_statistics_use_the_summary(
        self, qtbot, tmp_path
    ):
        dialog = self.dialog(qtbot, tmp_path)
        raw = dialog.raw_frame.copy()
        self.pick(dialog.period_combo, "month")
        self.pick(dialog.statistic_combo, "sum")
        assert dialog.statistic_combo.isEnabled()
        expected = raw.resample("MS").sum(min_count=1)
        pd.testing.assert_frame_equal(dialog.frame, expected)
        # the plot
        lines = dialog.plot.listDataItems()
        assert len(lines) == len(dialog.ticked_traces())
        for line, trace in zip(lines, dialog.ticked_traces()):
            assert np.allclose(line.getData()[1], expected[trace.label])
        # the time series table
        assert dialog.data_model.rowCount() == len(expected)
        # the trace statistics
        assert dialog.trace_model.stats["max"].equals(expected.max())

    def test_the_original_series_is_restored_without_reading_the_files(
        self, qtbot, tmp_path, monkeypatch
    ):
        dialog = self.dialog(qtbot, tmp_path)
        raw = dialog.raw_frame.copy()
        monkeypatch.setattr(
            type(dialog.run),
            "timeseries",
            lambda *a, **k: pytest.fail("the time series was read again"),
        )
        self.pick(dialog.period_combo, "year")
        assert len(dialog.frame) < len(raw)
        self.pick(dialog.period_combo, None)
        pd.testing.assert_frame_equal(dialog.frame, raw)
        assert not dialog.statistic_combo.isEnabled()
        assert dialog.data_model.rowCount() == len(raw)

    def test_the_ticks_are_kept(self, qtbot, tmp_path):
        dialog = self.dialog(qtbot, tmp_path)
        dialog.untick_all()
        key = dialog.traces[1].key
        dialog.trace_model.set_ticked({key})
        dialog.on_ticks_changed()
        self.pick(dialog.period_combo, "year")
        assert [t.key for t in dialog.ticked_traces()] == [key]

    def test_the_summary_is_kept_when_the_selection_changes(self, qtbot, tmp_path):
        dialog = self.dialog(qtbot, tmp_path)
        self.pick(dialog.period_combo, "year")
        dialog.update_selection()
        assert len(dialog.frame) == len(dialog.raw_frame.resample("YS").mean())

    def test_the_statistic_can_be_chosen_without_a_run(self, qtbot, tmp_path):
        dialog = ResultsDialog(output_dir=tmp_path)
        qtbot.addWidget(dialog)
        assert dialog.run is None
        self.pick(dialog.period_combo, "year")
        assert dialog.statistic_combo.isEnabled()
        self.pick(dialog.period_combo, None)
        assert not dialog.statistic_combo.isEnabled()

    def test_a_single_period_is_drawn_with_markers(self, qtbot, tmp_path):
        dialog = self.dialog(qtbot, tmp_path)
        # the whole run is shorter than a year
        assert dialog.raw_frame.index.year.nunique() == 1
        assert all(line.opts["symbol"] is None for line in dialog.plot.listDataItems())
        self.pick(dialog.period_combo, "year")
        assert len(dialog.frame) == 1
        lines = dialog.plot.listDataItems()
        assert lines
        assert all(line.opts["symbol"] == "o" for line in lines)
        # the envelope median is marked too
        dialog.mode_combo.setCurrentIndex(dialog.mode_combo.findData("envelope"))
        medians = [i for i in dialog.plot.listDataItems() if i.opts["pen"].width() == 3]
        assert medians
        assert all(line.opts["symbol"] == "o" for line in medians)

    def test_several_periods_need_no_marker(self, qtbot, tmp_path):
        dialog = self.dialog(qtbot, tmp_path)
        # replace the loaded series by four months of data
        index = pd.date_range("2020-01-01", "2020-04-10")
        dialog.raw_frame = pd.DataFrame(
            {c: np.arange(len(index), dtype=float) for c in dialog.raw_frame.columns},
            index=index,
        )
        self.pick(dialog.period_combo, "month")
        assert len(dialog.frame) == 4
        lines = dialog.plot.listDataItems()
        assert lines
        assert all(line.opts["symbol"] is None for line in lines)

    def test_the_statistic_stays_enabled_after_opening_a_run(self, qtbot, tmp_path):
        run_dir = export_results(make_model(scenario_size=3), tmp_path / "other")
        # the dialog opens on a folder without runs
        empty = tmp_path / "empty"
        empty.mkdir()
        dialog = ResultsDialog(output_dir=empty)
        qtbot.addWidget(dialog)
        assert dialog.run is None
        self.pick(dialog.period_combo, "month")
        # "Open other run..." selects a run folder
        dialog.load_runs(select_run=run_dir)
        assert dialog.run is not None
        dialog.recorder_list.selectAll()
        dialog.update_selection()
        assert len(dialog.frame) == 1
        assert dialog.period_combo.currentData() == "month"
        assert dialog.statistic_combo.isEnabled()

    def test_a_single_period_plot_has_one_marker_for_each_line(self, qtbot, tmp_path):
        dialog = self.dialog(qtbot, tmp_path)
        self.pick(dialog.period_combo, "year")
        dialog.untick_all()
        keys = {t.key for t in dialog.traces[:2]}
        dialog.trace_model.set_ticked(keys)
        dialog.on_ticks_changed()
        lines = dialog.plot.listDataItems()
        assert len(lines) == 2
        for line in lines:
            assert len(line.getData()[0]) == 1
            assert line.opts["symbol"] == "o"
            assert line.opts["symbolSize"] > 0

    def test_the_exceedance_curve_follows_the_summary(self, qtbot, tmp_path):
        dialog = self.dialog(qtbot, tmp_path)
        steps = len(dialog.raw_frame)
        assert steps > 1
        dialog.kind_combo.setCurrentIndex(1)
        assert dialog.plot_kind() == "exceedance"
        for line in dialog.plot.listDataItems():
            assert len(line.getData()[0]) == steps
        # one value for each period instead of one for each timestep
        self.pick(dialog.period_combo, "month")
        assert dialog.plot_kind() == "exceedance"
        lines = dialog.plot.listDataItems()
        assert lines
        for line in lines:
            assert len(line.getData()[0]) == len(dialog.frame)

    def test_a_single_period_exceedance_curve_has_a_marker(self, qtbot, tmp_path):
        dialog = self.dialog(qtbot, tmp_path)
        self.pick(dialog.period_combo, "year")
        assert len(dialog.frame) == 1
        dialog.kind_combo.setCurrentIndex(1)
        lines = dialog.plot.listDataItems()
        assert lines
        for line in lines:
            assert len(line.getData()[0]) == 1
            assert line.opts["symbol"] == "o"
            assert line.opts["symbolSize"] > 0
