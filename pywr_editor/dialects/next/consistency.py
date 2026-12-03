from typing import Any

from pywr_editor.dialects.next.scenarios import validate_domain
from pywr_editor.model.validation import Diagnostic

"""
 Consistency checks for pywr-next models, as non-blocking warnings: mistakes that the
 JSON Schema cannot express and that pywr-next reports late (a slot that a node does
 not offer, lists of different lengths) or not at all (a metric set that no output
 saves). Each rule was checked against pywr 2.0.0rc1. No Qt in this module.
"""

SLOTLESS_TYPES = frozenset(
    {
        "Catchment",
        "Delay",
        "Input",
        "Link",
        "LossLink",
        "Output",
        "PiecewiseLink",
        "PiecewiseStorage",
        "River",
        "RiverGauge",
        "Storage",
        "Turbine",
        "WaterTreatmentWorks",
    }
)
""" The node types that offer no slot: an edge with a slot is refused. Abstraction is
not listed, as its slots could not be checked against a model that builds on its own """
SLOT_TYPES = frozenset({"Reservoir", "RiverSplitWithGauge"})
""" The node types that offer slots on their output only """

TypeName = str


def describe_slot(slot: dict) -> str:
    """
    Describes a slot for a message.
    :param slot: The slot dictionary, such as {"type": "Split", "position": 1}.
    :return: The text.
    """
    kind = slot.get("type")
    if kind == "Split":
        return f"Split {slot.get('position')}"
    if kind == "User":
        return f'User "{slot.get("name")}"'
    return str(kind)


def _connects_to_outflow(part: Any) -> bool:
    """Whether a spill or compensation feeds the shared outflow of a reservoir."""
    if not isinstance(part, dict):
        return False
    return part.get("connect_to_outflow") is not False


def offered_output_slots(node: dict) -> list[dict] | None:
    """
    Lists the slots a node offers on its output side.
    :param node: The node dictionary.
    :return: The slots, or None if the node type is not checked. A node that offers
    no slot gives an empty list.
    """
    kind = node.get("type")
    if kind in SLOTLESS_TYPES:
        return []
    if kind == "Reservoir":
        slots = [{"type": "Storage"}]
        # the shared outflow is only created when a branch feeds it
        feeds = _connects_to_outflow(node.get("compensation")) or _connects_to_outflow(
            node.get("spill")
        )
        # the shared outflow is a link, with a River slot, unless set to an output
        if node.get("outflow_node_type") in (None, "LinkNode") and feeds:
            slots.append({"type": "River"})
        if isinstance(node.get("spill"), dict) and not _connects_to_outflow(
            node["spill"]
        ):
            slots.append({"type": "Spill"})
        if isinstance(node.get("compensation"), dict) and not _connects_to_outflow(
            node["compensation"]
        ):
            slots.append({"type": "Compensation"})
        return slots
    if kind == "RiverSplitWithGauge":
        splits = node.get("splits")
        splits = splits if isinstance(splits, list) else []
        slots = [{"type": "River"}]
        for position, split in enumerate(splits):
            # a split that has a slot name is only found by its name (pywr 2.0.0rc1
            # refuses its position)
            name = split.get("slot_name") if isinstance(split, dict) else None
            if isinstance(name, str):
                slots.append({"type": "User", "name": name})
            else:
                slots.append({"type": "Split", "position": position})
        return slots
    return None


def offers_input_slots(node: dict) -> bool | None:
    """
    Whether a node offers slots on its input side.
    :param node: The node dictionary.
    :return: False if no slot is offered, None if the node type is not checked.
    """
    if node.get("type") in SLOTLESS_TYPES | SLOT_TYPES:
        return False
    return None


def _name(item: Any) -> str | None:
    meta = item.get("meta") if isinstance(item, dict) else None
    name = meta.get("name") if isinstance(meta, dict) else None
    return name if isinstance(name, str) else None


def _items(network: dict, key: str) -> list:
    items = network.get(key)
    return items if isinstance(items, list) else []


def check_edge_slots(network: dict) -> list[Diagnostic]:
    """
    Reports the edges that use a slot that the node does not offer.
    :param network: The network dictionary.
    :return: The warnings.
    """
    nodes = {_name(n): n for n in _items(network, "nodes") if _name(n)}
    diagnostics = []
    for index, edge in enumerate(_items(network, "edges")):
        if not isinstance(edge, dict):
            continue
        for key, side, node_key in (
            ("from_slot", "output", "from_node"),
            ("to_slot", "input", "to_node"),
        ):
            slot = edge.get(key)
            node = nodes.get(edge.get(node_key))
            if not isinstance(slot, dict) or node is None:
                continue
            if side == "output":
                offered = offered_output_slots(node)
                if offered is None or slot in offered:
                    continue
                choices = (
                    "It offers the slots "
                    + ", ".join(describe_slot(s) for s in offered)
                    if offered
                    else "It offers no slot"
                )
            else:
                if offers_input_slots(node) is not False:
                    continue
                choices = "It offers no slot on its input"
            name = edge[node_key]
            diagnostics.append(
                Diagnostic(
                    severity="warning",
                    source="model",
                    message=f'The edge from "{edge.get("from_node")}" to '
                    f'"{edge.get("to_node")}" uses the slot "{describe_slot(slot)}" '
                    f'of the {node.get("type")} node "{name}", which does not '
                    f"offer it. {choices}",
                    path=("network", "edges", index, key),
                    component=("node", name),
                )
            )
    return diagnostics


def _output_metric_sets(output: Any) -> list[str]:
    value = output.get("metric_set") if isinstance(output, dict) else None
    if isinstance(value, str):
        return [value]
    if isinstance(value, list):
        return [v for v in value if isinstance(v, str)]
    return []


