import shutil

import pytest
from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QImage, QPainter
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QMenu

from pywr_editor import MainWindow
from pywr_editor.schematic import SchematicNode
from pywr_editor.schematic.keyboard import HELP_TEXT, SHAPE_TYPES
from tests.utils import resolve_model_path

NO = Qt.KeyboardModifier.NoModifier
ALT = Qt.KeyboardModifier.AltModifier
SHIFT = Qt.KeyboardModifier.ShiftModifier
CTRL = Qt.KeyboardModifier.ControlModifier


@pytest.fixture
def window(qtbot, tmp_path) -> MainWindow:
    model_file = tmp_path / "model.json"
    shutil.copy(resolve_model_path("model_delete_nodes.json"), model_file)
    window = MainWindow(str(model_file))
    window.hide()
    window.editor_settings.save_schematic_lock(False)
    yield window
    window.model_config.reset_change_flag()
    window.close()


def key(schematic, key, modifiers=NO):
    QTest.keyClick(schematic, key, modifiers)


def selected(schematic) -> list[str]:
    return sorted(n.name for n in schematic.selected_nodes)


def focus_name(schematic) -> str | None:
    kind_name = schematic.keyboard_item
    return kind_name[1] if kind_name else None


def focus(schematic, name: str, select: bool = True) -> None:
    schematic.set_keyboard_item(schematic.node_items[name], select=select)


def position(window, name: str) -> list[float]:
    return list(window.model_config.nodes.config(name)["position"]["schematic"])


class TestFocus:
    def test_items_are_in_reading_order(self, window):
        schematic = window.schematic
        order = [schematic.item_key(i)[1] for i in schematic.focusable_items()]
        assert set(order) == {
            "Reservoir",
            "Link1",
            "Link2",
            "Link3",
            "Link4",
            "Virtual storage",
        }
        # rows from the top, then left to right
        assert order[-1] == "Link1" or order.index("Link3") > order.index("Link2")
        assert order.index("Link2") < order.index("Link3")

    def test_tab_moves_through_the_items_and_leaves(self, window):
        schematic = window.schematic
        order = [schematic.item_key(i)[1] for i in schematic.focusable_items()]
        assert schematic.step_focus(True)
        assert focus_name(schematic) == order[0]
        assert selected(schematic) == [order[0]]
        for name in order[1:]:
            assert schematic.step_focus(True)
            assert focus_name(schematic) == name
            assert selected(schematic) == [name]
        # after the last item the focus is free to leave the schematic
        assert not schematic.step_focus(True)
        assert focus_name(schematic) == order[-1]
        # and backwards
        for name in reversed(order[:-1]):
            assert schematic.step_focus(False)
            assert focus_name(schematic) == name
        assert not schematic.step_focus(False)

    def test_arrows_move_to_the_nearest_item(self, window):
        schematic = window.schematic
        focus(schematic, "Link3")
        key(schematic, Qt.Key.Key_Right)
        assert focus_name(schematic) == "Reservoir"
        assert selected(schematic) == ["Reservoir"]
        key(schematic, Qt.Key.Key_Left)
        assert focus_name(schematic) == "Link3"
        key(schematic, Qt.Key.Key_Up)
        assert focus_name(schematic) == "Link2"
        key(schematic, Qt.Key.Key_Down)
        assert focus_name(schematic) in ("Link3", "Reservoir")

    def test_arrow_without_an_item_in_that_direction(self, window):
        schematic = window.schematic
        focus(schematic, "Link1")
        key(schematic, Qt.Key.Key_Right)
        assert focus_name(schematic) == "Link1"
        assert "No item" in window.statusBar().currentMessage()

    def test_home_and_end(self, window):
        schematic = window.schematic
        order = [schematic.item_key(i)[1] for i in schematic.focusable_items()]
        key(schematic, Qt.Key.Key_End)
        assert focus_name(schematic) == order[-1]
        key(schematic, Qt.Key.Key_Home)
        assert focus_name(schematic) == order[0]

    def test_the_focus_is_described(self, window):
        schematic = window.schematic
        focus(schematic, "Link2")
        message = window.statusBar().currentMessage()
        assert message.startswith("Link2,") and "connections" in message
        assert "selected" in message
        assert "Link2" in schematic.accessibleName()

    def test_the_focus_follows_the_item_after_a_redraw(self, window):
        schematic = window.schematic
        focus(schematic, "Link3")
        schematic.reload()
        assert schematic.keyboard_focus_item is schematic.node_items["Link3"]

    def test_focus_ring_is_drawn(self, window, monkeypatch):
        schematic = window.schematic
        focus(schematic, "Link3")
        monkeypatch.setattr(schematic, "hasFocus", lambda: True)
        item = schematic.node_items["Link3"]
        rect = item.sceneBoundingRect().adjusted(-30, -30, 30, 30)
        image = QImage(int(rect.width()), int(rect.height()), QImage.Format_ARGB32)
        image.fill(QColor(0, 0, 0, 0))
        painter = QPainter(image)
        painter.translate(-rect.topLeft())
        schematic.drawForeground(painter, rect)
        painter.end()
        drawn = [
            image.pixelColor(x, y).alpha() > 0
            for x in range(image.width())
            for y in range(image.height())
        ]
        assert any(drawn)

        # nothing is drawn without the focus
        monkeypatch.setattr(schematic, "hasFocus", lambda: False)
        image.fill(QColor(0, 0, 0, 0))
        painter = QPainter(image)
        painter.translate(-rect.topLeft())
        schematic.drawForeground(painter, rect)
        painter.end()
        assert not any(
            image.pixelColor(x, y).alpha() > 0
            for x in range(image.width())
            for y in range(image.height())
        )

    def test_schematic_is_in_the_tab_order(self, window):
        assert window.schematic.focusPolicy() == Qt.FocusPolicy.StrongFocus
        assert window.schematic.accessibleName().startswith("Schematic")
        assert window.schematic.accessibleDescription() == HELP_TEXT

    def test_help_key(self, window):
        key(window.schematic, Qt.Key.Key_Question, SHIFT)
        assert "Alt+Arrow" in window.statusBar().currentMessage()


