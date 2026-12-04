import json

import pytest

from pywr_editor.model import ModelConfig, validate_all, validate_model, validate_schema
from pywr_editor.model.validation import component_from_path, schema_info
from tests.utils import resolve_model_path


def base_model(**overrides) -> dict:
    model = {
        "metadata": {"title": "Test", "minimum_version": "1.19.0"},
        "timestepper": {"start": "2020-01-01", "end": "2020-01-10", "timestep": 1},
        "nodes": [
            {"name": "Input", "type": "Input", "max_flow": 5},
            {"name": "Output", "type": "Output", "max_flow": 5, "cost": -10},
        ],
        "edges": [["Input", "Output"]],
    }
    model.update(overrides)
    return model


@pytest.fixture
def make_config(tmp_path):
    def _make(model: dict) -> ModelConfig:
        file = tmp_path / "model.json"
        file.write_text(json.dumps(model))
        config = ModelConfig(str(file))
        assert config.load_error is None
        return config

    return _make


def messages(diagnostics, severity=None, source=None) -> list[str]:
    return [
        d.message
        for d in diagnostics
        if (severity is None or d.severity == severity)
        and (source is None or d.source == source)
    ]


def test_schema_info():
    info = schema_info()
    assert info["target_pywr_version"] == "1.23.0"


def test_valid_model(make_config):
    config = make_config(base_model())
    assert validate_all(config) == []


def test_schema_accepts_editor_keys(make_config):
    # positions, the editor configuration and node styles are not rejected
    model = base_model()
    model["nodes"][0]["position"] = {"schematic": [10, 20], "geographic": [-1, 50]}
    model["pywr_editor"] = {"shapes": [], "map": {"crs": "EPSG:4326"}}
    assert validate_schema(model) == []


def test_schema_errors_have_a_path_and_component():
    model = base_model()
    del model["timestepper"]["end"]
    diagnostics = validate_schema(model)
    errors = [d for d in diagnostics if d.severity == "error"]
    assert len(errors) == 1
    assert "'end' is a required property" in errors[0].message
    assert errors[0].path == ("timestepper",)

    model = base_model()
    model["edges"] = [["Input", 1]]
    errors = validate_schema(model)
    assert errors[0].path == ("edges", 0, 1)


def test_strict_findings_are_warnings():
    # the standard schema reads an invalid core definition as a custom parameter
    model = base_model()
    model["parameters"] = {
        "p": {
            "type": "ControlCurve",
            "storage_node": "Input",
            "control_curve": 12,
            "values": "wrong",
        }
    }
    diagnostics = validate_schema(model)
    assert len(diagnostics) == 1
    assert diagnostics[0].severity == "warning"
    assert diagnostics[0].component == ("parameter", "p")
    assert diagnostics[0].path == ("parameters", "p")


def test_duplicated_nodes_missing_edge_nodes(make_config):
    # the editor refuses to load these, but the model can change after it is loaded
    config = make_config(base_model())
    config.json["edges"].append(["Input", "Missing"])
    config.json["nodes"].append({"name": "Input", "type": "Output"})
    errors = messages(validate_model(config), "error")
    assert any("used by 2 nodes" in m for m in errors)
    assert any('"Missing", which does not exist' in m for m in errors)


def test_missing_references(make_config):
    model = base_model()
    model["nodes"][0]["max_flow"] = "missing_param"
    model["parameters"] = {
        "agg": {"type": "aggregated", "agg_func": "sum", "parameters": ["nope"]},
        "tbl": {"type": "tablesarray", "table": "no_table", "scenario": "no_scen"},
        "node_param": {"type": "flow", "node": "NoNode"},
    }
    diagnostics = validate_model(make_config(model), include_orphans=False)
    errors = messages(diagnostics, "error")
    assert (
        '"max_flow" refers to the parameter "missing_param", which does not exist'
        in errors
    )
    assert 'The parameter "nope" does not exist' in errors
    assert 'The table "no_table" does not exist' in errors
    assert 'The scenario "no_scen" does not exist' in errors
    assert 'The node "NoNode" does not exist' in errors
    node_diagnostic = next(d for d in diagnostics if "missing_param" in d.message)
    assert node_diagnostic.component == ("node", "Input")
    assert node_diagnostic.path == ("nodes", 0, "max_flow")


def test_custom_component_references_are_warnings(make_config):
    model = base_model(
        parameters={"c": {"type": "my_custom_parameter", "table": "whatever"}}
    )
    diagnostics = validate_model(make_config(model), include_orphans=False)
    assert messages(diagnostics, "error") == []
    assert len(messages(diagnostics, "warning")) == 1