def check_unsaved_metric_sets(network: dict) -> list[Diagnostic]:
    """
    Reports the metric sets that no output saves.
    :param network: The network dictionary.
    :return: The warnings.
    """
    used = {n for o in _items(network, "outputs") for n in _output_metric_sets(o)}
    diagnostics = []
    for index, metric_set in enumerate(_items(network, "metric_sets")):
        name = _name(metric_set)
        if name is None or name in used:
            continue
        diagnostics.append(
            Diagnostic(
                severity="warning",
                source="model",
                message=f'The metric set "{name}" is not saved by any output, so '
                "its values are not recorded",
                path=("network", "metric_sets", index),
                component=("metric set", name),
            )
        )
    return diagnostics


EXPECTED_FACTORS = {
    "Proportion": lambda nodes: nodes - 1,
    "Ratio": lambda nodes: nodes,
    "Coefficients": lambda nodes: nodes,
}
""" The number of factors of the relationship of an aggregated node, from the number of
nodes. Checked against pywr 2.0.0rc1, which refuses any other number """
RELATIONSHIP_RULES = {
    "Proportion": "one less than the number of nodes",
    "Ratio": "equal to the number of nodes",
    "Coefficients": "equal to the number of nodes",
}


def check_aggregated_factors(network: dict) -> list[Diagnostic]:
    """
    Reports the aggregated virtual nodes whose number of factors does not agree with
    the number of nodes.
    :param network: The network dictionary.
    :return: The warnings.
    """
    diagnostics = []
    for index, node in enumerate(_items(network, "virtual_nodes")):
        if not isinstance(node, dict) or node.get("type") != "Aggregated":
            continue
        relationship = node.get("relationship")
        nodes = node.get("nodes")
        if not isinstance(relationship, dict) or not isinstance(nodes, list):
            continue
        kind = relationship.get("type")
        factors = relationship.get("factors")
        if kind not in EXPECTED_FACTORS or not isinstance(factors, list):
            continue
        expected = EXPECTED_FACTORS[kind](len(nodes))
        if len(factors) == expected:
            continue
        name = _name(node)
        diagnostics.append(
            Diagnostic(
                severity="warning",
                source="model",
                message=f'The {kind} relationship of the virtual node "{name}" has '
                f"{len(factors)} factors for {len(nodes)} nodes. The number of "
                f"factors must be {RELATIONSHIP_RULES[kind]} ({expected})",
                path=("network", "virtual_nodes", index, "relationship", "factors"),
                component=("virtual node", name) if name else None,
            )
        )
    return diagnostics


def _group_sizes(model: dict) -> dict[str, int]:
    domain = model.get("scenarios")
    groups = domain.get("groups") if isinstance(domain, dict) else None
    sizes = {}
    for group in groups if isinstance(groups, list) else []:
        if (
            isinstance(group, dict)
            and isinstance(group.get("name"), str)
            and isinstance(group.get("size"), int)
        ):
            sizes[group["name"]] = group["size"]
    return sizes


def check_scenario_values(model: dict) -> list[Diagnostic]:
    """
    Reports the scenario constants (ConstantScenario) that have a number of values
    that differs from the size of their scenario group. The parameters of the network
    and the local parameters of the nodes are checked.
    :param model: The model dictionary.
    :return: The warnings.
    """
    network = model.get("network")
    if not isinstance(network, dict):
        return []
    sizes = _group_sizes(model)
    places = [
        (("network", "parameters", i), p, None)
        for i, p in enumerate(_items(network, "parameters"))
    ]
    for ni, node in enumerate(_items(network, "nodes")):
        places += [
            (("network", "nodes", ni, "parameters", i), p, _name(node))
            for i, p in enumerate(_items(node, "parameters"))
        ]
    diagnostics = []
    for path, parameter, owner in places:
        if (
            not isinstance(parameter, dict)
            or parameter.get("type") != "ConstantScenario"
        ):
            continue
        size = sizes.get(parameter.get("scenario_group"))
        values = parameter.get("values")
        values = values.get("values") if isinstance(values, dict) else None
        if size is None or not isinstance(values, list) or len(values) == size:
            continue
        name = _name(parameter)
        where = (
            f'the local parameter "{name}" of the node "{owner}"'
            if owner
            else (f'the parameter "{name}"')
        )
        diagnostics.append(
            Diagnostic(
                severity="warning",
                source="model",
                message=f"The scenario constant {where} has {len(values)} values for "
                f'the {size} scenarios of the group "{parameter.get("scenario_group")}"',
                path=(*path, "values", "values"),
                component=("node", owner) if owner else ("parameter", name),
            )
        )
    return diagnostics


def check_scenario_groups(model: dict) -> list[Diagnostic]:
    """
    Reports the scenario groups whose labels or subset do not agree with the size,
    and the other problems of the scenario domain.
    :param model: The model dictionary.
    :return: The warnings.
    """
    return [
        Diagnostic(
            severity="warning",
            source="model",
            message=f"Scenarios: {problem}",
            path=("scenarios",),
        )
        for problem in validate_domain(model.get("scenarios"))
    ]


def validate_consistency(model: dict) -> list[Diagnostic]:
    """
    Runs the consistency checks of a pywr-next model.
    :param model: The model dictionary.
    :return: The warnings.
    """
    network = model.get("network")
    diagnostics = []
    if isinstance(network, dict):
        diagnostics += check_edge_slots(network)
        diagnostics += check_unsaved_metric_sets(network)
        diagnostics += check_aggregated_factors(network)
    diagnostics += check_scenario_values(model)
    diagnostics += check_scenario_groups(model)
    return diagnostics
