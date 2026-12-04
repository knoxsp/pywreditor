import html
import inspect
import math
from typing import TYPE_CHECKING, Literal, Sequence, Union

import PySide6
from PySide6 import QtGui
from PySide6.QtCore import (
    QLineF,
    QPoint,
    QPointF,
    QRect,
    QRectF,
    Qt,
    QUuid,
    Signal,
    Slot,
)
from PySide6.QtGui import QPainter, QPen
from PySide6.QtWidgets import (
    QApplication,
    QFileDialog,
    QFrame,
    QGraphicsItem,
    QGraphicsScene,
    QGraphicsView,
    QGridLayout,
    QLabel,
    QPushButton,
)

from pywr_editor.dialogs import InspectorTree
from pywr_editor.model import (
    BaseShape,
    Constants,
    EdgeRecord,
    LineArrowShape,
    ModelConfig,
    RectangleShape,
    TextShape,
)
from pywr_editor.model.constants import UNCHANGED
from pywr_editor.node_shapes import get_node_icon_classes
from pywr_editor.schematic import (
    AbstractSchematicItem,
    AbstractSchematicShape,
    AddNodeCommand,
    AddShapeCommand,
    ConnectNodeCommand,
    DeleteItemCommand,
    LayoutNodesCommand,
    MoveItemCommand,
    SchematicArrow,
    SchematicBBoxUtils,
    SchematicNode,
    SchematicRectangle,
    SchematicText,
    SetNodeStyleCommand,
    SetNodeTypeStyleCommand,
    get_scaling_factor,
    units_to_factor,
)
from pywr_editor.schematic.layout import (
    force_directed_layout,
    infer_positions,
    snap_to_grid,
)
from pywr_editor.style import Color, Theme, stylesheet_dict_to_str
from pywr_editor.toolbar import LibraryPanel
from pywr_editor.utils import Logging

from .canvas import SchematicCanvas
from .connecting_node_props import ConnectingNodeProps
from .edge import Edge, TempEdge
from .keyboard import SchematicKeyboardMixin
from .legend import NodeTypeGroup, SchematicLegend
from .map import (
    ATTRIBUTION,
    ATTRIBUTION_URL,
    MAX_ZOOM,
    FootprintItem,
    GeoTransform,
    GisOverlay,
    NodeFootprints,
    Projector,
    TileLayer,
    count_outside_area_of_use,
    europe_extent_merc,
    is_map_item,
    looks_like_degrees,
)
from .minimap import SchematicMinimap

if TYPE_CHECKING:
    from pywr_editor import MainWindow