def test_existing_references_are_not_reported(make_config):
    model = base_model(
        parameters={
            "p": {"type": "constant", "value": 1},
            "agg": {"type": "aggregated", "agg_func": "sum", "parameters": ["p"]},
        },
        tables={"t": {"url": "t.csv"}},
        scenarios=[{"name": "s", "size": 2}],
    )
    model["nodes"][0]["max_flow"] = "agg"
    diagnostics = validate_model(make_config(model), include_orphans=False)
    assert messages(diagnostics, "error") == []


def test_missing_files_are_warnings(make_config):
    model = base_model(
        tables={"t": {"url": "does_not_exist.csv"}},
        includes=["does_not_exist.py"],
    )
    warnings = messages(validate_model(make_config(model)), "warning")
    assert 'The file "does_not_exist.csv" does not exist' in warnings
    assert 'The imported file "does_not_exist.py" does not exist' in warnings


def test_orphans_are_warnings(make_config):
    model = base_model(parameters={"unused": {"type": "constant", "value": 1}})
    model["nodes"].append({"name": "Lonely", "type": "Output"})
    diagnostics = validate_model(make_config(model))
    warnings = messages(diagnostics, "warning")
    assert 'The node "Lonely" is not connected to any other node' in warnings
    assert 'The parameter "unused" is not used by any component' in warnings
    assert messages(validate_model(make_config(model), include_orphans=False)) == []


def test_validate_all_lists_errors_first(make_config):
    config = make_config(
        base_model(parameters={"unused": {"type": "constant", "value": 1}})
    )
    config.json["edges"].append(["Input", "Missing"])
    severities = [d.severity for d in validate_all(config)]
    assert severities == sorted(severities, key=lambda s: s != "error")
    assert severities[0] == "error"


def test_component_from_path():
    model = base_model(parameters={"p": {"type": "constant", "value": 1}})
    assert component_from_path(model, ("nodes", 1, "cost")) == ("node", "Output")
    assert component_from_path(model, ("parameters", "p", "value")) == (
        "parameter",
        "p",
    )
    assert component_from_path(model, ("timestepper", "end")) is None
    assert component_from_path(model, ("nodes", 9)) is None


def test_real_test_model_has_no_errors():
    config = ModelConfig(resolve_model_path("model_1.json"))
    assert messages(validate_all(config), "error") == []


def test_preflight_releases_the_solver_in_its_thread(monkeypatch, make_config):
    from pywr_editor.model import PreflightWorker, preflight

    class FakeModel:
        solver = object()

        def setup(self):
            pass

    model = FakeModel()
    monkeypatch.setattr(preflight, "load_pywr_model", lambda *args, **kwargs: model)
    results = []
    worker = PreflightWorker(base_model(), "model.json")
    worker.finished.connect(lambda error, elapsed: results.append(error))
    worker.run()

    assert results == [None]
    assert model.solver is None


def test_release_solver_ignores_failures():
    from pywr_editor.model.pywr_worker import release_solver

    class ReadOnlyModel:
        @property
        def solver(self):
            return object()

    release_solver(None)
    release_solver(ReadOnlyModel())


def split_model(node: dict, outputs: int = 2) -> dict:
    """A model with an Input, a split node and one Output for each slot."""
    names = [f"Out{i}" for i in range(outputs)]
    nodes = [
        {"name": "Input", "type": "Input", "max_flow": 5},
        {"name": "Split", **node},
    ] + [{"name": name, "type": "Output", "max_flow": 5, "cost": -10} for name in names]
    edges = [["Input", "Split"]] + [
        ["Split", name, f"s{i}", None] for i, name in enumerate(names)
    ]
    return base_model(nodes=nodes, edges=edges)


class TestEdgeLength:
    # a model with an edge of fewer than two items is refused when it is loaded
    @pytest.mark.parametrize(
        "edge", [["Input", "Output", "x"], ["Input", "Output", None, None, "x"]]
    )
    def test_edges_with_the_wrong_number_of_items_are_errors(self, make_config, edge):
        model = base_model()
        model["edges"] = [edge]
        errors = messages(validate_all(make_config(model)), "error")
        assert any("An edge has two items" in e for e in errors)
        assert any(f"The edge has {len(edge)} item" in e for e in errors)

    def test_diagnostic_points_to_the_edge(self, make_config):
        model = base_model()
        model["edges"] = [["Input", "Output"], ["Input", "Output", "x"]]
        found = [
            d
            for d in validate_all(make_config(model))
            if "An edge has two" in d.message
        ]
        assert [d.path for d in found] == [("edges", 1)]

    @pytest.mark.parametrize(
        "edge", [["Input", "Output"], ["Input", "Output", None, None]]
    )
    def test_two_and_four_item_edges_are_valid(self, make_config, edge):
        model = base_model()
        model["edges"] = [edge]
        assert not any(
            "An edge has two" in m for m in messages(validate_all(make_config(model)))
        )


