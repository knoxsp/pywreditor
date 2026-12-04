import copy
import json

import pytest

from pywr_editor.dialects.next.consistency import (
    check_aggregated_factors,
    check_edge_slots,
    check_scenario_groups,
    check_scenario_values,
    check_unsaved_metric_sets,
    offered_output_slots,
    validate_consistency,
)
from pywr_editor.dialects.next.validation import validate_all
from tests.utils import model_path

NEXT_MODELS = model_path() / "pywr_next"


def load(name: str) -> dict:
    return json.loads((NEXT_MODELS / name).read_text())


def literal(value: float) -> dict:
    return {"type": "Literal", "value": value}


def with_edge(model: dict, **edge) -> dict:
    model = copy.deepcopy(model)
    model["network"]["edges"].append(edge)
    return model


@pytest.fixture
def simple() -> dict:
    return load("simple1.json")


def messages(diagnostics) -> list[str]:
    return [d.message for d in diagnostics]


class TestEdgeSlots:
    def test_a_node_without_slots_is_not_given_one(self, simple):
        model = with_edge(
            simple, from_node="link1", to_node="demand1", from_slot={"type": "River"}
        )
        found = check_edge_slots(model["network"])
        assert len(found) == 1
        diagnostic = found[0]
        assert diagnostic.severity == "warning"
        assert diagnostic.path == ("network", "edges", 2, "from_slot")
        assert diagnostic.component == ("node", "link1")
        assert 'slot "River"' in diagnostic.message
        assert "Link node" in diagnostic.message
        assert "offers no slot" in diagnostic.message

    def test_no_slot_is_fine(self, simple):
        assert check_edge_slots(simple["network"]) == []

    def test_no_node_takes_a_slot_on_its_input(self, simple):
        model = with_edge(
            simple, from_node="supply1", to_node="link1", to_slot={"type": "Storage"}
        )
        found = check_edge_slots(model["network"])
        assert [d.path[-1] for d in found] == ["to_slot"]
        assert found[0].component == ("node", "link1")

    def test_a_node_type_that_is_not_checked_is_left_alone(self, simple):
        model = copy.deepcopy(simple)
        model["network"]["nodes"][1]["type"] = "Abstraction"
        model = with_edge(
            model, from_node="link1", to_node="demand1", from_slot={"type": "River"}
        )
        assert check_edge_slots(model["network"]) == []

    def test_an_edge_to_a_missing_node_is_left_to_the_other_checks(self, simple):
        model = with_edge(
            simple, from_node="nope", to_node="demand1", from_slot={"type": "River"}
        )
        assert check_edge_slots(model["network"]) == []


class TestReservoirSlots:
    @staticmethod
    def slots(**fields) -> list[str]:
        node = {"type": "Reservoir", "meta": {"name": "r"}, **fields}
        return [s["type"] for s in offered_output_slots(node)]

    def test_the_storage_slot_is_always_offered(self):
        assert self.slots() == ["Storage"]

    def test_the_river_slot_needs_a_branch_that_feeds_a_link_outflow(self):
        # the outflow is a link by default
        assert self.slots(spill={}) == ["Storage", "River"]
        assert self.slots(compensation={"flow": literal(1)}) == ["Storage", "River"]
        assert self.slots(spill={}, outflow_node_type="LinkNode")[-1] == "River"
        assert self.slots(spill={}, outflow_node_type="OutputNode") == ["Storage"]

    def test_the_spill_slot_needs_a_spill_that_is_not_connected_to_the_outflow(self):
        assert self.slots(spill={"connect_to_outflow": False}) == ["Storage", "Spill"]
        assert "Spill" not in self.slots(spill={"connect_to_outflow": True})

    def test_the_compensation_slot(self):
        found = self.slots(
            compensation={"flow": literal(1), "connect_to_outflow": False}
        )
        assert found == ["Storage", "Compensation"]
        assert "Compensation" not in self.slots(compensation={"flow": literal(1)})

    def test_an_edge_uses_the_slots_the_reservoir_offers(self):
        model = load("reservoir_with_river1.json")
        assert check_edge_slots(model["network"]) == []
        model["network"]["nodes"][1]["outflow_node_type"] = "OutputNode"
        found = check_edge_slots(model["network"])
        assert len(found) == 1
        assert "It offers the slots Storage" in found[0].message


