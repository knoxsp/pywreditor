import copy
import hashlib
import json
import os
from collections import Counter
from pathlib import Path

import pyproj
from pandas import period_range
from PySide6.QtCore import QObject, Signal

from pywr_editor.dialects import ModelDialect, detect_dialect, get_dialect
from pywr_editor.model import (
    Constants,
    Edges,
    GisLayers,
    Includes,
    ModelFileInfo,
    Nodes,
    Parameters,
    PywrNodesData,
    PywrParametersData,
    PywrRecordersData,
    Recorders,
    Scenarios,
    Shapes,
    Tables,
)
from pywr_editor.model.constants import UNCHANGED
from pywr_editor.model.node_config import valid_node_size
from pywr_editor.model.sidecar import (
    inline_editor_data,
    read_into_model,
    sidecar_path,
    split_model,
    write_sidecar,
)
from pywr_editor.style import Color


class ModelConfig(QObject):
    model_changed = Signal()
    """ Signal emitted when a change is applied to the model configuration """

    def __init__(
        self,
        json_file: str | None = None,
        new_dialect: str = "v1",
        network: str | None = None,
        template: dict | None = None,
    ):
        """
        Initialise the class.
        :param json_file: The path to the model file
        :param new_dialect: The dialect of a new model, when there is no model file
        ("v1" or "next"). The dialect of a model file is detected.
        :param network: The name of the network to show when the model has several
        networks (pywr-next). Default: the first one.
        :param template: The dictionary a new model (no model file) starts from, such
        as an example. Default: an empty model.
        """
        super().__init__()
        self.json_file = json_file
        self.new_dialect = new_dialect
        self.template = template
        self.network = network
        self.read_only = False
        """ A model that is shown but cannot be changed or saved """
        self.network_names: list[str] = []
        """ The networks of a multi-network model (see NextDialect.show_network) """
        self.read_only_note: str | None = None
        """ What a read-only model shows, for the user """

        # load the model
        self.json = dict()
        self.changed_ = False
        self.load_error = None
        self.load_adjustments: list[str] = []
        """ What was added or rewritten in memory when a pywr v1 model was opened, in
        words. Nothing is written to the file until the model is saved """
        self.sidecar_error: str | None = None
        """ The reason why the file with the editor data cannot be read """
        self.file_signature: tuple[int, int, str] | None = None
        """ The modification time, the size and the hash of the model file the last
        time it was loaded or saved by the editor. See file_changed_externally() """
        self.sidecar_save_error: str | None = None
        """ Why the file with the editor data could not be written by the last save,
        in which case the data is in the model file. None if there was no problem """
        self.load_model()
        # stop performing other tasks if the model cannot be loaded
        if not self.is_valid():
            return

        self.dialect.setup_model(self)

    def setup_v1_model(self) -> None:
        """
        Adds the missing sections, checks a pywr v1 model and adds its components.
        :return: None
        """
        # add missing keys and validate the model
        self.check_missing_keys()
        self.validate()
        # stop performing other tasks if the model cannot be loaded
        if not self.is_valid():
            return

        # pywr data
        self.pywr_parameter_data = PywrParametersData()
        self.pywr_recorder_data = PywrRecordersData()
        self.pywr_node_data = PywrNodesData()

        # loads the module components
        self.file = ModelFileInfo(self.json_file)
        self.nodes = Nodes(model=self)
        self.edges = Edges(model=self)
        self.parameters = Parameters(model=self)
        self.recorders = Recorders(model=self)
        self.tables = Tables(model=self)
        self.scenarios = Scenarios(model=self)
        self.includes = Includes(model=self)
        self.shapes = Shapes(model=self)
        self.gis_layers = GisLayers(model=self)

        # custom components cannot use same name as built-in parameters. Pywr always
        # prioritises its own
        self.validate_custom_components()

    def has_changed(self) -> None:
        """
        Flag that the model has changed.
        :return: None
        """
        self.changed_ = True
        self.model_changed.emit()

    def reset_change_flag(self) -> None:
        """
        Reset the change flag.
        :return: None
        """
        self.changed_ = False

    @property
    def metadata(self) -> dict | None:
        """
        Returns the metadata dictionary.
        :return: The metadata configuration
        """
        return self.json["metadata"]

    @property
    def title(self) -> str | None:
        """
        Returns the model title.
        :return: The model title.
        """
        return self.metadata["title"]

    @property
    def timestepper(self) -> dict | None:
        """
        Returns the section with the start and end dates and the time step
        ("timestepper" in pywr v1, "time" in pywr-next).
        :return: The time configuration
        """
        return self.json[self.dialect.time_key]

    @property
    def start_date(self) -> str | None:
        """
        Returns the timestepper start date.
        :return: The start date or None when not available.
        """
        if (
            "start" in self.timestepper
            and isinstance(self.timestepper["start"], str)
            and len(self.timestepper["start"].split("-")) == 3
        ):
            return self.timestepper["start"]
        return None

    @start_date.setter
    def start_date(self, date: str) -> None:
        """
        Updates the start date.
        :param date: The date as string.
        :return: None
        """
        self.timestepper["start"] = date
        self.has_changed()

    @property
    def end_date(self) -> str | None:
        """
        Returns the timestepper end date.
        :return: The end date as string or None when not available.
        """
        if (
            "end" in self.timestepper
            and isinstance(self.timestepper["end"], str)
            and len(self.timestepper["end"].split("-")) == 3
        ):
            return self.timestepper["end"]
        return None

    @end_date.setter
    def end_date(self, date: str) -> None:
        """
        Updates the end date.
        :param date: The date as string.
        :return: None
        """
        self.timestepper["end"] = date
        self.has_changed()

    @property
    def time_delta(self) -> int:
        """
        Returns the time step in days.
        :return: The timestep or 1 when not available.
        """
        days = self.dialect.timestep_days(self.timestepper)
        return 1 if days is None else days

    @time_delta.setter
    def time_delta(self, time_delta: int) -> None:
        """
        Updates the time step.
        :param time_delta: The new timestep as number of days.
        :return: None
        """
        self.dialect.set_timestep_days(self.timestepper, time_delta)
        self.has_changed()

    @property
    def number_of_steps(self) -> int | None:
        """
        Returns the number of time steps.
        :return: The time steps if the "timestepper" dictionary is properly configured.
        """
        range_vars = [self.start_date, self.end_date, self.time_delta]
        if all([v is not None for v in range_vars]):
            try:
                return len(
                    period_range(
                        self.start_date,
                        self.end_date,
                        freq=f"{self.time_delta}D",
                    )
                )
            except ValueError:
                return None
        return None

    @staticmethod
    def empty_model() -> dict:
        """
        Returns the configuration for an empty pywr v1 model.
        :return: The model configuration.
        """
        return get_dialect("v1").empty_model()

    def load_model(self) -> None:
        """
        Loads the model configuration as dictionary.
        :return: None.
        """
        self.dialect: ModelDialect = get_dialect(self.new_dialect)
        """ The dialect of the model (pywr v1 or pywr-next) """
        self.json = self.dialect.empty_model()

        if not self.json_file:
            if self.template is not None:
                self.json = copy.deepcopy(self.template)
            return

        # check file existence
        if os.path.exists(self.json_file) is False:
            self.load_error = f"The file '{self.json_file}' does not exist"
            return

        # check that the file is writable
        with open(self.json_file, "a") as fid:
            if not fid.writable():
                self.load_error = "You do not have write permissions to edit the model"
                return

        try:
            self.file_signature = self._file_signature()
            with open(self.json_file, "r") as file:
                self.json = json.load(file)
        except Exception as e:
            self.load_error = (
                "The JSON file contains the following syntax error and "
                + f"cannot be loaded:\n\n{type(e).__name__}: {e}\n\n"
                + "Please fix the error by manually editing the JSON file"
            )
            return

        self.dialect = detect_dialect(self.json)

        # the editor data is stored next to the model (see sidecar.py)
        if isinstance(self.json, dict):
            self.sidecar_error = read_into_model(self.json_file, self.json)

    def check_missing_keys(self) -> None:
        """
        Checks for missing keys in the dictionary.
        :return: None
        """
        self.load_adjustments = []
        added = []

        # check for missing keys with array as value
        for key in ["nodes", "edges", "includes", "scenarios"]:
            if key not in self.json:
                self.json[key] = []
                added.append(key)

        # check for missing keys with dictionary as value
        for key in [
            "parameters",
            "recorders",
            "timestepper",
            "metadata",
            "tables",
            Constants.EDITOR_CONFIG_KEY.value,
        ]:
            if key not in self.json:
                self.json[key] = {}
                self.has_changed()
                # the editor data is not part of the model for the user
                if key != Constants.EDITOR_CONFIG_KEY.value:
                    added.append(key)
        if added:
            self.load_adjustments.append(
                "Added the empty section"
                + ("s" if len(added) > 1 else "")
                + f" {', '.join(added)}"
            )

        if (
            Constants.SHAPES_KEY.value
            not in self.json[Constants.EDITOR_CONFIG_KEY.value]
        ):
            self.json[Constants.EDITOR_CONFIG_KEY.value][
                Constants.SHAPES_KEY.value
            ] = []
            self.has_changed()

        self.migrate_legacy_positions()

        # note: the "map" key is only added when a map setting is changed (see
        # writable_map_config), as practically every existing model file predates it

        # check that the metadata dictionary and its key/value pairs are defined
        default_metadata = {
            "minimum_version": "1.19.0",
            "title": "Untitled",
            "description": "Missing description",
        }
        defaulted = []
        for key, value in default_metadata.items():
            if key not in self.json["metadata"] or not isinstance(
                self.json["metadata"][key], str
            ):
                self.json["metadata"][key] = value
                defaulted.append(f'{key} to "{value}"')
        if defaulted:
            self.load_adjustments.append(
                f"Set the metadata {', '.join(defaulted)}, as the model has no "
                "valid value"
            )

        # a new model is built by the editor: there is no file to compare with
        if not self.json_file:
            self.load_adjustments = []

    def migrate_legacy_positions(self) -> None:
        """
        Moves the schematic position stored by previous versions of the editor in the
        "editor_position" key to the "schematic" key defined by the pywr
        specification. A legacy value replaces any existing "schematic" value, as it
        is the position displayed by the editor.
        :return: None
        """
        legacy_key = Constants.LEGACY_POSITION_KEY.value
        key = Constants.POSITION_KEY.value
        moved = 0
        removed = 0
        for node in self.json.get("nodes", []):
            position = node.get("position") if isinstance(node, dict) else None
            if not isinstance(position, dict) or legacy_key not in position:
                continue
            legacy_value = position.pop(legacy_key)
            if isinstance(legacy_value, (list, tuple)) and len(legacy_value) == 2:
                position[key] = legacy_value
                moved += 1
            else:
                # an invalid value is discarded, it is not a position that was moved
                removed += 1
            self.has_changed()
        if moved:
            self.load_adjustments.append(
                f"Moved the schematic position of {moved} node"
                f"{'s' if moved > 1 else ''} from the key {legacy_key} to {key}"
            )
        if removed:
            self.load_adjustments.append(
                f"Removed the invalid key {legacy_key} of {removed} node"
                f"{'s' if removed > 1 else ''}"
            )

    def is_valid(self) -> bool:
        """
        Checks if the model is valid.
        :return: True if the model is valid, False otherwise.
        """
        return self.load_error is None

    def validate(self) -> None:
        """
        Validates the model.
        :return: None
        """
        # additional explanation to append to the error messages below
        error_to_append = (
            "Please fix the error by manually editing the JSON file. This may "
            + "happen when you created or edited the model file outside of the editor"
        )

        # check the value type of the following keys
        value_types = {
            "metadata": dict,
            "parameters": dict,
            "timestepper": dict,
            "nodes": list,
            "edges": list,
            "includes": list,
            "scenarios": list,
        }
        for key, value_type in value_types.items():
            if not isinstance(self.json[key], value_type):
                self.load_error = (
                    f"The value for the '{key}' key must be a "
                    + f"{value_type.__name__}. {error_to_append}"
                )
                return

        # check that all nodes have the "name" and "type" keys and are strings
        for ni, node_config in enumerate(self.json["nodes"]):
            missing_key = None
            if "type" not in node_config or not isinstance(node_config["type"], str):
                missing_key = "type"
            elif "name" not in node_config or not isinstance(node_config["name"], str):
                missing_key = "name"
            if missing_key is not None:
                self.load_error = (
                    f"The node at position {ni} does not have a valid "
                    + f"'{missing_key}' key. {error_to_append}"
                )
                return

        # check the type, size of edges and that the node names exist
        all_node_names = [node["name"] for node in self.json["nodes"]]
        for ei, edge_config in enumerate(self.json["edges"]):
            # an edge must be a list of two elements at least (slots may be provided)
            if not isinstance(edge_config, list) or len(edge_config) < 2:
                self.load_error = (
                    f"The edge at position '{ei}' must be a list of at least two "
                    + f"items {error_to_append}"
                )
                return

            # node names must be strings
            if not all([isinstance(edge_name, str) for edge_name in edge_config[0:2]]):
                self.load_error = (
                    f"The edge at position '{ei}' must contain valid strings "
                    + f"{error_to_append}"
                )
                return

            # check that the edge nodes exist
            wrong_node_name = None
            if edge_config[0] not in all_node_names:
                wrong_node_name = edge_config[0]
            elif edge_config[1] not in all_node_names:
                wrong_node_name = edge_config[1]

            if wrong_node_name is not None:
                self.load_error = (
                    f"The node '{wrong_node_name}' for the edge at position "
                    + f"{ei} does not exist.  {error_to_append}"
                )
                return

        # check that node names are unique. pywr allows adding nodes with the same
        # name. However, when duplicated nodes  are connected to another node, the
        # last duplicated node is taken. Do not allow duplicated nodes as the name
        # uniquely identifies a node in pywr and the schematic.
        d = Counter(all_node_names)
        duplicated = [k for k, v in d.items() if v > 1]
        if len(duplicated) > 0:
            self.load_error = (
                "The following node names are duplicated: "
                + f"{', '.join(duplicated)}. Each node must have a unique name to "
                + f"be correctly identified. {error_to_append}"
            )
            return

        # check that all recorders and parameters have dictionaries and have the
        # "type" key
        for key in ["parameters", "recorders"]:
            if key in self.json.keys():
                for name, config in self.json["parameters"].items():
                    if not isinstance(config, dict) or len(config) == 0:
                        self.load_error = (
                            f"The {key[0:-1]} '{name}' must have a valid "
                            + f"dictionary as configuration. {error_to_append}"
                        )
                    elif "type" not in config.keys() or not isinstance(
                        config["type"], str
                    ):
                        self.load_error = (
                            f"The {key[0:-1]} '{name}' must have a valid 'type' "
                            + f"key. {error_to_append}"
                        )
                        return

    def validate_custom_components(self) -> None:
        """
        Validates custom parameters, recorders and nodes.
        :return: None
        """
        custom_param_dict = self.includes.get_custom_parameters()
        custom_parameter_keys = list(custom_param_dict.keys())
        if self.load_error is None and custom_param_dict:
            duplicated_keys = list(
                set(PywrParametersData().keys).intersection(custom_parameter_keys)
            )
            if duplicated_keys:
                class_names = [
                    custom_param_dict[key]["class"] for key in duplicated_keys
                ]
                self.load_error = (
                    "The following custom parameter classes use the same "
                    + f"name as a Pywr built-in class: {', '.join(class_names)}. "
                    + "Remove or rename the classes to avoid any conflicts and "
                    + "undesired model behaviours"
                )

    @property
    def has_changes(self) -> bool:
        """
        Return True if there are committed changes to the model configuration.
        :return: True if the model dictionary has changed. False otherwise.
        """
        return self.changed_

    def reload_file_info(self) -> None:
        """
        Updates the file information.
        :return: None
        """
        self.file = ModelFileInfo(self.json_file)

    @property
    def clean_json(self) -> dict:
        """
        Returns the model without the data of the editor. This is what is written in
        the model file, and what is run, validated and shown.
        :return: The model dictionary. Its nodes are copies, but the other values are
        shared with the model.
        """
        return split_model(self.json)[0]

    def _file_signature(self) -> tuple[int, int, str] | None:
        """
        Returns what identifies the content of the model file.
        :return: The modification time, the size and the hash of the content, or None
        if the file cannot be read.
        """
        if not self.json_file:
            return None
        try:
            stat = os.stat(self.json_file)
            with open(self.json_file, "rb") as file:
                digest = hashlib.sha256(file.read()).hexdigest()
        except OSError:
            return None
        return stat.st_mtime_ns, stat.st_size, digest

    def file_changed_externally(self) -> bool:
        """
        Checks whether the model file has been changed since the editor loaded or
        saved it, by another program. The content of the file is compared with itself
        and not with the model in memory, which is never identical to it (the file
        does not have the editor data and the editor adds the missing sections to the
        model). The file is read only when its modification time or size changed.
        :return: True if the file has a different content. False if it is the same,
        or if it cannot be read (e.g. a program is replacing it): it is checked again
        at the next call.
        """
        if not self.json_file or self.file_signature is None:
            return False
        try:
            stat = os.stat(self.json_file)
        except OSError:
            return False
        if self.file_signature[:2] == (stat.st_mtime_ns, stat.st_size):
            return False
        signature = self._file_signature()
        if signature is None:
            return False
        if signature[2] == self.file_signature[2]:
            # the file was touched without changing its content
            self.file_signature = signature
            return False
        return True

    @property
    def as_string(self) -> str | bool:
        """
        Saves the model as JSON string, without the data of the editor.
        :return: A string containing the model, or False if the model cannot be
        converted to a string.
        """
        # noinspection PyBroadException
        try:
            return json.dumps(self.clean_json, indent=2)
        except Exception:
            return False

    def save(self) -> bool | str:
        """
        Saves the model file, and the editor data in its sidecar file (see sidecar.py)
        :return: True if the file is successfully saved, the error message otherwise.
        """
        if self.read_only:
            # the model on the screen is a view of the file, which is not changed
            return "This model is read-only: it cannot be saved"
        model, editor_data = split_model(self.json)
        # the sidecar is written first. If it cannot be written (e.g. a read-only
        # folder), the model is still saved, with the editor data in it, as the
        # previous versions of the editor did: this is read back when the model is
        # loaded, and no data is lost
        self.sidecar_save_error = None
        try:
            write_sidecar(
                self.json_file,
                editor_data,
                # keep a copy of a file that could not be read, as it is replaced
                backup_existing=self.sidecar_error is not None,
            )
            self.sidecar_error = None
        except Exception as e:
            self.sidecar_save_error = (
                "The editor data (the shapes, node styles and map settings) cannot be "
                f"saved in {sidecar_path(self.json_file)} because:\n\n"
                f"{type(e).__name__}: {e}\n\n"
                "The model is saved, with the editor data inside the model file."
            )
            model = inline_editor_data(
                model, editor_data, sidecar_path(self.json_file).exists()
            )

        try:
            with open(self.json_file, "w") as outfile:
                json.dump(model, outfile, indent=2)
        except Exception as e:
            return f"The model cannot be saved because:\n\n{type(e).__name__}: {e}\n\n"

        self.reload_file_info()
        self.file_signature = self._file_signature()

        return True

    @property
    def editor_config(self) -> dict:
        """
        Returns the editor configuration dictionary.
        :return: None
        """
        return self.json[Constants.EDITOR_CONFIG_KEY.value]

    @property
    def schematic_size(self) -> list[float]:
        """
        Gets the size of the schematic.
        :return: The schematic size from the model config file. If not available or
        invalid, the default size is returned.
        """
        schematic_size_key = Constants.SCHEMATIC_SIZE_KEY.value
        default_schematic_size = Constants.DEFAULT_SCHEMATIC_SIZE.value
        if (
            schematic_size_key in self.editor_config
            and isinstance(self.editor_config[schematic_size_key], list)
            and len(self.editor_config[schematic_size_key]) == 2
        ):
            return self.editor_config[schematic_size_key]
        else:
            # store the schematic size if it is not set or wrong
            self.editor_config[Constants.SCHEMATIC_SIZE_KEY.value] = (
                default_schematic_size
            )
            return default_schematic_size

    def update_schematic_size(self, size: list[float]) -> None:
        """
        Sets the schematic size in the model config file.
        :param size: The width and height in pixel.
        :return: None
        """
        self.editor_config[Constants.SCHEMATIC_SIZE_KEY.value] = size
        self.has_changed()

    @property
    def map_config(self) -> dict:
        """
        Gets the map configuration dictionary (CRS, basemap visibility and GIS
        overlay layers) for reading. When the model does not have a map section, a
        detached dictionary with the defaults is returned, so that merely opening
        and saving a model does not add the section to its file. Use
        writable_map_config to change the settings.
        :return: The map configuration dictionary.
        """
        map_dict = self.editor_config.get(Constants.MAP_KEY.value)
        if not isinstance(map_dict, dict):
            return self._default_map_config()

        layers_key = Constants.GIS_LAYERS_KEY.value
        if not isinstance(map_dict.get(layers_key), list):
            # not stored: this is only a view with the defaults
            return {**map_dict, layers_key: []}
        return map_dict

    @property
    def writable_map_config(self) -> dict:
        """
        Gets the map configuration dictionary stored in the model, creating the
        section with the defaults and healing the invalid keys if needed. Use this
        before changing a map setting.
        :return: The map configuration dictionary.
        """
        map_key = Constants.MAP_KEY.value
        if not isinstance(self.editor_config.get(map_key), dict):
            self.editor_config[map_key] = self._default_map_config()
        map_dict = self.editor_config[map_key]
        if not isinstance(map_dict.get(Constants.GIS_LAYERS_KEY.value), list):
            map_dict[Constants.GIS_LAYERS_KEY.value] = []
        return map_dict

    @staticmethod
    def _default_map_config() -> dict:
        """
        Returns a new map configuration dictionary with the default values.
        :return: The dictionary.
        """
        return {
            "crs": Constants.DEFAULT_GEOGRAPHIC_CRS.value,
            "show_basemap": True,
            Constants.GIS_LAYERS_KEY.value: [],
        }

    @staticmethod
    def _is_valid_crs(crs: object) -> bool:
        """
        Checks that a value is a CRS definition pyproj can parse.
        :param crs: The value.
        :return: True if the CRS is valid.
        """
        if not isinstance(crs, str):
            return False
        try:
            pyproj.CRS.from_user_input(crs)
            return True
        except pyproj.exceptions.CRSError:
            return False

    def node_type_style(self, node_type: str | None) -> dict:
        """
        Gets the style stored for a node type. The nodes use it unless they have
        their own colour or size.
        :param node_type: The node type.
        :return: A dictionary with the "color" and "size" keys. The value is None
        when not set.
        """
        styles = self.editor_config.get(Constants.NODE_TYPES_KEY.value)
        style = styles.get(node_type) if isinstance(styles, dict) else None
        if not isinstance(style, dict):
            style = {}
        color = style.get("color")
        return {
            "color": (
                color if isinstance(color, str) and color in Color.colors else None
            ),
            "size": valid_node_size(style.get("size")),
        }

    def set_node_type_style(
        self,
        node_type: str,
        color: str | None | object = UNCHANGED,
        size: float | None | object = UNCHANGED,
    ) -> None:
        """
        Sets or removes the style of a node type.
        :param node_type: The node type.
        :param color: The colour name. None removes it, UNCHANGED keeps it.
        :param size: The scale factor. None removes it, UNCHANGED keeps it.
        :return: None
        """
        key = Constants.NODE_TYPES_KEY.value
        if not isinstance(self.editor_config.get(key), dict):
            self.editor_config[key] = {}
        styles = self.editor_config[key]
        style = dict(styles.get(node_type) or {})
        for name, value in (("color", color), ("size", size)):
            if value is UNCHANGED:
                continue
            if value is None:
                style.pop(name, None)
            else:
                style[name] = value
        if style:
            styles[node_type] = style
        else:
            styles.pop(node_type, None)
        if not styles:
            del self.editor_config[key]
        self.has_changed()

    @property
    def stored_geographic_crs(self) -> object | None:
        """
        Gets the CRS stored in the model, even if it is not valid. The CRS is read
        from the "crs" key of the model metadata. Models saved by older versions
        of the editor keep it in the map settings, which is used when the metadata
        does not have it.
        :return: The stored value, None if the model does not have one.
        """
        metadata = self.json.get("metadata")
        if isinstance(metadata, dict) and metadata.get("crs") is not None:
            return metadata["crs"]
        return self.map_config.get("crs")

    @property
    def geographic_crs(self) -> str:
        """
        Gets the CRS to use to interpret the nodes' "geographic" coordinates. The
        stored value is not changed when it is invalid.
        :return: The CRS from the model config file as an EPSG string (e.g.
        "EPSG:4326"). If not available or invalid, the default CRS is returned.
        """
        crs = self.stored_geographic_crs
        if self._is_valid_crs(crs):
            return crs
        return Constants.DEFAULT_GEOGRAPHIC_CRS.value

    @property
    def has_valid_geographic_crs(self) -> bool:
        """
        Whether the stored CRS is missing (the default applies) or valid.
        :return: False if the model stores an invalid CRS, True otherwise.
        """
        crs = self.stored_geographic_crs
        return crs is None or self._is_valid_crs(crs)

    def update_geographic_crs(self, crs: str) -> None:
        """
        Sets the CRS to use to interpret the nodes' "geographic" coordinates. This
        is stored in the "crs" key of the model metadata. A CRS stored by older
        versions in the map settings is removed.
        :param crs: The CRS as an EPSG string (e.g. "EPSG:4326").
        :return: None
        """
        if not isinstance(self.json.get("metadata"), dict):
            self.json["metadata"] = {}
        self.json["metadata"]["crs"] = crs
        map_dict = self.editor_config.get(Constants.MAP_KEY.value)
        if isinstance(map_dict, dict):
            map_dict.pop("crs", None)
        self.has_changed()

    def normalize_file_path(self, file: str | None) -> str | None:
        """
        If the path is relative, returns the absolute path from the model JSON file
        path. If the path is absolute, returns the same input.
        :param file: The file.
        :return: The file with the adjusted path.
        """
        if (
            file is not None
            and not os.path.isabs(file)
            and self.file.file_path is not None
        ):
            return os.path.normpath(os.path.join(self.file.file_path, file))
        return file

    def path_to_relative(
        self, path: str | Path, ignore_outside_model_path: bool = True
    ) -> str:
        """
        Converts the absolute path to a path relative to the model JSON file.
        :param path: The absolute path.
        :param ignore_outside_model_path: If the path is outside the model JSON
        path (i.e. it contains "..") the absolute path is returned. Default to True.
        :return: The relative path if the path is absolute and the JSON file has been
        saved.
        """
        if isinstance(path, Path):
            path = str(path)

        if path and os.path.isabs(path) and self.file.file_path:
            # on Windows relpath raise an exception if the two paths are on a
            # different drive
            try:
                rel_path = os.path.relpath(path, self.file.file_path)
                if not ignore_outside_model_path:
                    return rel_path
                elif ignore_outside_model_path and ".." not in rel_path:
                    return rel_path
                return path
            except ValueError:
                return path

        return path

    def does_file_exist(self, file: str) -> bool:
        """
        Checks if a file exists in the same folder of the model configuration. If the
        path is relative, the file is searched in the JSON file path.
        :param file: The file to search.
        :return: True if the file exists, False otherwise.
        """
        return os.path.exists(self.normalize_file_path(file))