class TestSelect:
    def test_space_selects_the_focused_item(self, window):
        schematic = window.schematic
        focus(schematic, "Link3", select=False)
        assert selected(schematic) == []
        key(schematic, Qt.Key.Key_Space)
        assert selected(schematic) == ["Link3"]

    def test_ctrl_space_toggles(self, window):
        schematic = window.schematic
        focus(schematic, "Link3")
        focus(schematic, "Reservoir", select=False)
        key(schematic, Qt.Key.Key_Space, CTRL)
        assert selected(schematic) == ["Link3", "Reservoir"]
        key(schematic, Qt.Key.Key_Space, CTRL)
        assert selected(schematic) == ["Link3"]

    def test_shift_arrow_extends_the_selection(self, window):
        schematic = window.schematic
        focus(schematic, "Link3")
        key(schematic, Qt.Key.Key_Right, SHIFT)
        assert selected(schematic) == ["Link3", "Reservoir"]
        assert focus_name(schematic) == "Reservoir"

    def test_toolbar_follows_the_keyboard_selection(self, window):
        schematic = window.schematic
        focus(schematic, "Link3")
        assert window.app_actions.get("delete-node").isEnabled()
        assert window.app_actions.get("edit-node").isEnabled()


class TestMove:
    def test_alt_arrow_moves_the_selection(self, window):
        schematic = window.schematic
        window.editor_settings.save_schematic_lock(False)
        focus(schematic, "Link3")
        before = position(window, "Link3")
        step = 10
        settings = window.editor_settings
        if settings.is_snap_to_grid_enabled:
            step = max(settings.grid_size, 1)
        key(schematic, Qt.Key.Key_Right, ALT)
        assert position(window, "Link3") == [before[0] + step, before[1]]
        key(schematic, Qt.Key.Key_Down, ALT)
        assert position(window, "Link3") == [before[0] + step, before[1] + step]
        assert window.model_config.has_changes
        # one undo per key press
        window.undo_stack.undo()
        assert position(window, "Link3") == [before[0] + step, before[1]]
        window.undo_stack.undo()
        assert position(window, "Link3") == before
        window.undo_stack.redo()
        assert position(window, "Link3") == [before[0] + step, before[1]]

    def test_shift_moves_a_larger_step(self, window):
        schematic = window.schematic
        window.editor_settings.save_schematic_lock(False)
        focus(schematic, "Link3")
        before = position(window, "Link3")
        key(schematic, Qt.Key.Key_Left, ALT)
        small = before[0] - position(window, "Link3")[0]
        key(schematic, Qt.Key.Key_Right, ALT)
        key(schematic, Qt.Key.Key_Left, ALT | SHIFT)
        assert before[0] - position(window, "Link3")[0] == small * 5

    def test_all_selected_items_move(self, window):
        schematic = window.schematic
        window.editor_settings.save_schematic_lock(False)
        focus(schematic, "Link3")
        focus(schematic, "Reservoir", select=False)
        key(schematic, Qt.Key.Key_Space, CTRL)
        before = {n: position(window, n) for n in ("Link3", "Reservoir")}
        key(schematic, Qt.Key.Key_Down, ALT)
        for name, old in before.items():
            assert position(window, name)[1] > old[1]
        assert window.undo_stack.undoText() == "moved 2 items"

    def test_a_locked_schematic_does_not_move(self, window):
        schematic = window.schematic
        window.editor_settings.save_schematic_lock(True)
        focus(schematic, "Link3")
        before = position(window, "Link3")
        commands = window.undo_stack.count()
        key(schematic, Qt.Key.Key_Right, ALT)
        assert position(window, "Link3") == before
        assert "locked" in window.statusBar().currentMessage()
        assert window.undo_stack.count() == commands

    def test_nothing_moves_while_the_model_runs(self, window):
        schematic = window.schematic
        window.editor_settings.save_schematic_lock(False)
        window.is_model_running = True
        focus(schematic, "Link3")
        before = position(window, "Link3")
        key(schematic, Qt.Key.Key_Right, ALT)
        assert position(window, "Link3") == before
        window.is_model_running = False