class Schematic(SchematicKeyboardMixin, QGraphicsView):
    padding: int = 50
    """ canvas padding """
    pan_margin: int = 50_000
    """ extra space, on each side of the schematic bounds, that can be panned to -
    this is what makes the canvas feel unbounded rather than just large """
    max_view_size_delta: int = 50
    """ max step increment to use when resizing the schematic """
    schematic_move_event = Signal(QPointF)
    """ event emitted when schematic is moved """
    connect_node_event = Signal(SchematicNode)
    gis_layers_changed = Signal()
    """ Emitted when the GIS layers of the model were changed and drawn again """
    geo_view_changed = Signal(bool)
    """ Emitted after the schematic switched to (True) or from (False) the geographic
    view """
    """ event emitted when a node is being connected to another """
    min_zoom = get_scaling_factor("zoom-out", 3)
    """ min zoom factor"""
    max_listed_nodes = 3
    """ The maximum number of node names listed in the geographic view warnings """
    max_zoom = get_scaling_factor("zoom-in", 3)
    """ max zoom factor"""
    shape_class_map = {
        "TextShape": SchematicText,
        "RectangleShape": SchematicRectangle,
        "LineArrowShape": SchematicArrow,
    }
    """ map of model class to schematic class for shapes """

    def __init__(self, model_config: ModelConfig, app: "MainWindow"):
        """
        :param model_config: The instance representing the model dictionary.
        :param app: The application.
        :return: None
        """
        super().__init__(app)
        self.init = True
        self.model_config = model_config
        self.app = app
        self.editor_settings = self.app.editor_settings
        self.canvas_drag = False

        # state for pressing on an unselected node (see mousePressEvent) - this
        # pans the schematic instead of selecting/dragging the node straight away
        self._middle_pan_pos: QPoint | None = None
        self._node_press_target: Union["SchematicNode", None] = None
        self._node_press_last_pos: QPoint | None = None
        self._node_press_moved = False

        # initialises the schematic view
        schematic_size = model_config.schematic_size
        self.schematic_width = schematic_size[0]
        self.schematic_height = schematic_size[1]
        self.scaling_factor = self.editor_settings.zoom_level
        self.connecting_node_props = ConnectingNodeProps()
        self.init_keyboard()
        self.node_items: dict[str, SchematicNode] = {}
        self.shape_items: dict[
            str, SchematicText | SchematicRectangle | SchematicArrow
        ] = {}
        self.hidden_node_types: set[str] = set(self.editor_settings.hidden_node_types)
        self.hidden_nodes: set[str] = set(self.editor_settings.hidden_nodes)
        """ Names of the nodes individually hidden by the user """
        self.logger = Logging().logger(self.__class__.__name__)
        # lazily built (see geo_projector) - most models never use the geographic
        # view, so building the CRS transformer on every schematic load would be
        # wasted work
        self._geo_projector: Projector | None = None
        self._geo_transform: GeoTransform | None = None
        # view transform and centre to restore when leaving the geographic view
        self._schematic_view_state: tuple[QtGui.QTransform, QPointF] | None = None

        self.schematic_move_event.connect(self.on_schematic_move)
        self.connect_node_event.connect(self.on_connect_node_end)
        # every control of the geographic view follows this signal
        self.geo_view_changed.connect(self.sync_geo_view_action)
        self.node_classes = get_node_icon_classes()

        # behaviour
        # CacheBackground is not used: the background now always fills the whole
        # viewport (see add_scene_decorations), and caching it produced stale,
        # incorrectly-sized background pixmaps that left parts of the viewport
        # unpainted after the window was resized to its real initial geometry.
        # FullViewportUpdate is used instead of BoundingRectViewportUpdate for the
        # same reason: the latter only repaints the union of changed items'
        # bounding rects, which left the newly-exposed background unpainted (and
        # showing stale content) after the initial resize to the window's real
        # size, since that background-brush area is not itself a scene item.
        self.setViewportUpdateMode(QGraphicsView.ViewportUpdateMode.FullViewportUpdate)
        self.setResizeAnchor(QGraphicsView.ViewportAnchor.AnchorUnderMouse)
        # zoom anchoring is handled manually in scale_view(), because Qt's built-in
        # AnchorUnderMouse anchors around the real OS cursor position, which fights
        # with the scene-point compensation done there
        self.setTransformationAnchor(QGraphicsView.ViewportAnchor.NoAnchor)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setAcceptDrops(True)

        # appearance
        self.setRenderHints(
            QPainter.Antialiasing
            | QPainter.SmoothPixmapTransform
            | QPainter.TextAntialiasing
        )
        self.update_scene_size()
        self.setAlignment(Qt.AlignCenter)

        # draw the scene
        self.scene = QGraphicsScene(parent=self)
        # noinspection PyUnresolvedReferences
        self.scene.changed.connect(self.on_scene_change)
        # noinspection PyUnresolvedReferences
        self.scene.selectionChanged.connect(self.on_selection_changed)
        self.setScene(self.scene)
        self.setFrameShape(QFrame.Shape.NoFrame)

        # add the canvas
        self.canvas = None
        self.add_scene_decorations()

        # adjust the view
        self.scale(self.scaling_factor, self.scaling_factor)
        center = self.app.editor_settings.schematic_center
        if center is not None:
            self.centerOn(center)

        # overlay widgets (floating on top of the viewport, not scene items)
        self.overlay_layout = QGridLayout(self)
        self.overlay_layout.setContentsMargins(10, 10, 10, 10)

        self.abort_node_connection_button = None
        self.add_abort_node_connection_button()

        self.legend = SchematicLegend(self)
        self.overlay_layout.addWidget(self.legend, 0, 0, self.legend_alignment)

        self.minimap = SchematicMinimap(self)

        self.geo_view_banner = QLabel(self)
        self.geo_view_banner.setObjectName("geo-view-banner")
        self.geo_view_banner.setStyleSheet(
            stylesheet_dict_to_str(
                {
                    "#geo-view-banner": {
                        "background-color": f"rgba{str(Color('amber', 100).rgba(.9))}",
                        "border": f"1px solid {Color('amber', 300).hex}",
                        "border-radius": "4px",
                        "color": Color("amber", 900).hex,
                        "padding": "4px 10px",
                    },
                }
            )
        )
        self.geo_view_banner.setTextFormat(Qt.TextFormat.RichText)
        self.geo_view_banner.setOpenExternalLinks(False)
        self.geo_view_banner.linkActivated.connect(self.on_geo_banner_link)
        self.geo_view_banner.hide()
        self.overlay_layout.addWidget(
            self.geo_view_banner,
            0,
            0,
            Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop,
        )

        # the OSM basemap and its attribution, which must be visible with the tiles
        self.tile_layer = TileLayer(self)
        self.gis_overlay = GisOverlay(self)
        self.node_footprints = NodeFootprints(self)
        self.tile_layer.basemap_visible = bool(
            self.model_config.map_config.get("show_basemap", True)
        )
        self.attribution = QLabel(
            f'<a href="{ATTRIBUTION_URL}">{ATTRIBUTION}</a>', self
        )
        self.attribution.setObjectName("map-attribution")
        self.attribution.setOpenExternalLinks(True)
        self.attribution.setStyleSheet(
            stylesheet_dict_to_str(
                {
                    "#map-attribution": {
                        "background-color": f"rgba{str(Color('gray', 50).rgba(.8))}",
                        "color": Color("gray", 600).hex,
                        "font-size": "11px",
                        "padding": "1px 4px",
                    },
                }
            )
        )
        self.attribution.hide()
        # the attribution is on its own row at the bottom, so that it never
        # overlaps the legend
        self.overlay_layout.addWidget(
            self.attribution,
            1,
            0,
            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignBottom,
        )
        self.overlay_layout.setRowStretch(0, 1)
        self.overlay_layout.setRowStretch(1, 0)
        self.tile_layer.active_changed.connect(self.attribution.setVisible)
        self.tile_layer.active_changed.connect(self.minimap.reposition)
        self.tile_layer.active_changed.connect(self.show_map_notice)

    @Slot(bool)
    def show_map_notice(self, active: bool) -> None:
        """
        Tells the user, the first time the map is shown, that the tiles are
        downloaded from the internet, as this is the first network request the
        editor makes.
        :param active: Whether the map tiles are shown.
        :return: None
        """
        if not active or self.editor_settings.is_map_notice_shown:
            return
        self.editor_settings.save_map_notice_shown()
        self.app.statusBar().showMessage(
            "The map tiles are downloaded from OpenStreetMap and stored on this "
            "computer",
            15000,
        )

    def add_scene_decorations(self) -> None:
        """
        Adds the background to the scene. The canvas is unbounded: there is no
        visible border or frame marking the schematic bounds, only nodes, edges
        and shapes on a flat background that always fills the viewport (it is
        not a scene item, so it never visually grows or shrinks when zooming).
        :return: None
        """
        self.scene.setBackgroundBrush(Color("gray", 300).qcolor)
        # follow the theme
        Theme.on_change(self, lambda view: view.on_theme_change())
        # kept only for schematic.py's size tracking and run-mode dimming - it no
        # longer draws anything (see SchematicCanvas.paint)
        self.canvas = SchematicCanvas(
            width=self.schematic_width, height=self.schematic_height
        )
        self.scene.addItem(self.canvas)

    def on_theme_change(self) -> None:
        """
        Updates the scene when the theme changes. The background is set again and the
        items are repainted (and their cached rendering discarded). Colours set by the
        user in the model are not changed.
        :return: None
        """
        self.scene.setBackgroundBrush(Color("gray", 300).qcolor)
        for item in self.scene.items():
            if hasattr(item, "apply_theme"):
                item.apply_theme()
            item.update()
        self.scene.update()
        self.viewport().update()
        # the legend icons are pixmaps, so they must be rendered again
        self.legend.refresh()

    def drawBackground(self, painter: QPainter, rect: QRectF | QRect) -> None:
        """
        Paints the schematic background and, when enabled, a grid on top of it.
        :param painter: The painter instance.
        :param rect: The exposed area, in scene coordinates.
        :return: None
        """
        super().drawBackground(painter, rect)
        # every pan and zoom repaints the background: load the tiles for the
        # new area (this does not change the scene while it is painted)
        self.tile_layer.request_refresh()

        if not self.editor_settings.is_grid_shown:
            return

        grid_size = max(self.editor_settings.grid_size, 1)
        left = int(rect.left()) - (int(rect.left()) % grid_size)
        top = int(rect.top()) - (int(rect.top()) % grid_size)

        lines = []
        x = left
        while x < rect.right():
            lines.append(QLineF(x, rect.top(), x, rect.bottom()))
            x += grid_size
        y = top
        while y < rect.bottom():
            lines.append(QLineF(rect.left(), y, rect.right(), y))
            y += grid_size

        pen = QPen(Color("gray", 200).qcolor)
        pen.setCosmetic(True)
        painter.setPen(pen)
        painter.drawLines(lines)

    def draw(self) -> None:
        """
        Draw the schematic.
        :return: None
        """
        is_geo_view = self.editor_settings.is_geo_view_enabled
        # the nodes that cannot be placed on the map are drawn at a default
        # location, which is not saved unless the node is moved
        default_geo_nodes = 0
        geo_default_count = (
            sum(
                self.geo_point(node.geographic_position) is None
                for node in map(
                    self.model_config.nodes.node, self.model_config.nodes.get_all()
                )
            )
            if is_geo_view
            else 0
        )
        default_centre = self.geo_default_centre() if is_geo_view else None

        # draw the nodes
        for node_index, node_props in enumerate(self.model_config.nodes.get_all()):
            node_config = self.model_config.nodes.node(node_props)

            if is_geo_view:
                position = self.geo_to_scene(node_config.geographic_position)
                if position is None:
                    position = self.geo_default_position(
                        default_centre, default_geo_nodes, geo_default_count
                    )
                    default_geo_nodes += 1
                self.add_node(node_props=node_props, position_override=position)
                continue

            # position is not available: place the node where it is on the map, or in
            # the centre if it has no geographic position either. The position is
            # saved with the model like any other change
            if node_config.position is None:
                node_props = self.model_config.nodes.set_position(
                    node_index=node_index,
                    position=self.geo_to_scene(node_config.geographic_position)
                    or [self.schematic_width / 2, self.schematic_height / 2],
                )

            # draw the node
            self.add_node(node_props=node_props)

        self.update_geo_view_banner()

        # draw the edges
        for source_node_name, source_node_obj in self.node_items.items():
            target_nodes = self.model_config.edges.targets(source_node_name)
            if target_nodes is not None:
                # one edge is drawn between two nodes, also when the model has several
                # (that use different slots)
                for target_node_name in dict.fromkeys(target_nodes):
                    target_node_obj = self.node_items[target_node_name]
                    edge = Edge(
                        source=source_node_obj,
                        target=target_node_obj,
                        edge_color_name=self.model_config.edges.color(source_node_name),
                        hide_arrow=self.editor_settings.are_edge_arrows_hidden,
                    )
                    edge.setVisible(
                        source_node_obj.isVisible() and target_node_obj.isVisible()
                    )
                    self.scene.addItem(edge)

        # draw the shapes
        for shape_obj in self.model_config.shapes.get_all():
            self.add_shape(shape_obj)

        self.legend.refresh()
        self.minimap.refresh()
        self.tile_layer.refresh()
        self.gis_overlay.refresh()
        self.node_footprints.refresh()

        if self.init is True:
            self.init = False

    def reload(self) -> None:
        """
        Reloads the scene and schematic.
        :return: None
        """
        # the scene deletes its items: the tiles must be removed first
        self.tile_layer.clear()
        self.gis_overlay.clear()
        self.node_footprints.clear()
        self.scene.clear()
        self.add_scene_decorations()
        self.node_items = {}
        self.draw()

    def add_node(
        self,
        node_props: dict,
        position_override: Sequence[float] | None = None,
    ) -> SchematicNode:
        """
        Add a new graphical node to the schematic.
        :param node_props: The dictionary with the node properties.
        :param position_override: The [x, y] scene position to use instead of the
        node's stored schematic position. Used by the geographic view. Optional.
        :return: The graphical node instance.
        """
        node_obj = SchematicNode(
            node_props=node_props, view=self, position_override=position_override
        )
        if self.is_node_hidden(node_obj):
            node_obj.setVisible(False)
        self.scene.addItem(node_obj)
        self.node_items[node_obj.name] = node_obj

        return node_obj

    def delete_node(self, node_name: str) -> list[EdgeRecord]:
        """
        Deletes the provided node and its edges from the schematic and model
        configuration.
        :param node_name: The node name.
        :return: The list of model edges that were deleted.
        """
        # find the node shape on the schematic
        node_item = self.node_items[node_name]
        deleted_edges: list[EdgeRecord] = []

        # delete edges on the schematic when node is source node
        for c_node in node_item.connected_nodes["target_nodes"]:
            edge_item = c_node.delete_edge(node_name=node_item.name, edge_type="source")
            if edge_item:
                deleted_edges += self.delete_edge(edge_item)

        # delete edges on the schematic when node is target node
        for c_node in node_item.connected_nodes["source_nodes"]:
            edge_item = c_node.delete_edge(node_name=node_item.name, edge_type="target")
            if edge_item:
                deleted_edges += self.delete_edge(edge_item)

        # remove the graphic item in schematic and model config
        self.model_config.nodes.delete(node_name)
        del self.node_items[node_name]
        self.scene.removeItem(node_item)
        if node_name in self.hidden_nodes:
            self.hidden_nodes.discard(node_name)
            self.editor_settings.save_hidden_nodes(sorted(self.hidden_nodes))

        return deleted_edges

    def add_shape(self, shape_obj: BaseShape) -> None:
        """
        Add a shape to the schematic.
        :param shape_obj: The instance of the shape object.
        :return: None
        """
        shape = self.shape_class_map[shape_obj.__class__.__name__](
            shape_id=shape_obj.id, shape=shape_obj, view=self
        )
        self.shape_items[shape_obj.id] = shape
        self.scene.addItem(shape)

    def delete_shape(self, shape_id: str) -> None:
        """
        Delete the shape matching the provided ID.
        :param shape_id: The shape ID.
        :return: None.
        """
        if shape_id not in self.shape_items:
            return

        shape_item = self.shape_items[shape_id]
        # remove the graphic item in schematic and model config
        self.model_config.shapes.delete(shape_item.id)
        del self.shape_items[shape_id]
        self.scene.removeItem(shape_item)

    def delete_edge(self, edge_item: Edge) -> list[EdgeRecord]:
        """
        Deletes the edge from the schematic and model configuration. The schematic
        draws one edge for the nodes, however many edges (using different slots) the
        model has between them: all are deleted.
        :param edge_item: The schematic Edge instance.
        :return: The deleted model edges (nodes, slots and the rest of the edge).
        """
        self.scene.removeItem(edge_item)
        # delete edges from model config and return the deleted model edges
        edges = self.model_config.edges.find_records(
            edge_item.source.name, edge_item.target.name
        )
        self.model_config.edges.delete(edge_item.source.name, edge_item.target.name)
        return edges

    def add_abort_node_connection_button(self) -> None:
        """
        Adds the abort node connection button.
        :return: None
        """
        button = QPushButton(
            "Select the node to connect. Press ESC or click here to abort"
        )
        button.setObjectName("abort-button")
        Theme.bind(
            button,
            lambda w: stylesheet_dict_to_str(
                {
                    "#abort-button": {
                        "background": Color("blue", 100).hex,
                        "border": 0,
                        "color": Color("blue", 600).hex,
                        ":hover": {
                            "background": Color("blue", 200).hex,
                            "border": 0,
                            "color": Color("blue", 800).hex,
                        },
                    }
                }
            ),
        )
        # noinspection PyUnresolvedReferences
        button.clicked.connect(self.on_connect_node_end)

        self.overlay_layout.addWidget(
            button,
            0,
            0,
            Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop,
        )
        button.hide()
        self.abort_node_connection_button = button

    @property
    def geo_projector(self) -> Projector:
        """
        Returns the CRS projector used by the geographic view, building it the
        first time it is needed (see to_geo_px()).
        :return: The Projector instance.
        """
        if self._geo_projector is None:
            self._geo_projector = Projector(self.model_config.geographic_crs)
        return self._geo_projector

    @property
    def geo_transform(self) -> GeoTransform:
        """
        Returns the transform between Web Mercator coordinates and scene
        coordinates, fitted to the nodes with a geographic position (or to Europe
        when there are none). It is built the first time it is needed and rebuilt
        by rebuild_geo_projector().
        :return: The GeoTransform instance.
        """
        if self._geo_transform is None:
            merc_points = self.located_merc_points()
            if len(merc_points) == 0:
                merc_points = list(europe_extent_merc())
            self._geo_transform = GeoTransform.fit(
                merc_points, (self.schematic_width, self.schematic_height)
            )
        return self._geo_transform

    def geo_point(self, position: Sequence[float] | None) -> tuple[float, float] | None:
        """
        Projects a node's geographic position to Web Mercator.
        :param position: The [x, y] position in the model's geographic CRS.
        :return: The Web Mercator (x, y) coordinates in metres, or None if the
        position is missing or cannot be placed on the map.
        """
        if position is None:
            return None
        try:
            point = self.geo_projector.lonlat_to_merc(position[0], position[1])
        except Exception:
            return None
        return point if GeoTransform.is_finite(point) else None

    def located_merc_points(self) -> list[tuple[float, float]]:
        """
        Returns the Web Mercator coordinates of the nodes that have a geographic
        position that can be placed on the map.
        :return: The list of (x, y) coordinates.
        """
        points = []
        for node_props in self.model_config.nodes.get_all():
            node_config = self.model_config.nodes.node(node_props)
            point = self.geo_point(node_config.geographic_position)
            if point is not None:
                points.append(point)
        return points

    def geo_located_scene_points(self) -> list[tuple[float, float]]:
        """
        Returns the scene position of the nodes that have a geographic position that
        can be placed on the map.
        :return: The list of (x, y) scene coordinates.
        """
        points = []
        for node_props in self.model_config.nodes.get_all():
            node_config = self.model_config.nodes.node(node_props)
            point = self.geo_to_scene(node_config.geographic_position)
            if point is not None:
                points.append((point[0], point[1]))
        return points

    def geo_to_scene(self, position: Sequence[float] | None) -> list[float] | None:
        """
        Transforms a node's geographic position to scene coordinates.
        :param position: The [x, y] position in the model's geographic CRS.
        :return: The [x, y] scene coordinates, or None if the position is missing
        or cannot be placed on the map.
        """
        point = self.geo_point(position)
        if point is None:
            return None
        scene_x, scene_y = self.geo_transform.merc_to_scene(*point)
        return [round(scene_x, 4), round(scene_y, 4)]

    def to_geo_px(self, lonlat: Sequence[float]) -> list[float]:
        """
        Transforms a node's geographic coordinates to scene coordinates, via Web
        Mercator. The transform is fitted to the extent of the nodes (see
        GeoTransform), so one scene unit is not a fixed distance. The current view zoom
        (see scale_view()) provides the on-screen magnification.
        :param lonlat: The [longitude, latitude] pair, in the model's configured
        geographic CRS.
        :return: The transformed [x, y] scene coordinates. The centre of the
        schematic if the position cannot be placed on the map.
        """
        position = self.geo_to_scene(lonlat)
        if position is None:
            return [self.schematic_width / 2, self.schematic_height / 2]
        return position

    def from_geo_px(self, x: float, y: float) -> list[float] | None:
        """
        Transforms scene coordinates in the geographic view to a geographic position
        in the model's CRS. This is the inverse of geo_to_scene().
        :param x: The scene x coordinate.
        :param y: The scene y coordinate.
        :return: The [x, y] position in the model's geographic CRS, or None if the
        scene position is outside the map or cannot be converted.
        """
        merc = self.geo_transform.scene_to_merc(x, y)
        if not GeoTransform.is_finite(merc):
            return None
        try:
            position = self.geo_projector.merc_to_lonlat(*merc)
        except Exception:
            return None
        if not all(math.isfinite(v) for v in position):
            return None
        return [round(position[0], 6), round(position[1], 6)]

    def geo_default_centre(self) -> tuple[float, float]:
        """
        Returns the scene position where the nodes without a geographic position are
        placed: the centre of the nodes that have one (not of the visible area, which
        can be anywhere), or of the map if there are none.
        :return: The (x, y) scene coordinates.
        """
        return self.geo_transform.centre_scene

    @staticmethod
    def geo_default_position(
        centre: Sequence[float], index: int, total: int
    ) -> list[float]:
        """
        Returns the default scene position of a node without a geographic position.
        These nodes are laid on a grid around the centre, so they do not overlap.
        :param centre: The (x, y) scene coordinates of the centre of the grid.
        :param index: The index of the node among the nodes without a position.
        :param total: The number of nodes without a position.
        :return: The [x, y] scene position.
        """
        columns = max(math.ceil(math.sqrt(total)), 1)
        rows = math.ceil(total / columns)
        spacing = 80
        return [
            round(centre[0] + ((index % columns) - (columns - 1) / 2) * spacing, 4),
            round(centre[1] + ((index // columns) - (rows - 1) / 2) * spacing, 4),
        ]

    def rebuild_geo_projector(self) -> None:
        """
        Rebuilds the CRS projector and the scene transform used by the geographic
        view. Call this after the model's geographic CRS setting changes or before
        the view is drawn in the geographic coordinate system.
        :return: None
        """
        try:
            self._geo_projector = Projector(self.model_config.geographic_crs)
        except Exception:
            self._geo_projector = Projector(Constants.DEFAULT_GEOGRAPHIC_CRS.value)
        self._geo_transform = None

    def nodes_without_geo_position(self) -> list[str]:
        """
        Returns the names of the nodes that do not have a valid geographic position.
        These are placed at a default location in the geographic view.
        :return: The node names.
        """
        names = []
        for props in self.model_config.nodes.get_all():
            node = self.model_config.nodes.node(props)
            if self.geo_point(node.geographic_position) is None:
                names.append(node.name)
        return names

    def missing_position_message(self) -> str | None:
        """
        Returns the warning about the nodes without a geographic position. This names
        the nodes, up to a few, so they can be found.
        :return: The message or None if all the nodes have a position.
        """
        names = self.nodes_without_geo_position()
        if len(names) == 0:
            return None

        listed = ", ".join(f"'{name}'" for name in names[: self.max_listed_nodes])
        if len(names) > self.max_listed_nodes:
            listed += f" and {len(names) - self.max_listed_nodes} more"
        noun = "node has" if len(names) == 1 else "nodes have"
        return (
            f"{len(names)} {noun} no geographic position ({listed}) - drag "
            f"{'it' if len(names) == 1 else 'them'} into place"
        )

    @Slot(str)
    def on_geo_banner_link(self, link: str) -> None:
        """
        Handles a link in the geographic view banner.
        :param link: The link target.
        :return: None
        """
        if link == "missing-nodes":
            self.show_nodes_without_geo_position()

    def show_nodes_without_geo_position(self) -> None:
        """
        Selects the nodes without a geographic position and centres the view on them.
        :return: None
        """
        names = set(self.nodes_without_geo_position())
        items = [
            item
            for item in self.items()
            if isinstance(item, SchematicNode) and item.name in names
        ]
        if len(items) == 0:
            return

        self.scene.clearSelection()
        bounds = QRectF()
        for item in items:
            item.setSelected(True)
            bounds = bounds.united(item.sceneBoundingRect())
        self.centerOn(bounds.center())

    def geo_view_messages(self) -> list[str]:
        """
        Returns the warnings to show in the banner of the geographic view.
        :return: The list of messages. Empty if there is nothing to warn about.
        """
        if not self.editor_settings.is_geo_view_enabled:
            return []

        messages = []
        if not self.model_config.has_valid_geographic_crs:
            messages.append(
                f"The map CRS '{self.model_config.stored_geographic_crs}' is not "
                f"valid, {self.model_config.geographic_crs} is used instead"
            )

        missing = self.missing_position_message()
        if missing is not None:
            messages.append(missing)

        return messages + self.crs_warnings()

    def crs_warnings(self) -> list[str]:
        """
        Returns the warnings about the nodes' geographic positions not fitting the
        model's geographic CRS.
        :return: The list of messages. Empty if the positions look right.
        """
        positions = [
            node.geographic_position
            for node in map(
                self.model_config.nodes.node, self.model_config.nodes.get_all()
            )
            if node.geographic_position is not None
        ]
        crs = self.model_config.geographic_crs
        messages = []
        result = count_outside_area_of_use(crs, positions)
        if result is not None and result[0] > 0:
            messages.append(
                f"{result[0]} of {result[1]} nodes are outside the area where "
                f"{crs} is valid - check the CRS and the axis order"
            )
        if result is not None and result[0] == result[1] and result[1] > 0:
            # nothing fits the CRS: look for one that fits all the positions
            for candidate in ("EPSG:27700", "EPSG:4326", "EPSG:3857"):
                if candidate == crs:
                    continue
                candidate_result = count_outside_area_of_use(candidate, positions)
                if candidate_result is not None and candidate_result[0] == 0:
                    messages.append(f"The positions fit {candidate}: set it as the CRS")
                    break
        if looks_like_degrees(crs, positions):
            messages.append(
                "The positions look like longitudes and latitudes, but "
                f"{crs} uses metres - check the CRS"
            )
        return messages

    def update_geo_view_banner(self) -> None:
        """
        Shows the warnings of the geographic view in the banner, or hides it if
        there are none.
        :return: None
        """
        messages = self.geo_view_messages()
        if len(messages) == 0:
            self.geo_view_banner.hide()
            return

        missing = self.missing_position_message()
        lines = []
        for message in messages:
            line = html.escape(message)
            if message == missing:
                line += ' (<a href="missing-nodes">show</a>)'
            lines.append(line)
        self.geo_view_banner.setText("<br>".join(lines))
        self.geo_view_banner.show()

    @Slot()
    def increase_height(self) -> None:
        """
        Increases the schematic height.
        :return: None
        """
        self.schematic_height = self.schematic_height + self.max_view_size_delta
        self.update_size()

    @Slot()
    def decrease_height(self) -> None:
        """
        Decreases the schematic height. This only resizes the (purely cosmetic)
        bounds outline - the canvas is unbounded, so nodes may end up outside it.
        :return: None
        """
        self.schematic_height = max(
            self.max_view_size_delta,
            self.schematic_height - self.max_view_size_delta,
        )
        self.update_size()

    @Slot()
    def increase_width(self) -> None:
        """
        Increases the schematic width.
        :return: None
        """
        self.schematic_width = self.schematic_width + self.max_view_size_delta
        self.update_size()

    @Slot()
    def decrease_width(self) -> None:
        """
        Decreases the schematic width. This only resizes the (purely cosmetic)
        bounds outline - the canvas is unbounded, so nodes may end up outside it.
        :return: None
        """
        self.schematic_width = max(
            self.max_view_size_delta,
            self.schematic_width - self.max_view_size_delta,
        )
        self.update_size()

    def update_scene_size(self) -> None:
        """
        Updates the scene size. This is deliberately much larger than the
        schematic bounds (see pan_margin) so that panning never hits an edge in
        practice, even though the canvas is not literally infinite.
        :return: None
        """
        margin = self.padding + self.pan_margin
        self.setSceneRect(
            -margin,
            -margin,
            self.schematic_width + margin * 2,
            self.schematic_height + margin * 2,
        )

    def update_size(self) -> None:
        """
        Updates the schematic size.
        :return: None
        """
        self.update_scene_size()
        self.canvas.update_size(self.schematic_width, self.schematic_height)
        self.model_config.update_schematic_size(
            [self.schematic_width, self.schematic_height]
        )

    def minimise_size(self) -> None:
        """
        Shrinks the (purely cosmetic) bounds outline to tightly wrap the items on
        the schematic.
        :return: None
        """
        max_min_bbox = SchematicBBoxUtils(self.items()).min_max_bounding_box_coordinates
        self.schematic_width = max_min_bbox.max_x.value
        self.schematic_height = max_min_bbox.max_y.value

        self.update_size()

    def toggle_lock(self) -> None:
        """
        Locks the schematic so that any node cannot be moved.
        :return: None
        """
        for item in self.items():
            if isinstance(item, (SchematicNode, AbstractSchematicShape)):
                item.setFlag(
                    QGraphicsItem.ItemIsMovable,
                    # this is False when schematic is going to be locked
                    self.editor_settings.is_schematic_locked,
                )

        self.editor_settings.save_schematic_lock(
            not self.editor_settings.is_schematic_locked
        )

    def wheelEvent(self, event: PySide6.QtGui.QWheelEvent) -> None:
        """
        Handles zoom using the mouse wheel.
        :param event: The event being triggered.
        :return: None
        """
        units = event.angleDelta().y()
        if self.editor_settings.is_zoom_reversed:
            units = -units

        self.scale_view(
            units_to_factor(units),
            anchor=event.position().toPoint(),
        )
        event.accept()

    def reset_scale(self) -> None:
        """
        Resets the scale to 100%.
        :return: None
        """
        self.setTransform(QtGui.QTransform())

    @property
    def zoom_limits(self) -> tuple[float, float]:
        """
        Returns the minimum and maximum zoom of the view. The schematic limits are
        too narrow for a map, as the geographic view must go from the whole world
        to the most detailed tiles, so it uses the scales of these tile zoom levels.
        :return: The (minimum, maximum) view scale.
        """
        if not self.editor_settings.is_geo_view_enabled:
            return self.min_zoom, self.max_zoom

        transform = self.geo_transform
        return (
            min(self.min_zoom, transform.scale_for_zoom(0)),
            max(self.max_zoom, transform.scale_for_zoom(MAX_ZOOM)),
        )

    def scale_view(self, f: float, anchor: QPoint | None = None) -> None:
        """
        Scales the view and handles the zoom buttons status.
        :param f: The scaling factor.
        :param anchor: The viewport position (e.g. the mouse cursor) to keep
            fixed on screen while zooming. When not provided, the viewport
            centre is used. This is needed because AnchorUnderMouse is
            overridden by Qt whenever the scene content fits the viewport on
            an axis (scrollbars are always off here and the view is centre
            aligned), so the zoom anchor is restored manually.
        :return: None
        """
        new_scale = self.transform().scale(f, f).mapRect(QRectF(0, 0, 1, 1)).width()
        self.scaling_factor = round(new_scale, 4)

        # the limits are checked on the unrounded scale, as the geographic view
        # can be zoomed out to scales smaller than the rounding precision
        min_zoom, max_zoom = self.zoom_limits
        if self.scaling_factor is not None:
            # zoom out button
            if new_scale <= min_zoom:
                self.app.app_actions.get("zoom-out").setDisabled(True)
            else:
                self.app.app_actions.get("zoom-out").setDisabled(False)
            # block scaling
            if new_scale < min_zoom:
                return

            if new_scale >= max_zoom:
                # zoom in button
                self.app.app_actions.get("zoom-in").setDisabled(True)
            else:
                self.app.app_actions.get("zoom-in").setDisabled(False)
            # block scaling
            if new_scale > max_zoom:
                return

            # zoom 100% button
            if self.scaling_factor == 1:
                self.app.app_actions.get("zoom-100").setDisabled(True)
            else:
                self.app.app_actions.get("zoom-100").setDisabled(False)

        self.app.editor_settings.save_zoom_level(self.scaling_factor)

        if anchor is None:
            anchor = self.viewport().rect().center()
        old_scene_pos = self.mapToScene(anchor)
        self.scale(f, f)
        new_scene_pos = self.mapToScene(anchor)
        delta = new_scene_pos - old_scene_pos
        self.translate(delta.x(), delta.y())
        self.tile_layer.request_refresh()

    @Slot(QPointF)
    def on_schematic_move(self, position: QPointF) -> None:
        """
        Slot called when the schematic is moved (by dragging it or when the toolbar
        button is clicked).
        :param position: The new position.
        :return: None
        """
        self.app.editor_settings.save_schematic_center(position)

    @Slot()
    def center_view_on(self, position: QPointF | None = None) -> None:
        """
        Centers the view on the provided position. If this is None, the schematic is
        centered on the nodes and shapes (or on the scene centre if there are none),
        as the scene is much larger than the content.
        :param position: The position to center the schematic on. Optional.
        :return: None
        """
        if not position:  # can be also False when triggered from QAction
            bbox = SchematicBBoxUtils(self.items()).min_max_bounding_box_coordinates
            if bbox.min_x.value is None:
                position = self.scene.sceneRect().center()
            else:
                position = QPointF(
                    (bbox.min_x.value + bbox.max_x.value) / 2,
                    (bbox.min_y.value + bbox.max_y.value) / 2,
                )
        self.centerOn(position)
        # noinspection PyUnresolvedReferences
        self.schematic_move_event.emit(position)

    @Slot()
    def infer_geographic_positions(self) -> None:
        """
        Estimates the geographic position of the nodes that do not have one from the
        position of the connected nodes (see infer_positions()) and saves it. The
        nodes that already have a position are not changed. The change can be
        undone.
        :return: None
        """
        if not self.editor_settings.is_geo_view_enabled:
            self.app.statusBar().showMessage(
                "Switch to the geographic view to estimate the node positions", 5000
            )
            return
        if getattr(self.app, "editing_locked", False):
            return

        names, known = [], {}
        for node_props in self.model_config.nodes.get_all():
            name = self.model_config.nodes.node(node_props).name
            names.append(name)
            point = self.geo_point(
                self.model_config.nodes.node(node_props).geographic_position
            )
            if point is not None:
                known[name] = point
        missing = [name for name in names if name not in known]
        if len(missing) == 0:
            self.app.statusBar().showMessage("All the nodes have a position", 5000)
            return

        xs = [p[0] for p in known.values()] or [0.0]
        ys = [p[1] for p in known.values()] or [0.0]
        extent = max(max(xs) - min(xs), max(ys) - min(ys))
        edges = [(e.source, e.target) for e in self.model_config.edges.records()]
        inferred = infer_positions(known, names, edges, spread=extent / 150)
        if len(inferred) == 0:
            self.app.statusBar().showMessage(
                "No node without a position is connected to a node with one", 8000
            )
            return

        positions = {}
        for name, (x, y) in inferred.items():
            lon_lat = self.geo_projector.merc_to_lonlat(x, y)
            positions[name] = [round(lon_lat[0], 6), round(lon_lat[1], 6)]
        self.app.undo_stack.push(LayoutNodesCommand(self, positions, geographic=True))
        unplaced = len(missing) - len(positions)
        self.app.statusBar().showMessage(
            f"Estimated the position of {len(positions)} nodes"
            + (f"; {unplaced} are not connected to a located node" if unplaced else ""),
            8000,
        )

    @Slot()
    def auto_layout(self) -> None:
        """
        Spreads the nodes with a force-directed layout, which pushes all the nodes
        apart while keeping the connected ones close. The schematic positions are
        changed (the geographic positions are not) and the change can be undone. When
        snap-to-grid is enabled, the nodes are put on distinct grid points.
        :return: None
        """
        if self.editor_settings.is_geo_view_enabled:
            self.app.statusBar().showMessage(
                "Switch to the schematic view to lay out the nodes", 5000
            )
            return
        if getattr(self.app, "editing_locked", False):
            return

        names = [item.name for item in self.node_items.values()]
        initial = {
            name: (item.pos().x(), item.pos().y())
            for name, item in self.node_items.items()
        }
        edges = [(e.source, e.target) for e in self.model_config.edges.records()]
        snap = self.editor_settings.is_snap_to_grid_enabled
        grid_size = max(self.editor_settings.grid_size, 1)
        # keep the nodes a few cells apart so that snapping does not crowd them
        spacing = max(90.0, 3.0 * grid_size) if snap else 90.0
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            positions = force_directed_layout(names, edges, initial, spacing=spacing)
            if snap:
                positions = snap_to_grid(positions, grid_size)
        finally:
            QApplication.restoreOverrideCursor()
        self.app.undo_stack.push(LayoutNodesCommand(self, positions))

    @Slot()
    def fit_view(self) -> None:
        """
        Fits the view to the schematic items. The scene rect itself is not used,
        as it is deliberately much larger than the content (see pan_margin) to
        give the canvas unbounded panning.
        :return: None
        """
        bbox = SchematicBBoxUtils(self.items()).min_max_bounding_box_coordinates
        if bbox.min_x.value is None:
            return
        self.fitInView(
            QRectF(
                bbox.min_x.value,
                bbox.min_y.value,
                bbox.max_x.value - bbox.min_x.value,
                bbox.max_y.value - bbox.min_y.value,
            ),
            Qt.KeepAspectRatio,
        )

    def select_node_by_name(self, node_name: str) -> None:
        """
        Marks a node as selected by identifying the node with its name.
        :param node_name: The node name
        :return: None
        """
        for node in self.items():
            if isinstance(node, SchematicNode) and node.name == node_name:
                node.setSelected(True)
                break

    @Slot()
    def toggle_labels(self) -> None:
        """
        Shows or hides the node labels on the schematic.
        :return: None
        """
        for node in self.items():
            if isinstance(node, SchematicNode):
                node.label.toggle_label()

        self.editor_settings.save_hide_labels(
            not self.editor_settings.are_labels_hidden
        )

    @Slot()
    def toggle_arrows(self) -> None:
        """
        Shows or hides the edge arrows on the schematic.
        :return: None
        """
        for item in self.items():
            if isinstance(item, Edge):
                item.toggle_arrow()

        self.editor_settings.save_hide_arrows(
            not self.editor_settings.are_edge_arrows_hidden
        )

    def set_minimap_visible(self, visible: bool) -> None:
        """
        Shows or hides the minimap and persists the choice.
        :param visible: True to show the minimap, False to hide it.
        :return: None
        """
        self.editor_settings.save_hide_minimap(not visible)
        self.minimap.refresh()

    def resizeEvent(self, event) -> None:
        """
        Keeps the minimap in the bottom-right corner of the view.
        :param event: The resize event.
        :return: None
        """
        super().resizeEvent(event)
        if hasattr(self, "minimap"):
            self.minimap.reposition()

    @Slot()
    def toggle_legend(self) -> None:
        """
        Shows or hides the schematic legend.
        :return: None
        """
        self.legend.toggle()

    @Slot()
    def toggle_coordinate_system(self) -> None:
        """
        Switches the schematic between the schematic and the geographic
        coordinate system.
        :return: None
        """
        self.set_geo_view(not self.editor_settings.is_geo_view_enabled)

    def set_geo_view(self, enable: bool) -> None:
        """
        Switches the schematic to the geographic or the schematic coordinate system,
        and persists the choice once the schematic is drawn. Not undoable - this is
        a display preference, like the legend/grid/label toggles. If the geographic
        view cannot be drawn, the schematic view is kept.
        :param enable: True to enable the geographic view, False for the schematic.
        :return: None
        """
        was_enabled = self.editor_settings.is_geo_view_enabled
        if enable == was_enabled:
            # keep the controls in line when they were changed by the user
            self.sync_geo_view_action()
            return
        if getattr(self.app, "is_model_running", False):
            # redrawing the schematic would remove the run mode (locked nodes and
            # the tooltips with the results)
            self.sync_geo_view_action()
            return

        if enable:
            # the geographic view is fitted to the nodes, which changes the zoom and
            # the centre of the view. Remember them to restore the schematic view
            self._schematic_view_state = (
                QtGui.QTransform(self.transform()),
                self.mapToScene(self.viewport().rect().center()),
            )
        # the drawing reads the setting
        self.editor_settings.save_geo_view(enable)
        try:
            if enable:
                self.rebuild_geo_projector()
                # the nodes without a position are placed at the centre of the view
                self.centerOn(*self.geo_transform.centre_scene)
            self.reload()
        except Exception as error:
            self.logger.exception("Cannot switch the coordinate system")
            self.editor_settings.save_geo_view(was_enabled)
            self._schematic_view_state = None
            self._geo_transform = None
            self.reload()
            self.sync_geo_view_action()
            self.app.statusBar().showMessage(
                f"Cannot draw the geographic view: {error}", 10000
            )
            return

        if enable:
            self.fit_geo_view()
        elif self._schematic_view_state is not None:
            transform, centre = self._schematic_view_state
            self.setTransform(transform)
            self.centerOn(centre)
            self.scaling_factor = round(self.transform().m11(), 4)
            self.editor_settings.save_zoom_level(self.scaling_factor)
            self._schematic_view_state = None
        self.geo_view_changed.emit(enable)

    def sync_geo_view_action(self) -> None:
        """
        Updates the checked state of the toolbar action with the current setting.
        Changing the state does not trigger the action.
        :return: None
        """
        action = self.app.app_actions.get("toggle-geo-view")
        if action is not None:
            action.setChecked(self.editor_settings.is_geo_view_enabled)

    def draw_safely(self) -> None:
        """
        Draws the schematic when the model is opened. If the geographic view, which
        is restored from the previous session, cannot be drawn, the schematic view
        is used so that the model can always be opened.
        :return: None
        """
        try:
            self.draw()
        except Exception:
            if not self.editor_settings.is_geo_view_enabled:
                raise
            self.logger.exception("Cannot draw the geographic view")
            self.editor_settings.save_geo_view(False)
            self.sync_geo_view_action()
            self.reload()

    def fit_geo_view(self) -> None:
        """
        Fits the geographic view to the nodes or, when no node has a geographic
        position, to Europe.
        :return: None
        """
        located = self.geo_located_scene_points()
        if len(located) > 0:
            # the nodes without a position (and the edges to them) are not used, as
            # they can be far from the located ones
            xs, ys = zip(*located)
            self.fitInView(
                QRectF(min(xs), min(ys), max(xs) - min(xs), max(ys) - min(ys)).adjusted(
                    -40, -40, 40, 40
                ),
                Qt.KeepAspectRatio,
            )
            return

        south_west, north_east = europe_extent_merc()
        x1, y2 = self.geo_transform.merc_to_scene(*south_west)
        x2, y1 = self.geo_transform.merc_to_scene(*north_east)
        self.fitInView(QRectF(x1, y1, x2 - x1, y2 - y1), Qt.KeepAspectRatio)

    @property
    def legend_alignment(self) -> Qt.AlignmentFlag:
        """
        Returns the overlay alignment to use for the legend widget, based on the
        configured horizontal position.
        :return: The alignment flags.
        """
        horizontal = (
            Qt.AlignmentFlag.AlignRight
            if self.editor_settings.legend_position == "right"
            else Qt.AlignmentFlag.AlignLeft
        )
        return horizontal | Qt.AlignmentFlag.AlignBottom

    def set_legend_position(self, position: Literal["left", "right"]) -> None:
        """
        Moves the legend to the left or right side of the schematic and persists
        the choice.
        :param position: "left" or "right".
        :return: None
        """
        self.editor_settings.save_legend_position(position)
        self.overlay_layout.setAlignment(self.legend, self.legend_alignment)
        self.minimap.reposition()

    def refresh_gis_layers(self) -> None:
        """
        Draws the GIS layers of the model again, e.g. after the layers were added,
        removed or changed. The layers are only shown in the geographic view.
        :return: None
        """
        self.gis_overlay.refresh()
        self.gis_layers_changed.emit()

    def on_geographic_crs_changed(self) -> None:
        """
        Draws the schematic again after the model's geographic CRS was changed, as
        the positions of the nodes on the map change. The view is fitted to the
        nodes again. Nothing is drawn in the schematic view.
        :return: None
        """
        self.rebuild_geo_projector()
        if not self.editor_settings.is_geo_view_enabled:
            return

        self.reload()
        self.fit_geo_view()

    def set_basemap_visible(self, visible: bool) -> None:
        """
        Shows or hides the OSM basemap and its attribution, without reloading the
        schematic. The tiles are only displayed in the geographic view.
        :param visible: True to show the basemap, False to hide it.
        :return: None
        """
        # whether a model has a basemap is saved with the model
        self.model_config.writable_map_config["show_basemap"] = visible
        self.model_config.has_changed()
        self.tile_layer.set_basemap_visible(visible)

    def set_grid_visible(self, visible: bool) -> None:
        """
        Shows or hides the schematic grid and persists the choice.
        :param visible: True to show the grid, False to hide it.
        :return: None
        """
        self.editor_settings.save_show_grid(visible)
        self.viewport().update()

    def set_grid_size(self, size: int) -> None:
        """
        Sets the schematic grid size and persists the choice.
        :param size: The grid size, in pixels.
        :return: None
        """
        self.editor_settings.save_grid_size(size)
        if self.editor_settings.is_grid_shown:
            self.viewport().update()

    def node_type_groups(self) -> list[NodeTypeGroup]:
        """
        Groups the nodes currently on the schematic by their pywr type, for use by
        the legend.
        :return: A list of node type groups, sorted alphabetically by label.
        """
        groups: dict[str, NodeTypeGroup] = {}
        for node in self.node_items.values():
            node_type = node.model_node.type
            if node_type is None:
                continue

            if node_type not in groups:
                label = node.model_node.humanised_type
                # the generic "Custom" group name is not specific enough to tell
                # different custom node types apart in the legend
                if label == node.model_node.custom_node_group_name:
                    label = node_type.title()

                groups[node_type] = NodeTypeGroup(
                    type=node_type,
                    label=label,
                    pixmap=SchematicLegend.pixmap_for_node_type(node.model_node),
                    count=0,
                    hidden=node_type in self.hidden_node_types,
                )
            groups[node_type]["count"] += 1

        return sorted(groups.values(), key=lambda group: group["label"].lower())

    def set_node_type_hidden(self, node_type: str, hidden: bool) -> None:
        """
        Shows or hides all the nodes of the provided type on the schematic. Edges
        are also hidden when either of the nodes they connect is hidden.
        :param node_type: The node type to show or hide.
        :param hidden: True to hide the nodes of this type, False to show them.
        :return: None
        """
        if hidden:
            self.hidden_node_types.add(node_type)
        else:
            self.hidden_node_types.discard(node_type)

        for node in self.node_items.values():
            if node.model_node.type == node_type:
                node.setVisible(not self.is_node_hidden(node))

        self.refresh_edge_visibility()
        self.node_footprints.sync_visibility()

        self.editor_settings.save_hidden_node_types(list(self.hidden_node_types))

    def is_node_hidden(self, node: SchematicNode) -> bool:
        """
        Checks whether a node is hidden, either individually or through its type.
        :param node: The schematic node.
        :return: True if the node must not be shown.
        """
        return (
            node.name in self.hidden_nodes
            or node.model_node.type in self.hidden_node_types
        )

    def set_node_hidden(self, node_name: str, hidden: bool) -> None:
        """
        Hides or shows a single node on the schematic. The setting is stored.
        :param node_name: The node name.
        :param hidden: True to hide the node, False to show it.
        :return: None
        """
        self.set_nodes_hidden([node_name], hidden)

    def set_nodes_hidden(self, node_names: list[str], hidden: bool) -> None:
        """
        Hides or shows several nodes on the schematic. The setting is stored.
        :param node_names: The node names.
        :param hidden: True to hide the nodes, False to show them.
        :return: None
        """
        for node_name in node_names:
            if hidden:
                self.hidden_nodes.add(node_name)
            else:
                self.hidden_nodes.discard(node_name)

            node = self.node_items.get(node_name)
            if node is not None:
                if hidden:
                    node.setSelected(False)
                node.setVisible(not self.is_node_hidden(node))

        self.refresh_edge_visibility()
        self.node_footprints.sync_visibility()
        self.minimap.refresh()
        self.editor_settings.save_hidden_nodes(sorted(self.hidden_nodes))

    def set_nodes_style(
        self,
        node_names: list[str],
        color: str | None | object = UNCHANGED,
        size: float | None | object = UNCHANGED,
    ) -> None:
        """
        Sets the colour and size of one or more nodes. This overrides the style of
        the node type. The change can be undone.
        :param node_names: The node names.
        :param color: The colour name. None removes the colour, UNCHANGED keeps it.
        :param size: The size factor. None removes the size, UNCHANGED keeps it.
        :return: None
        """
        if len(node_names) == 0:
            return
        self.app.undo_stack.push(SetNodeStyleCommand(self, node_names, color, size))

    def show_node_style_dialog(self, node_names: list[str]) -> None:
        """
        Opens the modal to change the colour and size of the nodes. This overrides
        the style of their node type.
        :param node_names: The node names.
        :return: None
        """
        from pywr_editor.dialogs.node_style_dialog import NodeStyleDialog

        first = self.node_items[node_names[0]]
        single = len(node_names) == 1
        dialog = NodeStyleDialog(
            title="Node colour and size",
            description=(
                f'Style of "{node_names[0]}". Overrides the style of its node type.'
                if single
                else f"Style of {len(node_names)} nodes. Overrides the style of "
                "their node type."
            ),
            default_label="Use node type style",
            color=first.model_node.node_color if single else None,
            size=first.model_node.node_size if single else None,
            parent=self.app,
        )
        if dialog.exec():
            self.set_nodes_style(node_names, color=dialog.color, size=dialog.size)

    def show_node_type_style_dialog(self, node_type: str, label: str) -> None:
        """
        Opens the modal to change the colour and size of a node type.
        :param node_type: The node type.
        :param label: The name of the type shown to the user.
        :return: None
        """
        from pywr_editor.dialogs.node_style_dialog import NodeStyleDialog

        style = self.model_config.node_type_style(node_type)
        dialog = NodeStyleDialog(
            title="Node type colour and size",
            description=(
                f'Style of all the "{label}" nodes. Colour and size set on a '
                "node take priority."
            ),
            default_label="Default",
            color=style["color"],
            size=style["size"],
            parent=self.app,
        )
        if dialog.exec():
            self.set_node_type_style(node_type, color=dialog.color, size=dialog.size)

    def set_nodes_color(self, node_names: list[str], color: str | None) -> None:
        """
        Sets (or removes) the colour of one or more nodes. The change can be undone.
        :param node_names: The node names.
        :param color: The colour name. None removes the colour.
        :return: None
        """
        self.set_nodes_style(node_names, color=color)

    def set_node_type_style(
        self,
        node_type: str,
        color: str | None | object = UNCHANGED,
        size: float | None | object = UNCHANGED,
    ) -> None:
        """
        Sets the colour and size of all the nodes of a type, unless the nodes have
        their own style. The change can be undone.
        :param node_type: The node type.
        :param color: The colour name. None removes the colour, UNCHANGED keeps it.
        :param size: The size factor. None removes the size, UNCHANGED keeps it.
        :return: None
        """
        self.app.undo_stack.push(SetNodeTypeStyleCommand(self, node_type, color, size))

    def refresh_edge_visibility(self) -> None:
        """
        Hides the edges when either of the nodes they connect is hidden.
        :return: None
        """
        for item in self.items():
            if (
                isinstance(item, Edge)
                and item.source is not None
                and item.target is not None
            ):
                item.setVisible(item.source.isVisible() and item.target.isVisible())

    @Slot()
    def export_current_view(self) -> None:
        """
        Exports the current view.
        :return: None
        """
        file = QFileDialog().getSaveFileName(
            self, "Save current view as image", "", "PNG (*.png)"
        )
        file_name = file[0]

        if len(file_name) > 0:
            self.scene.clearSelection()
            # images are always exported in the light theme
            with Theme.temporary_mode("light"):
                pixmap = self.grab()
            pixmap.save(file_name)
            self.app.statusBar().showMessage(f"Exported current view as {file_name}")
        else:
            self.app.statusBar().showMessage("Schematic export aborted")

    def set_read_only(self) -> None:
        """
        Locks the nodes of a read-only model, so that they cannot be moved.
        :return: None
        """
        for item in self.items():
            if isinstance(item, (SchematicNode, AbstractSchematicShape)):
                item.setFlag(QGraphicsItem.ItemIsMovable, False)

    def set_run_mode(self, enable: bool) -> None:
        """
        Enables the run mode when the model is running.
        :param enable: Whether the model is running.
        :return: None
        """
        if enable:
            self.canvas.setOpacity(0.7)
        else:
            self.canvas.setOpacity(1)

        for item in self.items():
            if isinstance(item, SchematicNode):
                if enable:
                    # lock node position and selection
                    item.setFlag(QGraphicsItem.ItemIsMovable, False)
                    item.setFlag(QGraphicsItem.ItemIsSelectable, False)

                    # draw new tooltip with the live values of the model
                    worker = self.app.run_widget.worker
                    model = None if worker is None else worker.pywr_model
                    if model is None:
                        # the model is run by another process (pywr-next): its
                        # values are not available, so the tooltip is not changed
                        tooltip_text = item.tooltip_text
                    else:

                        cell_style = "style='padding:2px 6px;"
                        cell_style += f"border:1px solid {Color('neutral', 400).hex}'"

                        tooltip_text = "<table>"
                        tooltip_text += "<tr><td colspan='2'><b style='font-size:12pt'>"
                        tooltip_text += f"{item.name}</td></tr>"

                        node = model.nodes[item.name]
                        all_attributes = inspect.getmembers(
                            node,
                            lambda a: not inspect.isroutine(a),
                        )
                        for (
                            attr_raw_name,
                            result_data,
                        ) in InspectorTree.get_node_value_dict(
                            model, all_attributes
                        ).items():
                            if attr_raw_name == "prev_flow":
                                continue
                            attr_name = item.model_node.humanise_attribute_name(
                                attr_raw_name
                            )
                            tooltip_text += "<tr>"
                            # data with scenarios
                            if result_data["has_scenarios"]:
                                tooltip_text += f"<td colspan='2'>{attr_name} "
                                tooltip_text += "<table style='margin-left:10px;"
                                tooltip_text += "border-collapse:collapse'>"
                                tooltip_text += (
                                    f"<tr><td {cell_style}><b>Combination</b>"
                                )
                                tooltip_text += (
                                    f"</td><td {cell_style}><b>Value</b></td></tr>"
                                )
                                for sc_value in result_data["data"]:
                                    tooltip_text += f"<tr><td {cell_style}>"
                                    tooltip_text += f"{sc_value['name']}</td>"
                                    tooltip_text += (
                                        f"<td {cell_style}>{sc_value['value']}"
                                    )
                                    tooltip_text += "</td></tr>"
                                tooltip_text += "</table></td>"
                            # single value
                            else:
                                tooltip_text += f"<td>{attr_name}:</td>"
                                tooltip_text += (
                                    f"<td>{result_data['data']['value']}</td>"
                                )
                            tooltip_text += "</tr>"
                        tooltip_text += "</table>"
                else:
                    # unlock node position and selection
                    item.setFlag(QGraphicsItem.ItemIsMovable, True)
                    item.setFlag(QGraphicsItem.ItemIsSelectable, True)

                    # restore tooltip
                    tooltip_text = item.tooltip_text

                item.setToolTip(tooltip_text)

    @Slot()
    def select_all_items(self) -> None:
        """
        Select all items on the schematic.
        :return: None
        """
        for item in self.items():
            item.setSelected(True)

    @Slot()
    def de_select_all_items(self) -> None:
        """
        De-select all items on the schematic.
        :return: None
        """
        self.scene.clearSelection()

    @Slot(list)
    def on_delete_item(self, items: list["AbstractSchematicItem"]) -> None:
        """
        Delete the provided list of nodes (and their edges), and annotation shapes from
        the schematic and model configuration.
        :return: None
        """
        command = DeleteItemCommand(schematic=self, selected_items=items)
        self.app.undo_stack.push(command)

    def no_connection_message(self, node: "SchematicNode") -> str:
        """
        Explains why a node cannot be connected to any other node.
        :param node: The node.
        :return: The message.
        """
        model = self.model_config
        for item in self.items():
            if isinstance(item, SchematicNode) and item != node:
                issue = model.dialect.check_connection(model, node.name, item.name)
                # the reasons that depend on the node, not on the other node
                if issue is not None and issue.kind in ("from_sink", "virtual"):
                    return issue.message
        return f'"{node.name}" is already connected to every node it can be connected to'

    @Slot(SchematicNode)
    def on_connect_node_start(self, node: "SchematicNode") -> None:
        """
        Connects the node to another one on the schematic.
        :param node: The node where the new edge needs to start.
        :return: None
        """
        # do not start if there is nothing the node can be connected to
        candidates = [
            item
            for item in self.items()
            if isinstance(item, SchematicNode)
            and item != node
            and item.is_connectable(node)
        ]
        if not candidates:
            self.app.statusBar().showMessage(self.no_connection_message(node), 10000)
            return

        self.connecting_node_props.enabled = True
        self.connecting_node_props.source_node = node
        self.viewport().setCursor(Qt.CrossCursor)
        self.abort_node_connection_button.show()
        self.app.app_actions.get("add-edge").setEnabled(False)

        # disable actions
        for action_key in [
            "remove-edges",
            "edit-node",
            "delete-node",
            "select-all",
            "select-none",
        ]:
            self.app.app_actions.get(action_key).setEnabled(False)

        # enable connecting mode for nodes. Exclude virtual and already connected nodes
        for item in self.items():
            item: SchematicNode
            if isinstance(item, SchematicNode) and item != node:
                if item.is_connectable(node):
                    item.connecting_mode_on = True
                    item.setFlag(QGraphicsItem.ItemIsMovable, False)
                else:
                    item.setFlag(QGraphicsItem.ItemIsSelectable, True)
                    item.setOpacity(item.disabled_node_opacity)
                    item.setEnabled(False)

        # draw new temporary edge
        new_temp_edge = TempEdge(node, self)
        self.connecting_node_props.temp_edge = new_temp_edge
        self.scene.addItem(new_temp_edge)

    @Slot(SchematicNode)
    def on_connect_node_end(
        self, target_node: Union["SchematicNode", None] = None
    ) -> None:
        """
        Actions to perform after a node has been connected.
        :param target_node: The target node to connect the new edge to. This is
        supplied when the user click on a node on the schematic (via mousePressEvent).
        If the user aborts the connection or clicks on the canvas, the target is None.
        :return: None
        """
        source_node = self.connecting_node_props.source_node
        if source_node is None:
            return

        # remove the temporary dge
        self.scene.removeItem(self.connecting_node_props.temp_edge)

        # create the new edge if the target mode is available (this may be False or
        # None when the connection is aborted)
        issue = (
            target_node.connection_issue(source_node) if target_node else None
        )
        if issue is not None:
            self.app.statusBar().showMessage(issue.message, 10000)
        elif target_node:
            command = ConnectNodeCommand(
                schematic=self,
                source_node_name=source_node.name,
                target_node_name=target_node.name,
            )
            self.app.undo_stack.push(command)

        # reset
        self.connecting_node_props.reset()
        self.keyboard_target = None
        self.abort_node_connection_button.hide()
        self.viewport().setCursor(Qt.ArrowCursor)
        for item in self.items():
            if isinstance(item, SchematicNode):
                # restore style and behaviour
                item.setFlag(
                    QGraphicsItem.ItemIsMovable,
                    not self.editor_settings.is_schematic_locked,
                )
                item.setEnabled(True)
                item.connecting_mode_on = False
                if item.opacity() == item.disabled_node_opacity:
                    item.setOpacity(1)

        self.de_select_all_items()
        for action_key in ["select-all", "select-none"]:
            self.app.app_actions.get(action_key).setEnabled(True)

    def mousePressEvent(self, event: PySide6.QtGui.QMouseEvent) -> None:
        """
        Enables the schematic panning on mouse click only when the canvas is
        selected. Pressing on an unselected node does not select or drag it
        straight away either: the user must first click it (see
        mouseReleaseEvent) to select it, and only then can a further press drag
        it (handled natively by Qt, since a selected node is movable). This means
        a drag that merely starts on an unselected node pans the schematic
        instead of selecting/moving it - see _start_node_press.
        :param event: The event being triggered.
        :return: None
        """
        if event.button() == Qt.MiddleButton:
            # pan the canvas
            self._middle_pan_pos = event.pos()
            self.viewport().setCursor(Qt.ClosedHandCursor)
            event.accept()
            return

        if event.button() == Qt.LeftButton:
            # enable selection rectangle
            if event.modifiers() == Qt.ControlModifier:
                self.setDragMode(QGraphicsView.DragMode.RubberBandDrag)
            else:
                items = self.items(event.pos())
                node = next(
                    (item for item in items if isinstance(item, SchematicNode)), None
                )
                from_footprint = node is None
                if node is None:
                    # a click on the polygon of a node acts on the node
                    footprint = next(
                        (item for item in items if isinstance(item, FootprintItem)),
                        None,
                    )
                    node = footprint.node if footprint is not None else None

                if (
                    node is not None
                    and not node.isSelected()
                    and not self.connecting_node_props.enabled
                    and not self.editor_settings.is_schematic_locked
                ):
                    self._start_node_press(node, event.pos())
                    event.accept()
                    return

                if (
                    from_footprint
                    and node is not None
                    and not self.connecting_node_props.enabled
                ):
                    # the polygon of a node that is locked or already selected
                    self.de_select_all_items()
                    node.setSelected(True)
                    event.accept()
                    return

                # check that no selectable item was selected and canvas can be
                # dragged
                is_selectable = map(
                    lambda item: isinstance(
                        item, (SchematicNode, AbstractSchematicShape, FootprintItem)
                    ),
                    items,
                )
                if event.modifiers() == Qt.ShiftModifier and not any(is_selectable):
                    # Shift + drag on the empty canvas draws a selection box
                    self.de_select_all_items()
                    self.setDragMode(QGraphicsView.DragMode.RubberBandDrag)
                elif len(items) > 0 and not any(is_selectable):
                    # enable canvas dragging
                    self.de_select_all_items()
                    self.canvas_drag = True
                    self.setDragMode(QGraphicsView.DragMode.ScrollHandDrag)

        super().mousePressEvent(event)

    def _start_node_press(self, node: "SchematicNode", view_pos: QPoint) -> None:
        """
        Begins tracking a mouse press on an unselected node symbol. The rest of
        the gesture pans the schematic (see mouseMoveEvent); the node itself is
        only selected if the mouse is released without having moved (a plain
        click - see mouseReleaseEvent).
        :param node: The node that was pressed.
        :param view_pos: The press position, in view/viewport coordinates.
        :return: None
        """
        self._node_press_target = node
        self._node_press_last_pos = view_pos
        self._node_press_moved = False
        self.canvas_drag = True

    def mouseReleaseEvent(self, event: PySide6.QtGui.QMouseEvent) -> None:
        """
        Handles drag, node position saving and toolbar buttons.
        :param event: The event being triggered.
        :return: None
        """
        if event.button() == Qt.MiddleButton and self._middle_pan_pos is not None:
            self._middle_pan_pos = None
            self.viewport().unsetCursor()
            center = self.mapToScene(self.viewport().geometry()).boundingRect().center()
            self.schematic_move_event.emit(center)
            event.accept()
            return

        if event.button() == Qt.LeftButton and self._node_press_target is not None:
            node = self._node_press_target

            if not self._node_press_moved:
                # a plain click with no drag - select the node. A further press
                # can now drag it, since it is selected (see mousePressEvent)
                self.de_select_all_items()
                node.setSelected(True)
            # else: the press dragged the schematic - the node is deliberately
            # left unselected and unmoved

            self._node_press_target = None
            self._node_press_moved = False
            self.canvas_drag = False
            event.accept()
            return

        super().mouseReleaseEvent(event)
        if event.button() == Qt.LeftButton:
            # perform action on selected nodes
            if self.canvas_drag is False:
                items: list["AbstractSchematicItem"] = self.scene.selectedItems()
                # save position only if the nodes were moved
                if any([n.has_position_changed() for n in items]):
                    command = MoveItemCommand(schematic=self, selected_items=items)
                    self.app.undo_stack.push(command)
            else:
                # export the new scene center
                items = self.items(event.pos())
                # check that no selectable item was selected
                is_selectable = map(
                    lambda item: isinstance(item, SchematicNode)
                    or isinstance(item, AbstractSchematicShape),
                    items,
                )
                if len(items) > 0 and not any(is_selectable):
                    center = (
                        self.mapToScene(self.viewport().geometry())
                        .boundingRect()
                        .center()
                    )
                    self.schematic_move_event.emit(center)

            # disable drag of canvas regardless of item
            self.setDragMode(QGraphicsView.DragMode.NoDrag)
            self.canvas_drag = False

            # connect nodes when mode is enabled
            items = self.items(event.pos())
            if self.connecting_node_props.enabled is True:
                # force cursor again after dragging
                self.viewport().setCursor(Qt.CrossCursor)

                valid_items = [
                    item for item in items if isinstance(item, SchematicNode)
                ]
                if len(valid_items) > 0:
                    selected_item = valid_items[0]
                    if self.connecting_node_props.source_node.is_connectable(
                        selected_item
                    ):
                        # noinspection PyUnresolvedReferences
                        self.connect_node_event.emit(valid_items[0])
                    else:
                        # noinspection PyUnresolvedReferences
                        self.app.warning_info_message.emit(
                            "Connect node",
                            "You cannot connect "
                            + f"{self.connecting_node_props.source_node.name} to "
                            + f"{selected_item.name} because the node is virtual or is "
                            + "already connected",
                            "warn",
                        )

    def mouseMoveEvent(self, event: PySide6.QtGui.QMouseEvent) -> None:
        """
        Handles actions when the mouse pointer moves. While a press on an
        unselected node is in progress (see mousePressEvent), this pans the
        schematic manually instead of moving/selecting the node.
        :param event: The event being triggered.
        :return: None
        """
        if self._middle_pan_pos is not None:
            delta = event.pos() - self._middle_pan_pos
            self.horizontalScrollBar().setValue(
                self.horizontalScrollBar().value() - delta.x()
            )
            self.verticalScrollBar().setValue(
                self.verticalScrollBar().value() - delta.y()
            )
            self._middle_pan_pos = event.pos()
            event.accept()
            return

        if self._node_press_target is not None:
            delta = event.pos() - self._node_press_last_pos
            if delta.manhattanLength() > 0:
                self._node_press_moved = True

            h_bar = self.horizontalScrollBar()
            v_bar = self.verticalScrollBar()
            h_bar.setValue(h_bar.value() - delta.x())
            v_bar.setValue(v_bar.value() - delta.y())

            self._node_press_last_pos = event.pos()
            event.accept()
            return

        if self.connecting_node_props.enabled:
            # Updated the temporary edge position
            self.connecting_node_props.temp_edge.adjust(self.mapToScene(event.pos()))

        super().mouseMoveEvent(event)

    def dragMoveEvent(self, event: PySide6.QtGui.QDragMoveEvent) -> None:
        """
        Accepts the drag move events.
        :param event: The event being triggered.
        :return: None
        """
        event.accept()

    def dragEnterEvent(self, event: PySide6.QtGui.QDragEnterEvent) -> None:
        """
        Accepts the drag enter events.
        :param event: The event being triggered.
        :return: None
        """
        super().dragEnterEvent(event)
        # noinspection PyTypeChecker
        panel: LibraryPanel = self.app.findChild(LibraryPanel)

        if (
            event.mimeData().hasText()
            and isinstance(event.mimeData().text(), str)
            # item is a node or a shape
            and (
                event.mimeData().text() in panel.node_dict
                or "Shape." in event.mimeData().text()
            )
        ):
            event.accept()
            self.update()
        else:
            event.setAccepted(False)

    def dropEvent(self, event: PySide6.QtGui.QDropEvent) -> None:
        """
        Adds the dropped node to the schematic.
        :param event: The event being triggered.
        :return: None
        """
        super().dropEvent(event)
        if event.mimeData().hasText():
            position = self.mapToScene(event.pos()).toTuple()
            position = tuple(map(lambda x: round(x, 5), position))
            self.add_item_at(event.mimeData().text(), position)
        self.update()

    def add_item_at(self, mime_type: str, position: tuple[float, float]) -> None:
        """
        Adds a node or an annotation shape to the schematic, as an undoable action.
        :param mime_type: The node type, or "Shape.<class>" for a shape (the text the
        library puts in a drag).
        :param position: The scene position.
        :return: None
        """
        shape_obj = None

        if "Shape." in mime_type:
            if "TextShape" in mime_type:
                shape_obj = TextShape.create(position=position)

            elif "RectangleShape" in mime_type:
                shape_obj = RectangleShape.create(
                    position=position,
                    size=[
                        SchematicRectangle.min_rect_width,
                        SchematicRectangle.min_rect_height,
                    ],
                )
            elif "ArrowShape" in mime_type:
                shape_obj = LineArrowShape.create(
                    position=position,
                    length=SchematicArrow.min_line_length,
                    angle=-45,
                )

            # push command
            if shape_obj:
                command = AddShapeCommand(schematic=self, added_shape_obj=shape_obj)
                self.app.undo_stack.push(command)
        else:
            # add the new node to the model
            node_props = self.model_config.dialect.create_node(
                name=f"Node {QUuid().createUuid().toString()[1:7]}",
                node_type=mime_type,
                position=position,
            )

            # register the action in the undo stack
            command = AddNodeCommand(schematic=self, added_node_dict=node_props)
            self.app.undo_stack.push(command)

    @Slot()
    def on_scene_change(self) -> None:
        """
        Checks when new items are added to the schematic.
        :return: None
        """
        # when there is only one item (the canvas), prevent the schematic from being
        # minimised
        # (the map tiles and the GIS layers are not schematic items)
        if len([item for item in self.scene.items() if not is_map_item(item)]) == 1:
            enabled = False
        else:
            enabled = True
        if self.app.app_actions.get("minimise").isEnabled() != enabled:
            self.app.app_actions.get("minimise").setEnabled(enabled)

    @property
    def selected_nodes(self) -> list["SchematicNode"]:
        """
        Returns a list of selected nodes.
        :return: The list of selected SchematicItem instances.
        """
        return [
            item
            for item in self.scene.selectedItems()
            if isinstance(item, SchematicNode)
        ]

    @Slot()
    def on_selection_changed(self) -> None:
        """
        Slot called when the selection on the scene changes. This is used to
        enable/disable the toolbar buttons for nodes only. Annotation shapes
        are ignored.
        :return: None
        """
        if self.connecting_node_props.enabled is True:
            return

        panel = self.app.toolbar.tabs["Operations"].panels["Operations"]
        delete_edge_button = panel.buttons["Disconnect"]
        delete_edge_action = self.app.app_actions.get("remove-edges")
        add_edge_action = self.app.app_actions.get("add-edge")
        edit_node_action = self.app.app_actions.get("edit-node")
        delete_node_action = self.app.app_actions.get("delete-node")
        select_node_action = self.app.app_actions.get("select-none")

        # always disconnect the signals
        try:
            # noinspection PyUnresolvedReferences
            edit_node_action.triggered.disconnect()
        except RuntimeError:
            pass
        try:
            # noinspection PyUnresolvedReferences
            delete_node_action.triggered.disconnect()
        except RuntimeError:
            pass

        selected_items = self.selected_nodes

        items_count = len(selected_items)
        if items_count == 1:
            item = selected_items[0]
            # a single click shows the node in the node data panel, if it is visible
            if not item.model_node.is_virtual:
                self.app.node_data_panel.follow_node(item.name)
            # add and delete edge
            if not selected_items[0].model_node.is_virtual:
                # if there are no connected nodes, keep the button disabled
                if item.add_delete_edge_actions(delete_edge_button.dropdown_menu):
                    delete_edge_action.setDisabled(False)
                else:
                    delete_edge_action.setDisabled(True)

                add_edge_action.triggered.connect(
                    lambda *args, node=item: self.on_connect_node_start(node)
                )
                add_edge_action.setDisabled(False)

            # edit node
            edit_node_action.triggered.connect(item.on_edit_node)
            edit_node_action.setDisabled(False)

            # delete node
            delete_node_action.triggered.connect(item.on_delete_item)
            delete_node_action.setDisabled(False)

            # select none
            select_node_action.setDisabled(False)
        elif items_count > 1:
            # delete multiple selected nodes
            # noinspection PyDefaultArgument
            delete_node_action.triggered.connect(
                lambda *args, nodes=selected_items: self.on_delete_item(nodes)
            )

        # restore state
        if items_count == 0:
            edit_node_action.setDisabled(True)
            delete_node_action.setDisabled(True)
            select_node_action.setDisabled(True)

        if items_count != 1:
            add_edge_action.setDisabled(True)
            delete_edge_action.setDisabled(True)
            edit_node_action.setDisabled(True)
