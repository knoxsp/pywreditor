import copy
import difflib
from collections.abc import Callable
from typing import TYPE_CHECKING, Any

from PySide6.QtGui import QUndoCommand

if TYPE_CHECKING:
    from pywr_editor.model import ModelConfig

"""
 Repairs of the references to components that do not exist: the reference is pointed
 at the most similar existing name, or the missing component is created.
"""

SIMILARITY_CUTOFF = 0.6
""" The minimum similarity (0 to 1) for a name to be proposed """
CREATABLE_KINDS = ("parameter", "scenario")
""" The kinds of component that can be created from the name alone """


def component_names(model_config: "ModelConfig", kind: str) -> list[str]:
    """
    Returns the names of the components of a kind.
    :param model_config: The model configuration.
    :param kind: "node", "parameter", "table" or "scenario".
    :return: The names.
    """
    if kind == "scenario":
        return [
            s["name"]
            for s in model_config.scenarios.get_all() or []
            if isinstance(s, dict) and isinstance(s.get("name"), str)
        ]
    section = {
        "node": model_config.nodes,
        "parameter": model_config.parameters,
        "table": model_config.tables,
    }[kind]
    return list(section.names or [])


def similar_name(name: str, candidates: list[str]) -> str | None:
    """
    Finds the name that is the most similar to a missing one.
    :param name: The missing name.
    :param candidates: The names that exist.
    :return: The candidate that differs only by case if there is one, otherwise the
    most similar one above the cutoff, or None.
    """
    for candidate in candidates:
        if candidate != name and candidate.lower() == name.lower():
            return candidate
    matches = difflib.get_close_matches(
        name, [c for c in candidates if c != name], n=1, cutoff=SIMILARITY_CUTOFF
    )
    return matches[0] if matches else None


def new_component(kind: str, name: str) -> dict:
    """
    Returns the definition of the component to create for a missing name.
    :param kind: One of CREATABLE_KINDS.
    :param name: The name.
    :return: A constant parameter of value 0, or a scenario of size 1.
    """
    if kind == "parameter":
        return {"type": "constant", "value": 0}
    if kind == "scenario":
        return {"name": name, "size": 1}
    raise ValueError(f"A {kind} cannot be created from its name")


LIST_SECTIONS = ("nodes", "scenarios")
""" The sections of the model that are lists of dictionaries with a "name" """


def value_at(model: dict, path: tuple[str | int, ...]) -> Any:
    """Returns the value at a path of the model dictionary."""
    value = model
    for key in path:
        value = value[key]
    return value


def set_value_at(model: dict, path: tuple[str | int, ...], new: Any) -> None:
    """Sets the value at a path of the model dictionary."""
    value_at(model, path[:-1])[path[-1]] = new


def owner_name(model: dict, path: tuple[str | int, ...]) -> str | None:
    """
    Returns the name of the node or scenario that owns the value at a path.
    :param model: The model dictionary.
    :param path: The path to the value.
    :return: The name, or None if the path is not in a node or a scenario.
    """
    if len(path) < 2 or path[0] not in LIST_SECTIONS or not isinstance(path[1], int):
        return None
    try:
        item = model[path[0]][path[1]]
    except (KeyError, IndexError, TypeError):
        return None
    name = item.get("name") if isinstance(item, dict) else None
    return name if isinstance(name, str) else None


def locate(
    model: dict, path: tuple[str | int, ...], owner: str | None, current: Any
) -> tuple[str | int, ...] | None:
    """
    Finds where a reference is now. The index of a node or a scenario in its list
    changes when another one is deleted, restored or added, so the owner is found by
    its name.
    :param model: The model dictionary.
    :param path: The path where the reference was.
    :param owner: The name of the node or scenario that owns the reference, if any.
    :param current: The value the reference is expected to have.
    :return: The path, or None if the owner or the reference cannot be found, or the
    reference does not have the expected value.
    """
    if owner is not None:
        items = model.get(path[0])
        if not isinstance(items, list):
            return None
        matches = [
            i
            for i, item in enumerate(items)
            if isinstance(item, dict) and item.get("name") == owner
        ]
        if len(matches) != 1:
            return None
        path = (path[0], matches[0], *path[2:])
    try:
        found = value_at(model, path) == current
    except (KeyError, IndexError, TypeError):
        return None
    return path if found else None


