from typing import TYPE_CHECKING

from pywr_editor.model import NodeConfig
from pywr_editor.model.undo import ModelUndoCommand, tracked
from pywr_editor.utils import Logging

from ..node import SchematicNode
from ..shapes.abstract_schematic_shape import AbstractSchematicShape

if TYPE_CHECKING:
    from pywr_editor.schematic import AbstractSchematicItem, Schematic


class MoveItemCommand(ModelUndoCommand):
    """
    Undo command used to undo/redo position change of schematic items (nodes, edges
    and shapes).
    """

    def __init__(
        self,
        schematic: "Schematic",
        selected_items: list["AbstractSchematicItem"],
    ):
        """
        Initialise the command.
        :param schematic: The Schematic instance.
        :param selected_items: The list of selected schematic item instances to move.
        :return: None
        """
        super().__init__()

        self.logger = Logging().logger(self.__class__.__name__)
        self.schematic = schematic
        self.model_config = schematic.model_config

        # list of nodes and shape configuration
        self.moved_item_configs = []
        for item in selected_items:
            if isinstance(item, SchematicNode):
                self.moved_item_configs.append(
                    self.model_config.nodes.config(item.name, as_dict=False)
                )
            elif isinstance(item, AbstractSchematicShape):
                self.moved_item_configs.append(self.model_config.shapes.find(item.id))
        # in the geographic view the nodes' geographic position is moved
        self.is_geo_view = schematic.editor_settings.is_geo_view_enabled
        self.prev_positions: list[tuple[float, float] | list[float] | None] = []
        self.updated_positions: list[tuple[float, float]] = []

        total_nodes = len(selected_items)
        suffix = "item" if total_nodes == 1 else "items"
        self.setText(f"moved {total_nodes} {suffix}")

    def set_node_position(self, name: str, position: list[float] | None) -> None:
        """
        Sets the position of a node: its geographic position in the geographic
        view, its schematic position otherwise.
        :param name: The node name.
        :param position: The position. None removes the geographic position.
        :return: None
        """
        if self.is_geo_view:
            self.model_config.nodes.set_geographic_position(
                node_name=name, position=position
            )
            self.schematic.node_footprints.update(name)
        else:
            self.model_config.nodes.set_position(node_name=name, position=position)

    @tracked
    def redo(self) -> None:
        """
        Saves the position of the moved nodes.
        :return: None
        """
        # items are moved for the first time
        if not self.updated_positions:
            # one change for all the items
            with self.model_config.batch():
                for config in self.moved_item_configs:
                    if isinstance(config, NodeConfig):
                        item = self.schematic.node_items[config.name]
                    else:
                        item = self.schematic.shape_items[config.id]

                    is_geo_node = self.is_geo_view and isinstance(config, NodeConfig)
                    self.prev_positions.append(
                        item.prev_geographic if is_geo_node else item.prev_position
                    )

                    # store the new positions of any selected nodes as long as the
                    # items were moved
                    item.save_position_if_moved()
                    self.updated_positions.append(
                        item.prev_geographic if is_geo_node else item.position
                    )
            self.logger.debug(f"Moved {len(self.moved_item_configs)} items")
        # redo position after undo
        else:
            with self.model_config.batch():
                for item_config, position in zip(
                    self.moved_item_configs, self.updated_positions
                ):
                    if isinstance(item_config, NodeConfig):
                        self.set_node_position(item_config.name, position)
                        self.logger.debug(
                            f"Moved node '{item_config.name}' back to {position}"
                        )
                    else:
                        self.model_config.shapes.set_position(
                            shape_id=item_config.id, position=position
                        )
                        self.logger.debug(
                            f"Moved shape '{item_config.id}' back to {position}"
                        )
            self.schematic.reload()

    @tracked
    def undo(self) -> None:
        """
        Restores the previous position.
        :return: None
        """
        with self.model_config.batch():
            for item_config, prev_position in zip(
                self.moved_item_configs, self.prev_positions
            ):
                if isinstance(item_config, NodeConfig):
                    self.set_node_position(item_config.name, prev_position)
                    self.logger.debug(
                        f"Restored position '{item_config.name}' to {prev_position}"
                    )
                else:
                    self.model_config.shapes.set_position(
                        shape_id=item_config.id, position=prev_position
                    )
                    self.logger.debug(
                        f"Restored position '{item_config.id}' to {prev_position}"
                    )

        self.schematic.reload()
