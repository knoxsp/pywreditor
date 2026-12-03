import hashlib
import json
import os
from datetime import datetime
from typing import TYPE_CHECKING, Literal

from PySide6.QtCore import QPointF, QSettings

from pywr_editor.model import ModelFileInfo

if TYPE_CHECKING:
    from pywr_editor import MainWindow


class Settings:
    json_file = None
    lock_key = "schematic/lock"
    hide_labels_key = "schematic/hide_labels"
    hide_arrows_key = "schematic/hide_arrows"
    hide_legend_key = "schematic/hide_legend"
    hide_minimap_key = "schematic/hide_minimap"
    geo_view_key = "schematic/geo_view"
    map_notice_key = "schematic/map_notice_shown"
    hidden_node_types_key = "schematic/hidden_node_types"
    hidden_nodes_key = "schematic/hidden_nodes"
    zoom_level_key = "schematic/zoom_level"
    schematic_center_key = "schematic/schematic_center"
    reverse_zoom_key = "schematic/reverse_zoom"
    legend_position_key = "schematic/legend_position"
    grid_size_key = "schematic/grid_size"
    snap_to_grid_key = "schematic/snap_to_grid"
    show_grid_key = "schematic/show_grid"
    recent_projects_key = "recent_projects"
    run_to_date_key = "run_to_date"
    theme_key = "appearance/theme"
    python_paths_key = "python/paths"
    solver_key = "run/solver"
    next_solver_key = "run/next_solver"
    output_dir_key = "run/output_dir"
    run_scenarios_key = "run/scenarios"
    save_results_key = "run/save_results"
    default_solver = "glpk-edge"
    default_next_solver = "clp"
    default_save_results = True
    python_modules_key = "python/modules"
    console_python_key = "console/python"

    storage_format = QSettings.Format.NativeFormat
    """ Where the settings are stored: the registry on Windows, a property list on
    macOS and an ini file on Linux. The tests use ini files, as only these can be
    redirected to a temporary folder """

    def __init__(self, json_file: str | None = None):
        """
        Initialises the class.
        :param json_file: The path to the JSON file.
        :return: None
        """
        self.json_file = json_file
        self.org_name = "pywr-editor"
        self.app_name = None

        # store the information per file/model
        if self.json_file is not None:
            self.instance.setValue("file", self.json_file)
            self.app_name = hashlib.md5(self.json_file.encode()).hexdigest()

        self.window_state_version = 3
        """ The version of the layout of the docked panels. The saved layout is
        ignored when it was stored by a version with different panels """
        self.store_geometry_widget = [
            "toolbar",
            "components_tree",
            "schematic",
        ]

    @property
    def instance(self) -> QSettings:
        """
        Returns the settings instance.
        :returns The QSettings object.
        """
        return QSettings(
            self.storage_format,
            QSettings.Scope.UserScope,
            self.org_name,
            self.app_name or "",
        )

    @property
    def global_instance(self) -> QSettings:
        """
        Returns the settings instance. This is not connected to the model file.
        :returns The QSettings object.
        """
        return QSettings(
            self.storage_format, QSettings.Scope.UserScope, self.org_name, ""
        )

    @property
    def theme(self) -> str:
        """
        Returns the saved theme preference. This is not connected to the model file.
        :return: "light", "dark" or "system". System is the default.
        """
        value = self.global_instance.value(self.theme_key, defaultValue="system")
        return value if value in ("light", "dark", "system") else "system"

    def save_theme(self, theme: str) -> None:
        """
        Saves the theme preference. This is not connected to the model file.
        :param theme: "light", "dark" or "system". Any other value is saved as
        system.
        :return: None
        """
        self.global_instance.setValue(
            self.theme_key, theme if theme in ("light", "dark", "system") else "system"
        )

    def save_window_attributes(self, window: "MainWindow") -> None:
        """
        Saves the window and widget's geometry and state.
        :param window: The window instance.
        :return: None
        """
        if self.app_name is None:
            return

        qsettings = self.instance

        qsettings.setValue("window/geometry", window.saveGeometry())
        qsettings.setValue("window/state", window.saveState(self.window_state_version))
        for widget in self.store_geometry_widget:
            w = getattr(window, widget)
            qsettings.setValue(f"{widget}/geometry", w.saveGeometry())
            if hasattr(w, "saveState"):
                qsettings.setValue(f"{widget}/state", w.saveState())

    def restore_window_attributes(self, window: "MainWindow") -> None:
        """
        Restores the  window and widget's geometry and state.
        :param window: The window instance.
        :return: None
        """
        if self.app_name is None:
            return

        qsettings = self.instance

        window.restoreGeometry(qsettings.value("window/geometry"))
        window.restoreState(qsettings.value("window/state"), self.window_state_version)
        for widget in self.store_geometry_widget:
            w = getattr(window, widget)
            w.restoreGeometry(qsettings.value(f"{widget}/geometry"))
            if hasattr(w, "restoreState"):
                w.restoreState(qsettings.value(f"{widget}/state"))

    @property
    def is_schematic_locked(self) -> bool:
        """
        Returns the schematic lock status.
        :return: True if the schematic is locked, False otherwise.
        """
        return self.str_to_bool(self.instance.value(self.lock_key, defaultValue=False))

    def save_schematic_lock(self, lock: bool) -> None:
        """
        Sets the schematic lock status.
        :return: None.
        """
        if self.app_name is None:
            return
        self.instance.setValue(self.lock_key, lock)

    @property
    def are_labels_hidden(self) -> bool:
        """
        Whether the schematic labels should be hidden.
        :return: True if the schematic label are hidden, False otherwise.
        """
        return self.str_to_bool(
            self.instance.value(self.hide_labels_key, defaultValue=False)
        )

    def save_hide_labels(self, hide: bool) -> None:
        """
        Sets the display status of the schematic labels.
        :param hide: True to hide the labels, False otherwise.
        :return: None.
        """
        if self.app_name is None:
            return
        self.instance.setValue(self.hide_labels_key, hide)

    @property
    def run_to_date(self) -> bool:
        """
        Returns the run to date.
        :return: The date as string
        """
        return self.instance.value(self.run_to_date_key)

    def save_run_to_date(self, date: str) -> None:
        """
        Stores the run to date for a model.
        :param date: The date as string.
        :return: None.
        """
        if self.app_name is None and not isinstance(date, str):
            return
        self.instance.setValue(self.run_to_date_key, date)

    @property
    def are_edge_arrows_hidden(self) -> bool:
        """
        Whether the schematic edge arrows should be hidden.
        :return: True if the schematic arrows are hidden, False otherwise.
        """
        return self.str_to_bool(
            self.instance.value(self.hide_arrows_key, defaultValue=False)
        )

    def save_hide_arrows(self, hide: bool) -> None:
        """
        Sets the display status of the schematic edge arrows.
        :param hide: True to hide the edge arrows, False otherwise.
        :return: None.
        """
        if self.app_name is None:
            return
        self.instance.setValue(self.hide_arrows_key, hide)

    @property
    def are_legend_hidden(self) -> bool:
        """
        Whether the schematic legend should be hidden.
        :return: True if the schematic legend is hidden, False otherwise.
        """
        return self.str_to_bool(
            self.instance.value(self.hide_legend_key, defaultValue=False)
        )

    def save_hide_legend(self, hide: bool) -> None:
        """
        Sets the display status of the schematic legend.
        :param hide: True to hide the legend, False otherwise.
        :return: None.
        """
        if self.app_name is None:
            return
        self.instance.setValue(self.hide_legend_key, hide)

    @property
    def python_paths(self) -> list[str]:
        """
        The folders (source folders or virtual environments) added to the Python
        search path when the model is run.
        :return: The list of paths.
        """
        value = self.instance.value(self.python_paths_key, defaultValue=[])
        if isinstance(value, str):
            value = [value]
        return [str(p) for p in value or []]

    def save_python_paths(self, paths: list[str]) -> None:
        """
        Saves the Python paths used to run the model.
        :param paths: The list of paths.
        :return: None.
        """
        if self.app_name is None:
            return
        self.instance.setValue(self.python_paths_key, list(paths))

    @property
    def solver(self) -> str:
        """
        The Pywr solver used to run the model, unless the model file sets one.
        :return: The solver name. Defaults to glpk-edge.
        """
        return str(
            self.instance.value(self.solver_key, defaultValue=self.default_solver)
        )

    @property
    def next_solver(self) -> str:
        """
        The solver used to run pywr-next models.
        :return: The solver name. Defaults to clp.
        """
        return str(
            self.instance.value(
                self.next_solver_key, defaultValue=self.default_next_solver
            )
        )

    def save_next_solver(self, name: str) -> None:
        """
        Saves the solver used to run pywr-next models.
        :param name: The solver name.
        :return: None.
        """
        if self.app_name is None:
            return
        self.instance.setValue(self.next_solver_key, name)

    def save_solver(self, name: str) -> None:
        """
        Saves the Pywr solver used to run the model.
        :param name: The solver name.
        :return: None.
        """
        if self.app_name is None:
            return
        self.instance.setValue(self.solver_key, name)

    @property
    def output_dir(self) -> str:
        """
        The folder where the run results are saved, as set by the user.
        :return: The folder. An empty string means the "outputs" folder next to the
        model file. A relative path is relative to the model folder.
        """
        return str(self.instance.value(self.output_dir_key, defaultValue=""))

    def save_output_dir(self, folder: str) -> None:
        """
        Saves the folder where the run results are saved.
        :param folder: The folder.
        :return: None.
        """
        if self.app_name is None:
            return
        self.instance.setValue(self.output_dir_key, folder)

    @property
    def run_scenarios(self) -> str:
        """
        The scenarios chosen for the runs of the model.
        :return: A JSON object with the chosen indexes of each scenario that is
        restricted. An empty string means every scenario.
        """
        return str(self.instance.value(self.run_scenarios_key, defaultValue=""))

    def save_run_scenarios(self, selection: dict) -> None:
        """
        Saves the scenarios chosen for the runs of the model.
        :param selection: The chosen indexes by scenario name. An empty dictionary
        means every scenario.
        :return: None.
        """
        if self.app_name is None:
            return
        if selection:
            self.instance.setValue(self.run_scenarios_key, json.dumps(selection))
        else:
            self.instance.remove(self.run_scenarios_key)

    @property
    def are_results_saved(self) -> bool:
        """
        Whether the recorder results are saved when a run ends.
        :return: True if the results are saved. Defaults to True.
        """
        return self.str_to_bool(
            self.instance.value(
                self.save_results_key, defaultValue=self.default_save_results
            )
        )

    def save_results_enabled(self, enabled: bool) -> None:
        """
        Sets whether the recorder results are saved when a run ends.
        :param enabled: True to save the results.
        :return: None.
        """
        if self.app_name is None:
            return
        self.instance.setValue(self.save_results_key, enabled)

    @property
    def python_modules(self) -> list[str]:
        """
        The modules imported before the model is loaded, so that the custom
        components they define are registered with Pywr.
        :return: The list of module names.
        """
        value = self.instance.value(self.python_modules_key, defaultValue=[])
        if isinstance(value, str):
            value = [value]
        return [str(m) for m in value or []]

    def save_python_modules(self, modules: list[str]) -> None:
        """
        Saves the modules imported before the model is loaded.
        :param modules: The list of module names.
        :return: None.
        """
        if self.app_name is None:
            return
        self.instance.setValue(self.python_modules_key, list(modules))

    @property
    def console_python(self) -> str:
        """
        The Python interpreter running the console kernel.
        :return: The path to the interpreter. Empty to use the editor's own Python.
        """
        return str(self.instance.value(self.console_python_key, defaultValue="") or "")

    def save_console_python(self, path: str) -> None:
        """
        Saves the Python interpreter running the console kernel.
        :param path: The path to the interpreter. Empty to use the editor's Python.
        :return: None.
        """
        if self.app_name is None:
            return
        self.instance.setValue(self.console_python_key, path.strip())

    @property
    def are_minimap_hidden(self) -> bool:
        """
        Whether the schematic minimap (overview) should be hidden.
        :return: True if the minimap is hidden, False otherwise. Defaults to False.
        """
        return self.str_to_bool(
            self.instance.value(self.hide_minimap_key, defaultValue=False)
        )

    def save_hide_minimap(self, hide: bool) -> None:
        """
        Sets the display status of the schematic minimap.
        :param hide: True to hide the minimap, False otherwise.
        :return: None.
        """
        if self.app_name is None:
            return
        self.instance.setValue(self.hide_minimap_key, hide)

    @property
    def is_geo_view_enabled(self) -> bool:
        """
        Whether the schematic should plot nodes using their geographic (lon/lat)
        position instead of their schematic position.
        :return: True if the geographic view is enabled, False otherwise.
        """
        return self.str_to_bool(
            self.instance.value(self.geo_view_key, defaultValue=False)
        )

    def save_geo_view(self, enabled: bool) -> None:
        """
        Sets whether the schematic should use the geographic view.
        :param enabled: True to enable the geographic view, False otherwise.
        :return: None.
        """
        if self.app_name is None:
            return
        self.instance.setValue(self.geo_view_key, enabled)

    @property
    def is_map_notice_shown(self) -> bool:
        """
        Whether the user was told that the map tiles are downloaded from the
        internet.
        :return: True if the notice was already shown, False otherwise.
        """
        return self.str_to_bool(
            self.instance.value(self.map_notice_key, defaultValue=False)
        )

    def save_map_notice_shown(self, shown: bool = True) -> None:
        """
        Stores whether the user was told that the map tiles are downloaded from the
        internet.
        :param shown: True if the notice was shown.
        :return: None.
        """
        if self.app_name is None:
            return
        self.instance.setValue(self.map_notice_key, shown)

    @property
    def hidden_node_types(self) -> list[str]:
        """
        Returns the list of node types currently hidden on the schematic.
        :return: The list of node type keys. Empty if none are hidden.
        """
        raw_value = self.instance.value(self.hidden_node_types_key, defaultValue="[]")
        try:
            node_types = json.loads(raw_value)
        except (TypeError, ValueError):
            return []
        if not isinstance(node_types, list):
            return []
        return node_types

    def save_hidden_node_types(self, node_types: list[str]) -> None:
        """
        Stores the list of node types currently hidden on the schematic.
        :param node_types: The list of node type keys to store.
        :return: None.
        """
        if self.app_name is None:
            return
        self.instance.setValue(self.hidden_node_types_key, json.dumps(node_types))

    @property
    def hidden_nodes(self) -> list[str]:
        """
        Returns the names of the individual nodes hidden on the schematic.
        :return: The list of node names. Empty if none are hidden.
        """
        raw_value = self.instance.value(self.hidden_nodes_key, defaultValue="[]")
        try:
            names = json.loads(raw_value)
        except (TypeError, ValueError):
            return []
        if not isinstance(names, list):
            return []
        return names

    def save_hidden_nodes(self, names: list[str]) -> None:
        """
        Stores the names of the individual nodes hidden on the schematic.
        :param names: The list of node names to store.
        :return: None.
        """
        if self.app_name is None:
            return
        self.instance.setValue(self.hidden_nodes_key, json.dumps(names))

    @property
    def zoom_level(self) -> float:
        """
        Returns the schematic zoom level.
        :return: None
        """
        return float(self.instance.value(self.zoom_level_key, defaultValue=1))

    def save_zoom_level(self, zoom_level: float) -> None:
        """
        Stores the schematic zoom level.
        :param zoom_level: The zoom level
        :return: None
        """
        if self.app_name is None:
            return
        self.instance.setValue(self.zoom_level_key, zoom_level)

    @property
    def schematic_center(self) -> QPointF:
        """
        Returns the schematic centre.
        :return: None
        """
        return self.instance.value(self.schematic_center_key)

    def save_schematic_center(self, position: list[QPointF] | list[QPointF]) -> None:
        """
        Stores the schematic zoom level.
        :param position: The schematic centre as list or tuple of QPointF.
        :return: None
        """
        if self.app_name is None:
            return
        self.instance.setValue(self.schematic_center_key, position)

    @property
    def is_zoom_reversed(self) -> bool:
        """
        Whether the scroll-wheel zoom direction is reversed.
        :return: True if the zoom direction is reversed, False otherwise.
        """
        return self.str_to_bool(
            self.instance.value(self.reverse_zoom_key, defaultValue=False)
        )

    def save_reverse_zoom(self, reverse: bool) -> None:
        """
        Sets whether the scroll-wheel zoom direction is reversed.
        :param reverse: True to reverse the zoom direction, False otherwise.
        :return: None.
        """
        if self.app_name is None:
            return
        self.instance.setValue(self.reverse_zoom_key, reverse)

    @property
    def legend_position(self) -> Literal["left", "right"]:
        """
        Returns the schematic legend's horizontal position.
        :return: "left" or "right". Defaults to "left".
        """
        position = self.instance.value(self.legend_position_key, defaultValue="left")
        return position if position in ("left", "right") else "left"

    def save_legend_position(self, position: Literal["left", "right"]) -> None:
        """
        Stores the schematic legend's horizontal position.
        :param position: "left" or "right".
        :return: None.
        """
        if self.app_name is None:
            return
        self.instance.setValue(self.legend_position_key, position)

    @property
    def grid_size(self) -> int:
        """
        Returns the schematic grid size.
        :return: The grid size, in pixels. Defaults to 25.
        """
        return int(self.instance.value(self.grid_size_key, defaultValue=25))

    def save_grid_size(self, size: int) -> None:
        """
        Stores the schematic grid size.
        :param size: The grid size, in pixels.
        :return: None.
        """
        if self.app_name is None:
            return
        self.instance.setValue(self.grid_size_key, size)

    @property
    def is_snap_to_grid_enabled(self) -> bool:
        """
        Whether nodes are snapped to the nearest grid point when moved on the
        schematic.
        :return: True if snap-to-grid is enabled, False otherwise.
        """
        return self.str_to_bool(
            self.instance.value(self.snap_to_grid_key, defaultValue=False)
        )

    def save_snap_to_grid(self, enable: bool) -> None:
        """
        Sets whether nodes are snapped to the nearest grid point when moved on the
        schematic.
        :param enable: True to enable snap-to-grid, False otherwise.
        :return: None.
        """
        if self.app_name is None:
            return
        self.instance.setValue(self.snap_to_grid_key, enable)

    @property
    def is_grid_shown(self) -> bool:
        """
        Whether the grid is drawn on the schematic background.
        :return: True if the grid is shown, False otherwise.
        """
        return self.str_to_bool(
            self.instance.value(self.show_grid_key, defaultValue=False)
        )

    def save_show_grid(self, show: bool) -> None:
        """
        Sets whether the grid is drawn on the schematic background.
        :param show: True to show the grid, False otherwise.
        :return: None.
        """
        if self.app_name is None:
            return
        self.instance.setValue(self.show_grid_key, show)

    def _get_recent_files_list(self) -> list[str]:
        """
        Returns the stored recent-file paths as a proper list. QSettings' INI
        backend serialises a single-item list the same way as a plain string,
        so a 1-entry list is read back as a bare str rather than a list of one
        - this normalises both that case and the unset (None) case.
        :return: The list of recent file paths (empty if none are stored).
        """
        recent_files = self.global_instance.value(self.recent_projects_key)
        if recent_files is None:
            return []
        if isinstance(recent_files, str):
            return [recent_files]
        return recent_files

    def get_recent_files(self) -> list[dict[str, str | ModelFileInfo]]:
        """
        Returns the list of recent open files.
        :return: The files as dictionary or an empty list if no file has been stored.
        """
        recent_files = self._get_recent_files_list()
        valid_files = []
        file_info = []

        if recent_files is not None:
            for json_file in recent_files:
                json_file = os.path.normpath(json_file)

                # remove non-existing files
                if not os.path.exists(json_file):
                    continue
                # collect file information
                # noinspection PyBroadException
                try:
                    with open(json_file, "r") as file:
                        content = json.load(file)
                        if "metadata" in content and "title" in content["metadata"]:
                            file_info.append(
                                {
                                    "file": json_file,
                                    "title": content["metadata"]["title"],
                                    "last_updated": ModelFileInfo(
                                        json_file
                                    ).last_modified_on,
                                    "last_updated_obj": datetime.strptime(
                                        ModelFileInfo(json_file).last_modified_on,
                                        "%d-%m-%Y %H:%M",
                                    ),
                                }
                            )
                            valid_files.append(json_file)
                except Exception:
                    pass

        # store only existing and non-duplicated files
        self.global_instance.setValue(self.recent_projects_key, list(set(valid_files)))

        return sorted(file_info, key=lambda d: d["last_updated_obj"], reverse=True)

    def save_recent_file(self, file: str) -> None:
        """
        Stores a new file in the recent file list.
        :return: None.
        """
        # this is not connected to any model file
        recent_files = self._get_recent_files_list()

        if file not in recent_files:
            recent_files.append(file)

        self.global_instance.setValue(self.recent_projects_key, recent_files)

    def clear_recent_files(self) -> None:
        """
        Clears the list of recent files.
        :return: None
        """
        self.global_instance.setValue(self.recent_projects_key, [])

    @staticmethod
    def str_to_bool(value: str) -> bool:
        """
        Converts a string to boolean. QSettings stores python boolean as lowercase
        strings.
        :param value: The value to convert.
        :return: The string as boolean.
        """
        return value.lower() == "true" if isinstance(value, str) else bool(value)
