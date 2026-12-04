from typing import TYPE_CHECKING, Union

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QAction, QColor, QKeyEvent, QPainter, QPen
from PySide6.QtWidgets import QGraphicsItem, QMenu

from pywr_editor.schematic.node import SchematicNode
from pywr_editor.schematic.shapes.abstract_schematic_shape import (
    AbstractSchematicShape,
)

if TYPE_CHECKING:
    from pywr_editor.schematic import Schematic

"""
 Keyboard operation of the schematic. Every action that needs the mouse has a key:

   Tab, Shift+Tab    next / previous item (the focus leaves the schematic after the last)
   Arrows            the nearest item in that direction (Home / End: first / last)
   Shift+Arrow       the same, adding the item to the selection
   Space             select the focused item (Ctrl+Space: toggle it in the selection)
   Enter             open the focused node (double-click)
   Delete            delete the selected items
   Alt+Arrow         move the selected items by a step (Shift: 5 steps)
   C                 connect the selected node: Tab or arrows pick the target,
                     Enter confirms, Escape aborts
   A, Insert         add a node or shape: a menu lists the types
   Menu, Shift+F10   open the context menu of the focused node
   ?                 show this list

 Selection follows the focus: moving the focus selects the item. The focus is drawn as
 a dashed frame around the item. No Qt events other than keys are handled here.
"""

HELP_TEXT = (
    "Tab/Arrows: move focus and select. Shift+Arrow: add to selection. Space: "
    "select. Ctrl+Space: toggle. Enter: open. Delete: delete. Alt+Arrow: move "
    "(Shift: bigger step). C: connect (Tab/Arrows pick, Enter confirms, Esc aborts). "
    "A: add a node or shape. Menu: context menu."
)
SHAPE_TYPES = {
    "Text box": "Shape.TextShape",
    "Rectangle": "Shape.RectangleShape",
    "Arrow": "Shape.ArrowShape",
}
""" The shapes the keyboard can add, with the type the library uses """
DIRECTIONS = {
    Qt.Key.Key_Left: (-1, 0),
    Qt.Key.Key_Right: (1, 0),
    Qt.Key.Key_Up: (0, -1),
    Qt.Key.Key_Down: (0, 1),
}
MOVE_STEP = 10
""" The step of a move by key, in scene pixels, when there is no grid """
LARGE_STEP = 5
""" How many steps the Shift modifier moves """

ItemKey = tuple[str, str]
""" ("node", name) or ("shape", id), so that the focus survives a redraw """


