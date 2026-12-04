import copy
import itertools
import json
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from pywr_editor.model import ModelConfig

"""
 The scenarios a run uses, chosen without changing the model file. The choice is kept
 in the settings of the model and applied to a copy of the model that is run:

   - pywr v1: the combinations of the chosen scenarios are set as the
     "scenario_combinations" of the copy (the model's own combinations are filtered);
   - pywr-next: the chosen scenarios of a group become its "subset" (the model's own
     combinations are filtered).

 No Qt in this module.
"""

Selection = dict[str, list[int]]
""" The scenarios chosen, by the name of the scenario (pywr v1) or group (pywr-next).
Only the scenarios that are restricted are in it """


@dataclass(frozen=True)
class ScenarioInfo:
    """A scenario (pywr v1) or group of scenarios (pywr-next) of a model."""

    name: str
    indices: list[int]
    """ The scenarios the model runs by default, as indexes of the whole set """
    labels: dict[int, str] = field(default_factory=dict)
    """ The label of the scenarios that have one """
    size: int = 0
    """ The size of the whole set """

    def label(self, index: int) -> str:
        """The label of a scenario, or its index if it has none."""
        return self.labels.get(index, str(index))


def _is_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def available_scenarios(model_config: "ModelConfig") -> list[ScenarioInfo]:
    """
    Lists the scenarios that a model runs by default.
    :param model_config: The model configuration.
    :return: The scenarios, in the order of the model. Those that are not valid are
    left out.
    """
    if model_config.dialect.key == "next":
        return _next_scenarios(model_config.json.get("scenarios"))
    return _v1_scenarios(model_config.json.get("scenarios"))


def _v1_scenarios(scenarios: Any) -> list[ScenarioInfo]:
    found = []
    for scenario in scenarios if isinstance(scenarios, list) else []:
        if not isinstance(scenario, dict):
            continue
        name, size = scenario.get("name"), scenario.get("size")
        if not isinstance(name, str) or not _is_int(size) or size < 1:
            continue
        indices = list(range(size))
        values = scenario.get("slice")
        if (
            isinstance(values, list)
            and values
            and all(v is None or _is_int(v) for v in values)
        ):
            try:
                indices = indices[slice(*values)]
            except ValueError:
                pass
        names = scenario.get("ensemble_names")
        labels = (
            {i: str(n) for i, n in enumerate(names)}
            if isinstance(names, list) and len(names) == size
            else {}
        )
        found.append(ScenarioInfo(name, indices, labels, size))
    return found


def _next_scenarios(domain: Any) -> list[ScenarioInfo]:
    from pywr_editor.dialects.next.scenarios import groups_of, subset_indices

    found = []
    for group in groups_of(domain):
        name, size = group.get("name"), group.get("size")
        indices = subset_indices(group)
        if not isinstance(name, str) or not _is_int(size) or not indices:
            continue
        names = group.get("labels")
        labels = (
            {i: str(n) for i, n in enumerate(names)}
            if isinstance(names, list) and len(names) == size
            else {}
        )
        found.append(ScenarioInfo(name, list(indices), labels, size))
    return found


def prune(selection: Any, available: list[ScenarioInfo]) -> Selection:
    """
    Drops what the model no longer has from a saved choice: scenarios that were
    removed, indexes that are no longer run, and choices that restrict nothing.
    :param selection: The saved choice.
    :param available: The scenarios of the model.
    :return: The choice that still applies. A choice of no scenario of a set is
    dropped too, as a run needs at least one.
    """
    if not isinstance(selection, dict):
        return {}
    by_name = {s.name: s for s in available}
    pruned = {}
    for name, chosen in selection.items():
        info = by_name.get(name)
        if info is None or not isinstance(chosen, list):
            continue
        kept = sorted({i for i in chosen if _is_int(i) and i in info.indices})
        if kept and kept != sorted(info.indices):
            pruned[name] = kept
    return pruned


