import numpy as np
import pyqtgraph as pg
import pytest

from pywr_editor.model.results import exceedance_curve, export_results
from tests.test_results import make_model


class TestExceedanceCurve:
    def test_values_are_in_decreasing_order(self):
        _, values = exceedance_curve([3, 1, 5, 2, 4])
        assert values.tolist() == [5, 4, 3, 2, 1]

    def test_values_equal_a_sorted_copy(self):
        data = np.random.default_rng(1).normal(size=200)
        _, values = exceedance_curve(data)
        assert np.array_equal(values, np.sort(data)[::-1])

    def test_probabilities_are_the_weibull_positions(self):
        probabilities, _ = exceedance_curve([10, 20, 30, 40])
        assert probabilities.tolist() == pytest.approx([20, 40, 60, 80])

    def test_probabilities_are_increasing_and_never_0_or_100(self):
        probabilities, _ = exceedance_curve(np.arange(1000))
        assert np.all(np.diff(probabilities) > 0)
        assert 0 < probabilities[0] and probabilities[-1] < 100

    def test_a_constant_series_is_a_flat_line(self):
        _, values = exceedance_curve([2.5] * 30)
        assert set(values.tolist()) == {2.5}

    def test_missing_values_are_ignored(self):
        probabilities, values = exceedance_curve([1, np.nan, 3, np.nan])
        assert values.tolist() == [3, 1]
        assert probabilities.tolist() == pytest.approx([100 / 3, 200 / 3])

    @pytest.mark.parametrize("data", [[], [np.nan, np.nan]])
    def test_no_value(self, data):
        probabilities, values = exceedance_curve(data)
        assert len(probabilities) == 0 and len(values) == 0

    def test_a_single_value(self):
        probabilities, values = exceedance_curve([7])
        assert values.tolist() == [7] and probabilities.tolist() == [50.0]


class TestResultsDialogExceedance:
    @staticmethod
    def dialog(qtbot, tmp_path):
        from pywr_editor.dialogs import ResultsDialog

        export_results(make_model(scenario_size=3), tmp_path)
        dialog = ResultsDialog(output_dir=tmp_path)
        qtbot.addWidget(dialog)
        dialog.recorder_list.selectAll()
        dialog.update_selection()
        return dialog

    @staticmethod
    def lines(dialog):
        return [(i.name(), *i.getData()) for i in dialog.plot.listDataItems()]

    def test_time_series_is_the_default(self, qtbot, tmp_path):
        dialog = self.dialog(qtbot, tmp_path)
        assert dialog.plot_kind() == "time"
        assert isinstance(dialog.plot.getAxis("bottom"), pg.DateAxisItem)

    def test_each_ticked_trace_is_plotted_as_an_exceedance_curve(self, qtbot, tmp_path):
        dialog = self.dialog(qtbot, tmp_path)
        ticked = dialog.ticked_traces()
        assert len(ticked) == 6
        dialog.kind_combo.setCurrentIndex(1)
        assert dialog.plot_kind() == "exceedance"
        lines = self.lines(dialog)
        assert [name for name, *_ in lines] == [t.label for t in ticked]
        for (name, x, y), trace in zip(lines, ticked):
            probabilities, values = exceedance_curve(dialog.frame[trace.label])
            assert np.allclose(x, probabilities)
            assert np.allclose(y, values)

    def test_the_axis_is_not_a_date_axis(self, qtbot, tmp_path):
        dialog = self.dialog(qtbot, tmp_path)
        dialog.kind_combo.setCurrentIndex(1)
        assert not isinstance(dialog.plot.getAxis("bottom"), pg.DateAxisItem)
        assert dialog.plot.getAxis("bottom").labelText == "Exceedance probability (%)"

    def test_switching_back_restores_the_time_series(self, qtbot, tmp_path):
        dialog = self.dialog(qtbot, tmp_path)
        before = self.lines(dialog)
        ticked = [t.label for t in dialog.ticked_traces()]
        dialog.kind_combo.setCurrentIndex(1)
        dialog.kind_combo.setCurrentIndex(0)
        assert isinstance(dialog.plot.getAxis("bottom"), pg.DateAxisItem)
        assert [t.label for t in dialog.ticked_traces()] == ticked
        after = self.lines(dialog)
        assert [n for n, *_ in after] == [n for n, *_ in before]
        assert all(np.allclose(a[2], b[2]) for a, b in zip(after, before))

    def test_ticking_a_trace_updates_the_exceedance_curves(self, qtbot, tmp_path):
        dialog = self.dialog(qtbot, tmp_path)
        dialog.kind_combo.setCurrentIndex(1)
        dialog.untick_all()
        assert self.lines(dialog) == []
        assert "Tick one or more traces" in dialog.plot_message.text()

    def test_the_envelope_choice_is_disabled(self, qtbot, tmp_path):
        dialog = self.dialog(qtbot, tmp_path)
        assert dialog.mode_combo.isEnabled()
        dialog.kind_combo.setCurrentIndex(1)
        assert not dialog.mode_combo.isEnabled()
        dialog.kind_combo.setCurrentIndex(0)
        assert dialog.mode_combo.isEnabled()

    def test_the_range_of_one_plot_does_not_hide_the_other(self, qtbot, tmp_path):
        dialog = self.dialog(qtbot, tmp_path)
        dialog.show()
        # a zoomed time series has no auto range
        dialog.plot.setXRange(1.5e9, 1.6e9, padding=0)
        assert dialog.plot.getViewBox().autoRangeEnabled()[0] is False
        dialog.kind_combo.setCurrentIndex(1)
        assert dialog.plot.getViewBox().autoRangeEnabled()[0] is not False
        # a zoomed exceedance curve has none either
        dialog.plot.setXRange(10, 20, padding=0)
        assert dialog.plot.getViewBox().autoRangeEnabled()[0] is False
        dialog.kind_combo.setCurrentIndex(0)
        assert dialog.plot.getViewBox().autoRangeEnabled()[0] is not False