class TestRiverSplitSlots:
    @staticmethod
    def slots(*splits) -> list[tuple]:
        node = {
            "type": "RiverSplitWithGauge",
            "meta": {"name": "g"},
            "splits": list(splits),
        }
        return [
            (s["type"], s.get("position", s.get("name")))
            for s in offered_output_slots(node)
        ]

    def test_a_split_is_found_by_position_or_by_name(self):
        assert self.slots({"factor": literal(0.1)}) == [("River", None), ("Split", 0)]
        named = self.slots({"factor": literal(0.1), "slot_name": "abs"})
        assert named == [("River", None), ("User", "abs")]

    def test_a_slot_that_is_not_offered(self):
        model = load("river_split_with_gauge1.json")
        gauge = next(
            n["meta"]["name"]
            for n in model["network"]["nodes"]
            if n["type"] == "RiverSplitWithGauge"
        )
        assert check_edge_slots(model["network"]) == []
        for slot in (
            {"type": "Split", "position": 50},
            {"type": "User", "name": "unknown"},
            {"type": "Spill"},
        ):
            bad = with_edge(model, from_node=gauge, to_node="demand1", from_slot=slot)
            assert len(check_edge_slots(bad["network"])) == 1, slot


class TestUnsavedMetricSets:
    def test_a_metric_set_that_no_output_saves(self, simple):
        model = copy.deepcopy(simple)
        model["network"]["metric_sets"].append(
            {"meta": {"name": "unused"}, "filters": {"all_nodes": True}}
        )
        found = check_unsaved_metric_sets(model["network"])
        assert len(found) == 1
        assert found[0].component == ("metric set", "unused")
        assert found[0].path == ("network", "metric_sets", 1)
        assert '"unused"' in found[0].message

    def test_every_metric_set_is_saved(self, simple):
        assert check_unsaved_metric_sets(simple["network"]) == []

    def test_an_output_can_save_a_list_of_metric_sets(self, simple):
        model = copy.deepcopy(simple)
        model["network"]["metric_sets"].append({"meta": {"name": "b"}, "metrics": []})
        model["network"]["outputs"][1]["metric_set"] = ["all", "b"]
        assert check_unsaved_metric_sets(model["network"]) == []

    def test_no_output_at_all(self, simple):
        model = copy.deepcopy(simple)
        model["network"]["outputs"] = []
        assert len(check_unsaved_metric_sets(model["network"])) == 1


class TestAggregatedFactors:
    @staticmethod
    def model(simple, kind: str, factors: int, nodes: int = 3) -> dict:
        model = copy.deepcopy(simple)
        model["network"]["virtual_nodes"] = [
            {
                "meta": {"name": "agg"},
                "type": "Aggregated",
                "nodes": [{"name": f"n{i}"} for i in range(nodes)],
                "relationship": {
                    "type": kind,
                    "factors": [literal(1.0)] * factors,
                },
            }
        ]
        return model

    @pytest.mark.parametrize(
        ("kind", "factors", "ok"),
        [
            ("Proportion", 2, True),
            ("Proportion", 3, False),
            ("Proportion", 1, False),
            ("Ratio", 3, True),
            ("Ratio", 2, False),
            ("Ratio", 4, False),
            ("Coefficients", 3, True),
            ("Coefficients", 2, False),
        ],
    )
    def test_the_number_of_factors(self, simple, kind, factors, ok):
        found = check_aggregated_factors(self.model(simple, kind, factors)["network"])
        assert (found == []) is ok
        if not ok:
            assert found[0].component == ("virtual node", "agg")
            assert found[0].path == (
                "network",
                "virtual_nodes",
                0,
                "relationship",
                "factors",
            )
            assert f"{factors} factors for 3 nodes" in found[0].message

    def test_other_relationships_are_not_checked(self, simple):
        model = self.model(simple, "Exclusive", 0)
        del model["network"]["virtual_nodes"][0]["relationship"]["factors"]
        assert check_aggregated_factors(model["network"]) == []


