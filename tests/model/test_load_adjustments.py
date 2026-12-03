import json

import pytest

from pywr_editor.model import ModelConfig


def full_model() -> dict:
    """A model that needs no adjustment when it is opened."""
    return {
        "metadata": {
            "title": "Test",
            "description": "A test model",
            "minimum_version": "1.19.0",
        },
        "timestepper": {"start": "2020-01-01", "end": "2020-01-10", "timestep": 1},
        "nodes": [
            {"name": "Input", "type": "Input", "max_flow": 5},
            {"name": "Output", "type": "Output", "max_flow": 5, "cost": -10},
        ],
        "edges": [["Input", "Output"]],
        "includes": [],
        "scenarios": [],
        "parameters": {},
        "recorders": {},
        "tables": {},
    }


@pytest.fixture
def load(tmp_path):
    def _load(model: dict) -> tuple[ModelConfig, str]:
        file = tmp_path / "model.json"
        file.write_text(json.dumps(model, indent=2))
        text = file.read_text()
        config = ModelConfig(str(file))
        assert config.load_error is None
        return config, text

    return _load


class TestLoadAdjustments:
    def test_a_complete_model_has_no_adjustment(self, load):
        config, _ = load(full_model())
        assert config.load_adjustments == []

    def test_missing_sections_are_listed(self, load):
        model = full_model()
        for key in ["parameters", "recorders", "tables", "includes", "scenarios"]:
            del model[key]
        config, _ = load(model)
        assert config.load_adjustments == [
            "Added the empty sections includes, scenarios, parameters, recorders, "
            "tables"
        ]

    def test_one_missing_section(self, load):
        model = full_model()
        del model["tables"]
        config, _ = load(model)
        assert config.load_adjustments == ["Added the empty section tables"]

    def test_the_editor_data_is_not_listed(self, load):
        # the "pywr_editor" key is always added and is not part of the model for the
        # user
        config, _ = load(full_model())
        assert "pywr_editor" in config.json
        assert config.load_adjustments == []

    def test_metadata_defaults_are_listed(self, load):
        model = full_model()
        del model["metadata"]["title"]
        model["metadata"]["description"] = 5
        config, _ = load(model)
        assert config.load_adjustments == [
            'Set the metadata title to "Untitled", description to "Missing '
            'description", as the model has no valid value'
        ]
        assert config.json["metadata"]["title"] == "Untitled"

    def test_legacy_positions_are_counted(self, load):
        model = full_model()
        for node in model["nodes"]:
            node["position"] = {"editor_position": [10, 20]}
        config, _ = load(model)
        assert config.load_adjustments == [
            "Moved the schematic position of 2 nodes from the key "
            "editor_position to schematic"
        ]
        assert config.json["nodes"][0]["position"] == {"schematic": [10, 20]}

    def test_one_legacy_position(self, load):
        model = full_model()
        model["nodes"][0]["position"] = {"editor_position": [10, 20]}
        config, _ = load(model)
        assert config.load_adjustments == [
            "Moved the schematic position of 1 node from the key editor_position "
            "to schematic"
        ]

    @pytest.mark.parametrize("invalid", [None, [1], "x", [1, 2, 3]])
    def test_an_invalid_legacy_position_is_removed_not_moved(self, load, invalid):
        model = full_model()
        model["nodes"][0]["position"] = {"editor_position": invalid}
        config, _ = load(model)
        assert config.load_adjustments == [
            "Removed the invalid key editor_position of 1 node"
        ]
        assert "editor_position" not in config.json["nodes"][0]["position"]

    def test_valid_and_invalid_legacy_positions_are_counted_apart(self, load):
        model = full_model()
        model["nodes"][0]["position"] = {"editor_position": [1, 2]}
        model["nodes"][1]["position"] = {"editor_position": None}
        config, _ = load(model)
        assert config.load_adjustments == [
            "Moved the schematic position of 1 node from the key editor_position "
            "to schematic",
            "Removed the invalid key editor_position of 1 node",
        ]

    def test_all_adjustments_are_reported_in_order(self, load):
        model = full_model()
        del model["recorders"]
        del model["metadata"]["title"]
        model["nodes"][0]["position"] = {"editor_position": [1, 2]}
        config, _ = load(model)
        assert [a.split(" ")[0] for a in config.load_adjustments] == [
            "Added",
            "Moved",
            "Set",
        ]

    def test_the_file_is_not_changed_by_opening_it(self, load, tmp_path):
        model = {"nodes": [], "edges": []}
        config, text = load(model)
        assert config.load_adjustments
        assert config.has_changes is True
        assert (tmp_path / "model.json").read_text() == text

    def test_a_new_model_has_no_adjustment(self):
        assert ModelConfig().load_adjustments == []
