import copy
import json
import random

import pytest

from pywr_editor.model.change_log import ChangeLog, diff
from pywr_editor.model.change_patch import PatchError, apply_changes


def roundtrip(old: dict, new: dict) -> None:
    """Applies the diff of two models forwards and backwards."""
    changes = list(diff(old, new))
    forward = copy.deepcopy(old)
    apply_changes(forward, changes)
    # the order of the keys and the items is restored too
    assert json.dumps(forward) == json.dumps(new)
    backward = copy.deepcopy(new)
    apply_changes(backward, changes, reverse=True)
    assert json.dumps(backward) == json.dumps(old)


class TestPatch:
    def test_scalar_and_dictionary(self):
        roundtrip(
            {"a": 1, "b": {"c": 2, "d": [1, 2]}, "e": "x"},
            {"a": 5, "b": {"c": 2, "d": [1, 3], "f": 0}, "g": None},
        )

    def test_dictionary_order_is_restored(self):
        roundtrip({"a": 1, "b": 2, "c": 3, "d": 4}, {"b": 2, "x": 0, "d": 4, "y": 1})

    def test_named_items(self):
        old = [{"name": n, "v": i} for i, n in enumerate("ABCDEF")]
        new = [old[0], {"name": "X", "v": 9}, old[2], old[4], {"name": "Y"}, old[5]]
        roundtrip({"nodes": old}, {"nodes": new})

    def test_reordered_items(self):
        old = [{"name": n} for n in "ABCD"]
        new = [{"name": n} for n in "DBAC"]
        roundtrip({"nodes": old}, {"nodes": new})
        roundtrip({"nodes": old}, {"nodes": new[:3] + [{"name": "Z"}]})

    def test_edges(self):
        roundtrip(
            {"edges": [["A", "B"], ["B", "C"], ["C", "D"], ["B", "C"]]},
            {"edges": [["B", "C"], ["X", "Y"], ["C", "D"]]},
        )

    def test_type_change(self):
        roundtrip({"a": 1, "b": {"x": 1}}, {"a": True, "b": [1, 2]})

    def test_does_not_alias_values(self):
        old = {"nodes": []}
        new = {"nodes": [{"name": "A", "v": [1]}]}
        changes = list(diff(old, new))
        model = copy.deepcopy(old)
        apply_changes(model, changes)
        model["nodes"][0]["v"].append(2)
        assert changes[0].new == {"name": "A", "v": [1]}

    def test_model_is_untouched_when_the_changes_do_not_match(self):
        changes = list(
            diff({"nodes": [{"name": "A"}, {"name": "B"}]}, {"nodes": [{"name": "A"}]})
        )
        model = {"nodes": [{"name": "A"}, {"name": "C"}], "x": 1}
        before = copy.deepcopy(model)
        with pytest.raises(PatchError):
            apply_changes(model, changes)
        assert model == before

        # the change of a node that does not exist anymore
        changes = list(
            diff({"nodes": [{"name": "A", "v": 1}]}, {"nodes": [{"name": "A", "v": 2}]})
        )
        model = {"nodes": [{"name": "B"}]}
        with pytest.raises(PatchError):
            apply_changes(model, changes)
        assert model == {"nodes": [{"name": "B"}]}

    def test_values_that_differ_from_the_recorded_ones_are_not_overwritten(self):
        changes = list(diff({"a": {"size": 1}}, {"a": {"size": 2}}))
        # undoing a change of 1 -> 2 must not overwrite a value that is now 99
        model = {"a": {"size": 99}}
        with pytest.raises(PatchError):
            apply_changes(model, changes, reverse=True)
        assert model == {"a": {"size": 99}}
        # the type is checked too
        model = {"a": {"size": 2.0}}
        with pytest.raises(PatchError):
            apply_changes(model, changes, reverse=True)
        # redoing needs the value that was there before
        with pytest.raises(PatchError):
            apply_changes({"a": {"size": 3}}, changes)

    def test_missing_property_is_not_created(self):
        changes = list(diff({"a": {"size": 1}}, {"a": {"size": 2}}))
        model = {"a": {}}
        with pytest.raises(PatchError):
            apply_changes(model, changes, reverse=True)
        assert model == {"a": {}}

    def test_removed_item_must_be_the_recorded_one(self):
        changes = list(diff({"nodes": [{"name": "A", "v": 1}]}, {"nodes": []}))
        # the node was edited after: the redo must not delete the edited node
        model = {"nodes": [{"name": "A", "v": 2}]}
        with pytest.raises(PatchError):
            apply_changes(model, changes)
        assert model == {"nodes": [{"name": "A", "v": 2}]}

    @pytest.mark.parametrize("field", ["name", "id"])
    def test_an_existing_name_is_not_inserted_again(self, field):
        old = {"items": [{field: "A", "v": 1}, {field: "B"}]}
        new = {"items": [{field: "B"}]}
        changes = list(diff(old, new))
        # undo the removal of A, when the model has an A already
        for existing in ({field: "A", "v": 1}, {field: "A", "v": 5}):
            model = {"items": [{field: "B"}, existing]}
            before = copy.deepcopy(model)
            with pytest.raises(PatchError, match="already"):
                apply_changes(model, changes, reverse=True)
            assert model == before

        # the same applies to the redo of an addition
        added = list(diff(new, old))
        model = {"items": [{field: "A"}, {field: "B"}]}
        with pytest.raises(PatchError, match="already"):
            apply_changes(model, added)
        assert model == {"items": [{field: "A"}, {field: "B"}]}

    def test_equal_items_without_a_name_can_be_inserted_again(self):
        # the edges are identified by their content, and can be repeated
        old = {"edges": [["A", "B"], ["A", "B"], ["B", "C"]]}
        new = {"edges": [["A", "B"], ["B", "C"]]}
        changes = list(diff(old, new))
        model = copy.deepcopy(new)
        apply_changes(model, changes, reverse=True)
        assert model == old

    def test_the_order_must_be_the_recorded_one(self):
        old = {"nodes": [{"name": "A"}, {"name": "B"}, {"name": "C"}]}
        new = {"nodes": [{"name": "C"}, {"name": "A"}, {"name": "B"}]}
        changes = list(diff(old, new))
        with pytest.raises(PatchError):
            apply_changes(
                {"nodes": [{"name": "B"}, {"name": "A"}, {"name": "C"}]}, changes
            )

    def test_groups_are_applied_all_or_none(self):
        from pywr_editor.model.change_patch import apply_change_groups

        first = list(diff({"s": []}, {"s": [{"name": "a"}]}))
        second = list(
            diff({"s": [{"name": "a"}]}, {"s": [{"name": "a"}, {"name": "b"}]})
        )
        # "a" disappeared, so the first group cannot be undone after the second
        model = {"s": [{"name": "b"}]}
        before = copy.deepcopy(model)
        with pytest.raises(PatchError):
            apply_change_groups(model, [first, second], reverse=True)
        assert model == before


