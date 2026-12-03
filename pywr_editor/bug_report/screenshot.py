import atexit
import shutil
import tempfile
from pathlib import Path

from PySide6.QtCore import QRect
from PySide6.QtGui import QColor, QPainter, QPixmap
from PySide6.QtWidgets import (
    QDockWidget,
    QGraphicsSimpleTextItem,
    QGraphicsTextItem,
    QMainWindow,
    QWidget,
)

"""
 Screenshots for the bug report. A screenshot can show node names and values, so the
 names and values can be hidden: the text of the schematic is hidden while the image is
 taken and the panels that list components or show their data, and the status bar,
 are covered. The image is saved in a temporary folder that is deleted when the editor
 closes.
"""

COVER_COLOUR = QColor("#9ca3af")
_temp_dir: Path | None = None


def text_items(window: QMainWindow) -> list:
    """The text items of the schematic scene (labels of nodes, edges and shapes)."""
    schematic = getattr(window, "schematic", None)
    scene = schematic.scene if schematic is not None else None
    if scene is None:
        return []
    return [
        item
        for item in scene.items()
        if isinstance(item, (QGraphicsTextItem, QGraphicsSimpleTextItem))
    ]


def covered_areas(window: QMainWindow) -> list[QRect]:
    """The areas of the window that hide names and values, in window coordinates."""
    widgets: list[QWidget] = [
        d for d in window.findChildren(QDockWidget) if d.isVisible()
    ]
    status_bar = window.statusBar()
    if status_bar is not None and status_bar.isVisible():
        widgets.append(status_bar)
    areas = []
    for widget in widgets:
        top_left = widget.mapTo(window, widget.rect().topLeft())
        areas.append(QRect(top_left, widget.size()))
    return areas


def grab_window(window: QMainWindow, hide_names: bool = True) -> QPixmap:
    """
    Takes a screenshot of the window.
    :param window: The main window.
    :param hide_names: Whether to hide the names and values: the text of the
    schematic is left out and the docks and the status bar are covered.
    :return: The image.
    """
    hidden = []
    if hide_names:
        for item in text_items(window):
            if item.isVisible():
                item.setVisible(False)
                hidden.append(item)
    try:
        pixmap = window.grab()
    finally:
        for item in hidden:
            item.setVisible(True)
    if hide_names:
        painter = QPainter(pixmap)
        for area in covered_areas(window):
            painter.fillRect(area, COVER_COLOUR)
        painter.end()
    return pixmap


def temp_dir() -> Path:
    """The folder of the screenshots, created when first needed."""
    global _temp_dir
    if _temp_dir is None or not _temp_dir.is_dir():
        _temp_dir = Path(tempfile.mkdtemp(prefix="pywr-editor-report-"))
    return _temp_dir


def save_temp_screenshot(pixmap: QPixmap) -> Path | None:
    """
    Saves a screenshot in the temporary folder.
    :param pixmap: The image.
    :return: The path of the file, or None if it could not be written.
    """
    path = temp_dir() / f"screenshot-{len(list(temp_dir().iterdir())) + 1}.png"
    return path if pixmap.save(str(path), "PNG") else None


def cleanup_temp_files() -> None:
    """Deletes the folder of the screenshots."""
    global _temp_dir
    if _temp_dir is not None:
        shutil.rmtree(_temp_dir, ignore_errors=True)
        _temp_dir = None


atexit.register(cleanup_temp_files)
