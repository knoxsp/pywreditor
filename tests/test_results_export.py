import numpy as np
import pandas as pd
import pytest
from PySide6.QtGui import QImage
from PySide6.QtWidgets import QFileDialog, QMessageBox

from pywr_editor.dialogs import ResultsDialog
from pywr_editor.model.results import export_results, rows_in_range
from tests.test_results import make_model


def seconds(date: str) -> float:
    return pd.Timestamp(date).value / 1e9


class TestRowsInRange:
    frame = pd.DataFrame({"a": range(5)}, index=pd.date_range("2020-01-01", periods=5))

    def test_no_limit_returns_everything(self):
        assert rows_in_range(self.frame, None, None) is self.frame

    def test_both_limits_are_included(self):
        out = rows_in_range(self.frame, seconds("2020-01-02"), seconds("2020-01-04"))
        assert out["a"].tolist() == [1, 2, 3]

    def test_one_limit(self):
        assert rows_in_range(self.frame, seconds("2020-01-04"), None)["a"].tolist() == [
            3,
            4,
        ]
        assert rows_in_range(self.frame, None, seconds("2020-01-02"))["a"].tolist() == [
            0,
            1,
        ]

    def test_a_range_outside_the_data_is_empty(self):
        assert rows_in_range(self.frame, seconds("2021-01-01"), None).empty

    def test_an_empty_frame_is_returned_as_it_is(self):
        empty = pd.DataFrame()
        assert rows_in_range(empty, 1, 2) is empty