def random_model(rng: random.Random) -> dict:
    names = list("ABCDEFGHIJ")
    rng.shuffle(names)
    return {
        "metadata": {"title": "t", "n": rng.randint(0, 3)},
        "nodes": [
            {"name": n, "v": rng.randint(0, 3), "p": {"x": rng.randint(0, 2)}}
            for n in names[: rng.randint(0, 8)]
        ],
        "edges": [
            [rng.choice("ABC"), rng.choice("DEF")] for _ in range(rng.randint(0, 6))
        ],
        "parameters": {
            f"p{i}": {"v": rng.randint(0, 2)} for i in range(5) if rng.random() < 0.6
        },
        "scenarios": [
            {"name": f"s{i}", "size": i} for i in range(3) if rng.random() < 0.7
        ],
        "list": [rng.randint(0, 3) for _ in range(rng.randint(0, 4))],
    }


class TestRandomised:
    @pytest.mark.parametrize("seed", range(300))
    def test_roundtrip(self, seed):
        rng = random.Random(seed)
        roundtrip(random_model(rng), random_model(rng))


class TestChangeLogDoesNotAlias:
    def test_logged_values_are_not_altered_by_later_edits(self):
        model = {"nodes": []}
        log = ChangeLog()
        log.start(model)
        model["nodes"].append({"name": "A", "max_flow": 1})
        first = log.record(model)
        model["nodes"][0]["max_flow"] = 99
        log.record(model)
        assert first.changes[0].new == {"name": "A", "max_flow": 1}
