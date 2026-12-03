from typing import TYPE_CHECKING

import PySide6
import qtawesome as qta
from PySide6.QtCore import QPoint, Qt, Slot
from PySide6.QtGui import QAction, QIcon
from PySide6.QtWidgets import (
    QAbstractItemView,
    QHeaderView,
    QStyle,
    QStyledItemDelegate,
    QTreeWidget,
    QTreeWidgetItem,
)

from pywr_editor.model.dependencies import used_by
from pywr_editor.model import Constants, ModelConfig
from pywr_editor.style import Color, Theme, stylesheet_dict_to_str
from pywr_editor.utils import maybe_delete_component
from pywr_editor.widgets import ContextualMenu, ExtensionIcon

from .expanded_item_states import ExpandedItemStates
from .tree_widget_node import TreeWidgetNode
from .tree_widget_parameter import TreeWidgetParameter, TreeWidgetParameterName
from .tree_widget_recorder import TreeWidgetRecorder, TreeWidgetRecorderName
from .tree_widget_table import TreeWidgetTable
from .tree_widget_value import TreeWidgetComponent

if TYPE_CHECKING:
    from pywr_editor import MainWindow


class ComponentsTree(QTreeWidget):
    def __init__(self, model_config: ModelConfig, parent: "MainWindow"):
        """
        Initialises the component tree.
        :param model_config: The ModelConfig instance.
        :param parent: The parent window.
        """
        super().__init__(parent)
        self.parent = parent
        self.model_config = model_config
        self.json = model_config.json
        self.items: dict[str, QTreeWidgetItem] = {}
        self.expanded_state = ExpandedItemStates()
        self.init: bool = True
        self.filter_text = ""
        # add the context menu
        self.setContextMenuPolicy(Qt.CustomContextMenu)
        # noinspection PyUnresolvedReferences
        self.customContextMenuRequested.connect(self.on_context_menu)
        # locate item on schematic on mouse click
        # noinspection PyUnresolvedReferences
        self.itemClicked.connect(self.on_item_click)
        # store the expanded state when an item is expanded via the arrows or by
        # double-clicking
        # noinspection PyUnresolvedReferences
        self.itemExpanded.connect(self.on_expanded_item)
        # noinspection PyUnresolvedReferences
        self.itemCollapsed.connect(self.on_collapse_item)

        # select several nodes with Ctrl/Shift (and Ctrl+A on the filtered list)
        self.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.setFocusPolicy(Qt.ClickFocus)
        # bold font on selected
        self.setItemDelegate(StyleDelegate(self))
        self.setHeaderLabels(("Component", "Value"))
        self.setColumnCount(2)

        self.header().resizeSection(0, 200)
        # the value column fills the remaining width of the surrounding panel
        self.header().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self.header().setStretchLastSection(True)
        Theme.bind(self, lambda w: w.stylesheet())
        # item colours and icons are set when the tree is populated
        Theme.on_change(self, lambda w: None if w.init else w.reload())

    def draw(self) -> None:
        """
        Draws the widget.
        :return: None
        """
        # enable sorting
        self.setSortingEnabled(True)
        self.sortByColumn(0, Qt.SortOrder.AscendingOrder)

        self._populate_model_info()
        self._populate_nodes()
        # only show the components of the model dialect. The pywr-next components
        # are listed generically
        kinds = {kind.key: kind for kind in self.model_config.dialect.component_kinds()}
        v1_populators = {
            "parameter": self._populate_parameters,
            "table": self._populate_tables,
            "recorder": self._populate_recorders,
            "scenario": self._populate_scenarios,
        }
        for key, kind in kinds.items():
            if kind.list_key is not None:
                self._populate_list(kind)
            elif key in v1_populators:
                v1_populators[key]()
        self.insertTopLevelItems(0, [group for group in self.items.values()])

        # do not let user sort columns
        self.setSortingEnabled(False)
        self.init = False

    def reload(self) -> None:
        """
        Reloads the tree with the saved expanded state.
        :return: None
        """
        self.clear()
        self.draw()
        self._restore_expanded_state()
        # the tree is rebuilt, so the search has to be applied again
        if self.filter_text:
            self.filter_items(self.filter_text)

    def _restore_expanded_state(self) -> None:
        """
        Collapses the tree and expands the items whose state was stored. These are
        node's and parameter's names that are unique.
        :return: None
        """
        self.collapseAll()
        for name in self.expanded_state.get_all():
            targets = self.findItems(name, Qt.MatchExactly | Qt.MatchRecursive, 0)
            for target in targets:
                if self.expanded_state.is_state_stored(target):
                    target.setExpanded(True)

    @staticmethod
    def _is_component(item: QTreeWidgetItem) -> bool:
        """
        Whether the item is a node, parameter, recorder or table. Its children
        are the properties of the component.
        """
        return isinstance(
            item,
            (
                TreeWidgetNode,
                TreeWidgetParameterName,
                TreeWidgetRecorderName,
                TreeWidgetTable,
                TreeWidgetComponent,
            ),
        )

    @staticmethod
    def _item_matches(item: QTreeWidgetItem, text: str) -> bool:
        return text in item.text(0).lower() or text in item.text(1).lower()

    def filter_items(self, text: str) -> int:
        """
        Shows only the items matching the text (case-insensitive) in their name or
        value, together with their parents. The properties of a node, parameter,
        recorder or table are not searched, but they are shown with the component
        when it matches. The groups with matches are expanded; the expanded state
        stored by the user is restored when the filter is cleared.
        :param text: The text to search. An empty text shows all the items.
        :return: The number of matching components.
        """
        text = text.strip().lower()
        self.filter_text = text
        matches = 0

        # expanding items must not be stored as a choice of the user
        self.blockSignals(True)
        try:
            if not text:
                self._set_hidden_recursive(self.invisibleRootItem(), False)
                self._restore_expanded_state()
                return 0

            def visit(item: QTreeWidgetItem, show_all: bool) -> bool:
                """Shows or hides the item and returns whether it is visible."""
                nonlocal matches
                if show_all:
                    item.setHidden(False)
                    self._set_hidden_recursive(item, False)
                    return True

                own = self._item_matches(item, text)
                if self._is_component(item):
                    # the properties are shown with the component, not searched
                    matches += own
                    item.setHidden(not own)
                    if own:
                        self._set_hidden_recursive(item, False)
                        item.setExpanded(False)
                    return own

                if item.childCount() == 0:
                    matches += own
                    item.setHidden(not own)
                    return own

                # a group: a matching name shows everything inside it
                visible = False
                for i in range(item.childCount()):
                    visible = visit(item.child(i), own) or visible
                item.setHidden(not (own or visible))
                if own or visible:
                    item.setExpanded(True)
                return own or visible

            root = self.invisibleRootItem()
            for i in range(root.childCount()):
                visit(root.child(i), False)
        finally:
            self.blockSignals(False)
        return matches

    def _set_hidden_recursive(self, item: QTreeWidgetItem, hidden: bool) -> None:
        for i in range(item.childCount()):
            child = item.child(i)
            child.setHidden(hidden)
            self._set_hidden_recursive(child, hidden)

    def _populate_nodes(self) -> None:
        """
        Populates the tree widget with the nodes.
        :return: None
        """
        # initialise the node list
        nodes = {
            **{name: [] for name in self.model_config.dialect.node_types().values()},
            **{Constants.CUSTOM_NODE_GROUP_NAME.value: []},
        }

        # group nodes by type
        model_nodes = self.model_config.nodes
        for node_dict in model_nodes.get_all():
            group = model_nodes.node(node_dict).humanised_type
            item = TreeWidgetNode(
                node_dict=node_dict,
                model_config=self.model_config,
            )
            self.expanded_state.store_state(item)

            # a type the editor does not know gets its own group
            nodes.setdefault(group, []).append(item)

        # add groups
        parent_item = QTreeWidgetItem(self)
        parent_item.setText(0, "Nodes")

        for node_group, nodes_list in nodes.items():
            nodes_count = len(nodes_list)
            if nodes_count == 0:
                continue
            node_group_item = QTreeWidgetItem(parent_item)
            node_group_item.setText(0, f"{node_group} ({nodes_count})")
            node_group_item.addChildren(nodes_list)
            parent_item.addChild(node_group_item)
            self.expanded_state.store_state(node_group_item)

        if self.init:
            self.expanded_state.add(parent_item, True)
        else:  # always store the state
            self.expanded_state.store_state(parent_item)

        self.items["nodes"] = parent_item

    def _populate_parameters(self) -> None:
        """
        Populates the tree widget with the parameters.
        :return: None
        """
        # parameters
        if self.model_config.parameters is None:
            return

        parent_item = QTreeWidgetItem(self)
        parent_item.setText(0, "Parameters")

        for name, config in self.model_config.parameters.get_all().items():
            sub_item = TreeWidgetParameterName(name=name)
            sub_item.setText(0, name)
            param_config_item = TreeWidgetParameter(
                parameter_config=config,
                model_config=self.model_config,
                parent=sub_item,
            )
            self.expanded_state.store_state(sub_item)
            sub_item.addChildren(param_config_item.items)
            parent_item.addChild(sub_item)

        if self.init:
            self.expanded_state.add(parent_item, True)
        else:
            self.expanded_state.store_state(parent_item)
        self.items["parameters"] = parent_item

    def _populate_list(self, kind) -> None:
        """
        Populates the tree widget with a list of pywr-next components.
        :param kind: The ComponentKind, with the key of the list in the network.
        :return: None
        """
        from pywr_editor.dialects.next.schema import bundled_schema

        network = self.model_config.json.get("network", {})
        components = network.get(kind.list_key) or []
        parent_item = QTreeWidgetItem(self)
        parent_item.setText(0, kind.label)
        tag = bundled_schema().tag_key(kind.definition) if kind.definition else "type"
        for component in components:
            if not isinstance(component, dict):
                continue
            sub_item = TreeWidgetComponent(component, kind.key, tag)
            self.expanded_state.store_state(sub_item)
            parent_item.addChild(sub_item)

        if self.init:
            self.expanded_state.add(parent_item, True)
        else:
            self.expanded_state.store_state(parent_item)
        self.items[kind.list_key] = parent_item

    def _populate_model_info(self) -> None:
        """
        Populates the tree widget with the model information.
        :return: None
        """
        if self.model_config.metadata is None:
            return

        model_items = QTreeWidgetItem(self)
        model_items.setText(0, "Model")

        # metadata
        for key, value in self.model_config.metadata.items():
            if isinstance(value, str) and len(value) == 0:  # do not print empty fields
                continue

            item = QTreeWidgetItem(model_items)
            item.setText(0, self.humanise_key(key))
            if key == "description":
                item.setText(1, str(value)[0:100])
            else:
                item.setText(1, str(value))
            item.setToolTip(1, str(value))

        # file information
        fields = ["file_name", "size", "created_on"]
        for field in fields:
            value = getattr(self.model_config.file, field)
            if value is None:
                continue

            item = QTreeWidgetItem(model_items)
            item.setText(0, self.humanise_key(field))
            item.setText(1, str(value))
            item.setToolTip(1, str(value))

        if self.init:
            self.expanded_state.add(model_items, True)
        else:
            self.expanded_state.store_state(model_items)
        self.items["model"] = model_items

    def _populate_tables(self) -> None:
        """
        Populates the tree widget with the tables.
        :return: None
        """
        if self.model_config.tables.get_all() is None:
            return

        tables = QTreeWidgetItem(self)
        tables.setText(0, "Tables")

        for (
            table_name,
            table_config,
        ) in self.model_config.tables.get_all().items():
            item = TreeWidgetTable(
                table_name=table_name,
                parent=tables,
                table_dict=table_config,
                model_config=self.model_config,
            )
            item.setText(0, table_name)
            ext = self.model_config.tables.get_extension(table_name)
            if ext:
                item.setToolTip(0, f"{table_name} ({ext} table)")
                item.setIcon(0, QIcon(ExtensionIcon(ext)))

        self.items["tables"] = tables

    def _populate_recorders(self) -> None:
        """
        Populates the tree widget with the recorders.
        :return: None
        """
        if self.model_config.recorders is None:
            return

        parent_item = QTreeWidgetItem(self)
        parent_item.setText(0, "Recorders")
        self.items["recorders"] = parent_item

        if not self.model_config.recorders.get_all():
            return

        # get config for all recorders
        for name, config in self.model_config.recorders.get_all().items():
            sub_item = TreeWidgetRecorderName(name=name)
            sub_item.setText(0, name)
            recorder_config_item = TreeWidgetRecorder(
                recorder_config=config,
                model_config=self.model_config,
                parent=sub_item,
            )
            sub_item.addChildren(recorder_config_item.items)
            parent_item.addChild(sub_item)

    def _populate_scenarios(self) -> None:
        """
        Populates the tree widget with the scenarios.
        :return: None
        """
        if not self.model_config.scenarios:
            return

        parent_item = QTreeWidgetItem(self)
        parent_item.setText(0, "Scenarios")

        scenarios = self.model_config.scenarios
        for name in scenarios.names:
            item = QTreeWidgetItem(parent_item)
            item.setText(0, name)
            size = scenarios.get_size(name)
            if size == 1:
                text = "ensemble"
            else:
                text = "ensembles"
            item.setText(1, f"{scenarios.get_size(name)} {text}")

        if self.init:
            self.expanded_state.add(parent_item, True)
        else:
            self.expanded_state.store_state(parent_item)

        self.items["scenarios"] = parent_item

    @Slot(QTreeWidgetItem)
    def on_expanded_item(self, item: PySide6.QtWidgets.QTreeWidgetItem) -> None:
        """
        Saves the expanded state for items when user expands an item (by
        double-clicking on it or using the arrow)
        :param item: The expanded item.
        :return: None
        """
        if self.expanded_state.is_state_stored(item):
            self.expanded_state.add(item, False)

    @Slot(QTreeWidgetItem)
    def on_collapse_item(self, item: PySide6.QtWidgets.QTreeWidgetItem) -> None:
        """
        Removes the expanded state for items when user expands an item
        (by double-clicking on it or using the arrow)
        :param item: The collapsed item.
        :return: None
        """
        if self.expanded_state.is_state_stored(item):
            self.expanded_state.remove(item, False)

    @Slot(QTreeWidgetItem)
    def on_item_click(self, clicked_item: QTreeWidgetItem) -> None:
        """
        Slots triggered when an item is clicked.
        :param clicked_item: The item being clicked.
        :return:
        """
        schematic = self.parent.schematic
        schematic.de_select_all_items()

        # several nodes selected: select them all on the schematic
        selected_nodes = [
            i for i in self.selectedItems() if isinstance(i, TreeWidgetNode)
        ]
        if len(selected_nodes) > 1:
            for node_item in selected_nodes:
                if node_item.name in schematic.node_items:
                    schematic.node_items[node_item.name].setSelected(True)
            return

        # center node on the schematic
        if (
            isinstance(clicked_item, TreeWidgetNode)
            and hasattr(clicked_item, "name")
            and clicked_item.name in schematic.node_items
        ):
            item = schematic.node_items[clicked_item.name]
            item.setSelected(True)
            schematic.center_view_on(item.scenePos())

    @Slot(QAction)
    def on_locate_in_tree(self, node_name: str) -> None:
        """
        Locates the node in tree using its name.
        :param node_name: The node name to locate.
        :return: None
        """
        targets = self.findItems(node_name, Qt.MatchExactly | Qt.MatchRecursive, 0)
        for t in targets:
            if isinstance(t, TreeWidgetNode):
                # select, expand and scroll to the target node
                t.setSelected(True)
                t.setExpanded(True)
                self.scrollToItem(t, QAbstractItemView.ScrollHint.PositionAtCenter)

    @Slot(QPoint)
    def on_context_menu(self, pos: QPoint) -> None:
        """
        Opens the context menu.
        :param pos: The position.
        :return: None
        """
        # disable menu if model is running
        if self.parent.editing_locked:
            return

        item = self.itemAt(pos)
        icon_color = Color("gray", 500).qcolor
        edit_icon = qta.icon("msc.edit", color=icon_color)
        delete_icon = qta.icon("msc.trash", color=icon_color)

        if isinstance(item, TreeWidgetNode):
            # same menu as on the schematic
            node_items = self.parent.schematic.node_items
            schematic_node = node_items.get(item.name)
            if schematic_node is not None:
                targets = [item]
                if item.isSelected():
                    targets = [
                        i for i in self.selectedItems() if isinstance(i, TreeWidgetNode)
                    ]
                menu = schematic_node.create_context_menu(
                    [node_items[i.name] for i in targets if i.name in node_items]
                )
                menu.exec(self.mapToGlobal(pos))
        if isinstance(item, TreeWidgetTable):
            table_name = item.name
            context_menu = ContextualMenu()
            context_menu.set_title(table_name)

            # Edit table
            edit_action = context_menu.addAction(edit_icon, "Edit")
            # noinspection PyUnresolvedReferences
            edit_action.triggered.connect(
                lambda *args, name=table_name: self.on_edit_table(name)
            )

            # Delete table
            edit_action = context_menu.addAction(delete_icon, "Delete...")
            # noinspection PyUnresolvedReferences
            edit_action.triggered.connect(
                lambda *args, name=table_name: self.on_delete_table(name)
            )
            self.add_dependencies_action(context_menu, "table", table_name)

            context_menu.exec(self.mapToGlobal(pos))
        elif isinstance(item, TreeWidgetParameterName):
            parameter_name = item.name
            context_menu = ContextualMenu()
            context_menu.set_title(parameter_name)

            # Edit parameter
            edit_action = context_menu.addAction(edit_icon, "Edit")
            # noinspection PyUnresolvedReferences
            edit_action.triggered.connect(
                lambda *args, name=parameter_name: self.on_edit_parameter(
                    parameter_name
                )
            )

            # Delete parameter
            edit_action = context_menu.addAction(delete_icon, "Delete...")
            # noinspection PyUnresolvedReferences
            edit_action.triggered.connect(
                lambda *args, name=parameter_name: self.on_delete_parameter(
                    parameter_name
                )
            )
            self.add_dependencies_action(context_menu, "parameter", parameter_name)
            context_menu.exec(self.mapToGlobal(pos))
        elif isinstance(item, TreeWidgetComponent):
            context_menu = ContextualMenu()
            context_menu.set_title(item.name)
            edit_action = context_menu.addAction(edit_icon, "Edit")
            # noinspection PyUnresolvedReferences
            edit_action.triggered.connect(
                lambda *args, kind=item.kind, name=item.name: (
                    self.parent.open_component_dialog(kind, name)
                )
            )
            if item.kind == "parameter" and self.model_config.dialect.supports(
                "metric-sets"
            ):
                metric_action = context_menu.addAction(
                    qta.icon("msc.graph", color=icon_color), "Add to metric set..."
                )
                # noinspection PyUnresolvedReferences
                metric_action.triggered.connect(
                    lambda *args, name=item.name: self.on_add_to_metric_set(name)
                )
            self.add_dependencies_action(context_menu, item.kind, item.name)
            context_menu.exec(self.mapToGlobal(pos))
        elif isinstance(item, TreeWidgetRecorderName):
            recoder_name = item.name
            context_menu = ContextualMenu()
            context_menu.set_title(recoder_name)

            # Edit recorder
            edit_action = context_menu.addAction(edit_icon, "Edit")
            # noinspection PyUnresolvedReferences
            edit_action.triggered.connect(
                lambda *args, name=recoder_name: self.on_edit_recorder(recoder_name)
            )

            # Delete recorder
            edit_action = context_menu.addAction(delete_icon, "Delete...")
            # noinspection PyUnresolvedReferences
            edit_action.triggered.connect(
                lambda *args, name=recoder_name: self.on_delete_recorder(recoder_name)
            )
            self.add_dependencies_action(context_menu, "recorder", recoder_name)

            context_menu.exec(self.mapToGlobal(pos))

    def add_dependencies_action(self, menu, kind: str, name: str) -> None:
        """
        Adds the action to show the dependencies of a component to a menu.
        :param menu: The menu.
        :param kind: The component kind.
        :param name: The component name.
        :return: None
        """
        action = menu.addAction(
            qta.icon("msc.references", color=Color("gray", 500).qcolor),
            "Show dependencies...",
        )
        # noinspection PyUnresolvedReferences
        action.triggered.connect(
            lambda *args, k=kind, n=name: self.parent.show_dependencies(k, n)
        )

    def on_add_to_metric_set(self, parameter_name: str) -> None:
        """
        Opens the dialog to add a pywr-next parameter to a metric set.
        :param parameter_name: The parameter name.
        :return: None
        """
        from pywr_editor.dialogs.next_components.add_to_metric_set_dialog import (
            add_to_metric_set,
        )

        add_to_metric_set(
            self.model_config, [("Parameter", parameter_name, None)], self.parent
        )

    @Slot(str)
    def on_edit_node(self, node_name: str) -> None:
        """
        Opens the dialog to edit the selected node.
        :param node_name: The node name to edit.
        :return: None
        """
        self.parent.open_node_dialog(node_name)

    @Slot(str)
    def on_delete_node(self, node_name: str) -> None:
        """
        Deletes the selected node.
        :param node_name: The node name to edit.
        :return: None
        """
        self.parent.schematic.on_delete_nodes(
            [self.parent.schematic.schematic_items[node_name]]
        )

    @Slot(str)
    def on_edit_table(self, table_name: str) -> None:
        """
        Opens the dialog to edit the selected table.
        :param table_name: The table name to edit.
        :return: None
        """
        self.parent.open_component_dialog("table", table_name)

    @Slot()
    def on_delete_table(self, table_name: str) -> None:
        """
        Deletes the selected table.
        :param table_name: The table name to delete.
        :return: None
        """
        # check if table is being used and warn before deleting
        total_components = self.model_config.tables.is_used(table_name)

        # ask before deleting
        if maybe_delete_component(
            table_name,
            total_components,
            self,
            used_by=used_by(self.model_config, "table", table_name),
        ):
            # delete the table from the model configuration
            self.model_config.tables.delete(table_name)
            # update tree and status bar
            self.reload()
            self.parent.statusBar().showMessage(f'Deleted table "{table_name}"')

    @Slot(str)
    def on_edit_parameter(self, parameter_name: str) -> None:
        """
        Opens the dialog to edit the selected parameter.
        :param parameter_name: The parameter name to edit.
        :return: None
        """
        self.parent.open_component_dialog("parameter", parameter_name)

    @Slot()
    def on_delete_parameter(self, parameter_name: str) -> None:
        """
        Deletes the selected parameter.
        :param parameter_name: The parameter name to delete.
        :return: None
        """
        # check if parameter is being used and warn before deleting
        total_components = self.model_config.parameters.is_used(parameter_name)

        # ask before deleting
        if maybe_delete_component(
            parameter_name,
            total_components,
            self,
            used_by=used_by(self.model_config, "parameter", parameter_name),
        ):
            # delete the parameter from the model configuration
            self.model_config.parameters.delete(parameter_name)
            # update tree and status bar
            self.reload()
            self.parent.statusBar().showMessage(f'Deleted parameter "{parameter_name}"')

    @Slot(str)
    def on_edit_recorder(self, recorder_name: str) -> None:
        """
        Opens the dialog to edit the selected recorder.
        :param recorder_name: The recorder name to edit.
        :return: None
        """
        self.parent.open_component_dialog("recorder", recorder_name)

    @Slot()
    def on_delete_recorder(self, recorder_name: str) -> None:
        """
        Deletes the selected recorder.
        :param recorder_name: The recorder name to delete.
        :return: None
        """
        # check if the recorder is being used and warn before deleting
        total_components = self.model_config.recorders.is_used(recorder_name)

        # ask before deleting
        if maybe_delete_component(
            recorder_name,
            total_components,
            self,
            used_by=used_by(self.model_config, "recorder", recorder_name),
        ):
            # delete the recorder from the model configuration
            self.model_config.recorders.delete(recorder_name)
            # update tree and status bar
            self.reload()
            self.parent.statusBar().showMessage(f'Deleted recorder "{recorder_name}"')

    @staticmethod
    def humanise_key(key: str) -> str:
        """
        Returns a human-readable version of a tree key. For example "minimum_version"
        is converted to "Minimum version".
        :param key: The kye to convert.
        :return: The converted string.
        """
        key = str(key).replace("_", " ")
        key = "{}{}".format(key[0].upper(), key[1:])
        return key

    @staticmethod
    def stylesheet(as_dict: bool = False) -> str | dict:
        """
        Returns the stylesheet.
        :param as_dict: Whether to return the stylesheet as dictionary. Default to
        False.
        :return: The stylesheet as string.
        """
        style = {
            "QTreeWidget": {"border": "none"},
            "QTreeWidget::item": {"color": Color("gray", 900).hex},
            "QTreeWidget::item:hover, QTreeWidget::item:selected": {
                "background": "transparent",
            },
            "QTreeWidget::item:selected": {"border": "none"},
            "QTreeWidget::branch:has-siblings:!adjoins-item": {
                "border-image": "url(:components-tree/branch-vline) 0"
            },
            "QTreeWidget::branch:has-siblings:adjoins-item ": {
                "border-image: url(:components-tree/branch-more) 0"
            },
            "QTreeWidget::branch:!has-children:!has-siblings:adjoins-item": {
                "border-image: url(:components-tree/branch-end) 0"
            },
        }
        if not as_dict:
            return stylesheet_dict_to_str(style)
        return style


class StyleDelegate(QStyledItemDelegate):
    # noinspection PyUnresolvedReferences
    def paint(
        self,
        painter: PySide6.QtGui.QPainter,
        option: PySide6.QtWidgets.QStyleOptionViewItem,
        index: PySide6.QtCore.QModelIndex | PySide6.QtCore.QPersistentModelIndex,
    ) -> None:
        """
        Paints the tree item.
        :param painter: The painter instance.
        :param option: The option.
        :param index: The item index.
        :return: None
        """
        super().initStyleOption(option, index)

        # preserve background on item if set
        if (
            option.state & QStyle.State_Selected
            or option.state & QStyle.State_MouseOver
        ):
            if index.data(Qt.ItemDataRole.BackgroundRole) is not None:
                painter.fillRect(
                    option.rect, index.data(Qt.ItemDataRole.BackgroundRole)
                )

        # make fond bold when an item is selected
        if option.state & QStyle.State_Selected:
            option.font.setBold(True)

        super().paint(painter, option, index)
