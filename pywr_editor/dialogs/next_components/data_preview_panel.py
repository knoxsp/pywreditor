from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QAbstractItemView,
    QLabel,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from pywr_editor.model.data_preview import MAX_COLUMNS, DataPreview

"""
 Shows the start of the data file of a table or time series: a message when the file
 cannot be read, otherwise the first rows and the size of the file.
"""


class DataPreviewPanel(QWidget):
    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("data_preview")
        self.message = QLabel()
        self.message.setObjectName("data_preview_message")
        self.message.setWordWrap(True)
        self.table = QTableWidget()
        self.table.setObjectName("data_preview_table")
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        self.table.setMaximumHeight(220)
        self.table.setAccessibleName("Preview of the data file")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.message)
        layout.addWidget(self.table)
        self.show_preview(None)

    def show_preview(self, preview: DataPreview | None) -> None:
        """
        Shows a preview.
        :param preview: The preview. None clears the panel.
        :return: None
        """
        self.table.clear()
        self.table.setRowCount(0)
        self.table.setColumnCount(0)
        if preview is None:
            self.message.setText("")
            self.table.hide()
            return
        text = preview.message or ""
        if preview.ok:
            columns = preview.columns[:MAX_COLUMNS]
            self.table.setColumnCount(len(columns))
            self.table.setHorizontalHeaderLabels(columns)
            self.table.setRowCount(len(preview.rows))
            for row, values in enumerate(preview.rows):
                for column, value in enumerate(values[:MAX_COLUMNS]):
                    self.table.setItem(row, column, QTableWidgetItem(value))
            self.table.show()
            note = self.size_note(preview)
            text = f"{text}. {note}" if text else note
        else:
            self.table.hide()
        self.message.setStyleSheet("color: #d13438" if preview.error else "")
        self.message.setText(text)

    @staticmethod
    def size_note(preview: DataPreview) -> str:
        """Describes how much of the file is shown."""
        shown = len(preview.rows)
        columns = len(preview.columns)
        if preview.truncated:
            total = (
                f"of {preview.total_rows} rows" if preview.total_rows else "of the rows"
            )
            return f"First {shown} {total}, {columns} columns."
        rows = "row" if shown == 1 else "rows"
        return f"{shown} {rows}, {columns} columns."