class TestConnect:
    def test_connect_with_the_keyboard(self, window):
        schematic = window.schematic
        model = window.model_config
        focus(schematic, "Link1")
        before = list(model.edges.targets("Link1"))
        key(schematic, Qt.Key.Key_C)
        assert schematic.connecting_node_props.enabled
        assert schematic.connecting_node_props.source_node.name == "Link1"
        assert schematic.keyboard_target is not None
        assert "Connect" in window.statusBar().currentMessage()
        target = schematic.keyboard_target[1]

        key(schematic, Qt.Key.Key_Return)
        assert not schematic.connecting_node_props.enabled
        assert schematic.keyboard_target is None
        assert model.edges.targets("Link1") == before + [target]
        # one undo step
        window.undo_stack.undo()
        assert model.edges.targets("Link1") == before

    def test_tab_picks_another_target(self, window):
        schematic = window.schematic
        focus(schematic, "Link1")
        key(schematic, Qt.Key.Key_C)
        targets = [schematic.item_key(i)[1] for i in schematic.connection_targets()]
        assert len(targets) >= 2
        first = schematic.keyboard_target[1]
        key(schematic, Qt.Key.Key_Tab)
        second = schematic.keyboard_target[1]
        assert second != first and second in targets
        key(schematic, Qt.Key.Key_Backtab, SHIFT)
        assert schematic.keyboard_target[1] == first
        # the temporary edge follows the target
        key(schematic, Qt.Key.Key_Tab)
        target = schematic.node_items[schematic.keyboard_target[1]]
        edge = schematic.connecting_node_props.temp_edge
        assert edge.target_point == schematic.item_centre(target)
        key(schematic, Qt.Key.Key_Space)
        assert window.model_config.edges.targets("Link1")[-1] == second
        assert not schematic.connecting_node_props.enabled

    def test_arrow_picks_the_target_in_that_direction(self, window):
        schematic = window.schematic
        focus(schematic, "Link1")
        key(schematic, Qt.Key.Key_C)
        current = schematic.find_item(schematic.keyboard_target)
        expected = schematic.nearest_in_direction(
            current, schematic.connection_targets(), (-1, 0)
        )
        key(schematic, Qt.Key.Key_Left)
        if expected is not None:
            assert schematic.keyboard_target == schematic.item_key(expected)

    def test_abort(self, window):
        schematic = window.schematic
        model = window.model_config
        focus(schematic, "Link1")
        before = list(model.edges.targets("Link1"))
        key(schematic, Qt.Key.Key_C)
        assert schematic.connecting_node_props.enabled
        # the Escape shortcut runs this
        schematic.on_connect_node_end()
        assert not schematic.connecting_node_props.enabled
        assert schematic.keyboard_target is None
        assert model.edges.targets("Link1") == before

    def test_needs_one_selected_node(self, window):
        schematic = window.schematic
        schematic.scene.clearSelection()
        key(schematic, Qt.Key.Key_C)
        assert not schematic.connecting_node_props.enabled
        assert "Select one node" in window.statusBar().currentMessage()

    def test_not_while_the_model_runs(self, window):
        schematic = window.schematic
        focus(schematic, "Link1")
        window.is_model_running = True
        key(schematic, Qt.Key.Key_C)
        assert not schematic.connecting_node_props.enabled
        window.is_model_running = False


