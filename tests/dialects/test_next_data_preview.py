import json

import pytest
from PySide6.QtWidgets import QMessageBox

from pywr_editor.dialogs.next_components.components_dialog import (
    NextTablesDialog,
    NextTimeSeriesDialog,
)
from pywr_editor.form.widgets.metric_widget import MetricWidget
from pywr_editor.model import ModelConfig, data_preview as dp

try:
    import pyarrow  # noqa: F401

    HAS_PYARROW = True
except ImportError:  # pragma: no cover
    HAS_PYARROW = False


DIALOG_MODULE = "pywr_editor.dialogs.next_components.components_dialog"


@pytest.fixture(autouse=True)
def no_modal_boxes(monkeypatch):
    monkeypatch.setattr(
        "pywr_editor.form.form.QMessageBox.critical", staticmethod(lambda *args: None)
    )
    monkeypatch.setattr(
        f"{DIALOG_MODULE}.QMessageBox.question",
        staticmethod(lambda *args: QMessageBox.StandardButton.Yes),
    )


@pytest.fixture
def folder(tmp_path):
    (tmp_path / "inflow.csv").write_text(
        "date,north,south\n2020-01-01,1,2\n2020-01-02,3,4\n2020-01-03,5,6\n"
    )
    (tmp_path / "scalar.csv").write_text("name,low,high\nA,1,2\nB,3,4\n")
    (tmp_path / "transposed.csv").write_text("x,A,B\ny,C,D\nlow,1,2\nhigh,3,4\n")
    (tmp_path / "semicolon.csv").write_text("date;a\n2020-01-01;1\n")
    (tmp_path / "broken.csv").write_bytes(b"\xff\xfe\x00\x01\xff\xff\n\x00\x00")
    (tmp_path / "empty.csv").write_text("")
    return tmp_path


@pytest.fixture
def model_file(folder) -> str:
    return str(folder / "model.json")


def series(path="inflow.csv", **extra) -> dict:
    return {"meta": {"name": "inflow"}, "type": "Pandas", "path": path, **extra}


def table(url="scalar.csv", lookup=None) -> dict:
    return {
        "meta": {"name": "t"},
        "format": "CSV",
        "type": "Scalar",
        "url": url,
        "lookup": lookup or {"type": "Row", "cols": 1},
    }


