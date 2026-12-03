from PySide6.QtCore import Slot
from PySide6.QtWidgets import QMessageBox, QPushButton, QSizePolicy, QWidget


class LoadAdjustmentsButton(QPushButton):
    def __init__(self, adjustments: list[str], parent: QWidget | None = None):
        """
        Initialises the status bar button that tells what was adjusted in memory when
        a pywr v1 model was opened. Clicking it lists the adjustments.
        :param adjustments: The adjustments, in words.
        :param parent: The parent widget.
        """
        super().__init__(parent)
        self.adjustments = adjustments
        self.saved = False

        self.setText(f"Adjusted on opening ({len(adjustments)})")
        self.setFlat(True)
        self.setSizePolicy(QSizePolicy.Minimum, QSizePolicy.Minimum)
        self.setToolTip(self.message())
        # noinspection PyUnresolvedReferences
        self.clicked.connect(self.show_message)

    def mark_saved(self) -> None:
        """
        Tells that the adjustments were written to the file, so the file has changed.
        :return: None
        """
        self.saved = True
        self.setText(f"Adjusted on opening ({len(self.adjustments)}, saved)")
        self.setToolTip(self.message())

    def message(self) -> str:
        """
        Returns the text that lists the adjustments.
        :return: The text.
        """
        lines = "\n".join(f"- {adjustment}" for adjustment in self.adjustments)
        if self.saved:
            return (
                "The model was adjusted in memory when it was opened, and the "
                "adjustments were written to the file when it was saved:\n\n"
                f"{lines}"
            )
        return (
            "The model was adjusted in memory when it was opened:\n\n"
            f"{lines}\n\n"
            "The file has not been changed. The adjustments are written when the "
            "model is saved. To keep the file as it is, close the model and choose "
            "Discard."
        )

    @Slot()
    def show_message(self) -> None:
        """
        Shows the adjustments.
        :return: None
        """
        QMessageBox.information(self, "Model adjusted on opening", self.message())
