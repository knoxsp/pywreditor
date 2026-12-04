import json
from collections import Counter
from functools import cache
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator

from pywr_editor.model.connection_rules import (
    Endpoint,
    find_edge_issues,
    find_unrouted,
)
from pywr_editor.model.edges import EdgeRecord
from pywr_editor.model.validation import Diagnostic, _leaf_error, _shorten

"""
 Validation of pywr-next models: the structure is checked against the JSON Schema
 exported by pywr-next, then the editor checks what the schema cannot express, which
 pywr-next checks when it loads a model (duplicate names and invalid edges).
"""

SCHEMA_DIR = Path(__file__).parents[2] / "model" / "schemas"
SCHEMA_FILE = "pywr-next-model.schema.json"

COMPONENT_LISTS = {
    "nodes": "node",
    "virtual_nodes": "virtual node",
    "parameters": "parameter",
    "tables": "table",
    "time_series": "time series",
    "metric_sets": "metric set",
    "outputs": "output",
}
""" The lists of components in the network, with the kind of their items """


def schema_info() -> dict:
    """
    Returns the version information of the bundled pywr-next schema.
    :return: The dictionary stored in schemas/SOURCE-pywr-next.json.
    """
    return json.loads((SCHEMA_DIR / "SOURCE-pywr-next.json").read_text())


@cache
def _validator() -> Draft202012Validator:
    return Draft202012Validator(json.loads((SCHEMA_DIR / SCHEMA_FILE).read_text()))


def component_name(item: Any) -> str | None:
    """
    Returns the name of a pywr-next component, which is stored in its "meta".
    :param item: The component dictionary.
    :return: The name or None if the component has no valid name.
    """
    if isinstance(item, dict) and isinstance(item.get("meta"), dict):
        name = item["meta"].get("name")
        if isinstance(name, str):
            return name
    return None


def component_from_path(
    model: dict, path: tuple[str | int, ...]
) -> tuple[str, str] | None:
    """
    Identifies the component a path belongs to.
    :param model: The model dictionary.
    :param path: The path in the model dictionary, such as
    ("network", "nodes", 3, "max_flow").
    :return: The (kind, name) of the component or None if the path is not in a
    named component.
    """
    if len(path) < 3 or path[0] != "network" or path[1] not in COMPONENT_LISTS:
        return None
    try:
        name = component_name(model["network"][path[1]][path[2]])
    except (KeyError, IndexError, TypeError):
        return None
    return None if name is None else (COMPONENT_LISTS[path[1]], name)


TYPED_LISTS = {
    "nodes": "Node",
    "virtual_nodes": "VirtualNode",
    "parameters": "Parameter",
    "tables": "DataTable",
    "time_series": "TimeSeries",
    "metric_sets": "MetricSet",
    "outputs": "Output",
}
""" The lists of the network, with the schema definition of their items """


def unknown_types(model: dict) -> list[Diagnostic]:
    """
    Finds the components of the network whose type is not in the bundled schema, such
    as a type that a later release of pywr-next added. The schema cannot check their
    settings, but pywr-next may well accept them: they are reported as warnings and
    kept as they are.
    :param model: The model dictionary.
    :return: A warning for each component with an unknown type.
    """
    from pywr_editor.dialects.next.schema import bundled_schema

    network = model.get("network")
    if not isinstance(network, dict):
        return []
    schema = bundled_schema()
    version = schema_info()["pywr_version"]
    diagnostics = []
    for key, definition in TYPED_LISTS.items():
        known = schema.types(definition)
        if not known:
            continue
        tag = schema.tag_key(definition)
        for index, item in enumerate(_components(network, key)):
            kind = item.get(tag) if isinstance(item, dict) else None
            if not isinstance(kind, str) or kind in known:
                continue
            name = component_name(item)
            diagnostics.append(
                Diagnostic(
                    severity="warning",
                    source="schema",
                    message=f'The {COMPONENT_LISTS[key]} "{name}" has the type '
                    f'"{kind}", which is not in the schema of pywr-next {version} '
                    "bundled with the editor, so its settings are not checked. It "
                    "may come from a later release of pywr-next",
                    path=("network", key, index, tag),
                    component=None if name is None else (COMPONENT_LISTS[key], name),
                )
            )
    return diagnostics