class TestReadFile:
    def test_time_series(self, model_file):
        preview = dp.preview_time_series(series(time_col="date"), model_file)
        assert preview.ok and not preview.error
        assert preview.columns == ["date", "north", "south"]
        assert preview.rows[0] == ["2020-01-01", "1", "2"]
        assert preview.total_rows == 3 and not preview.truncated
        assert preview.suggestions == ["date", "north", "south"]

    def test_read_options_are_used(self, model_file):
        preview = dp.preview_time_series(
            series("semicolon.csv", kwargs={"sep": ";"}), model_file
        )
        assert preview.columns == ["date", "a"]

    def test_options_that_read_everything_are_ignored(self, model_file):
        kwargs = {"nrows": 1, "chunksize": 1, "iterator": True}
        preview = dp.preview_time_series(series(kwargs=kwargs), model_file)
        assert len(preview.rows) == 3

    def test_large_file_is_read_partially(self, folder, model_file):
        lines = ["date,v"] + [f"2020-01-01,{n}" for n in range(500)]
        (folder / "large.csv").write_text("\n".join(lines))
        preview = dp.preview_time_series(series("large.csv"), model_file)
        assert len(preview.rows) == dp.MAX_ROWS
        assert preview.truncated
        assert preview.total_rows == 500

    def test_file_too_large_to_count(self, folder, model_file, monkeypatch):
        monkeypatch.setattr(dp, "COUNT_LIMIT", 10)
        lines = ["date,v"] + [f"2020-01-01,{n}" for n in range(50)]
        (folder / "large.csv").write_text("\n".join(lines))
        preview = dp.preview_time_series(series("large.csv"), model_file)
        assert preview.truncated and preview.total_rows is None
        assert len(preview.rows) == dp.MAX_ROWS

    def test_missing_column(self, model_file):
        preview = dp.preview_time_series(series(time_col="day"), model_file)
        assert preview.error and 'no column "day"' in preview.message
        # the columns are still offered
        assert preview.suggestions == ["date", "north", "south"]

    @pytest.mark.parametrize(
        "path, text",
        [
            ("nothing.csv", "does not exist"),
            ("broken.csv", "cannot be read"),
            ("empty.csv", "cannot be read"),
            (".", "folder"),
        ],
    )
    def test_unreadable_files_give_a_message(self, model_file, path, text):
        preview = dp.preview_time_series(series(path), model_file)
        assert preview.error and not preview.ok
        assert text in preview.message
        assert preview.suggestions == []

    def test_bad_options_give_a_message(self, model_file):
        preview = dp.preview_time_series(series(kwargs={"nope": 1}), model_file)
        assert preview.error and "cannot be read" in preview.message

    def test_unknown_file_type(self, folder, model_file):
        (folder / "data.xyz").write_text("a,b")
        preview = dp.preview_time_series(series("data.xyz"), model_file)
        assert not preview.error and not preview.ok
        assert "cannot be previewed" in preview.message

    def test_cases_without_a_preview(self, model_file):
        for component, text in [
            (series(""), "Set the file"),
            ({"type": "Placeholder", "meta": {"name": "x"}}, "no file"),
            ({"type": "Python", "path": "a.csv", "meta": {}}, "Python function"),
            (series("https://example.org/a.csv"), "address"),
            (series(5), "Set the file"),
        ]:
            preview = dp.preview_time_series(component, model_file)
            assert not preview.ok and text in preview.message, component

    def test_unsaved_model_with_a_relative_path(self):
        preview = dp.preview_time_series(series(), None)
        assert not preview.ok and "Save the model" in preview.message

    def test_absolute_path_in_an_unsaved_model(self, folder):
        preview = dp.preview_time_series(series(str(folder / "inflow.csv")), None)
        assert preview.ok

    @pytest.mark.skipif(not HAS_PYARROW, reason="pyarrow is not installed")
    def test_parquet(self, folder, model_file):
        import pandas as pd

        pd.DataFrame({"date": ["a", "b"], "v": [1.0, 2.0]}).to_parquet(
            folder / "data.parquet"
        )
        preview = dp.preview_time_series(
            {"type": "Parquet", "path": "data.parquet", "meta": {}}, model_file
        )
        assert preview.columns == ["date", "v"]
        assert preview.rows[1] == ["b", "2.0"]


class TestTables:
    def test_row_lookup(self, model_file):
        preview = dp.preview_table(table(), model_file)
        assert preview.ok
        # every line is data
        assert preview.rows[0] == ["name", "low", "high"]
        assert preview.columns == ["1", "2", "3"]
        assert preview.suggestions == ["low", "high"]
        assert preview.total_rows == 3

    def test_two_index_columns(self, model_file):
        lookup = {"type": "Row", "cols": 2}
        assert dp.preview_table(table(lookup=lookup), model_file).suggestions == [
            "high"
        ]

    def test_col_lookup(self, model_file):
        lookup = {"type": "Col", "rows": 2}
        preview = dp.preview_table(table("transposed.csv", lookup), model_file)
        assert preview.suggestions == ["low", "high"]

    def test_messages(self, model_file):
        assert "does not exist" in dp.preview_table(table("no.csv"), model_file).message
        assert "Set the file" in dp.preview_table(table(""), model_file).message
        placeholder = {"format": "Placeholder", "meta": {}}
        assert "Only CSV" in dp.preview_table(placeholder, model_file).message
        assert "address" in dp.preview_table(table("http://a/b.csv"), None).message