class TestSaveFromTheDialog:
    @staticmethod
    def dialog(qtbot, tmp_path):
        export_results(make_model(scenario_size=3), tmp_path / "runs")
        dialog = ResultsDialog(output_dir=tmp_path / "runs")
        qtbot.addWidget(dialog)
        dialog.show()
        dialog.recorder_list.selectAll()
        dialog.update_selection()
        return dialog

    @staticmethod
    def choose(monkeypatch, path):
        calls = []

        def fake(*args, **kwargs):
            calls.append(args)
            return (str(path) if path else "", "")

        monkeypatch.setattr(QFileDialog, "getSaveFileName", fake)
        return calls

    def test_the_data_has_the_ticked_traces_and_all_the_rows(
        self, qtbot, tmp_path, monkeypatch
    ):
        dialog = self.dialog(qtbot, tmp_path)
        target = tmp_path / "out.csv"
        self.choose(monkeypatch, target)
        ticked = [t.label for t in dialog.ticked_traces()][:2]
        dialog.untick_all()
        keys = {t.key for t in dialog.traces if t.label in ticked}
        dialog.trace_model.set_ticked(keys)
        dialog.on_ticks_changed()
        dialog.on_save_data()

        saved = pd.read_csv(target, index_col="date", parse_dates=True)
        assert sorted(saved.columns) == sorted(ticked)
        assert len(saved) == len(dialog.frame)
        assert np.allclose(saved[ticked].to_numpy(), dialog.frame[ticked].to_numpy())

    def test_the_data_is_limited_to_the_range_shown(self, qtbot, tmp_path, monkeypatch):
        dialog = self.dialog(qtbot, tmp_path)
        target = tmp_path / "out.csv"
        self.choose(monkeypatch, target)
        dialog.plot.setXRange(seconds("2020-01-02"), seconds("2020-01-04"), padding=0)
        dialog.on_save_data()
        saved = pd.read_csv(target, index_col="date", parse_dates=True)
        assert saved.index.min() == pd.Timestamp("2020-01-02")
        assert saved.index.max() == pd.Timestamp("2020-01-04")
        assert len(saved) == 3

    def test_cancelling_the_data_dialog_saves_nothing(
        self, qtbot, tmp_path, monkeypatch
    ):
        dialog = self.dialog(qtbot, tmp_path)
        self.choose(monkeypatch, None)
        before = set(tmp_path.rglob("*"))
        dialog.on_save_data()
        assert set(tmp_path.rglob("*")) == before

    def test_no_ticked_trace_is_reported_and_no_dialog_is_shown(
        self, qtbot, tmp_path, monkeypatch
    ):
        dialog = self.dialog(qtbot, tmp_path)
        dialog.untick_all()
        calls = self.choose(monkeypatch, tmp_path / "x.csv")
        messages = []
        monkeypatch.setattr(
            QMessageBox, "information", lambda *a, **k: messages.append(a[2])
        )
        dialog.on_save_data()
        assert calls == []
        assert "no ticked traces" in messages[0]
        assert not (tmp_path / "x.csv").exists()

    def test_an_empty_time_range_is_not_reported_as_no_ticked_trace(
        self, qtbot, tmp_path, monkeypatch
    ):
        dialog = self.dialog(qtbot, tmp_path)
        assert dialog.ticked_traces()
        calls = self.choose(monkeypatch, tmp_path / "x.csv")
        messages = []
        monkeypatch.setattr(
            QMessageBox, "information", lambda *a, **k: messages.append(a[2])
        )
        # a range before the first date
        dialog.plot.setXRange(seconds("1990-01-01"), seconds("1990-02-01"), padding=0)
        dialog.on_save_data()
        assert calls == []
        assert "no ticked traces" not in messages[0]
        assert "time range" in messages[0]
        assert not (tmp_path / "x.csv").exists()

    def test_the_exceedance_view_saves_the_whole_traces(
        self, qtbot, tmp_path, monkeypatch
    ):
        # the x axis of the exceedance curve is a probability, not a date, so its
        # range must not be used to select rows
        dialog = self.dialog(qtbot, tmp_path)
        ticked = [t.label for t in dialog.ticked_traces()]
        dialog.kind_combo.setCurrentIndex(1)
        assert dialog.plot_kind() == "exceedance"
        dialog.plot.setXRange(0, 100, padding=0)
        target = tmp_path / "x.csv"
        self.choose(monkeypatch, target)
        messages = []
        monkeypatch.setattr(
            QMessageBox, "information", lambda *a, **k: messages.append(a[2])
        )
        dialog.on_save_data()
        assert messages == []
        saved = pd.read_csv(target, index_col="date")
        assert len(saved) == len(dialog.frame)
        assert list(saved.columns) == ticked

    def test_the_image_is_the_plot_on_screen(self, qtbot, tmp_path, monkeypatch):
        dialog = self.dialog(qtbot, tmp_path)
        target = tmp_path / "plot.png"
        self.choose(monkeypatch, target)
        dialog.on_save_image()
        image = QImage(str(target))
        assert not image.isNull()
        assert image.size() == dialog.plot.grab().size()

    def test_cancelling_the_image_dialog_saves_nothing(
        self, qtbot, tmp_path, monkeypatch
    ):
        dialog = self.dialog(qtbot, tmp_path)
        self.choose(monkeypatch, None)
        before = set(tmp_path.rglob("*"))
        dialog.on_save_image()
        assert set(tmp_path.rglob("*")) == before

    def test_an_image_that_cannot_be_written_is_reported(
        self, qtbot, tmp_path, monkeypatch
    ):
        dialog = self.dialog(qtbot, tmp_path)
        self.choose(monkeypatch, tmp_path / "missing" / "plot.png")
        messages = []
        monkeypatch.setattr(QMessageBox, "warning", lambda *a, **k: messages.append(a))
        dialog.on_save_image()
        assert len(messages) == 1

    def test_a_data_file_that_cannot_be_written_is_reported(
        self, qtbot, tmp_path, monkeypatch
    ):
        dialog = self.dialog(qtbot, tmp_path)
        self.choose(monkeypatch, tmp_path / "missing" / "out.csv")
        messages = []
        monkeypatch.setattr(QMessageBox, "warning", lambda *a, **k: messages.append(a))
        dialog.on_save_data()
        assert len(messages) == 1
