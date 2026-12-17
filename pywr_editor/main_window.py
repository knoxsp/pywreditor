import os.path
import sys
import traceback
from pathlib import Path
from typing import Literal

import PySide6
from PySide6.QtCore import QTimer, Signal, Slot
from PySide6.QtGui import (
    QAction,
    QColor,
    QGuiApplication,
    QIcon,
    QKeySequence,
    Qt,
    QUndoStack,
)
from PySide6.QtWidgets import (
    QDockWidget,
    QFileDialog,
    QInputDialog,
    QLabel,
    QMainWindow,
    QMessageBox,
    QWidget,
)

from pywr_editor.console import ConsolePanel
from pywr_editor.dialogs import (
    AboutButton,
    EdgeSlotsDialog,
    GisLayersDialog,
    IncludesDialog,
    JsonCodeViewer,
    MetadataDialog,
    NodeDataPanel,
    PythonPathsDialog,
    ResultsDialog,
    SearchDialog,
    StartScreen,
    ValidationDialog,
)
from pywr_editor.model import ModelConfig
from pywr_editor.schematic import Schematic, get_scaling_factor
from pywr_editor.style import AppStylesheet, Theme
from pywr_editor.toolbar import (
    AppearanceSettings,
    GridSettings,
    MapSettings,
    ModelNavigationSettings,
    RunSettings,
    RunWidget,
    SchematicItemsLibrary,
    ToolbarWidget,
)
from pywr_editor.toolbar.run_controls.timestepper import TimeStepperWidget
from pywr_editor.tree import ComponentsPanel, ComponentsTree
from pywr_editor.utils.help_links import build_help_menu
from pywr_editor.utils import (
    Action,
    Actions,
    JumpList,
    Logging,
    Settings,
    get_signal_sender,
)


class LockableUndoStack(QUndoStack):
    """An undo stack that ignores new commands when it is locked (a read-only model)."""

    locked = False

    def push(self, command) -> None:
        if self.locked:
            return
        super().push(command)