class TestColumnsOf:
    def model(self):
        return {
            "network": {
                "tables": [table()],
                "time_series": [series(), {"meta": {"name": "x"}, "type": "Python"}],
            }
        }

    def test_tables_and_time_series(self, model_file):
        assert dp.columns_of(self.model(), model_file, "tables", "t") == ["low", "high"]
        assert dp.columns_of(self.model(), model_file, "time_series", "inflow") == [
            "date",
            "north",
            "south",
        ]

    def test_nothing_found(self, model_file):
        for kind, name in [("tables", "zzz"), ("tables", None), ("time_series", "x")]:
            assert dp.columns_of(self.model(), model_file, kind, name) == []
        assert dp.columns_of({}, model_file, "tables", "t") == []
        assert (
            dp.columns_of({"network": {"tables": 5}}, model_file, "tables", "t") == []
        )

    def test_cache_follows_the_file(self, folder, model_file):
        model = self.model()
        assert dp.columns_of(model, model_file, "tables", "t") == ["low", "high"]
        (folder / "scalar.csv").write_text("name,one,two,three\nA,1,2,3\n")
        assert dp.columns_of(model, model_file, "tables", "t") == [
            "one",
            "two",
            "three",
        ]


def write_model(folder, **network) -> str:
    path = folder / "model.json"
    path.write_text(
        json.dumps(
            {
                "schema_version": "2",
                "metadata": {"title": "test"},
                "timestepper": {
                    "start": "2020-01-01",
                    "end": "2020-01-03",
                    "timestep": {"type": "Days", "days": 1},
                },
                "network": {"nodes": [], "edges": [], **network},
            }
        )
    )
    return str(path)


class TestDialogs:
    def test_time_series_preview_and_columns(self, qtbot, folder):
        model = ModelConfig(write_model(folder, time_series=[series(time_col="date")]))
        dialog = NextTimeSeriesDialog(model=model, selected_name="inflow")
        qtbot.addWidget(dialog)
        panel = dialog.preview_panel
        assert panel is not None
        assert panel.table.columnCount() == 3
        assert panel.table.rowCount() == 3
        assert "3 rows, 3 columns" in panel.message.text()
        combo = dialog.form.find_field("time_col").widget.combo_box
        assert [combo.itemText(i) for i in range(combo.count())] == [
            "",
            "date",
            "north",
            "south",
        ]
        assert combo.currentText() == "date"
        # the value was not changed by listing the columns
        assert not dialog.save_button.isEnabled()

    def test_preview_follows_the_path(self, qtbot, folder):
        model = ModelConfig(write_model(folder, time_series=[series()]))
        dialog = NextTimeSeriesDialog(model=model, selected_name="inflow")
        qtbot.addWidget(dialog)
        field = dialog.form.find_field("path")
        field.widget.line_edit.setText("semicolon.csv")
        dialog.refresh_preview()
        # a comma separated reading of the semicolon file has one column
        assert dialog.preview_panel.table.columnCount() == 1
        field.widget.line_edit.setText("nothing.csv")
        dialog.refresh_preview()
        panel = dialog.preview_panel
        assert panel.table.isHidden()
        assert "does not exist" in panel.message.text()
        combo = dialog.form.find_field("time_col").widget.combo_box
        assert combo.count() == 1

    def test_preview_follows_the_read_options(self, qtbot, folder):
        model = ModelConfig(write_model(folder, time_series=[series("semicolon.csv")]))
        dialog = NextTimeSeriesDialog(model=model, selected_name="inflow")
        qtbot.addWidget(dialog)
        assert dialog.preview_panel.table.columnCount() == 1
        dialog.form.find_field("kwargs").widget.text.setPlainText('{"sep": ";"}')
        dialog.refresh_preview()
        assert dialog.preview_panel.table.columnCount() == 2

    def test_a_change_updates_the_preview_after_a_pause(self, qtbot, folder):
        model = ModelConfig(write_model(folder, time_series=[series()]))
        dialog = NextTimeSeriesDialog(model=model, selected_name="inflow")
        qtbot.addWidget(dialog)
        dialog.form.find_field("path").widget.line_edit.setText("semicolon.csv")
        assert dialog.preview_timer.isActive()
        qtbot.waitUntil(lambda: dialog.preview_panel.table.columnCount() == 1)

    def test_time_column_not_in_the_file_is_reported(self, qtbot, folder):
        model = ModelConfig(write_model(folder, time_series=[series(time_col="day")]))
        dialog = NextTimeSeriesDialog(model=model, selected_name="inflow")
        qtbot.addWidget(dialog)
        assert 'no column "day"' in dialog.preview_panel.message.text()

    def test_table_preview(self, qtbot, folder):
        model = ModelConfig(write_model(folder, tables=[table()]))
        dialog = NextTablesDialog(model=model, selected_name="t")
        qtbot.addWidget(dialog)
        panel = dialog.preview_panel
        assert panel.table.rowCount() == 3
        assert panel.table.item(0, 1).text() == "low"

    def test_switching_components_replaces_the_preview(self, qtbot, folder):
        other = {**series("semicolon.csv"), "meta": {"name": "other"}}
        model = ModelConfig(write_model(folder, time_series=[series(), other]))
        dialog = NextTimeSeriesDialog(model=model, selected_name="inflow")
        qtbot.addWidget(dialog)
        dialog.select("other")
        assert dialog.preview_panel.table.columnCount() == 1
        assert dialog.form_container.count() == 2

    def test_saving_does_not_change_the_component(self, qtbot, folder):
        component = series(time_col="date", kwargs={"dayfirst": True})
        model = ModelConfig(write_model(folder, time_series=[component]))
        dialog = NextTimeSeriesDialog(model=model, selected_name="inflow")
        qtbot.addWidget(dialog)
        assert dialog.save() == component


