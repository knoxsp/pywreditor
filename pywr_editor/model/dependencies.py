from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, Iterator

if TYPE_CHECKING:
    from pywr_editor.model import ModelConfig

"""
 What a component refers to and what refers to it, for the delete prompts and the
 dependencies dialog. A component is a (kind, name) pair, with the kind "node",
 "parameter", "recorder", "table" or "scenario" for a pywr v1 model, and the kinds of
 pywr_editor.dialects.next.references for a pywr-next model.
"""

Component = tuple[str, str]

NODE_KEYS = ("node", "nodes", "storage_node", "storage_nodes")
""" The keys whose string values are node names """
IGNORED_KEYS = ("name", "type", "comment", "description", "position", "url")
""" The keys that never hold the name of a component """


@dataclass
class Dependencies:
    """The components a component refers to and the components that refer to it."""

    uses: list[Component] = field(default_factory=list)
    """ The components the component refers to """
    used_by: list[Component] = field(default_factory=list)
    """ The components that refer to the component """

    @property
    def is_unused(self) -> bool:
        """Whether no component refers to the component."""
        return not self.used_by


def _strings(config: Any, key: str | None = None) -> Iterator[tuple[str | None, str]]:
    """
    Walks a configuration and yields its string values with the key they are under
    (the key of the list for the items of a list), at any depth.
    """
    if isinstance(config, dict):
        for sub_key, value in config.items():
            # the values of the keys that pick an aggregation function (agg_func,
            # recorder_agg_func...) are function names, such as "sum"
            if sub_key in IGNORED_KEYS or str(sub_key).endswith("func"):
                continue
            yield from _strings(value, sub_key)
    elif isinstance(config, list):
        for item in config:
            yield from _strings(item, key)
    elif isinstance(config, str):
        yield key, config


def v1_references(model_config: "ModelConfig") -> dict[Component, set[Component]]:
    """
    Finds what each component of a pywr v1 model refers to. A string is a reference
    when it is the name of a component and the key it is under allows that kind: the
    node keys are nodes, "table" and "scenario" are tables and scenarios, a key with
    "recorder" in it is a recorder and any other key is a parameter. References inside
    nested definitions are found.
    :param model_config: The model configuration.
    :return: The set of components referred to by each component. Tables and
    scenarios refer to nothing.
    """
    names = {
        "node": set(model_config.nodes.names or []),
        "parameter": set(model_config.parameters.names or []),
        "recorder": set(model_config.recorders.names or []),
        "table": set(model_config.tables.names or []),
        "scenario": {
            s["name"]
            for s in model_config.scenarios.get_all() or []
            if isinstance(s, dict) and isinstance(s.get("name"), str)
        },
    }
    owners: list[tuple[Component, Any]] = []
    for node in model_config.json.get("nodes") or []:
        if isinstance(node, dict) and isinstance(node.get("name"), str):
            owners.append((("node", node["name"]), node))
    for kind, section in (("parameter", "parameters"), ("recorder", "recorders")):
        items = model_config.json.get(section)
        if isinstance(items, dict):
            owners.extend(((kind, name), config) for name, config in items.items())

    references: dict[Component, set[Component]] = {}
    for owner, config in owners:
        found = references.setdefault(owner, set())
        for key, text in _strings(config):
            if key in NODE_KEYS:
                kind = "node"
            elif key == "table":
                kind = "table"
            elif key == "scenario":
                kind = "scenario"
            elif key is not None and "recorder" in key:
                kind = "recorder"
            else:
                kind = "parameter"
            if text in names[kind] and (kind, text) != owner:
                found.add((kind, text))
    return references


def dependencies(model_config: "ModelConfig", kind: str, name: str) -> Dependencies:
    """
    Returns what a component refers to and what refers to it.
    :param model_config: The model configuration.
    :param kind: The component kind.
    :param name: The component name.
    :return: The dependencies, sorted by kind and name.
    """
    component = (kind, name)
    if model_config.dialect.key == "next":
        from pywr_editor.dialects.next.references import find_references

        uses: set[Component] = set()
        used_by: set[Component] = set()
        for reference in find_references(model_config.json):
            target = (reference.kind, reference.name)
            if reference.owner == component and target != component:
                uses.add(target)
            if target == component and reference.owner not in (None, component):
                used_by.add(reference.owner)
    else:
        references = v1_references(model_config)
        uses = set(references.get(component, set()))
        used_by = {owner for owner, found in references.items() if component in found}
    return Dependencies(uses=sorted(uses), used_by=sorted(used_by))


def used_by(model_config: "ModelConfig", kind: str, name: str) -> list[Component]:
    """Returns the components that refer to a component."""
    return dependencies(model_config, kind, name).used_by


def describe(components: list[Component], limit: int | None = None) -> str:
    """
    Lists components for a message.
    :param components: The (kind, name) pairs.
    :param limit: The most components to list, followed by the number left out.
    :return: Text such as 'parameter "a", node "b"'.
    """
    shown = components if limit is None else components[:limit]
    text = ", ".join(f'{kind} "{name}"' for kind, name in shown)
    if limit is not None and len(components) > limit:
        text += f" and {len(components) - limit} more"
    return text