class TestSplitNodes:
    @pytest.mark.parametrize("node_type", ["RiverSplit", "RiverSplitWithGauge"])
    @pytest.mark.parametrize("factors", [[], [1.0]])
    def test_fewer_than_two_factors_is_an_error(self, make_config, node_type, factors):
        node = {"type": node_type, "factors": factors, "slot_names": ["s0"]}
        if node_type == "RiverSplitWithGauge":
            node.update({"mrf": 1, "cost": 0})
        errors = messages(validate_all(make_config(split_model(node, 1))), "error")
        found = [e for e in errors if "A split needs at least two factors" in e]
        assert len(found) == 1
        assert f'"Split" has {len(factors)} factor' in found[0]

    def test_multi_split_link_with_one_factor(self, make_config):
        node = {
            "type": "MultiSplitLink",
            "nsteps": 1,
            "extra_slots": 0,
            "factors": [1.0],
            "slot_names": ["s0"],
        }
        errors = messages(validate_all(make_config(split_model(node, 1))), "error")
        assert any("A split needs at least two factors" in e for e in errors)

    def test_multi_split_link_factors_must_match_extra_slots(self, make_config):
        node = {
            "type": "MultiSplitLink",
            "nsteps": 1,
            "extra_slots": 2,
            "factors": [0.5, 0.5],
            "slot_names": ["s0", "s1", "s2"],
        }
        errors = messages(validate_all(make_config(split_model(node, 3))), "error")
        assert any(
            "extra_slots is 2" in e and "extra_slots + 1 (3)" in e for e in errors
        )

    def test_omitted_extra_slots_defaults_to_one(self, make_config):
        # pywr uses extra_slots=1: two factors are valid, three are not
        valid = {
            "type": "MultiSplitLink",
            "nsteps": 1,
            "factors": [0.5, 0.5],
            "slot_names": ["s0", "s1"],
        }
        errors = messages(validate_all(make_config(split_model(valid, 2))), "error")
        assert not any("extra_slots" in e for e in errors)
        invalid = {**valid, "factors": [0.2, 0.3, 0.5], "slot_names": ["a", "b", "c"]}
        errors = messages(validate_all(make_config(split_model(invalid, 3))), "error")
        found = [e for e in errors if "extra_slots is 1 (the default)" in e]
        assert len(found) == 1 and "extra_slots + 1 (2)" in found[0]

    @pytest.mark.parametrize(
        "node",
        [
            {"type": "RiverSplit", "factors": [0.5, 0.5], "slot_names": ["s0", "s1"]},
            {
                "type": "MultiSplitLink",
                "nsteps": 1,
                "extra_slots": 1,
                "factors": [0.5, 0.5],
                "slot_names": ["s0", "s1"],
            },
            # factors defined with parameters or missing are not checked
            {
                "type": "RiverSplit",
                "factors": ["a", "b", "c"],
                "slot_names": ["s0", "s1", "s2"],
            },
            {"type": "RiverSplitWithGauge", "mrf": 1, "cost": 0, "slot_names": []},
        ],
    )
    def test_valid_splits_have_no_new_message(self, make_config, node):
        outputs = len(node.get("slot_names", [])) or 1
        model = split_model(node, outputs)
        found = messages(validate_all(make_config(model)))
        assert not any("factor" in m for m in found), found

    def test_node_type_is_not_case_sensitive(self, make_config):
        node = {"type": "riversplitnode", "factors": [1.0], "slot_names": ["s0"]}
        errors = messages(validate_all(make_config(split_model(node, 1))), "error")
        assert any("A split needs at least two factors" in e for e in errors)


class TestRulesMatchThePywrEngine:
    """The engine refuses the models that the checks report as errors."""

    @staticmethod
    def load(model: dict) -> None:
        pywr_model = pytest.importorskip("pywr.model")
        pywr_model.Model.load(json.loads(json.dumps(model))).run()

    @pytest.mark.parametrize(
        "edge",
        [["Input"], ["Input", "Output", "x"], ["Input", "Output", None, None, "x"]],
    )
    def test_engine_refuses_bad_edge_lengths(self, edge):
        model = base_model()
        model["edges"] = [edge]
        with pytest.raises((ValueError, IndexError)):
            self.load(model)

    def test_engine_refuses_one_factor(self):
        node = {"type": "RiverSplit", "factors": [1.0], "slot_names": ["s0"]}
        with pytest.raises(ValueError, match="extra_slots"):
            self.load(split_model(node, 1))

    def test_engine_refuses_mismatched_multi_split_factors(self):
        node = {
            "type": "MultiSplitLink",
            "nsteps": 1,
            "extra_slots": 2,
            "factors": [0.5, 0.5],
            "slot_names": ["s0", "s1", "s2"],
        }
        with pytest.raises(ValueError, match="factors"):
            self.load(split_model(node, 3))

    def test_engine_accepts_the_valid_cases(self):
        node = {"type": "RiverSplit", "factors": [0.5, 0.5], "slot_names": ["s0", "s1"]}
        self.load(split_model(node, 2))
