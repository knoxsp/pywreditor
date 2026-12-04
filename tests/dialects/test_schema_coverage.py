import json
import tempfile
from pathlib import Path

from pywr_editor.dialects.next.coverage import (
    KNOWN_GAPS,
    schema_gaps,
    unexpected_gaps,
)
from pywr_editor.dialects.next.schema import NextSchema, bundled_schema
from pywr_editor.dialects.next.validation import (
    schema_info,
    unknown_types,
    validate_all,
    validate_schema,
)
from pywr_editor.model import ModelConfig
from pywr_editor.utils.pywr_version import (
    compare_versions,
    pywr_next_versions,
    schema_version_notice,
)
from tests.utils import model_path

NEXT_MODELS = model_path() / "pywr_next"


def test_every_node_type_of_the_schema_is_covered():
    """
    Fails when the bundled schema has a node type that the tables of the editor lack.
    See docs/updating-the-pywr-next-schema.md.
    """
    assert unexpected_gaps() == {}


def test_the_known_gaps_are_real():
    gaps = schema_gaps()
    for kind, types in KNOWN_GAPS.items():
        assert set(types) <= set(gaps[kind]), kind


def test_a_new_node_type_is_found():
    schema = bundled_schema().schema
    new = json.loads(json.dumps(schema))
    node_variants = new["$defs"]["Node"]["oneOf"]
    variant = json.loads(json.dumps(node_variants[0]))
    variant["properties"]["type"]["const"] = "BrandNewNode"
    node_variants.append(variant)
    gaps = unexpected_gaps(NextSchema(new))
    assert gaps == {
        "ungrouped": ["BrandNewNode"],
        "no_role": ["BrandNewNode"],
        "no_shape": ["BrandNewNode"],
    }


def model_with_new_types() -> dict:
    model = json.loads((NEXT_MODELS / "simple1.json").read_text())
    network = model["network"]
    network["nodes"].append(
        {
            "meta": {"name": "future", "position": {"schematic": [10, 10]}},
            "type": "FutureNode",
            "setting": {"a": [1, 2]},
        }
    )
    network["edges"].append({"from_node": "future", "to_node": "demand1"})
    network["parameters"].append(
        {"meta": {"name": "newparam"}, "type": "FutureParameter", "x": 1}
    )
    network["outputs"].append(
        {"meta": {"name": "newout"}, "type": "FutureOutput", "metric_set": "all"}
    )
    return model


class TestUnknownTypes:
    def test_each_component_with_an_unknown_type_has_one_warning(self):
        found = unknown_types(model_with_new_types())
        assert {(d.component, d.path[1]) for d in found} == {
            (("node", "future"), "nodes"),
            (("parameter", "newparam"), "parameters"),
            (("output", "newout"), "outputs"),
        }
        assert {d.severity for d in found} == {"warning"}
        assert all(d.path[-1] == "type" for d in found)
        assert all(schema_info()["pywr_version"] in d.message for d in found)

    def test_the_schema_errors_of_the_component_are_not_reported(self):
        diagnostics = validate_schema(model_with_new_types())
        assert {d.severity for d in diagnostics} == {"warning"}
        assert len(diagnostics) == 3

    def test_a_model_with_known_types_has_none(self):
        model = json.loads((NEXT_MODELS / "simple1.json").read_text())
        assert unknown_types(model) == []

    def test_a_real_error_next_to_an_unknown_type_is_still_reported(self):
        model = model_with_new_types()
        model["network"]["nodes"][0]["max_flow"] = "not a metric"
        errors = [d for d in validate_schema(model) if d.severity == "error"]
        assert [d.path[:3] for d in errors] == [("network", "nodes", 0)]

    def test_the_other_checks_still_run(self):
        model = model_with_new_types()
        model["network"]["edges"].append({"from_node": "future", "to_node": "nope"})
        messages = [d.message for d in validate_all(model)]
        assert any('"nope" does not exist' in m for m in messages)

    def test_the_model_opens_and_is_saved_unchanged(self):
        model = model_with_new_types()
        folder = Path(tempfile.mkdtemp())
        path = folder / "future.json"
        path.write_text(json.dumps(model, indent=2))
        config = ModelConfig(str(path))
        assert config.is_valid(), config.load_error
        assert "future" in config.nodes.names
        assert config.clean_json == model
        config.save()
        assert json.loads(path.read_text()) == model


class TestVersions:
    def test_the_order_of_versions(self):
        assert compare_versions("2.0.0rc1", "2.0.0rc1") == 0
        assert compare_versions("2.0.0", "2.0.0rc1") == 1
        assert compare_versions("2.0.0rc2", "2.0.0rc1") == 1
        assert compare_versions("2.0.0b3", "2.0.0rc1") == -1
        assert compare_versions("2.0.0a2", "2.0.0b1") == -1
        assert compare_versions("2.1.0", "2.0.0") == 1
        assert compare_versions("2.0", "2.0.0") == 0
        assert compare_versions("1.31.1", "2.0.0rc1") == -1

    def test_no_notice_when_the_versions_agree(self):
        assert schema_version_notice("2.0.0rc1", {}) is None
        assert schema_version_notice("2.0.0rc1", {"env": "2.0.0rc1"}) is None

    def test_a_newer_version_is_reported(self):
        text = schema_version_notice("2.0.0rc1", {"the environment x": "2.1.0"})
        assert "pywr 2.1.0 in the environment x is newer" in text
        assert "do not know" in text or "does not know" in text

    def test_an_older_version_is_reported(self):
        text = schema_version_notice(
            "2.0.0rc1", {"the Python of the editor": "2.0.0b3"}
        )
        assert "older than the schema" in text

    def test_both_are_reported(self):
        text = schema_version_notice("2.0.0rc1", {"a": "2.1.0", "b": "2.0.0b3"})
        assert "newer" in text and "older" in text

    def test_pywr_v1_is_not_a_pywr_next_version(self, monkeypatch):
        monkeypatch.setattr(
            "pywr_editor.utils.pywr_version.installed_pywr_version", lambda: "1.31.1"
        )
        monkeypatch.setattr(
            "pywr_editor.environments.installed_environments", lambda: []
        )
        assert pywr_next_versions() == {}

    def test_the_editor_environment_and_the_managed_environments_are_listed(
        self, monkeypatch, tmp_path
    ):
        from pywr_editor.environments import PywrEnvironment

        monkeypatch.setattr(
            "pywr_editor.utils.pywr_version.installed_pywr_version", lambda: "2.1.0"
        )
        monkeypatch.setattr(
            "pywr_editor.environments.installed_environments",
            lambda: [PywrEnvironment("2.0.0rc1", tmp_path)],
        )
        found = pywr_next_versions()
        assert found == {
            "the Python of the editor": "2.1.0",
            "the environment pywr-2.0.0rc1": "2.0.0rc1",
        }

    def test_the_validation_note_names_a_mismatch(self, monkeypatch):
        from pywr_editor.dialects import get_dialect

        monkeypatch.setattr(
            "pywr_editor.utils.pywr_version.pywr_next_versions",
            lambda: {"the Python of the editor": "2.1.0"},
        )
        note = get_dialect("next").validation_note()
        assert "Note: pywr 2.1.0" in note
        monkeypatch.setattr("pywr_editor.utils.pywr_version.pywr_next_versions", dict)
        assert "Note" not in get_dialect("next").validation_note()