def count_combinations(model_config: "ModelConfig", selection: Selection) -> int:
    """
    Counts the combinations a run would use.
    :param model_config: The model configuration.
    :param selection: The choice, already pruned.
    :return: The number of combinations.
    """
    available = available_scenarios(model_config)
    model = apply_selection(
        model_config.dialect.key, model_config.clean_json, selection
    )
    if model_config.dialect.key == "next":
        from pywr_editor.dialects.next.scenarios import total_scenarios

        return total_scenarios(model.get("scenarios")) or 0
    combinations = model.get("scenario_combinations")
    if combinations:
        return len(combinations)
    count = 1
    for info in available:
        count *= len(info.indices)
    return count


def apply_selection(dialect_key: str, model: dict, selection: Selection) -> dict:
    """
    Applies a choice to a copy of a model.
    :param dialect_key: "v1" or "next".
    :param model: The model dictionary, which is not changed.
    :param selection: The choice, already pruned.
    :return: The model to run.
    """
    model = copy.deepcopy(model)
    if not selection:
        return model
    if dialect_key == "next":
        _apply_next(model, selection)
    else:
        _apply_v1(model, selection)
    return model


def _apply_v1(model: dict, selection: Selection) -> None:
    infos = _v1_scenarios(model.get("scenarios"))
    existing = model.get("scenario_combinations")
    if isinstance(existing, list) and existing:
        rows = [
            row
            for row in existing
            if isinstance(row, list)
            and all(
                row[n] in selection[info.name]
                for n, info in enumerate(infos)
                if info.name in selection and n < len(row)
            )
        ]
    else:
        rows = [
            list(row)
            for row in itertools.product(
                *[selection.get(info.name, info.indices) for info in infos]
            )
        ]
    model["scenario_combinations"] = rows


def _apply_next(model: dict, selection: Selection) -> None:
    domain = model.get("scenarios")
    if not isinstance(domain, dict):
        return
    groups = [g for g in domain.get("groups") or [] if isinstance(g, dict)]
    for group in groups:
        chosen = selection.get(group.get("name"))
        if chosen is not None:
            group["subset"] = {"type": "Indices", "indices": list(chosen)}
    combinations = domain.get("combinations")
    if combinations:
        kept = []
        for combination in combinations:
            if not isinstance(combination, list):
                continue
            if all(
                _combination_index(value, group) in selection[group["name"]]
                for value, group in zip(combination, groups)
                if group.get("name") in selection
            ):
                kept.append(combination)
        domain["combinations"] = kept


def _combination_index(value: Any, group: dict) -> int | None:
    if _is_int(value):
        return value
    labels = group.get("labels") or []
    return labels.index(value) if value in labels else None


def describe(selection: Selection, available: list[ScenarioInfo]) -> str:
    """
    Summarises a choice for a tooltip or a message.
    :param selection: The choice, already pruned.
    :param available: The scenarios of the model.
    :return: For example "Climate: 2 of 5 (dry, wet); Demand: all".
    """
    parts = []
    for info in available:
        chosen = selection.get(info.name)
        if chosen is None:
            parts.append(f"{info.name}: all {len(info.indices)}")
        else:
            labels = ", ".join(info.label(i) for i in chosen[:4])
            more = ", ..." if len(chosen) > 4 else ""
            parts.append(
                f"{info.name}: {len(chosen)} of {len(info.indices)} ({labels}{more})"
            )
    return "; ".join(parts)


def load_selection(raw: str) -> Selection:
    """
    Reads a saved choice.
    :param raw: The JSON text from the settings.
    :return: The choice, empty if the text is not valid.
    """
    try:
        value = json.loads(raw) if raw else {}
    except ValueError:
        return {}
    return value if isinstance(value, dict) else {}


def run_model(
    model_config: "ModelConfig", raw_selection: str
) -> tuple[dict, Selection]:
    """
    Builds the model that a run uses.
    :param model_config: The model configuration.
    :param raw_selection: The choice saved in the settings, as JSON.
    :return: The model to run, and the choice that was applied (empty if the run uses
    every scenario of the model). The model file and the model of the editor are not
    changed.
    """
    selection = prune(load_selection(raw_selection), available_scenarios(model_config))
    model = apply_selection(
        model_config.dialect.key, model_config.clean_json, selection
    )
    return model, selection