class MainWindow(QMainWindow):
    warning_info_message = Signal(str, str, str)
    """ Signal emitted when a warning message is generated """
    error_message = Signal(str, bool)
    """ Signal emitted when an error message is generated """
    status_message = Signal(str)
    """ Signal emitted when the window status message is updated """
    save = Signal()
    """ Signal emitted when the model is saved """
    store_geometry_widget: list[str] = [
        "toolbar",
        "components_tree",
        "schematic",
    ]
    """ List of class attributes pointing to widgets whose geometry must be saved """

    def __init__(
        self,
        model_file: str | None = None,
        new_dialect: str = "v1",
        network: str | None = None,
        template: dict | None = None,
    ):
        """
        Initialises the editor.
        :param model_file: The path to the model file. Ignore this to start
        a new empty model.
        :param new_dialect: The dialect of a new empty model ("v1" or "next").
        :param network: The network of a pywr-next model with several networks to
        show (read-only). If None, the user is asked.
        :param template: The dictionary a new model starts from, such as an example.
        Ignore this to start an empty model.
        """
        super().__init__()
        self.logger = Logging().logger(self.__class__.__name__)
        self.warning_info_message.connect(self.on_alert_info_message)
        self.error_message.connect(self.on_error_message)
        Theme.bind(self, lambda w: AppStylesheet().get())

        # check the model file
        if model_file is not None and not os.path.exists(model_file):
            QMessageBox().critical(
                self,
                "File not found",
                f"Cannot open the file '{model_file}' because it does not exist.",
            )
            sys.exit(1)
        self.empty_model: bool = False
        self.prompt_unsaved_changes: bool = True
        """ Prompts the user for unsaved model changes """

        if model_file is None:
            self.logger.debug("No model file was provided")
            self.empty_model = True

        # load configurations
        self.model_file = model_file
        self.model_config = ModelConfig(
            model_file, new_dialect=new_dialect, network=network, template=template
        )
        if (
            network is None
            and self.model_config.read_only
            and len(self.model_config.network_names) > 1
        ):
            choice = self.ask_network(self.model_config.network_names)
            if choice is not None and choice != self.model_config.network:
                self.model_config = ModelConfig(
                    model_file, new_dialect=new_dialect, network=choice
                )
        # Show error if the JSON file does not load
        load_error = self.model_config.load_error
        if load_error is None and not self.model_config.dialect.can_open:
            label = self.model_config.dialect.label
            load_error = (
                f"This is a {label} model. The editor cannot open {label} models yet"
            )
        if load_error is not None:
            self.error_message.emit(load_error, False)
            # reopen the start screen. The reference is kept on the class as this
            # window is garbage collected and no window would otherwise be visible
            from pywr_editor.dialogs import StartScreen

            MainWindow.start_screen = StartScreen()
            MainWindow.start_screen.show()
            return
        self.model_config.model_changed.connect(self.on_model_change)

        # listen for file changes
        self.timer = QTimer(self)
        # noinspection PyUnresolvedReferences
        self.timer.timeout.connect(self.listen_for_changes)
        # the dictionary of a read-only model is a view of the file, which would
        # always look changed
        if not self.model_config.read_only:
            self.timer.start(3000)

        self.editor_settings = Settings(model_file)
        # store recent files
        if model_file is not None:
            self.editor_settings.save_recent_file(model_file)

        # load widgets
        self.schematic = Schematic(model_config=self.model_config, app=self)
        self.components_tree = ComponentsTree(self.model_config, parent=self)
        self.jump_list = self.setup_jump_list()

        # layout
        self.components_panel = ComponentsPanel(self.components_tree)
        # the components are in a dock, so that the node panels can be docked above
        # or below them
        self.components_dock = QDockWidget("Components", self)
        self.components_dock.setObjectName("components_dock")
        self.components_dock.setFeatures(
            QDockWidget.DockWidgetFeature.DockWidgetMovable
            | QDockWidget.DockWidgetFeature.DockWidgetFloatable
        )
        self.components_dock.setWidget(self.components_panel)

        # window
        self.set_window_title()
        self.resize(1000, 900)
        self.setAutoFillBackground(True)
        self.setPalette(QColor(Theme.color("window")))
        Theme.on_change(self, lambda w: w.setPalette(QColor(Theme.color("window"))))
        # nesting lets docked panels share the height or the width of an area
        self.setDockNestingEnabled(True)
        self.setCentralWidget(self.schematic)

        # the left and right docks take the full height of the window, and the
        # panels in them can share it
        for corner, area in (
            (Qt.Corner.TopLeftCorner, Qt.DockWidgetArea.LeftDockWidgetArea),
            (Qt.Corner.BottomLeftCorner, Qt.DockWidgetArea.LeftDockWidgetArea),
            (Qt.Corner.TopRightCorner, Qt.DockWidgetArea.RightDockWidgetArea),
            (Qt.Corner.BottomRightCorner, Qt.DockWidgetArea.RightDockWidgetArea),
        ):
            self.setCorner(corner, area)

        # Node data panel (dockable/undockable, shown on node double-click). By
        # default it is on the right, and it can be dragged to any side, above or
        # below the other panels
        self.node_data_panel = NodeDataPanel(self)
        self.addDockWidget(Qt.DockWidgetArea.LeftDockWidgetArea, self.components_dock)
        self.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea, self.node_data_panel)
        self.resizeDocks([self.components_dock], [320], Qt.Orientation.Horizontal)
        self.resizeDocks([self.node_data_panel], [380], Qt.Orientation.Horizontal)
        # adding the dock shows it: keep it hidden until a node is shown
        self.node_data_panel.hide()

        # Console (IPython kernel to run the model and read the results). The kernel
        # starts the first time the panel is shown
        self.console_panel = ConsolePanel(self)
        self.addDockWidget(Qt.DockWidgetArea.BottomDockWidgetArea, self.console_panel)
        self.console_panel.hide()

        # Actions
        self.undo_stack = LockableUndoStack(self)
        self.app_actions = Actions(window=self)
        Theme.on_change(self, lambda w: w.app_actions.refresh_icons())
        self.register_model_actions()
        self.register_nodes_actions()
        self.register_schematic_actions()
        self.register_model_run_actions()
        self.save.connect(self.on_save)

        # Toolbar
        self.toolbar = ToolbarWidget(self)
        self.addToolBar(self.toolbar)
        self.setup_toolbar()
        self.hide_unsupported_actions()
        if model_file is None and template is not None:
            # an example is not saved anywhere: enable "Save" and ask whether to save
            # it when the window is closed
            self.model_config.has_changed()
        # noinspection PyTypeChecker
        self.run_widget: RunWidget = self.toolbar.findChild(RunWidget)

        # Menu bar
        self.add_menu_bar()

        # Status bar
        self.add_status_bar()
        # noinspection PyUnresolvedReferences
        self.status_message.connect(self.on_status_message)

        # Show the window
        self.editor_settings.restore_window_attributes(self)
        # the restored window state can show the panel, but there is no node to show
        self.node_data_panel.hide()
        self.show()

        # Draw the widgets
        self.components_tree.draw()
        self.schematic.draw_safely()

        # handle schematic status during a model ru
        self.is_model_running = False
        self.validation_dialog: ValidationDialog | None = None
        self.run_widget.run_status_changed.connect(self.on_model_run)

        if self.model_config.read_only:
            self.lock_read_only()

    @property
    def is_read_only(self) -> bool:
        """
        Whether the model is shown but cannot be changed (a network of a model with
        several networks).
        """
        return self.model_config.read_only

    @property
    def editing_locked(self) -> bool:
        """
        Whether the model cannot be edited now: it is running or it is read-only.
        """
        return self.is_model_running or self.is_read_only

    def ask_network(self, names: list[str]) -> str | None:
        """
        Asks which network of a model with several networks to show.
        :param names: The names of the networks.
        :return: The name, or None if the user cancelled.
        """
        name, ok = QInputDialog.getItem(
            self,
            "Choose a network",
            "This model has several networks. The editor shows one network at a "
            "time, and it cannot change them yet. Which network do you want to see?",
            names,
            0,
            False,
        )
        return name if ok else None

    def edit_action_keys(self) -> list[str]:
        """
        Returns the keys of the actions that change the model or need it to be idle.
        """
        return [
            *[kind.action_key for kind in self.model_config.dialect.component_kinds()],
            "edit-metadata",
            "edit-imports",
            "edit-slots",
            "validate-model",
            "find-orphaned-nodes",
            "find-orphaned-parameters",
            "toggle-geo-view",
            "auto-layout",
            "infer-geo-positions",
            "manage-gis-layers",
        ]

    def lock_read_only(self) -> None:
        """
        Locks the window of a read-only model: nothing that changes the model can be
        started, and the model cannot be saved or run.
        :return: None
        """
        self.undo_stack.locked = True
        for action_name in [*self.edit_action_keys(), "save-model"]:
            self.app_actions.get(action_name).setDisabled(True)
        # noinspection PyTypeChecker
        self.toolbar.findChild(SchematicItemsLibrary).setDisabled(True)
        self.run_widget.setDisabled(True)
        self.time_stepper.set_running(True)
        self.map_settings.setDisabled(True)
        self.schematic.set_read_only()
        label = QLabel(self.model_config.read_only_note or "Read-only")
        label.setToolTip(label.text())
        self.statusBar().addPermanentWidget(label)

    def closeEvent(self, event: PySide6.QtGui.QCloseEvent) -> None:
        """
        Prompt whether to save the model and saves the widgets' geometry and state.
        :param event: The event being triggered.
        :return: None
        """
        if (
            self.model_config.read_only
            or self.model_config.has_changes is False
            or self.maybe_save()
        ):
            self.editor_settings.save_window_attributes(self)
        else:
            # the user cancelled or the model could not be saved: keep the window
            event.ignore()
            return

        self.timer.stop()
        self.console_panel.shutdown()

        # check if the run worker is still running
        try:
            worker = self.run_widget.worker
            if worker is not None and hasattr(worker, "shutdown"):
                # the service of a pywr-next run is another process, which must
                # have stopped before the editor closes
                worker.shutdown()
            elif worker is not None:
                worker.kill()
        except RuntimeError:
            pass
        # a running thread must not be deleted with the window
        if not self.run_widget.wait_for_thread():
            self.logger.error("The run thread did not stop in 10 seconds")
        event.accept()

    def register_model_actions(self) -> None:
        """
        Registers the action for the model tab.
        :return: None
        """
        self.app_actions.add(
            Action(
                key="new-model",
                name="New\n model",
                icon=":/toolbar/new",
                tooltip="Create a new and empty Pywr model",
                shortcut=QKeySequence.New,
                connection=self.new_empty_model,
            )
        )
        self.app_actions.add(
            Action(
                key="open-model",
                name="Open\n model file",
                icon=":/toolbar/open",
                tooltip="Open a new Pywr model file",
                shortcut=QKeySequence.Open,
                connection=self.open_model_file,
            )
        )
        self.app_actions.add(
            Action(
                key="convert-model",
                name="Convert to\n pywr-next",
                icon=":/toolbar/new",
                tooltip="Convert this pywr v1 model to a pywr-next model, saved in a "
                "new file",
                connection=self.convert_model,
            )
        )
        self.app_actions.add(
            Action(
                key="save-model",
                name="Save\n file",
                icon=":/toolbar/save",
                tooltip="Save the Pywr model file",
                shortcut=QKeySequence.Save,
                connection=self.save_model,
            )
        )
        self.app_actions.add(
            Action(
                key="reload-model",
                name="Reload\n file",
                icon=":/toolbar/reload",
                tooltip="Reload the JSON file if it was externally edited",
                connection=self.reload_model_file,
                button_separator=True,
            )
        )
        self.app_actions.add(
            Action(
                key="copy-file-path",
                name="Copy\n file path",
                icon=":/toolbar/open",
                tooltip="Copy the full path of the model file to the clipboard",
                connection=self.copy_file_path,
            )
        )
        self.app_actions.add(
            Action(
                key="search-in-model",
                name="Search",
                icon=":/toolbar/search",
                tooltip="Search the model for parameters, recorders, nodes and tables",
                shortcut=QKeySequence.StandardKey.Find,
                connection=self.search_in_model,
            )
        )
        self.app_actions.add(
            Action(
                key="open-json-reader",
                name="Show\n JSON",
                icon=":/toolbar/show-json",
                tooltip="Show the JSON document in the viewer",
                shortcut=QKeySequence("Ctrl+J"),
                connection=self.show_json,
            )
        )

        self.app_actions.add(
            Action(
                key="edit-metadata",
                name="Metadata",
                icon=":/toolbar/edit-metadata",
                tooltip="Change the model metadata",
                shortcut=QKeySequence("Ctrl+M"),
                connection=self.open_metadata_dialog,
            )
        )
        # the buttons to edit the components depend on the model dialect
        for kind in self.model_config.dialect.component_kinds():
            self.app_actions.add(
                Action(
                    key=kind.action_key,
                    name=kind.label,
                    icon=kind.icon,
                    tooltip=kind.tooltip,
                    shortcut=QKeySequence(kind.shortcut) if kind.shortcut else None,
                    connection=lambda *_, key=kind.key: self.open_component_dialog(key),
                )
            )
        self.app_actions.add(
            Action(
                key="edit-imports",
                name="Imports",
                icon=":/toolbar/edit-imports",
                tooltip="Add and delete imports of custom parameters, nodes and "
                "recorders",
                connection=self.open_imports_dialog,
            )
        )
        self.app_actions.add(
            Action(
                key="edit-python-paths",
                name="Python\npaths",
                icon=":/toolbar/edit-imports",
                tooltip="Add folders or virtual environments to the Python path "
                "used to run the model",
                connection=self.open_python_paths_dialog,
            )
        )
        self.app_actions.add(
            Action(
                key="edit-slots",
                name="Slots",
                icon=":/toolbar/edit-slots",
                tooltip="Change the name of the nodes' slots",
                connection=self.open_edge_slots_dialog,
            )
        )

        self.app_actions.add(
            Action(
                key="manage-pywr-next",
                name="pywr-next",
                icon=":/toolbar/run",
                tooltip="Install, locate or remove the pywr-next version used for "
                "pywr-next models",
                connection=self.open_pywr_next_environment,
            )
        )
        self.app_actions.add(
            Action(
                key="validate-model",
                name="Validate model",
                icon=":/toolbar/find-orphaned-parameters",
                tooltip="Check the model structure, the references between components "
                + "and\nthe external files, and check that pywr can load the model",
                shortcut=QKeySequence("Ctrl+Shift+V"),
                connection=self.open_validation_dialog,
            )
        )
        self.app_actions.add(
            Action(
                key="find-orphaned-nodes",
                name="Check network",
                icon=":/toolbar/find-orphaned-nodes",
                tooltip="Check that all nodes are connected",
                connection=self.check_network,
            )
        )
        self.app_actions.add(
            Action(
                key="find-orphaned-parameters",
                name="Find orphaned parameters",
                icon=":/toolbar/find-orphaned-parameters",
                tooltip="Find orphaned parameters. These are parameters which (1) have "
                + "no\nparent components or (2) are not referenced directly by a node",
                connection=self.find_orphaned_parameters,
            )
        )

    def register_nodes_actions(self):
        """
        Registers the action for the node tab.
        :return: None
        """
        self.app_actions.add(
            Action(
                key="select-all",
                name="Select all",
                icon=":/toolbar/select-all",
                tooltip="Select all nodes on the schematic",
                shortcut=QKeySequence.SelectAll,
                connection=self.schematic.select_all_items,
            )
        )
        self.app_actions.add(
            Action(
                key="select-none",
                name="Select none",
                icon=":/toolbar/select-none",
                tooltip="De-select all nodes on the schematic",
                shortcut=QKeySequence.Deselect,
                connection=self.schematic.de_select_all_items,
                is_disabled=True,
            )
        )
        self.app_actions.add_undo(icon=":/toolbar/undo")
        self.app_actions.add_redo(icon=":/toolbar/redo")
        self.app_actions.add(
            Action(
                key="remove-edges",
                name="Disconnect",
                icon=":/toolbar/remove-edge",
                tooltip="Provides a list of edges to delete for a selected node",
                button_dropdown=True,
                is_disabled=True,
            )
        )
        self.app_actions.add(
            Action(
                key="add-edge",
                name="Connect",
                icon=":/toolbar/add-edge",
                tooltip="Connect a selected node to another one on the schematic",
                is_disabled=True,
            )
        )
        self.app_actions.add(
            Action(
                key="delete-node",
                name="Delete",
                icon=":/toolbar/delete-node",
                tooltip="Delete the selected node and its edges from the schematic",
                is_disabled=True,
            )
        )
        self.app_actions.add(
            Action(
                key="edit-node",
                name="Edit",
                icon=":/toolbar/edit-node",
                tooltip="Edit the configuration of the selected node",
                is_disabled=True,
            )
        )
        # hidden action to abort node connection
        connect_node_action = QAction("Abort connect node")
        connect_node_action.setShortcut(QKeySequence.Cancel)
        # noinspection PyUnresolvedReferences
        connect_node_action.triggered.connect(self.schematic.on_connect_node_end)
        self.addAction(connect_node_action)
        self.app_actions.registry["connect-node-abort"] = connect_node_action

        # register shortcut to delete schematic items
        delete_item_action = QAction("Delete schematic item")
        delete_item_action.setShortcut(QKeySequence.StandardKey.Delete)
        # noinspection PyUnresolvedReferences
        delete_item_action.triggered.connect(
            lambda: self.schematic.on_delete_item(self.schematic.scene.selectedItems())
        )
        self.schematic.addAction(delete_item_action)
        self.app_actions.registry["delete-schematic-item"] = delete_item_action

    def register_schematic_actions(self) -> None:
        """
        Registers the action for the schematic tab.
        :return: None
        """
        self.app_actions.add(
            Action(
                key="increase-width",
                name="Increase\nwidth",
                icon=":toolbar/increase-width",
                tooltip="Increase the width of the schematic",
                connection=self.schematic.increase_width,
            )
        )
        self.app_actions.add(
            Action(
                key="decrease-width",
                name="Decrease\nwidth",
                icon=":toolbar/decrease-width",
                tooltip="Decrease the width of the schematic",
                connection=self.schematic.decrease_width,
                button_separator=True,
            )
        )
        self.app_actions.add(
            Action(
                key="increase-height",
                name="Increase\nheight",
                icon=":toolbar/increase-height",
                tooltip="Increase the height of the schematic",
                connection=self.schematic.increase_height,
            )
        )
        self.app_actions.add(
            Action(
                key="decrease-height",
                name="Decrease\nheight",
                icon=":toolbar/decrease-height",
                tooltip="Decrease the height of the schematic",
                connection=self.schematic.decrease_height,
                button_separator=True,
            )
        )
        self.app_actions.add(
            Action(
                key="minimise",
                name="Minimise",
                icon=":toolbar/minimise-schematic-size",
                tooltip="Minimise the size of the schematic to fit all nodes",
                is_disabled=self.empty_model,
                connection=self.schematic.minimise_size,
            )
        )
        self.app_actions.add(
            Action(
                key="lock",
                name="Lock",
                icon=":toolbar/lock-schematic",
                tooltip="Lock the nodes position on the schematic",
                is_checked=self.editor_settings.is_schematic_locked,
                connection=self.schematic.toggle_lock,
            )
        )
        self.app_actions.add(
            Action(
                key="toggle-labels",
                name="Hide labels",
                icon=":toolbar/toggle-schematic-labels",
                tooltip="Hide or show the node labels on the schematic",
                is_checked=self.editor_settings.are_labels_hidden,
                connection=self.schematic.toggle_labels,
            )
        )
        self.app_actions.add(
            Action(
                key="toggle-arrows",
                name="Hide arrows",
                icon=":toolbar/toggle-schematic-arrows",
                tooltip="Hide or show the edge arrows on the schematic",
                is_checked=self.editor_settings.are_edge_arrows_hidden,
                connection=self.schematic.toggle_arrows,
            )
        )
        self.app_actions.add(
            Action(
                key="toggle-legend",
                name="Hide legend",
                icon=":toolbar/toggle-schematic-legend",
                tooltip="Hide or show the node type legend on the schematic",
                is_checked=self.editor_settings.are_legend_hidden,
                connection=self.schematic.toggle_legend,
            )
        )
        self.app_actions.add(
            Action(
                key="toggle-geo-view",
                name="Geographic view",
                icon=":toolbar/toggle-geo-view",
                tooltip="Switch the schematic between the schematic and "
                "geographic coordinate system",
                is_checked=self.editor_settings.is_geo_view_enabled,
                connection=self.schematic.toggle_coordinate_system,
            )
        )
        self.app_actions.add(
            Action(
                key="manage-gis-layers",
                name="GIS layers",
                icon=":toolbar/manage-gis-layers",
                tooltip="Add, style and order the GeoJSON and Shapefile layers "
                "shown on the schematic in the geographic view",
                connection=self.open_gis_layers_dialog,
            )
        )
        self.app_actions.add(
            Action(
                key="center",
                name="Centre",
                icon=":toolbar/centre-schematic",
                tooltip="Centre the schematic",
                connection=self.schematic.center_view_on,
            )
        )
        self.app_actions.add(
            Action(
                key="auto-layout",
                name="Auto\nlayout",
                icon=":toolbar/plot-data",
                tooltip="Spread the nodes with a force-directed layout, keeping "
                "connected nodes close. Only the schematic positions are changed",
                connection=self.schematic.auto_layout,
            )
        )
        self.app_actions.add(
            Action(
                key="infer-geo-positions",
                name="Estimate\npositions",
                icon=":toolbar/toggle-geo-view",
                tooltip="Estimate the geographic position of the nodes that do not "
                "have one from the position of the connected nodes (geographic "
                "view only)",
                connection=self.schematic.infer_geographic_positions,
            )
        )
        self.app_actions.add(
            Action(
                key="zoom-in",
                name="Zoom\nin",
                icon=":toolbar/zoom-in",
                tooltip="Zoom in on the schematic",
                shortcut=QKeySequence.ZoomIn,
                connection=self.zoom_in,
            )
        )
        self.app_actions.add(
            Action(
                key="zoom-out",
                name="Zoom\nout",
                icon=":toolbar/zoom-out",
                tooltip="Zoom out on the schematic",
                shortcut=QKeySequence.ZoomOut,
                connection=self.zoom_out,
            )
        )
        self.app_actions.add(
            Action(
                key="zoom-100",
                name="100%",
                icon=":toolbar/zoom-100",
                tooltip="Zoom to 100%",
                is_disabled=True,  # disable when app starts and zoom is at 100%
                connection=self.zoom_100,
            )
        )
        self.app_actions.add(
            Action(
                key="export-current-view",
                name="Export view",
                icon=":toolbar/export-schematic-as-image",
                tooltip="Export current view as image",
                shortcut=QKeySequence("Ctrl+E"),
                connection=self.schematic.export_current_view,
            )
        )

    def register_model_run_actions(self) -> None:
        """
        Registers the action for the Run tab.
        :return: None
        """
        # self.app_actions.add(
        #     Action(
        #         key="plot-data",
        #         name="Plot\nresults",
        #         icon=":toolbar/plot-data",
        #         tooltip="Plot the results at the end of a run",
        #         is_disabled=True,
        #     )
        # )
        self.app_actions.add(
            Action(
                key="run-results",
                name="Results",
                icon=":toolbar/plot-data",
                tooltip="View the saved recorder results of the model runs in a "
                "table and a plot",
                connection=self.open_results_dialog,
            )
        )
        self.app_actions.add(
            Action(
                key="run-inspector",
                name="Inspector",
                icon=":toolbar/run-inspector",
                tooltip="Inspect the properties of all model components for an "
                + "active model run",
                is_disabled=True,
            )
        )

    def setup_toolbar(self) -> None:
        """
        Setups the toolbar.
        :return: None
        """
        # Model tab
        model_tab = self.toolbar.add_tab("Model")
        file_panel = model_tab.add_panel("File")
        file_panel.add_button(self.app_actions.get("new-model"))
        file_panel.add_button(self.app_actions.get("open-model"))
        file_panel.add_button(self.app_actions.get("save-model"))
        self.app_actions.get("save-model").setDisabled(True)
        file_panel.add_button(self.app_actions.get("reload-model"))
        file_panel.add_button(self.app_actions.get("convert-model"))
        file_panel.add_button(self.app_actions.get("copy-file-path"))
        self.app_actions.get("copy-file-path").setDisabled(
            not self.model_config.json_file
        )
        file_panel.add_button(self.app_actions.get("search-in-model"))
        file_panel.add_button(self.app_actions.get("open-json-reader"))

        settings_panel = model_tab.add_panel("Settings")
        settings_panel.add_button(self.app_actions.get("edit-metadata"))
        all_kinds = self.model_config.dialect.component_kinds()
        component_kinds = [kind for kind in all_kinds if kind.panel is None]
        settings_panel.add_vertical_small_buttons(
            [
                self.app_actions.get(kind.action_key)
                for kind in component_kinds
                if not kind.large_button
            ]
            + [
                self.app_actions.get("edit-imports"),
                self.app_actions.get("edit-slots"),
            ]
        )
        settings_panel.add_button(self.app_actions.get("edit-python-paths"))
        for kind in component_kinds:
            if kind.large_button:
                settings_panel.add_button(self.app_actions.get(kind.action_key))
        # the kinds that have their own panel
        for panel_name in dict.fromkeys(k.panel for k in all_kinds if k.panel):
            panel = model_tab.add_panel(panel_name)
            for kind in all_kinds:
                if kind.panel == panel_name:
                    panel.add_button(self.app_actions.get(kind.action_key))

        validation_panel = model_tab.add_panel("Validation", layout="vertical")
        validation_panel.add_button(
            self.app_actions.get("validate-model"), is_large=False
        )
        validation_panel.add_button(
            self.app_actions.get("find-orphaned-nodes"), is_large=False
        )
        validation_panel.add_button(
            self.app_actions.get("find-orphaned-parameters"), is_large=False
        )

        # Operation tab
        operation_tab = self.toolbar.add_tab("Operations")
        nodes_panel = operation_tab.add_panel("Undo", layout="vertical")
        nodes_panel.add_button(self.app_actions.get("undo"), is_large=False)
        nodes_panel.add_button(self.app_actions.get("redo"), is_large=False)

        nodes_panel = operation_tab.add_panel("Selection", layout="vertical")
        nodes_panel.add_button(self.app_actions.get("select-all"), is_large=False)
        nodes_panel.add_button(self.app_actions.get("select-none"), is_large=False)

        op_panel = operation_tab.add_panel("Operations")
        op_panel.add_button(self.app_actions.get("add-edge"))
        op_panel.add_button(self.app_actions.get("remove-edges"))
        op_panel.add_button(self.app_actions.get("edit-node"))
        op_panel.add_button(self.app_actions.get("delete-node"))

        nodes_panel = operation_tab.add_panel("Nodes Library", show_name=False)
        nodes_panel.add_widget(SchematicItemsLibrary(self))

        # Run tab
        run = self.toolbar.add_tab("Run")
        time_stepper_panel = run.add_panel("Time-stepper")
        self.time_stepper = TimeStepperWidget(self)
        time_stepper_panel.add_widget(self.time_stepper)

        nodes_panel = run.add_panel("Controls")
        run_widget = RunWidget(self)
        nodes_panel.add_widget(run_widget)
        dialect = self.model_config.dialect
        if not dialect.supports("run"):
            run_widget.setEnabled(False)
            run_widget.setToolTip(
                f"Running {dialect.label} models is not available yet"
            )

        results_panel = run.add_panel("Results")
        results_panel.add_button(self.app_actions.get("run-results"))
        results_panel.add_button(self.app_actions.get("run-inspector"))

        toggle_console_action = self.console_panel.toggleViewAction()
        toggle_console_action.setText("Console")
        toggle_console_action.setIcon(QIcon(":/toolbar/run"))
        toggle_console_action.setToolTip(
            "Show or hide the dockable IPython console to run the model and look at "
            "the results interactively"
        )
        if not dialect.supports("console"):
            toggle_console_action.setEnabled(False)
            toggle_console_action.setToolTip(
                f"The console is not available yet for {dialect.label} models"
            )
        console_panel = run.add_panel("Console")
        console_panel.add_button(toggle_console_action)

        # View tab
        schematic_tab = self.toolbar.add_tab("Schematic")
        zoom_panel = schematic_tab.add_panel("Zoom")
        zoom_panel.add_button(self.app_actions.get("zoom-in"))
        zoom_panel.add_button(self.app_actions.get("zoom-out"))
        zoom_panel.add_button(self.app_actions.get("zoom-100"))

        # two columns of (at most) three small buttons each
        display_panel = schematic_tab.add_panel("Display")
        display_panel.add_vertical_small_buttons(
            [
                self.app_actions.get("toggle-labels"),
                self.app_actions.get("toggle-arrows"),
                self.app_actions.get("toggle-legend"),
            ]
        )

        toggle_node_data_action = self.node_data_panel.toggleViewAction()
        toggle_node_data_action.setText("Node data")
        toggle_node_data_action.setIcon(QIcon(":/toolbar/edit-node"))
        toggle_node_data_action.setToolTip(
            "Show or hide the dockable panel with the data of the node currently "
            "selected on the schematic"
        )
        display_panel.add_vertical_small_buttons(
            [
                self.app_actions.get("toggle-geo-view"),
                self.app_actions.get("center"),
                toggle_node_data_action,
            ]
        )

        layout_panel = schematic_tab.add_panel("Layout")
        layout_panel.add_button(self.app_actions.get("auto-layout"))
        layout_panel.add_button(self.app_actions.get("infer-geo-positions"))

        size_panel = schematic_tab.add_panel("Size")
        size_panel.add_button(self.app_actions.get("increase-width"))
        size_panel.add_button(self.app_actions.get("decrease-width"))
        size_panel.add_button(self.app_actions.get("increase-height"))
        size_panel.add_button(self.app_actions.get("decrease-height"))
        size_panel.add_button(self.app_actions.get("minimise"), is_large=False)

        misc_panel = schematic_tab.add_panel("Misc", layout="vertical")
        misc_panel.add_button(self.app_actions.get("lock"), is_large=False)
        misc_panel.add_button(self.app_actions.get("manage-gis-layers"), is_large=False)
        misc_panel.add_button(
            self.app_actions.get("export-current-view"), is_large=False
        )

        # Settings tab
        settings_tab = self.toolbar.add_tab("Settings")
        navigation_panel = settings_tab.add_panel("Model -> Navigation")
        navigation_panel.add_widget(ModelNavigationSettings(self))
        run_panel = settings_tab.add_panel("Model -> Run")
        run_panel.add_widget(RunSettings(self))
        grid_panel = settings_tab.add_panel("Schematic -> Grid")
        grid_panel.add_widget(GridSettings(self))
        appearance_panel = settings_tab.add_panel("Application -> Appearance")
        appearance_panel.add_widget(AppearanceSettings(self))
        map_panel = settings_tab.add_panel("Schematic -> Map")
        self.map_settings = MapSettings(self)
        map_panel.add_widget(self.map_settings)
        environments_panel = settings_tab.add_panel("Application -> pywr-next")
        environments_panel.add_button(self.app_actions.get("manage-pywr-next"))

    def add_menu_bar(self) -> None:
        """
        Adds the menu bar, with the Help menu. The documentation of the format of the
        open model is listed first.
        :return: None
        """
        self.help_menu = build_help_menu(self, self.model_config.dialect.key)
        self.menuBar().addMenu(self.help_menu)

    def add_status_bar(self) -> None:
        """
        Adds the status bar
        :return: None
        """
        if self.model_config.load_error is None:
            self.statusBar().showMessage(
                f"Loaded {self.model_config.file.file_name} "
                + f"({self.model_config.dialect.label} model) with "
                + f"{self.model_config.nodes.count} nodes and "
                + f"{self.model_config.edges.count} edges"
            )
        self.statusBar().addPermanentWidget(AboutButton())

    def setup_jump_list(self) -> JumpList:
        """
        Setups the jump list to access recent files
        :return: The JumpList instance.
        """
        jump_list = None

        # noinspection PyBroadException
        try:
            jump_list = JumpList()
            # add recent files
            for file_info in self.editor_settings.get_recent_files():
                jump_list.add_recent_file(
                    title=file_info["title"],
                    file=Path(file_info["file"]),
                )

            # add tasks
            jump_list.add_task(
                title="Create new model",
                app_argument=["--create_new"],
                icon="new",
            )
            jump_list.add_task(
                title="Open model file",
                app_argument=["--browse"],
                icon="open",
            )
            jump_list.update()
        except Exception:
            self.logger.debug(
                f"Failed to init JumpList because: {traceback.format_exc()}"
            )

        return jump_list

    def model_path_abs(self) -> str:
        """
        Returns the absolute path of the model file.
        :return: The path, or an empty string for a model without a file.
        """
        json_file = self.model_config.json_file
        return os.path.abspath(json_file) if json_file else ""

    @Slot()
    def copy_file_path(self) -> None:
        """
        Copies the full path of the model file to the clipboard.
        :return: None
        """
        path = self.model_path_abs()
        if not path:
            return
        QGuiApplication.clipboard().setText(path)
        self.statusBar().showMessage(f"Copied to clipboard: {path}", 5000)

    def set_window_title(self) -> None:
        """
        Sets the window title.
        :return: None
        """
        if self.model_config.json_file:
            # show the parent folder to tell apart files with the same name
            folder = os.path.basename(os.path.dirname(self.model_path_abs()))
            title = (
                f"{self.model_config.title} - {self.model_config.file.file_name}"
                + (f" ({folder})" if folder else "")
                + (f" - network {self.model_config.network}, read-only"
                   if self.model_config.read_only else "")
            )
        else:
            title = f"New empty {self.model_config.dialect.label} model"
        self.setWindowTitle(title)

    def set_zoom(self, scene_scale_factor: float) -> None:
        """
        Zooms in or out on the schematic when the button is clicked.
        :param scene_scale_factor: The factor to use to scale the scene.
        :return: None
        """
        self.schematic.scale_view(scene_scale_factor)

    def zoom_in(self) -> None:
        """
        Zooms in on the schematic.
        :return: None
        """
        self.set_zoom(get_scaling_factor("zoom-in"))

    def zoom_out(self) -> None:
        """
        Zooms out on the schematic.
        :return: None
        """
        self.set_zoom(get_scaling_factor("zoom-out"))

    def zoom_100(self) -> None:
        """
        Sets the zoom at 100%.
         :return: None
        """
        self.schematic.reset_scale()

    def maybe_save(self) -> bool:
        """
        Asks user if they want to save the model file before exiting the editor.
        :return: True whether the close the window, False otherwise.
        """
        if not self.prompt_unsaved_changes:
            return True

        message = QMessageBox(self)
        message.setWindowTitle("Unsaved changes")
        message.setIcon(QMessageBox.Icon.Information)
        message.setText("The model has been modified")
        message.setInformativeText("Do you want to save your changes?")
        message.setStandardButtons(
            QMessageBox.StandardButton.Save
            | QMessageBox.StandardButton.Discard
            | QMessageBox.StandardButton.Cancel
        )
        message.setDefaultButton(QMessageBox.StandardButton.Cancel)

        answer = message.exec()
        if answer == QMessageBox.StandardButton.Save:
            return self.save_model()
        elif answer == QMessageBox.StandardButton.Cancel:
            return False
        # on discard close the window
        return True

    def save_model(self) -> bool:
        """
        Saves the model file.
        :return: True if the model was saved. False otherwise
        """
        if self.model_file is not None:
            status = self.model_config.save()
            if status is not True:
                self.error_message.emit(status, False)
            else:
                self.save.emit()
                self.undo_stack.setClean()
                if self.model_config.sidecar_save_error:
                    QMessageBox().warning(
                        self,
                        "The editor data is saved in the model",
                        self.model_config.sidecar_save_error,
                    )
        else:
            file_dialog = QFileDialog()
            file_dialog.setNameFilter("JSON file (*.json)")
            file_dialog.setAcceptMode(QFileDialog.AcceptMode.AcceptSave)
            file_dialog.exec()
            files = file_dialog.selectedFiles()
            if len(files) > 0:
                model_file = files[0]
                self.model_file = model_file
                self.model_config.json_file = model_file
                self.app_actions.get("copy-file-path").setEnabled(True)
                self.save_model()
                self.undo_stack.setClean()
            else:
                return False

        return True

    @Slot()
    def search_in_model(self) -> None:
        """
        Opens the search bar.
        :return: None
        """
        viewer = SearchDialog(parent=self, model=self.model_config)
        viewer.exec()

    @Slot()
    def show_json(self) -> None:
        """
        Opens the JSON viewer.
        :return: None
        """
        viewer = JsonCodeViewer(parent=self, file_content=self.model_config.clean_json)
        viewer.setWindowTitle(self.model_config.file.file_name)
        viewer.exec()

    @Slot()
    def open_metadata_dialog(self) -> None:
        """
        Opens the dialog to edit the model metadata.
        :return: None
        """
        dialog = MetadataDialog(model_config=self.model_config, parent=self)
        dialog.show()

    @Slot()
    def open_imports_dialog(self) -> None:
        """
        Opens the dialog to edit the model imports.
        :return: None
        """
        dialog = IncludesDialog(model_config=self.model_config, parent=self)
        dialog.show()

    @Slot()
    def open_results_dialog(
        self,
        run_dir: str | None = None,
        select_recorders: list[str] | None = None,
    ) -> ResultsDialog:
        """
        Opens the dialog to view the saved results.
        :param run_dir: The run to show. Default to the most recent one.
        :param select_recorders: The recorders to select. Default to none.
        :return: The dialog.
        """
        from pywr_editor.model.results import resolve_output_dir

        output_dir = resolve_output_dir(
            self.editor_settings.output_dir, self.model_config.json_file
        )
        dialog = ResultsDialog(
            output_dir=output_dir,
            select_run=run_dir if isinstance(run_dir, str) else None,
            select_recorders=select_recorders,
            parent=self,
        )
        dialog.setWindowModality(Qt.WindowModality.NonModal)
        dialog.show()
        return dialog

    def has_saved_results(self) -> bool:
        """
        Checks whether a run of the model has saved results.
        :return: True if there is at least one run in the output folder.
        """
        from pywr_editor.model.results import list_runs, resolve_output_dir

        return bool(
            list_runs(
                resolve_output_dir(
                    self.editor_settings.output_dir, self.model_config.json_file
                )
            )
        )

    def open_node_results(self, node_name: str) -> ResultsDialog:
        """
        Opens the results of the latest run with the results of a node selected: the
        recorders that record the node (pywr v1), or the results saved with the node
        name, also followed by the attribute (pywr-next).
        :param node_name: The node name.
        :return: The dialog.
        """
        from pywr_editor.model.results import results_of_node

        dialog = self.open_results_dialog()
        if dialog.run is not None:
            dialog.show_recorders(
                results_of_node(
                    self.model_config.dialect.key,
                    self.model_config.json,
                    node_name,
                    dialog.run.recorder_names,
                )
            )
        return dialog

    @Slot()
    def open_python_paths_dialog(self) -> None:
        """
        Opens the dialog to edit the Python paths used to run the model.
        :return: None
        """
        PythonPathsDialog(self.editor_settings, parent=self).exec()

    @Slot()
    def open_tables_dialog(self) -> None:
        """
        Opens the dialog to edit the model tables.
        :return: None
        """
        self.open_component_dialog("table")

    @Slot()
    def open_validation_dialog(self) -> None:
        """
        Opens the dialog showing the model validation results.
        :return: None
        """
        if self.validation_dialog is not None and self.validation_dialog.isVisible():
            self.validation_dialog.validate()
            self.validation_dialog.raise_()
            return

        dialog = ValidationDialog(parent=self)
        dialog.component_requested.connect(self.show_component)
        self.validation_dialog = dialog
        dialog.show()

    @Slot(str, str)
    def show_component(self, kind: str, name: str) -> None:
        """
        Shows a component in the schematic or in its dialog.
        :param kind: The component kind: node, parameter, recorder, table or scenario.
        :param name: The component name.
        :return: None
        """
        if kind == "node":
            self.schematic.scene.clearSelection()
            self.schematic.select_node_by_name(name, centre=True)
            return

        self.open_component_dialog(kind, name)

    def show_local_parameters(self, node_name: str) -> None:
        """
        Opens the dialog of the local parameters of a pywr-next node.
        :param node_name: The node name.
        :return: None
        """
        if self.model_config.dialect.key != "next":
            return
        from pywr_editor.dialogs.next_components.components_dialog import (
            open_local_parameters,
        )

        open_local_parameters(self.model_config, node_name, self)

    FEATURE_ACTIONS = {
        "imports": ["edit-imports"],
        "python-paths": ["edit-python-paths"],
        "slots": ["edit-slots"],
        "orphaned-parameters": ["find-orphaned-parameters"],
        "run-results": ["run-results"],
        "run-inspector": ["run-inspector"],
        "convert-to-next": ["convert-model"],
    }
    """ The ribbon actions of the editor features that a dialect may not have """

    def hide_unsupported_actions(self) -> None:
        """
        Hides the ribbon actions of the features the model dialect does not have.
        :return: None
        """
        dialect = self.model_config.dialect
        for feature, action_keys in self.FEATURE_ACTIONS.items():
            if dialect.supports(feature):
                continue
            for key in action_keys:
                action = self.app_actions.get(key)
                action.setVisible(False)
                action.setEnabled(False)

    def open_node_dialog(self, node_name: str) -> None:
        """
        Opens the dialog to edit a node.
        :param node_name: The node name.
        :return: None
        """
        dialect = self.model_config.dialect
        dialog_class = dialect.node_dialog_class()
        if not dialect.supports("node-dialog") or dialog_class is None:
            self.statusBar().showMessage(
                f"Editing {dialect.label} nodes is not available yet", 5000
            )
            return
        dialog_class(
            node_name=node_name, model_config=self.model_config, parent=self
        ).show()

    @Slot()
    def open_pywr_next_environment(self) -> None:
        """
        Opens the dialog showing the pywr-next environment, where it can be
        installed or removed.
        :return: None
        """
        from pywr_editor.dialogs.environments.install_dialog import (
            InstallEnvironmentDialog,
        )
        from pywr_editor.environments import pywr_next_environment

        InstallEnvironmentDialog(
            pywr_next_environment(), "run and convert pywr-next models", self
        ).show()

    def open_component_dialog(self, kind: str, name: str | None = None) -> None:
        """
        Opens the dialog of a kind of component of the model dialect.
        :param kind: The component kind, such as "parameter" or "table".
        :param name: The name of the component to select. Optional.
        :return: None
        """
        component_kind = self.model_config.dialect.component_kind(kind)
        if component_kind is None:
            self.logger.debug(
                f"The {self.model_config.dialect.label} models have no {kind} dialog"
            )
            return
        component_kind.open_dialog(
            model=self.model_config, selected_name=name, parent=self
        )

    @Slot()
    def open_gis_layers_dialog(self) -> None:
        """
        Opens the dialog to manage the GIS layers shown on the schematic.
        :return: None
        """
        dialog = GisLayersDialog(model_config=self.model_config, parent=self)
        dialog.show()

    @Slot()
    def open_edge_slots_dialog(self) -> None:
        """
        Opens the dialog to edit the model tables.
        :return: None
        """
        dialog = EdgeSlotsDialog(model_config=self.model_config, parent=self)
        dialog.show()

    @Slot()
    def open_parameters_dialog(self) -> None:
        """
        Opens the dialog to edit the model parameters.
        :return: None
        """
        self.open_component_dialog("parameter")

    @Slot()
    def open_recorders_dialog(self) -> None:
        """
        Opens the dialog to edit the model recorders.
        :return: None
        """
        self.open_component_dialog("recorder")

    @Slot()
    def open_scenarios_dialog(self) -> None:
        """
        Opens the dialog to edit the model scenarios.
        :return: None
        """
        self.open_component_dialog("scenario")

    @Slot(str)
    def on_status_message(self, message: str) -> None:
        """
        Updates the status bar message.
        :param message: The message to write in the status bar.
        :return: None
        """
        self.statusBar().showMessage(message)

    @Slot(str)
    def set_theme(self, preference: str) -> None:
        """
        Changes the theme and saves the choice.
        :param preference: "light", "dark" or "system".
        :return: None
        """
        self.editor_settings.save_theme(preference)
        Theme.apply_preference(preference)

    @Slot(str, str, str)
    def on_alert_info_message(
        self, title: str, message: str, alert_type: Literal["warn", "info"]
    ) -> None:
        """
        Shows an alert or info message.
        :param title: The window title.
        :param message: The alert message.
        :param alert_type: The message type (warn or info).
        :return: None
        """
        method = "information"
        if alert_type == "warn":
            method = "warning"
        dialog = getattr(QMessageBox(), method)
        dialog(self, title, message)

    @Slot(str, bool)
    def on_error_message(
        self, message: str, close: bool, title: str = "An error occurred"
    ) -> None:
        """
        Shows an error message. This closes the application.
        :param message: The error message.
        :param close: Whether to close the application.
        :param title: The error message title. Optional
        :return: None
        """
        QMessageBox().critical(self, title, message)
        if close:
            sys.exit(1)

    @Slot()
    def on_model_change(self) -> None:
        """
        Slot called by the global timer. This listens for model changes.
        :return: None
        """
        self.logger.debug(
            f"Running on_model_change Slot from {get_signal_sender(self)}"
        )
        # enable the "Save" button if there are changes
        save_button = self.app_actions.get("save-model")
        save_button.setEnabled(self.model_config.has_changes)

    @Slot(bool)
    def on_model_run(self, is_running: bool) -> None:
        """
        Handles the schematic and other widgets behaviour when the model is running.
        :param is_running: Whether the model is running.
        :return: None
        """
        # use flag to make other components aware the model is running
        self.is_model_running = is_running

        # disable toolbar buttons
        for action_name in self.edit_action_keys():
            self.app_actions.get(action_name).setDisabled(is_running)

        # disable the node library
        # noinspection PyTypeChecker
        node_library: SchematicItemsLibrary = self.toolbar.findChild(
            SchematicItemsLibrary
        )
        node_library.setDisabled(is_running)

        self.schematic.set_run_mode(is_running)
        self.map_settings.setDisabled(is_running)

        # handle the timestepper fields
        self.time_stepper.set_running(is_running)

    @Slot()
    def on_save(self) -> None:
        """
        Performs actions on model save.
        :return: None
        """
        self.logger.debug(f"Running on_save Slot from {get_signal_sender(self)}")
        self.statusBar().showMessage(
            f"Model last saved on {self.model_config.file.last_modified_on}"
        )
        self.components_tree.reload()
        self.app_actions.get("save-model").setDisabled(True)
        self.model_config.reset_change_flag()

    def find_orphaned_parameters(self) -> None:
        """
        Shows a list of orphaned parameters.
        :return: None
        """
        parameter_names = self.model_config.parameters.orphans()
        if parameter_names is None:
            status = "info"
            message = "The model does not have any orphaned parameters"
        else:
            status = "warn"
            message = (
                f"The model has the following {len(parameter_names)} orphaned "
                f"parameter(s): {', '.join(parameter_names)}"
            )

        # noinspection PyUnresolvedReferences
        self.warning_info_message.emit("Orphaned parameters", message, status)

    def check_network(self) -> None:
        """
        Shows the validation check error if the model does not pass the validation.
        :return: None
        """
        orphaned_nodes = self.model_config.nodes.orphans()
        if orphaned_nodes is None:
            status = "info"
            message = "All nodes are properly connected"
        else:
            status = "warn"
            for node_name in orphaned_nodes:
                self.schematic.select_node_by_name(node_name)
            if len(orphaned_nodes) == 1:
                message = (
                    f'The node "{orphaned_nodes[0]}" is not part of a valid route. '
                    "This has been highlighted on the schematic"
                )
            else:
                message = (
                    f"The following {len(orphaned_nodes)} nodes are not part "
                    f"of a valid route: {', '.join(orphaned_nodes)}. These "
                    "have been highlighted on the schematic"
                )

        # noinspection PyUnresolvedReferences
        self.warning_info_message.emit("Model network validation", message, status)

    @staticmethod
    @Slot()
    def new_empty_model() -> None:
        """
        Opens a new editor instance to start a new empty model, after asking for
        its format.
        :return: None
        """
        choice = ask_new_model()
        if choice is not None:
            MainWindow(new_dialect=choice[0], template=choice[1])

    @Slot()
    def convert_model(self) -> None:
        """
        Converts the model to pywr-next and shows the result.
        :return: None
        """
        from pywr_editor.dialogs.convert.convert_dialog import convert_to_next

        convert_to_next(self)

    @staticmethod
    @Slot()
    def open_model_file() -> None:
        """
        Browse for a new file and load it in the editor.
        :return: None
        """
        dialog = StartScreen()
        dialog.show()

    @Slot()
    def reload_model_file(self) -> None:
        """
        Reloads the JSON file.
        :return: None
        """
        message = QMessageBox(self)
        message.setWindowTitle("Reload model")
        message.setIcon(QMessageBox.Icon.Information)
        message.setText(
            "Do you really want to reload the model? Any unsaved changes will be lost"
        )
        # message.setInformativeText("Do you want to save your changes?")
        message.setStandardButtons(
            QMessageBox.StandardButton.Ok | QMessageBox.StandardButton.Cancel
        )
        message.setDefaultButton(QMessageBox.StandardButton.Cancel)

        answer = message.exec()
        if answer == QMessageBox.StandardButton.Ok:
            self.prompt_unsaved_changes = False
            MainWindow(self.model_file)
            self.close()

    @Slot()
    def listen_for_changes(self) -> None:
        """
        Check whether the file is changed externally and reload the model.
        :return: None
        """
        # do not refresh if the window has not focus
        if not self.window().isActiveWindow():
            return

        # noinspection PyBroadException
        try:
            # only reload the editor if there are not changes made using the editor
            if (
                self.model_config.file_changed_externally()
                and not self.model_config.has_changes
            ):
                self.logger.debug("Reloading model because it was changed externally")
                self.timer.stop()
                self.close()
                MainWindow(self.model_file)
        except Exception:
            pass