class TestMetricColumn:
    def metric_widget(self, qtbot, folder, value):
        from pywr_editor.dialects.next.schema import FieldSpec
        from pywr_editor.form import Form, FieldConfig

        model = ModelConfig(write_model(folder, tables=[table()]))
        spec = FieldSpec(name="metric", label="Metric", kind="ref", ref="Metric")
        form = Form(
            fields={
                "General": [
                    FieldConfig(
                        name="metric",
                        value=value,
                        field_type=MetricWidget,
                        field_args={"spec": spec, "model_config": model},
                    )
                ]
            },
        )
        qtbot.addWidget(form)
        form.load_fields()
        return form.find_field("metric").widget

    def test_columns_are_offered(self, qtbot, folder):
        widget = self.metric_widget(
            qtbot, folder, {"type": "Table", "table": "t", "column": "low"}
        )
        combo = widget.editors["column"].widget
        assert [combo.itemText(i) for i in range(combo.count())] == ["", "low", "high"]
        assert combo.currentText() == "low"
        assert widget.get_value() == {"type": "Table", "table": "t", "column": "low"}

    def test_columns_follow_the_table(self, qtbot, folder):
        (folder / "other.csv").write_text("n,aa\nA,1\n")
        widget = self.metric_widget(qtbot, folder, {"type": "Table", "table": "t"})
        model_file = folder / "model.json"
        data = json.loads(model_file.read_text())
        data["network"]["tables"].append(
            {**table("other.csv"), "meta": {"name": "other"}}
        )
        model_file.write_text(json.dumps(data))
        widget.model_config = ModelConfig(str(model_file))
        widget.editors["table"].widget.setCurrentText("other")
        combo = widget.editors["column"].widget
        assert [combo.itemText(i) for i in range(combo.count())] == ["", "aa"]

    def test_a_list_of_columns_is_kept(self, qtbot, folder):
        value = {"type": "Table", "table": "t", "column": ["low", "high"]}
        widget = self.metric_widget(qtbot, folder, value)
        assert widget.get_value() == value

    def test_a_column_not_in_the_file_is_kept(self, qtbot, folder):
        value = {"type": "Table", "table": "t", "column": "other"}
        widget = self.metric_widget(qtbot, folder, value)
        assert widget.get_value() == value
