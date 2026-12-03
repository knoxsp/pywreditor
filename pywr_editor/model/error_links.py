import re
from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from pywr_editor.model import ModelConfig

QUOTES = "'\"`"
MIN_UNQUOTED_LENGTH = 4
""" A name that is not quoted in the message must have at least this many characters,
otherwise it would match words of the message """


@dataclass(frozen=True)
class ErrorHint:
    """Guidance for a frequent cause of a run error."""

    pattern: str
    """ A regular expression found in the error """
    dialect: str | None
    """ The dialect key the hint applies to, or None for all """
    text: str
    """ The guidance """


ERROR_HINTS = (
    ErrorHint(
        r"no feasible solution|infeasible|no primal feasible",
        "v1",
        "The solver found no feasible solution. Look for a minimum flow, a minimum "
        "volume or a demand that the network cannot supply in the failed step, and "
        "for a node with a maximum below its minimum.",
    ),
    ErrorHint(
        r"not enough values to unpack|need more than \d value to unpack",
        "v1",
        "An edge may have the wrong number of items. An edge is [source, target], or "
        "[source, target, source slot, target slot]; an edge of three items, such as "
        "[source, target, slot], is not valid.",
    ),
    ErrorHint(
        r"extra_slots must be at least",
        "v1",
        "A river split or a multi split link needs at least two factors.",
    ),
)
""" The frequent causes of run errors that name no component """


def error_lines(text: str) -> list[str]:
    """
    Returns the lines of an error message that describe the error, leaving out the
    frames of a Python traceback (their file paths and source code).
    :param text: The message.
    :return: The lines.
    """
    lines = text.splitlines()
    kept = []
    i = 0
    while i < len(lines):
        line = lines[i]
        if line.lstrip().startswith('File "') and line.startswith(" "):
            i += 1
            # the source line of the frame, which is indented further
            if i < len(lines) and lines[i].startswith("    "):
                i += 1
            continue
        kept.append(line)
        i += 1
    return kept


def find_components(
    text: str, components: list[tuple[str, str]]
) -> list[tuple[str, str]]:
    """
    Finds the model components that a run error names.
    :param text: The error message.
    :param components: The (kind, name) pairs of the components of the model.
    :return: The components that are named, in the order they first appear. A name
    is found if it is quoted, or if it is a whole word of at least four characters.
    Names that are not in the model are never returned.
    """
    message = "\n".join(error_lines(text))
    found: dict[tuple[str, str], int] = {}
    for kind, name in components:
        if not name or (kind, name) in found:
            continue
        escaped = re.escape(name)
        quoted = re.search(rf"[{QUOTES}]{escaped}[{QUOTES}]", message)
        position = quoted.start() if quoted else None
        if position is None and len(name) >= MIN_UNQUOTED_LENGTH:
            word = re.search(rf"(?<![\w.\-]){escaped}(?![\w\-])", message)
            position = word.start() if word else None
        if position is not None:
            found[(kind, name)] = position
    return sorted(found, key=lambda component: found[component])


def error_hints(text: str, dialect: str | None) -> list[str]:
    """
    Returns the guidance for the frequent causes found in a run error.
    :param text: The error message.
    :param dialect: The dialect key of the model.
    :return: The guidance texts.
    """
    return [
        hint.text
        for hint in ERROR_HINTS
        if hint.dialect in (None, dialect)
        and re.search(hint.pattern, text, re.IGNORECASE)
    ]


def model_components(model_config: "ModelConfig") -> list[tuple[str, str]]:
    """
    Lists the components of a model that an error can name and the editor can show:
    the nodes and the global components (parameters, recorders and tables of a pywr
    model, the lists of the network of a pywr-next model). Local parameters and
    virtual nodes are returned by local_parameters() and virtual_nodes().
    :param model_config: The model configuration.
    :return: The (kind, name) pairs.
    """
    components = [("node", name) for name in model_config.nodes.names]
    dialect = model_config.dialect
    kinds = [k for k in dialect.component_kinds() if k.list_key is None]
    keys = {k.key for k in kinds}
    if "table" in keys:
        components += [("table", n) for n in model_config.tables.names]
    if "parameter" in keys:
        components += [("parameter", n) for n in model_config.parameters.names]
    if "recorder" in keys:
        components += [("recorder", n) for n in model_config.recorders.names]
    network = model_config.json.get("network", {})
    for kind in dialect.component_kinds():
        if kind.list_key is None:
            continue
        for component in network.get(kind.list_key) or []:
            meta = component.get("meta") if isinstance(component, dict) else None
            if isinstance(meta, dict) and isinstance(meta.get("name"), str):
                components.append((kind.key, meta["name"]))
    return components


def local_parameters(model_config: "ModelConfig") -> list[tuple[str, str]]:
    """
    Lists the local parameters of the nodes of a pywr-next model. The name of a local
    parameter is only unique within its node.
    :param model_config: The model configuration.
    :return: The (node name, parameter name) pairs. Empty for a pywr model.
    """
    if model_config.dialect.key != "next":
        return []
    pairs = []
    for node in model_config.json.get("network", {}).get("nodes") or []:
        meta = node.get("meta") if isinstance(node, dict) else None
        if not isinstance(meta, dict) or not isinstance(meta.get("name"), str):
            continue
        for parameter in node.get("parameters") or []:
            name = (parameter.get("meta") or {}).get("name")
            if isinstance(name, str):
                pairs.append((meta["name"], name))
    return pairs


def virtual_nodes(model_config: "ModelConfig") -> list[str]:
    """
    Lists the virtual nodes of a pywr-next model, which are not on the schematic.
    :param model_config: The model configuration.
    :return: The names. Empty for a pywr model.
    """
    if model_config.dialect.key != "next":
        return []
    return list(model_config.virtual_nodes.names)


def find_local_parameters(
    text: str, local: list[tuple[str, str]], nodes: list[str]
) -> list[tuple[str, str]]:
    """
    Finds the local parameters that a run error names. A local parameter is only
    returned if the error also names its node, as the same name can be used by the
    local parameters of several nodes.
    :param text: The error message.
    :param local: The (node name, parameter name) pairs of the model.
    :param nodes: The names of the nodes that the error names.
    :return: The (node name, parameter name) pairs, in the order they first appear.
    """
    # the node name takes the place of the kind, so the same name in two nodes is two
    # different components
    return find_components(text, [(n, name) for n, name in local if n in nodes])