def ask_new_model_dialect(parent: QWidget | None = None) -> str | None:
    """
    Asks for the format of a new model.
    :param parent: The parent widget. Optional.
    :return: The dialect key ("v1" or "next"), or None if cancelled.
    """
    from PySide6.QtWidgets import QInputDialog

    from pywr_editor.dialects import DIALECTS

    dialects = [d for d in reversed(DIALECTS) if d.can_open]
    labels = [f"{d.label} model" for d in dialects]
    label, ok = QInputDialog.getItem(
        parent, "New model", "Format of the new model", labels, 0, False
    )
    if not ok or label not in labels:
        return None
    return dialects[labels.index(label)].key


EMPTY_MODEL_LABEL = "Empty model"


def ask_new_model(parent: QWidget | None = None) -> tuple[str, dict | None] | None:
    """
    Asks for the format of a new model and for what it starts from: an empty model or
    an example network.
    :param parent: The parent widget.
    :return: The dialect key and the dictionary the model starts from (None for an
    empty model), or None if the user cancelled.
    """
    from pywr_editor.model.examples import example_model, examples

    dialect = ask_new_model_dialect(parent)
    if dialect is None:
        return None
    available = examples(dialect)
    if not available:
        return dialect, None
    labels = [EMPTY_MODEL_LABEL] + [
        f"{example.title} - {example.description}" for example in available
    ]
    label, ok = QInputDialog.getItem(
        parent, "New model", "Start from", labels, 0, False
    )
    if not ok or label not in labels:
        return None
    index = labels.index(label)
    if index == 0:
        return dialect, None
    return dialect, example_model(dialect, available[index - 1].key)