class TestDelete:
    def test_delete_the_selection(self, window):
        schematic = window.schematic
        model = window.model_config
        focus(schematic, "Link3")
        key(schematic, Qt.Key.Key_Delete)
        assert "Link3" not in schematic.node_items
        assert "Link3" not in model.nodes.names
        # the focus is on an item that is left
        assert schematic.keyboard_focus_item is not None
        assert focus_name(schematic) != "Link3"
        window.undo_stack.undo()
        assert "Link3" in schematic.node_items

    def test_delete_several_items(self, window):
        schematic = window.schematic
        focus(schematic, "Link3")
        focus(schematic, "Reservoir", select=False)
        key(schematic, Qt.Key.Key_Space, CTRL)
        key(schematic, Qt.Key.Key_Delete)
        assert "Link3" not in schematic.node_items
        assert "Reservoir" not in schematic.node_items
        window.undo_stack.undo()
        assert {"Link3", "Reservoir"} <= set(schematic.node_items)

    def test_delete_without_selection_does_nothing(self, window):
        schematic = window.schematic
        schematic.scene.clearSelection()
        key(schematic, Qt.Key.Key_Delete)
        assert len(schematic.node_items) == 6

    def test_not_while_the_model_runs(self, window):
        schematic = window.schematic
        focus(schematic, "Link3")
        window.is_model_running = True
        key(schematic, Qt.Key.Key_Delete)
        assert "Link3" in schematic.node_items
        window.is_model_running = False