def validate_schema(model: dict) -> list[Diagnostic]:
    """
    Validates the model structure against the bundled pywr-next schema.
    :param model: The model dictionary.
    :return: The list of diagnostics. A component whose type is not in the schema
    only has a warning: the schema errors inside it would only be confusing.
    """
    unknown = unknown_types(model)
    skipped = {d.path[:3] for d in unknown}
    diagnostics = []
    for error in sorted(
        _validator().iter_errors(model),
        key=lambda e: [str(p) for p in e.absolute_path],
    ):
        leaf = _leaf_error(error)
        path = tuple(leaf.absolute_path)
        if path[:3] in skipped:
            continue
        diagnostics.append(
            Diagnostic(
                severity="error",
                source="schema",
                message=_shorten(leaf.message),
                path=path,
                component=component_from_path(model, path),
            )
        )
    return diagnostics + unknown


def _components(network: dict, key: str) -> list:
    items = network.get(key)
    return items if isinstance(items, list) else []


def validate_network(model: dict) -> list[Diagnostic]:
    """
    Runs the checks that pywr-next makes when it loads a network and the schema
    cannot express: names must be unique, and edges must connect two different
    nodes that exist and are not virtual.
    :param model: The model dictionary.
    :return: The list of diagnostics.
    """
    network = model.get("network")
    if not isinstance(network, dict):
        return []
    diagnostics = []

    def duplicates(keys: list[str], label: str) -> None:
        counts = Counter(
            component_name(item)
            for key in keys
            for item in _components(network, key)
            if component_name(item) is not None
        )
        for name, count in sorted(counts.items()):
            if count > 1:
                diagnostics.append(
                    Diagnostic(
                        severity="error",
                        source="model",
                        message=f'The {label} name "{name}" is used {count} times',
                        path=("network", keys[0]),
                        component=(COMPONENT_LISTS[keys[0]], name),
                    )
                )

    # nodes and virtual nodes share their names
    duplicates(["nodes", "virtual_nodes"], "node")
    for key in ["parameters", "tables", "time_series", "metric_sets"]:
        duplicates([key], COMPONENT_LISTS[key])

    node_names = {component_name(n) for n in _components(network, "nodes")}
    virtual_names = {component_name(n) for n in _components(network, "virtual_nodes")}
    for ei, edge in enumerate(_components(network, "edges")):
        if not isinstance(edge, dict):
            continue
        problems = []
        for key, end in [("from_node", "source"), ("to_node", "target")]:
            name = edge.get(key)
            if name in virtual_names:
                problems.append(f'The {end} node "{name}" is a virtual node')
            elif name not in node_names:
                problems.append(f'The {end} node "{name}" does not exist')
        if edge.get("from_node") == edge.get("to_node"):
            problems.append(
                f'The node "{edge.get("from_node")}" is connected to itself'
            )
        for problem in problems:
            diagnostics.append(
                Diagnostic(
                    severity="error",
                    source="model",
                    message=problem,
                    path=("network", "edges", ei),
                )
            )
    diagnostics += validate_connections(model)
    diagnostics += validate_references(model)
    return diagnostics


def validate_references(model: dict) -> list[Diagnostic]:
    """
    Reports, as warnings, the references to components that do not exist. The schema
    accepts any name, but pywr-next cannot build the model.
    :param model: The model dictionary.
    :return: The list of diagnostics.
    """
    from pywr_editor.dialects.next.references import missing_references

    diagnostics = []
    for reference in missing_references(model):
        owner = (
            f'The {reference.owner[0]} "{reference.owner[1]}"'
            if reference.owner
            else "A component"
        )
        diagnostics.append(
            Diagnostic(
                severity="warning",
                source="model",
                message=f'{owner} refers to the {reference.kind} "{reference.name}", '
                "which does not exist",
                path=reference.path,
                component=reference.owner,
            )
        )
    return diagnostics


FILE_KEYS = ("url", "path")
""" The properties of tables, time series and parameters that name a data file """


