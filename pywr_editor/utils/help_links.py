from dataclasses import dataclass

from PySide6.QtCore import QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QMenu, QWidget


@dataclass(frozen=True)
class HelpLink:
    """A page of documentation."""

    key: str
    """ The dialect key the page is about ("v1" or "next"), or "editor" """
    label: str
    """ The text of the menu entry """
    url: str
    """ The address of the page """


HELP_LINKS = (
    HelpLink("v1", "pywr v1 documentation", "https://pywr.github.io/pywr/"),
    HelpLink("next", "pywr v2 documentation", "https://pywr.github.io/pywr-next/"),
    HelpLink(
        "editor", "Editor documentation", "https://github.com/pywr-editor/editor#readme"
    ),
)


def help_links(current: str | None = None) -> list[HelpLink]:
    """
    Returns the documentation pages, with the one of the current model format first.
    :param current: The dialect key of the open model ("v1" or "next"). If None, the
    pages are returned in the default order.
    :return: The pages. The other pages keep their default order.
    """
    return sorted(HELP_LINKS, key=lambda link: link.key != current)


def open_help_link(url: str) -> bool:
    """Opens a page in the default browser."""
    return QDesktopServices.openUrl(QUrl(url))


def build_help_menu(parent: QWidget | None, current: str | None = None) -> QMenu:
    """
    Builds the Help menu, with an entry for each documentation page.
    :param parent: The parent widget.
    :param current: The dialect key of the open model, if any. Its documentation is
    listed first.
    :return: The menu.
    """
    menu = QMenu("Help", parent)
    for link in help_links(current):
        action = menu.addAction(link.label)
        action.setToolTip(link.url)
        action.setStatusTip(link.url)
        action.triggered.connect(
            lambda _checked=False, url=link.url: open_help_link(url)
        )
    return menu


__all__ = ["HelpLink", "HELP_LINKS", "help_links", "open_help_link", "build_help_menu"]