class TestAdd:
    def test_menu_lists_nodes_and_shapes(self, window):
        menu = window.schematic.build_add_menu()
        data = [a.data() for a in menu.actions() if a.data()]
        assert "link" in data or "Link" in data or len(data) > 3
        for mime_type in SHAPE_TYPES.values():
            assert mime_type in data

    def test_add_a_node(self, window):
        schematic = window.schematic
        focus(schematic, "Link3")
        node_type = next(
            a.data() for a in schematic.build_add_menu().actions() if a.data()
        )
        before = set(schematic.node_items)
        assert schematic.add_item_by_key(node_type)
        new = set(schematic.node_items) - before
        assert len(new) == 1
        name = new.pop()
        # selected and focused, to the right of the node that had the focus
        assert selected(schematic) == [name]
        assert focus_name(schematic) == name
        assert position(window, name)[0] > position(window, "Link3")[0]
        window.undo_stack.undo()
        assert name not in schematic.node_items

    def test_add_a_shape(self, window):
        schematic = window.schematic
        before = set(schematic.shape_items)
        assert schematic.add_item_by_key(SHAPE_TYPES["Rectangle"])
        assert len(set(schematic.shape_items) - before) == 1
        assert schematic.keyboard_item[0] == "shape"
        window.undo_stack.undo()
        assert set(schematic.shape_items) == before

    def test_add_without_a_focused_item_uses_the_view_centre(self, window):
        schematic = window.schematic
        schematic.keyboard_item = None
        node_type = next(
            a.data() for a in schematic.build_add_menu().actions() if a.data()
        )
        before = set(schematic.node_items)
        assert schematic.add_item_by_key(node_type)
        assert len(set(schematic.node_items) - before) == 1

    def test_a_key_opens_the_menu(self, window, monkeypatch):
        shown = []
        monkeypatch.setattr(
            window.schematic, "exec_menu", lambda menu, point: shown.append(menu)
        )
        key(window.schematic, Qt.Key.Key_A)
        assert len(shown) == 1
        key(window.schematic, Qt.Key.Key_Insert)
        assert len(shown) == 2

    def test_choosing_in_the_menu_adds(self, window, monkeypatch):
        schematic = window.schematic
        focus(schematic, "Link3")

        def choose(menu, point):
            return next(a for a in menu.actions() if a.data())

        monkeypatch.setattr(schematic, "exec_menu", choose)
        before = set(schematic.node_items)
        key(schematic, Qt.Key.Key_A)
        assert len(set(schematic.node_items) - before) == 1

    def test_not_while_the_model_runs(self, window, monkeypatch):
        window.is_model_running = True
        shown = []
        monkeypatch.setattr(
            window.schematic, "exec_menu", lambda menu, point: shown.append(menu)
        )
        key(window.schematic, Qt.Key.Key_A)
        assert shown == []
        assert not window.schematic.add_item_by_key(SHAPE_TYPES["Text box"])
        window.is_model_running = False


class TestOpen:
    def test_enter_opens_the_node(self, window, monkeypatch):
        opened = []
        monkeypatch.setattr(
            SchematicNode, "on_show_node_data", lambda self: opened.append(self.name)
        )
        focus(window.schematic, "Link2")
        key(window.schematic, Qt.Key.Key_Return)
        key(window.schematic, Qt.Key.Key_Enter)
        assert opened == ["Link2", "Link2"]

    def test_menu_key_opens_the_context_menu(self, window, monkeypatch):
        shown = []
        monkeypatch.setattr(
            window.schematic, "exec_menu", lambda menu, point: shown.append(menu)
        )
        schematic = window.schematic
        focus(schematic, "Link2", select=False)
        key(schematic, Qt.Key.Key_Menu)
        assert len(shown) == 1
        # the node is selected, so that the menu acts on it
        assert selected(schematic) == ["Link2"]
        key(schematic, Qt.Key.Key_F10, SHIFT)
        assert len(shown) == 2


class TestToolbar:
    def test_every_toolbar_button_can_be_reached_with_tab(self, window):
        from pywr_editor.toolbar.base_button import ToolbarBaseButton

        buttons = window.toolbar.findChildren(ToolbarBaseButton)
        assert buttons
        for button in buttons:
            assert button.focusPolicy() & Qt.FocusPolicy.TabFocus, button.text()
            # a button has a name for assistive technology
            assert button.text() or button.toolTip() or button.accessibleName()

    def test_ribbon_tabs_can_be_reached(self, window):
        from PySide6.QtWidgets import QTabBar

        for bar in window.toolbar.findChildren(QTabBar):
            assert bar.focusPolicy() & Qt.FocusPolicy.TabFocus