class SchematicKeyboardMixin:
    """Adds the keyboard operation to the Schematic view."""

    def init_keyboard(self: "Schematic") -> None:
        """
        Sets up the focus and the state of the keyboard operation.
        :return: None
        """
        self.keyboard_item: ItemKey | None = None
        """ The item with the keyboard focus """
        self.keyboard_target: ItemKey | None = None
        """ The node a connection from the keyboard would end on """
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setAccessibleName("Schematic")
        self.setAccessibleDescription(HELP_TEXT)

    # ------------------------------------------------------------------ items
    @staticmethod
    def item_key(item: QGraphicsItem) -> ItemKey | None:
        """
        Identifies an item.
        :param item: The node or shape.
        :return: The key, None for any other item.
        """
        if isinstance(item, SchematicNode):
            return "node", item.name
        if isinstance(item, AbstractSchematicShape):
            return "shape", item.id
        return None

    def find_item(
        self: "Schematic", key: ItemKey | None
    ) -> Union[SchematicNode, AbstractSchematicShape, None]:
        """
        Finds an item by key.
        :param key: The key.
        :return: The item, None if it is not on the schematic.
        """
        if key is None:
            return None
        kind, name = key
        item = (
            self.node_items.get(name) if kind == "node" else self.shape_items.get(name)
        )
        if item is None or item.scene() is not self.scene:
            return None
        return item

    def focusable_items(self: "Schematic") -> list:
        """
        Lists the items the keyboard can reach, in reading order (rows from the top,
        left to right). Hidden items are left out.
        :return: The nodes and shapes.
        """
        items = [
            item
            for item in self.scene.items()
            if isinstance(item, (SchematicNode, AbstractSchematicShape))
            and item.isVisible()
            and self.item_key(item) is not None
        ]
        # the position, not the bounding box, which changes with the selection
        return sorted(
            items,
            key=lambda i: (
                round(i.scenePos().y() / 40),
                i.scenePos().x(),
                str(self.item_key(i)),
            ),
        )

    @staticmethod
    def item_centre(item: QGraphicsItem) -> QPointF:
        return item.sceneBoundingRect().center()

    @property
    def keyboard_focus_item(self: "Schematic"):
        """The item with the keyboard focus, None if there is none."""
        item = self.find_item(self.keyboard_item)
        if item is None:
            self.keyboard_item = None
        return item

    def set_keyboard_item(
        self: "Schematic",
        item: QGraphicsItem | None,
        select: bool = True,
        extend: bool = False,
        announce: bool = True,
    ) -> None:
        """
        Moves the keyboard focus to an item.
        :param item: The item, None to clear the focus.
        :param select: Whether to select the item.
        :param extend: Whether to keep the current selection.
        :param announce: Whether to describe the item in the status bar.
        :return: None
        """
        self.keyboard_item = self.item_key(item) if item is not None else None
        if item is None:
            self.viewport().update()
            return
        if select:
            if not extend:
                self.scene.clearSelection()
            item.setSelected(True)
        self.ensureVisible(item.sceneBoundingRect(), 80, 80)
        if announce:
            description = self.describe_item(item)
            self.setAccessibleName(f"Schematic, {description}")
            self.app.statusBar().showMessage(description, 8000)
        self.viewport().update()

    def describe_item(self: "Schematic", item: QGraphicsItem) -> str:
        """
        Describes an item for the status bar and assistive technology.
        :param item: The node or shape.
        :return: The description.
        """
        state = "selected" if item.isSelected() else "not selected"
        if isinstance(item, SchematicNode):
            config = self.model_config.nodes.config(item.name, as_dict=False)
            kind = config.humanised_type if config is not None else "node"
            edges = len(item.edges)
            links = f"{edges} connection{'' if edges == 1 else 's'}"
            return f"{item.name}, {kind}, {links}, {state}"
        return f"Annotation, {state}"

    # ------------------------------------------------------------- navigation
    def step_focus(self: "Schematic", forward: bool, extend: bool = False) -> bool:
        """
        Moves the focus to the next or previous item.
        :param forward: Whether to move forward.
        :param extend: Whether to add the item to the selection.
        :return: False if the focus is on the last (or first) item, so the focus can
        leave the schematic, True otherwise.
        """
        items = self.focusable_items()
        if not items:
            return False
        current = self.keyboard_focus_item
        if current is None:
            target = items[0] if forward else items[-1]
        else:
            index = items.index(current) if current in items else -1
            index += 1 if forward else -1
            if index < 0 or index >= len(items):
                return False
            target = items[index]
        self.set_keyboard_item(target, extend=extend)
        return True

    def move_focus(
        self: "Schematic", direction: tuple[int, int], extend: bool = False
    ) -> bool:
        """
        Moves the focus to the nearest item in a direction.
        :param direction: (dx, dy), each -1, 0 or 1.
        :param extend: Whether to add the item to the selection.
        :return: Whether the focus moved.
        """
        items = self.focusable_items()
        current = self.keyboard_focus_item
        if not items:
            return False
        if current is None:
            self.set_keyboard_item(items[0], extend=extend)
            return True
        target = self.nearest_in_direction(current, items, direction)
        if target is None:
            self.app.statusBar().showMessage("No item in that direction", 3000)
            return False
        self.set_keyboard_item(target, extend=extend)
        return True

    def nearest_in_direction(
        self: "Schematic", current, items: list, direction: tuple[int, int]
    ):
        """
        Finds the nearest item in a direction. Items off the axis count more.
        :param current: The item to start from.
        :param items: The candidates.
        :param direction: (dx, dy).
        :return: The item, None if there is none.
        """
        origin = self.item_centre(current)
        best, best_score = None, None
        for item in items:
            if item is current:
                continue
            delta = self.item_centre(item) - origin
            along = delta.x() * direction[0] + delta.y() * direction[1]
            across = abs(delta.x() * direction[1] - delta.y() * direction[0])
            if along <= 0:
                continue
            score = along + 2 * across
            if best_score is None or score < best_score:
                best, best_score = item, score
        return best

    # ----------------------------------------------------------------- actions
    @property
    def can_edit_by_key(self: "Schematic") -> bool:
        """Whether keys may change the model (not locked, not running)."""
        return not self.app.editing_locked and not self.connecting_node_props.enabled

    def selected_items_for_keys(self: "Schematic") -> list:
        """The selected nodes and shapes."""
        return [
            item
            for item in self.scene.selectedItems()
            if isinstance(item, (SchematicNode, AbstractSchematicShape))
        ]

    def move_selection_by_key(
        self: "Schematic", direction: tuple[int, int], large: bool = False
    ) -> bool:
        """
        Moves the selected items by a step, as one undoable action. Nothing moves
        when the schematic is locked.
        :param direction: (dx, dy).
        :param large: Whether to move 5 steps.
        :return: Whether items were moved.
        """
        from pywr_editor.schematic.commands.move_item_command import MoveItemCommand

        settings = self.editor_settings
        if not self.can_edit_by_key:
            return False
        if settings.is_schematic_locked:
            self.app.statusBar().showMessage(
                "The schematic is locked: unlock it to move items", 5000
            )
            return False
        items = self.selected_items_for_keys()
        if not items:
            return False
        step = MOVE_STEP
        if settings.is_snap_to_grid_enabled and not settings.is_geo_view_enabled:
            step = max(settings.grid_size, 1)
        step *= LARGE_STEP if large else 1
        for item in items:
            item.moveBy(direction[0] * step, direction[1] * step)
        moved = [item for item in items if item.has_position_changed()]
        if not moved:
            return False
        self.app.undo_stack.push(MoveItemCommand(schematic=self, selected_items=items))
        focus = self.keyboard_item
        if focus is not None:
            self.set_keyboard_item(self.find_item(focus), select=False, announce=False)
        return True

    def delete_selection_by_key(self: "Schematic") -> bool:
        """
        Deletes the selected items, as one undoable action.
        :return: Whether anything was deleted.
        """
        if not self.can_edit_by_key:
            return False
        items = self.selected_items_for_keys()
        if not items:
            return False
        # the items are drawn again after a delete, so the neighbour is kept as a key
        remaining = [self.item_key(i) for i in self.focusable_items() if i not in items]
        self.on_delete_item(items)
        neighbour = self.find_item(remaining[0]) if remaining else None
        if neighbour is not None:
            self.set_keyboard_item(neighbour, select=False)
        else:
            self.keyboard_item = None
        return True

    def toggle_focus_selection(self: "Schematic") -> None:
        """Toggles the focused item in the selection."""
        item = self.keyboard_focus_item
        if item is not None:
            item.setSelected(not item.isSelected())
            self.set_keyboard_item(item, select=False)

    def open_focused_node(self: "Schematic") -> bool:
        """
        Opens the focused node as a double-click does.
        :return: Whether a node was opened.
        """
        item = self.keyboard_focus_item
        if not isinstance(item, SchematicNode) or self.app.editing_locked:
            return False
        item.on_show_node_data()
        return True

    def start_connection_by_key(self: "Schematic") -> bool:
        """
        Starts to connect the selected node to another one.
        :return: Whether the connection mode started.
        """
        nodes = self.selected_nodes
        if (
            len(nodes) != 1
            or nodes[0].model_node.is_virtual
            or not self.can_edit_by_key
        ):
            self.app.statusBar().showMessage(
                "Select one node to connect it to another", 5000
            )
            return False
        self.on_connect_node_start(nodes[0])
        if not self.connecting_node_props.enabled:
            return False
        targets = self.connection_targets()
        source = self.connecting_node_props.source_node
        origin = self.item_centre(source)
        self.set_connection_target(
            min(
                targets,
                key=lambda t: (self.item_centre(t) - origin).manhattanLength(),
            )
        )
        return True

    def connection_targets(self: "Schematic") -> list:
        """The nodes the node being connected can be connected to, in reading order."""
        return [
            item
            for item in self.focusable_items()
            if isinstance(item, SchematicNode)
            and getattr(item, "connecting_mode_on", False)
        ]

    def set_connection_target(self: "Schematic", node: SchematicNode | None) -> None:
        """
        Picks the node that a connection from the keyboard ends on, and moves the
        temporary edge to it.
        :param node: The node.
        :return: None
        """
        props = self.connecting_node_props
        self.keyboard_target = self.item_key(node) if node is not None else None
        if node is None or not props.enabled:
            self.viewport().update()
            return
        props.temp_edge.adjust(self.item_centre(node))
        self.ensureVisible(node.sceneBoundingRect(), 80, 80)
        message = (
            f'Connect "{props.source_node.name}" to "{node.name}": Enter to confirm, '
            "Tab or arrows to pick another node, Escape to cancel"
        )
        self.setAccessibleName(f"Schematic, {message}")
        self.app.statusBar().showMessage(message, 10000)
        self.viewport().update()

    def connection_key(self: "Schematic", event: QKeyEvent) -> bool:
        """
        Handles a key while a connection is being made.
        :param event: The event.
        :return: Whether the key was used.
        """
        targets = self.connection_targets()
        current = self.find_item(self.keyboard_target)
        key = event.key()
        if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space):
            if current is not None:
                # noinspection PyUnresolvedReferences
                self.connect_node_event.emit(current)
                return True
            return False
        if key in (Qt.Key.Key_Tab, Qt.Key.Key_Backtab) and targets:
            forward = key == Qt.Key.Key_Tab and not (
                event.modifiers() & Qt.KeyboardModifier.ShiftModifier
            )
            index = targets.index(current) if current in targets else -1
            self.set_connection_target(
                targets[(index + (1 if forward else -1)) % len(targets)]
            )
            return True
        if key in DIRECTIONS and targets:
            if current is None:
                self.set_connection_target(targets[0])
                return True
            nearest = self.nearest_in_direction(current, targets, DIRECTIONS[key])
            if nearest is not None:
                self.set_connection_target(nearest)
            return True
        return False

    def build_add_menu(self: "Schematic") -> QMenu:
        """
        Builds the menu that lists the nodes and shapes that can be added.
        :return: The menu. Its actions carry the type in their data.
        """
        from pywr_editor.toolbar import LibraryPanel

        menu = QMenu("Add", self)
        menu.setObjectName("add_item_menu")
        panel: LibraryPanel | None = self.app.findChild(LibraryPanel)
        node_types = list(panel.node_dict) if panel is not None else []
        for node_type in node_types:
            action = menu.addAction(node_type)
            action.setData(node_type)
        menu.addSeparator()
        for label, mime_type in SHAPE_TYPES.items():
            action = menu.addAction(label)
            action.setData(mime_type)
        return menu

    def exec_menu(self: "Schematic", menu: QMenu, point) -> QAction | None:
        """
        Shows a menu at a point of the view and waits for a choice.
        :param menu: The menu.
        :param point: The point, in view coordinates.
        :return: The chosen action, None if the menu is closed.
        """
        return menu.exec(self.viewport().mapToGlobal(point))

    def show_add_menu(self: "Schematic") -> None:
        """
        Asks which node or shape to add, then adds it next to the focused item.
        :return: None
        """
        if not self.can_edit_by_key:
            return
        menu = self.build_add_menu()
        item = self.keyboard_focus_item
        point = (
            self.mapFromScene(item.sceneBoundingRect().bottomRight())
            if item is not None
            else self.viewport().rect().center()
        )
        action = self.exec_menu(menu, point)
        if action is not None and action.data():
            self.add_item_by_key(action.data())

    def new_item_position(self: "Schematic") -> tuple[float, float]:
        """
        Chooses where an item added from the keyboard goes: to the right of the focused
        item, or the middle of the view.
        :return: The scene position.
        """
        item = self.keyboard_focus_item
        settings = self.editor_settings
        if item is not None:
            rect = item.sceneBoundingRect()
            point = QPointF(rect.right() + 60, rect.top())
        else:
            point = self.mapToScene(self.viewport().rect().center())
        x, y = point.x(), point.y()
        if settings.is_snap_to_grid_enabled and not settings.is_geo_view_enabled:
            grid = max(settings.grid_size, 1)
            x, y = round(x / grid) * grid, round(y / grid) * grid
        return round(x, 5), round(y, 5)

    def add_item_by_key(self: "Schematic", mime_type: str) -> bool:
        """
        Adds a node or shape, selects it and gives it the focus.
        :param mime_type: The node type, or "Shape.<class>" for a shape.
        :return: Whether an item was added.
        """
        if not self.can_edit_by_key:
            return False
        before = {self.item_key(i) for i in self.focusable_items()}
        self.add_item_at(mime_type, self.new_item_position())
        added = [i for i in self.focusable_items() if self.item_key(i) not in before]
        if not added:
            return False
        self.set_keyboard_item(added[0])
        return True

    def show_focus_menu(self: "Schematic") -> None:
        """Opens the context menu of the focused node."""
        item = self.keyboard_focus_item
        if (
            not isinstance(item, SchematicNode)
            or self.app.editing_locked
            or self.connecting_node_props.enabled
        ):
            return
        selected = self.selected_nodes
        if item not in selected:
            self.scene.clearSelection()
            item.setSelected(True)
            selected = [item]
        point = self.mapFromScene(item.sceneBoundingRect().center())
        self.exec_menu(item.create_context_menu(selected), point)

    # -------------------------------------------------------------- Qt events
    def keyPressEvent(self: "Schematic", event: QKeyEvent) -> None:
        """
        Operates the schematic from the keyboard (see the module documentation).
        :param event: The event.
        :return: None
        """
        key, modifiers = event.key(), event.modifiers()
        shift = bool(modifiers & Qt.KeyboardModifier.ShiftModifier)
        ctrl = bool(modifiers & Qt.KeyboardModifier.ControlModifier)
        alt = bool(modifiers & Qt.KeyboardModifier.AltModifier)

        if self.connecting_node_props.enabled:
            if self.connection_key(event):
                event.accept()
                return
            super().keyPressEvent(event)
            return

        handled = True
        if key in DIRECTIONS and alt:
            self.move_selection_by_key(DIRECTIONS[key], large=shift)
        elif key in DIRECTIONS and not ctrl:
            self.move_focus(DIRECTIONS[key], extend=shift)
        elif key == Qt.Key.Key_Home:
            items = self.focusable_items()
            if items:
                self.set_keyboard_item(items[0])
        elif key == Qt.Key.Key_End:
            items = self.focusable_items()
            if items:
                self.set_keyboard_item(items[-1])
        elif key == Qt.Key.Key_Space:
            if ctrl:
                self.toggle_focus_selection()
            elif self.keyboard_focus_item is not None:
                self.set_keyboard_item(self.keyboard_focus_item)
            else:
                handled = False
        elif key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            handled = self.open_focused_node()
        elif key == Qt.Key.Key_Delete and not modifiers:
            handled = self.delete_selection_by_key()
        elif key == Qt.Key.Key_C and not modifiers:
            self.start_connection_by_key()
        elif key in (Qt.Key.Key_A, Qt.Key.Key_Insert) and not (ctrl or alt):
            self.show_add_menu()
        elif key == Qt.Key.Key_Menu or (key == Qt.Key.Key_F10 and shift):
            self.show_focus_menu()
        elif key == Qt.Key.Key_Question:
            self.app.statusBar().showMessage(HELP_TEXT, 20000)
        else:
            handled = False

        if handled:
            event.accept()
        else:
            super().keyPressEvent(event)

    def focusNextPrevChild(self: "Schematic", next_child: bool) -> bool:
        """
        Moves Tab and Shift+Tab through the items of the schematic. After the last (or
        before the first) item the focus leaves the schematic, so that the keyboard
        does not get stuck.
        :param next_child: True for Tab.
        :return: True if the focus moved to an item.
        """
        if self.connecting_node_props.enabled:
            return False
        if self.step_focus(next_child):
            return True
        return super().focusNextPrevChild(next_child)

    def focusInEvent(self: "Schematic", event) -> None:
        super().focusInEvent(event)
        if self.keyboard_focus_item is None and event.reason() in (
            Qt.FocusReason.TabFocusReason,
            Qt.FocusReason.BacktabFocusReason,
        ):
            items = self.focusable_items()
            selected = self.selected_items_for_keys()
            if selected:
                self.set_keyboard_item(selected[0], select=False)
            elif items:
                last = event.reason() == Qt.FocusReason.BacktabFocusReason
                self.set_keyboard_item(items[-1] if last else items[0], select=False)
        self.viewport().update()

    def focusOutEvent(self: "Schematic", event) -> None:
        super().focusOutEvent(event)
        self.viewport().update()

    def drawForeground(self: "Schematic", painter: QPainter, rect: QRectF) -> None:
        """
        Draws the keyboard focus as a dashed frame around the item, and the node a
        connection would end on.
        :param painter: The painter.
        :param rect: The exposed area.
        :return: None
        """
        super().drawForeground(painter, rect)
        if not self.hasFocus():
            return
        for key, colour in (
            (self.keyboard_item, self.palette().highlight().color()),
            (self.keyboard_target, QColor("#d13438")),
        ):
            item = self.find_item(key)
            if item is None:
                continue
            frame = item.sceneBoundingRect().adjusted(-6, -6, 6, 6)
            painter.save()
            # a light and a dark line, so the frame shows on any background
            outer = QPen(QColor("white"), 4)
            outer.setCosmetic(True)
            inner = QPen(colour, 2, Qt.PenStyle.DashLine)
            inner.setCosmetic(True)
            for pen in (outer, inner):
                painter.setPen(pen)
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.drawRect(frame)
            painter.restore()
