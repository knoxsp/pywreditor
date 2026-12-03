import difflib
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


def value_at(model: dict, path: tuple[str | int, ...]) -> Any:
    """Returns the value at a path of the model dictionary."""
    value = model
    for key in path:
        value = value[key]
    return value


def set_value_at(model: dict, path: tuple[str | int, ...], new: Any) -> None:
    """Sets the value at a path of the model dictionary."""
    value_at(model, path[:-1])[path[-1]] = new


class SetReferenceCommand(QUndoCommand):
    """Undo command to point a reference at another component."""

    def __init__(
        self,
        model_config: "ModelConfig",
        path: tuple[str | int, ...],
        kind: str,
        new_name: str,
    ):
        """
        Initialises the command.
        :param model_config: The model configuration.
        :param path: The path to the name of the component in the model dictionary.
        :param kind: The kind of the referenced component.
        :param new_name: The new name.
        """
        super().__init__()
        self.model_config = model_config
        self.path = path
        self.new_name = new_name
        self.old_name = value_at(model_config.json, path)
        self.setText(f'pointed a reference at the {kind} "{new_name}"')

    def redo(self) -> None:
        set_value_at(self.model_config.json, self.path, self.new_name)
        self.model_config.has_changed()

    def undo(self) -> None:
        set_value_at(self.model_config.json, self.path, self.old_name)
        self.model_config.has_changed()


class CreateComponentCommand(QUndoCommand):
    """Undo command to create a component that is referenced but does not exist."""

    def __init__(self, model_config: "ModelConfig", kind: str, name: str):
        """
        Initialises the command.
        :param model_config: The model configuration.
        :param kind: One of CREATABLE_KINDS.
        :param name: The name of the component to create.
        """
        super().__init__()
        self.model_config = model_config
        self.kind = kind
        self.name = name
        self.definition = new_component(kind, name)
        self.setText(f'created the {kind} "{name}"')

    def redo(self) -> None:
        section = (
            self.model_config.parameters
            if self.kind == "parameter"
            else self.model_config.scenarios
        )
        section.update(self.name, dict(self.definition))

    def undo(self) -> None:
        section = (
            self.model_config.parameters
            if self.kind == "parameter"
            else self.model_config.scenarios
        )
        section.delete(self.name)
