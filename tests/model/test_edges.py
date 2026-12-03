import pytest

from pywr_editor.model import EdgeRecord, Edges, ModelConfig
from tests.utils import resolve_model_path


class TestEdges:
    @staticmethod
    def edges(file: str) -> Edges:
        """
        Initialises the Edges class.
        :param file: The model configuration file name.
        :return: The Edges instance.
        """
        return Edges(ModelConfig(resolve_model_path(file)))

    def test_find_target_nodes(self):
        """
        Extracts target nodes.
        """
        edges = self.edges("model_2.json")
        assert edges.targets("Reservoir") == ["Link", "Link22"]

        edges = self.edges("model_3.json")

        # target exists
        assert edges.targets("Reservoir") == ["Link1"]
        # target Link222 does not exist
        assert edges.targets("Link1") is None
        # some target does not exist
        assert edges.targets("Link3") == ["Link4"]
        # provided source node does not exist
        assert edges.targets("ReservoirXXSSS") is None
        # source node does not exist
        assert edges.targets("Link35") is None

    def test_find_source_nodes(self):
        """
        Extracts source nodes.
        """
        edges = self.edges("model_delete_nodes.json")
        assert edges.get_sources("Link2") == ["Link1", "Link3"]
        assert edges.get_sources("Link1") == ["Reservoir"]

    @pytest.mark.parametrize(
        "slot_source, slot_target, expected_slots",
        [
            ("slot1", None, ["slot1", None]),
            ("slot1", "slot2", ["slot1", "slot2"]),
            (None, "slot2", [None, "slot2"]),
            (None, None, []),
        ],
    )
    def test_add_edge(self, slot_source, slot_target, expected_slots):
        """
        Tests the add edge method.
        """
        nodes = ["LinkXXX", "Link35"]
        edges = self.edges("model_4.json")
        edges.add(nodes[0], nodes[1], slot_source, slot_target)
        edge, _ = edges.find(*nodes)
        assert edge == nodes + expected_slots

    def test_delete_edge1(self):
        """
        Tests that the edges are properly deleted.
        """
        edges = self.edges("model_4.json")

        # delete 1 edge
        edges.delete("Reservoir", "Link1")
        assert edges.targets("Reservoir") is None

        # non-existing node - no error thrown
        edges.delete("ReservoirXXX", "Link1")
        assert edges.model.has_changes is True

    def test_delete_edge2(self):
        """
        Tests that the edges are properly deleted.
        """
        edges = self.edges("model_delete_edges.json")

        # delete one edge
        edges.delete("Link3", "Link2")
        assert edges.targets("Link3") == ["Link4"]
        assert edges.model.has_changes is True

        # delete 2 edges
        edges.delete("Link3", "Link2")
        edges.delete("Link3", "Link4")
        assert edges.get_all() == [
            ["Reservoir", "Link1"],
            ["Link1", "Link2"],
            ["Reservoir", "Link2"],
        ]
        assert edges.model.has_changes is True

        # delete all edges
        edges.delete("Link3", "Link2")
        edges.delete("Link3", "Link4")
        edges.delete("Reservoir", "Link1")
        edges.delete("Reservoir", "Link2")
        edges.delete("Link1", "Link2")
        assert edges.get_all() == []
        assert edges.model.has_changes is True

    def test_delete_all_edge(self):
        """
        Tests that the edges are properly deleted.
        """
        edges = self.edges("model_delete_edges.json")

        # delete all edges for source node
        edges.delete(source_node_name="Reservoir")
        assert edges.targets("Reservoir") is None
        assert edges.model.has_changes is True

        assert edges.get_all() == [
            ["Link1", "Link2"],
            ["Link3", "Link2"],
            ["Link3", "Link4"],
        ]

    def test_find_edge_by_index(self):
        """
        Test the find_edge_by_index method.
        """
        edges = self.edges("model_2.json")
        assert edges.find("Reservoir", "Link22") == (
            [
                "Reservoir",
                "Link22",
            ],
            1,
        )
        assert edges.find("Reservoir", "Missing") == (None, None)

    @pytest.mark.parametrize(
        "source, target, slot_pos, expected_slot_name",
        [
            # edge with no slots
            ("Reservoir", "Link22", 1, None),
            ("Reservoir", "Link22", 2, None),
            # edge with slot for source node
            ("Node w slot", "Node 2", 1, 0),
            ("Node w slot", "Node 2", 2, None),
            # edge with slot for target node
            ("Node 3", "Node w slot", 1, None),
            ("Node 3", "Node w slot", 2, 1),
            # empty strings
            ("Node 1 w slot", "Node 2 w slot", 1, 0),
            ("Node 1 w slot", "Node 2 w slot", 2, 1),
        ],
    )
    def test_get_slot(self, source, target, slot_pos, expected_slot_name):
        """
        Tests the get_slot method.
        """
        edges = self.edges("model_2.json")
        assert (
            edges.slot(
                source_node_name=source,
                target_node_name=target,
                slot_pos=slot_pos,
            )
            == expected_slot_name
        )

    @pytest.mark.parametrize(
        "source, target, slot_pos, slot_name, expected_slots",
        [
            # edge with no slots
            ("Reservoir", "Link22", 1, "S", ["S", None]),
            ("Reservoir", "Link22", 2, "S", [None, "S"]),
            ("Reservoir", "Link22", 1, 3, [3, None]),
            ("Reservoir", "Link22", 2, 7, [None, 7]),
            ("Reservoir", "Link22", 1, None, []),
            ("Reservoir", "Link22", 2, None, []),
            # edge with slot for source node
            ("Node w slot", "Node 2", 1, "A", ["A", None]),
            ("Node w slot", "Node 2", 2, "C", [0, "C"]),
            ("Node w slot", "Node 2", 1, 3, [3, None]),
            ("Node w slot", "Node 2", 2, 8, [0, 8]),
            ("Node w slot", "Node 2", 1, None, []),
            # nothing to change: the old edge is left as it is
            ("Node w slot", "Node 2", 2, None, [0]),
            # edge with slot for target node
            ("Node 3", "Node w slot", 1, "A", ["A", 1]),
            ("Node 3", "Node w slot", 2, "C", [None, "C"]),
            ("Node 3", "Node w slot", 1, 7, [7, 1]),
            ("Node 3", "Node w slot", 2, 1, [None, 1]),
            ("Node 3", "Node w slot", 1, None, [None, 1]),
            ("Node 3", "Node w slot", 2, None, []),
            # edge with both slots
            ("Node 1 w slot", "Node 2 w slot", 1, "A", ["A", 1]),
            ("Node 1 w slot", "Node 2 w slot", 2, "C", [0, "C"]),
            ("Node 1 w slot", "Node 2 w slot", 1, 6, [6, 1]),
            ("Node 1 w slot", "Node 2 w slot", 2, 7, [0, 7]),
            ("Node 1 w slot", "Node 2 w slot", 1, None, [None, 1]),
            ("Node 1 w slot", "Node 2 w slot", 2, None, [0, None]),
            # empty strings
            ("Node 1 w slot", "Node 2 w slot", 1, " ", [None, 1]),
            ("Node 1 w slot", "Node 2 w slot", 1, "", [None, 1]),
        ],
    )
    def test_set_slot(self, source, target, slot_pos, slot_name, expected_slots):
        """
        Tests the set_slot method.
        """
        edges = self.edges("model_2.json")
        edges.set_slot(
            source_node_name=source,
            target_node_name=target,
            slot_pos=slot_pos,
            slot_name=slot_name,
        )
        edge, _ = edges.find(source, target)
        assert edge == [source, target] + expected_slots