def validate_files(model: dict, model_file: str | None) -> list[Diagnostic]:
    """
    Reports, as warnings, the data files of the tables, time series and parameters
    that do not exist. They are relative to the folder of the model.
    :param model: The model dictionary.
    :param model_file: The path of the model file. The files cannot be checked if the
    model has not been saved.
    :return: The list of diagnostics.
    """
    from pywr_editor.model.schema_check import missing_file_message

    network = model.get("network")
    if not isinstance(network, dict) or model_file is None:
        return []
    diagnostics = []
    for key in ("tables", "time_series", "parameters"):
        for index, item in enumerate(_components(network, key)):
            if not isinstance(item, dict):
                continue
            for file_key in FILE_KEYS:
                message = missing_file_message(item.get(file_key), model_file)
                if message is None:
                    continue
                name = component_name(item)
                diagnostics.append(
                    Diagnostic(
                        severity="warning",
                        source="model",
                        message=message,
                        path=("network", key, index, file_key),
                        component=(COMPONENT_LISTS[key], name) if name else None,
                    )
                )
    return diagnostics


def connection_endpoints(network: dict) -> dict[str, Endpoint]:
    """
    Describes the nodes of a network for the connection rules.
    :param network: The "network" dictionary.
    :return: The end points by node name. Virtual nodes are included.
    """
    from pywr_editor.dialects.next import NextDialect
    from pywr_editor.dialects.next.model import humanise_type

    endpoints = {}
    for item in _components(network, "nodes"):
        name = component_name(item)
        if name is None or not isinstance(item, dict):
            continue
        node_type = item.get("type") if isinstance(item.get("type"), str) else None
        endpoints[name] = Endpoint(
            name=name,
            role=NextDialect.node_roles.get((node_type or "").lower()),
            label=humanise_type(node_type),
        )
    for item in _components(network, "virtual_nodes"):
        name = component_name(item)
        if name is not None:
            endpoints[name] = Endpoint(name=name, role=None, virtual=True)
    return endpoints


def network_edges(network: dict) -> list[EdgeRecord]:
    """
    Returns the edges of a network as records. Edges that are not valid are skipped.
    :param network: The "network" dictionary.
    :return: The edge records.
    """
    return [
        EdgeRecord(
            edge["from_node"],
            edge["to_node"],
            edge.get("from_slot"),
            edge.get("to_slot"),
        )
        for edge in _components(network, "edges")
        if isinstance(edge, dict)
        and isinstance(edge.get("from_node"), str)
        and isinstance(edge.get("to_node"), str)
    ]


def validate_connections(model: dict) -> list[Diagnostic]:
    """
    Reports the edges that pywr-next refuses (into an Input, out of an Output, a
    duplicate) and, as warnings, the nodes that are on no route from a source to a
    sink. Self-loops, virtual nodes and missing nodes are reported by
    validate_network().
    :param model: The model dictionary.
    :return: The list of diagnostics.
    """
    network = model.get("network")
    if not isinstance(network, dict):
        return []
    endpoints = connection_endpoints(network)
    edges = network_edges(network)
    # the indexes of the records are the indexes of the valid edges in the list
    positions = [
        i
        for i, edge in enumerate(_components(network, "edges"))
        if isinstance(edge, dict)
        and isinstance(edge.get("from_node"), str)
        and isinstance(edge.get("to_node"), str)
    ]
    diagnostics = []
    for index, issue in find_edge_issues(endpoints, edges):
        if issue.kind in ("self", "virtual"):
            continue
        diagnostics.append(
            Diagnostic(
                severity="error",
                source="model",
                message=issue.message,
                path=("network", "edges", positions[index]),
            )
        )
    node_index = {
        component_name(n): i for i, n in enumerate(_components(network, "nodes"))
    }
    for name in find_unrouted(endpoints, edges):
        diagnostics.append(
            Diagnostic(
                severity="warning",
                source="model",
                message=f'The node "{name}" is not on a route from a source (an Input, '
                "a Catchment or a Storage) to a sink (an Output or a Storage)",
                path=("network", "nodes", node_index.get(name, 0)),
                component=("node", name),
            )
        )
    return diagnostics


def validate_all(model: dict) -> list[Diagnostic]:
    """
    Runs the schema validation followed by the network checks.
    :param model: The model dictionary.
    :return: The list of diagnostics.
    """
    return validate_schema(model) + validate_network(model)