class TestScenarioValues:
    @staticmethod
    def model(simple, values: list, local: bool = False) -> dict:
        model = copy.deepcopy(simple)
        model["scenarios"] = {"groups": [{"name": "s", "size": 3}]}
        parameter = {
            "meta": {"name": "demand"},
            "type": "ConstantScenario",
            "scenario_group": "s",
            "values": {"type": "Literal", "values": values},
        }
        if local:
            model["network"]["nodes"][1]["parameters"] = [parameter]
        else:
            model["network"]["parameters"][0] = parameter
        return model

    def test_the_right_number_of_values(self, simple):
        assert check_scenario_values(self.model(simple, [1, 2, 3])) == []

    @pytest.mark.parametrize("values", [[1, 2], [1, 2, 3, 4], []])
    def test_the_wrong_number_of_values(self, simple, values):
        found = check_scenario_values(self.model(simple, values))
        assert len(found) == 1
        assert found[0].component == ("parameter", "demand")
        assert found[0].path == ("network", "parameters", 0, "values", "values")
        assert f"{len(values)} values for the 3 scenarios" in found[0].message

    def test_a_local_parameter(self, simple):
        found = check_scenario_values(self.model(simple, [1], local=True))
        assert len(found) == 1
        assert found[0].component == ("node", "link1")
        assert found[0].path == (
            "network",
            "nodes",
            1,
            "parameters",
            0,
            "values",
            "values",
        )
        assert "local parameter" in found[0].message

    def test_a_group_that_does_not_exist_is_left_to_the_references(self, simple):
        model = self.model(simple, [1, 2])
        model["scenarios"] = {"groups": []}
        assert check_scenario_values(model) == []

    def test_values_read_from_a_table_are_not_counted(self, simple):
        model = self.model(simple, [1, 2, 3])
        model["network"]["parameters"][0]["values"] = {"type": "Table", "table": "t"}
        assert check_scenario_values(model) == []


class TestScenarioGroups:
    def test_labels_that_do_not_agree_with_the_size(self):
        model = {"scenarios": {"groups": [{"name": "c", "size": 3, "labels": ["a"]}]}}
        found = check_scenario_groups(model)
        assert len(found) == 1
        assert "1 labels for 3 scenarios" in found[0].message
        assert found[0].severity == "warning"

    def test_a_subset_outside_the_size(self):
        model = {
            "scenarios": {
                "groups": [
                    {
                        "name": "c",
                        "size": 3,
                        "subset": {"type": "Indices", "indices": [5]},
                    }
                ]
            }
        }
        assert len(check_scenario_groups(model)) == 1

    def test_a_valid_domain_and_no_domain(self):
        model = {
            "scenarios": {
                "groups": [{"name": "c", "size": 2, "labels": ["a", "b"]}],
            }
        }
        assert check_scenario_groups(model) == []
        assert check_scenario_groups({}) == []


class TestValidation:
    def test_the_models_that_pywr_builds_have_no_consistency_warning(self):
        """No false positive on the models of the test suite that pywr-next loads."""
        flagged = {}
        for path in sorted(NEXT_MODELS.glob("*.json")):
            model = json.loads(path.read_text())
            if "network" not in model:
                continue
            found = validate_consistency(model)
            if found:
                flagged[path.name] = messages(found)
        assert flagged == {}

    def test_the_warnings_are_part_of_the_validation_and_none_is_an_error(self, simple):
        model = with_edge(
            simple, from_node="link1", to_node="demand1", from_slot={"type": "River"}
        )
        model["network"]["metric_sets"].append(
            {"meta": {"name": "unused"}, "filters": {"all_nodes": True}}
        )
        diagnostics = [
            d
            for d in validate_all(model)
            if "slot" in d.message or "metric set" in d.message
        ]
        assert len(diagnostics) == 2
        assert {d.severity for d in diagnostics} == {"warning"}
        assert all(d.path for d in diagnostics)
        assert all(d.component for d in diagnostics)