class TestEdgeRecord:
    @pytest.mark.parametrize(
        "v1_edge, expected",
        [
            (["A", "B"], EdgeRecord("A", "B")),
            # an edge with three items is read as a source slot
            (["A", "B", "s1"], EdgeRecord("A", "B", source_slot="s1")),
            (["A", "B", "s1", 2], EdgeRecord("A", "B", "s1", 2)),
            (["A", "B", None, "t"], EdgeRecord("A", "B", target_slot="t")),
        ],
    )
    def test_v1_round_trip(self, v1_edge, expected):
        """
        Tests the conversion of v1 edges to records and back.
        """
        record = EdgeRecord.from_v1(v1_edge)
        assert record == expected
        # pywr cannot load an edge with three items: both slots are written
        assert record.to_v1() == (v1_edge if len(v1_edge) != 3 else [*v1_edge, None])

    def test_records_and_find_record(self):
        """
        Tests that the edges are returned as records.
        """
        edges = TestEdges.edges("model_2.json")
        records = edges.records()
        assert len(records) == edges.count
        assert all(isinstance(record, EdgeRecord) for record in records)
        assert edges.find_record("Reservoir", "Link") == EdgeRecord("Reservoir", "Link")
        assert edges.find_record("Reservoir", "Missing") is None

    def test_add_record(self):
        """
        Tests that a record with slots is added as a v1 edge.
        """
        edges = TestEdges.edges("model_2.json")
        edges.delete("Reservoir", "Link")
        assert edges.add_record(EdgeRecord("Reservoir", "Link", None, "slot"))
        assert edges.find("Reservoir", "Link")[0] == ["Reservoir", "Link", None, "slot"]


class TestEdgesAreLoadableByPywr:
    """pywr unpacks the items after the node names as the source and target slots."""

    @staticmethod
    def items(edge: list) -> int:
        return len(edge)

    def test_a_source_slot_alone_is_written_with_both_slots(self):
        edges = TestEdges.edges("model_4.json")
        edges.add("LinkXXX", "Link35", "slot1")
        edge, _ = edges.find("LinkXXX", "Link35")
        assert edge == ["LinkXXX", "Link35", "slot1", None]

    def test_setting_only_the_source_slot_writes_four_items(self):
        edges = TestEdges.edges("model_4.json")
        edges.add("LinkXXX", "Link35")
        edges.set_slot("LinkXXX", "Link35", 1, "out")
        edge, _ = edges.find("LinkXXX", "Link35")
        assert edge == ["LinkXXX", "Link35", "out", None]

    def test_an_old_three_item_edge_is_rewritten_with_four_items(self):
        edges = TestEdges.edges("model_4.json")
        edges.model.json["edges"].append(["LinkXXX", "Link35", "out"])
        edges.set_slot("LinkXXX", "Link35", 2, "in")
        edge, _ = edges.find("LinkXXX", "Link35")
        assert edge == ["LinkXXX", "Link35", "out", "in"]

    def test_removing_the_last_slot_leaves_two_items(self):
        edges = TestEdges.edges("model_4.json")
        edges.add("LinkXXX", "Link35", "out")
        edges.set_slot("LinkXXX", "Link35", 1, None)
        edge, _ = edges.find("LinkXXX", "Link35")
        assert edge == ["LinkXXX", "Link35"]

    def test_no_edge_written_by_the_editor_has_three_items(self):
        edges = TestEdges.edges("model_4.json")
        for i, (a, b) in enumerate(
            [(None, "x"), ("x", None), ("x", "y"), (None, None)]
        ):
            edges.add("LinkXXX", "Link35", a, b)
        edges.set_slot("LinkXXX", "Link35", 1, "z")
        assert all(self.items(e) in (2, 4) for e in edges.get_all())