class SetReferenceCommand(QUndoCommand):
    """Undo command to point a reference at another component."""

    def __init__(
        self,
        model_config: "ModelConfig",
        path: tuple[str | int, ...],
        kind: str,
        new_name: str,
        refresh: Callable[[], None] | None = None,
    ):
        """
        Initialises the command.
        :param model_config: The model configuration.
        :param path: The path to the name of the component in the model dictionary.
        :param kind: The kind of the referenced component.
        :param new_name: The new name.
        :param refresh: Called after the command is applied or undone, to update the
        widgets that show the model, such as the components tree. Optional.
        """
        super().__init__()
        self.model_config = model_config
        self.path = path
        self.new_name = new_name
        self.old_name = value_at(model_config.json, path)
        self.owner = owner_name(model_config.json, path)
        self.refresh = refresh
        self.applied = False
        self.setText(f'pointed a reference at the {kind} "{new_name}"')

    def _change(self, before: str, after: str) -> bool:
        """
        Changes the reference, which is found by the name of its owner.
        :return: Whether it was changed. It is not if the model was changed in a way
        that the reference is not where it was or does not have the value expected.
        """
        path = locate(self.model_config.json, self.path, self.owner, before)
        if path is None:
            return False
        set_value_at(self.model_config.json, path, after)
        self.path = path
        self.model_config.has_changed()
        if self.refresh is not None:
            self.refresh()
        return True

    def redo(self) -> None:
        self.applied = self._change(self.old_name, self.new_name)

    def undo(self) -> None:
        if self.applied:
            self._change(self.new_name, self.old_name)
            self.applied = False


class CreateComponentCommand(QUndoCommand):
    """Undo command to create a component that is referenced but does not exist."""

    def __init__(
        self,
        model_config: "ModelConfig",
        kind: str,
        name: str,
        refresh: Callable[[], None] | None = None,
    ):
        """
        Initialises the command.
        :param model_config: The model configuration.
        :param kind: One of CREATABLE_KINDS.
        :param name: The name of the component to create.
        :param refresh: Called after the command is applied or undone, to update the
        widgets that show the model, such as the components tree. Optional.
        """
        super().__init__()
        self.model_config = model_config
        self.kind = kind
        self.name = name
        self.definition = new_component(kind, name)
        self.refresh = refresh
        self.created = False
        self.setText(f'created the {kind} "{name}"')

    @property
    def section(self):
        if self.kind == "parameter":
            return self.model_config.parameters
        return self.model_config.scenarios

    def current_definition(self) -> dict | None:
        """The definition of the component in the model, or None if it does not exist."""
        json = self.model_config.json
        if self.kind == "parameter":
            definition = (json.get("parameters") or {}).get(self.name)
            return definition if isinstance(definition, dict) else None
        for scenario in json.get("scenarios") or []:
            if isinstance(scenario, dict) and scenario.get("name") == self.name:
                return scenario
        return None

    def redo(self) -> None:
        # a component of the same name that was created since is not overwritten
        if self.current_definition() is not None:
            self.created = False
            return
        self.section.update(self.name, copy.deepcopy(self.definition))
        self.created = True
        if self.refresh is not None:
            self.refresh()

    def undo(self) -> None:
        if not self.created:
            return
        current = self.current_definition()
        if current is not None:
            # keep the changes made to the component, to restore them on redo
            self.definition = copy.deepcopy(current)
            self.section.delete(self.name)
        self.created = False
        if self.refresh is not None:
            self.refresh()
