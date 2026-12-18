from copy import deepcopy
from dataclasses import dataclass
from typing import Callable

"""
 Small example networks that a new model can start from. Each example is a complete
 model with nodes placed on the schematic, a timestepper and recorders, and is checked
 by the tests (it validates, and runs with the pywr version of its format).
"""

PROFILE = [0.8, 0.8, 0.9, 1.0, 1.1, 1.2, 1.3, 1.3, 1.2, 1.0, 0.9, 0.8]
""" A monthly demand profile, higher in the summer """


@dataclass(frozen=True)
class Example:
    """An example network."""

    key: str
    """ The identifier """
    title: str
    """ The name shown to the user """
    description: str
    """ What the network shows """
    build: Callable[[], dict]
    """ Returns a new model dictionary """


# pywr v1 -------------------------------------------------------------------------
def _v1_model(title: str, description: str, nodes: list, edges: list, **sections):
    model = {
        "metadata": {
            "title": title,
            "description": description,
            "minimum_version": "0.1",
        },
        "includes": [],
        "timestepper": {"start": "2015-01-01", "end": "2015-12-31", "timestep": 1},
        "scenarios": [],
        "nodes": [],
        "edges": edges,
        "tables": {},
        "parameters": {},
        "recorders": {},
    }
    for name, node_type, position, props in nodes:
        model["nodes"].append(
            {
                "name": name,
                "type": node_type,
                **props,
                "position": {"schematic": list(position)},
            }
        )
    for key, value in sections.items():
        model[key] = value
    return model


def _v1_single_reservoir() -> dict:
    return _v1_model(
        "Single reservoir",
        "A catchment fills a reservoir that supplies a demand with a seasonal profile.",
        [
            ("Catchment", "Catchment", (100, 300), {"flow": 8}),
            (
                "Reservoir",
                "Reservoir",
                (400, 300),
                {"max_volume": 1000, "initial_volume": 800, "cost": -1},
            ),
            ("Demand", "Output", (700, 300), {"max_flow": "demand", "cost": -10}),
        ],
        [["Catchment", "Reservoir"], ["Reservoir", "Demand"]],
        parameters={
            "demand": {
                "type": "aggregated",
                "agg_func": "product",
                "parameters": ["base demand", "demand profile"],
            },
            "base demand": {"type": "constant", "value": 10},
            "demand profile": {"type": "monthlyprofile", "values": PROFILE},
        },
        recorders={
            "Supplied": {"type": "numpyarraynode", "node": "Demand"},
            "Reservoir volume": {
                "type": "numpyarraystorage",
                "node": "Reservoir",
            },
        },
    )


def _v1_abstraction() -> dict:
    return _v1_model(
        "River abstraction with a compensation flow",
        "A river supplies an abstraction to a demand. A minimum flow stays in the "
        "river and the rest continues to the sea.",
        [
            ("Catchment", "Catchment", (100, 300), {"flow": "river flow"}),
            ("Abstraction", "Link", (400, 200), {"max_flow": 15}),
            ("Demand", "Output", (700, 200), {"max_flow": 12, "cost": -10}),
            ("Compensation", "Link", (400, 400), {"min_flow": 3}),
            ("Sea", "Output", (700, 400), {}),
        ],
        [
            ["Catchment", "Abstraction"],
            ["Abstraction", "Demand"],
            ["Catchment", "Compensation"],
            ["Compensation", "Sea"],
        ],
        parameters={
            "river flow": {
                "type": "monthlyprofile",
                "values": [x * 14 for x in PROFILE[::-1]],
            },
        },
        recorders={
            "Abstracted": {"type": "numpyarraynode", "node": "Abstraction"},
            "Flow to the sea": {"type": "numpyarraynode", "node": "Sea"},
            "Demand deficit": {"type": "numpyarraynodedeficit", "node": "Demand"},
        },
    )


def _v1_two_reservoirs() -> dict:
    return _v1_model(
        "Two reservoirs and a demand",
        "Two reservoirs supply a demand. The storage cost of the first one is lower "
        "(more negative), so water is kept in it and the second one is drawn down "
        "first.",
        [
            ("Catchment 1", "Catchment", (100, 150), {"flow": 8}),
            ("Catchment 2", "Catchment", (100, 450), {"flow": 5}),
            (
                "Reservoir 1",
                "Reservoir",
                (400, 150),
                {"max_volume": 600, "initial_volume": 500, "cost": -2},
            ),
            (
                "Reservoir 2",
                "Reservoir",
                (400, 450),
                {"max_volume": 400, "initial_volume": 400, "cost": -1},
            ),
            ("Supply", "Link", (700, 300), {}),
            ("Demand", "Output", (1000, 300), {"max_flow": 14, "cost": -10}),
        ],
        [
            ["Catchment 1", "Reservoir 1"],
            ["Catchment 2", "Reservoir 2"],
            ["Reservoir 1", "Supply"],
            ["Reservoir 2", "Supply"],
            ["Supply", "Demand"],
        ],
        recorders={
            "Supplied": {"type": "numpyarraynode", "node": "Demand"},
            "Volume 1": {"type": "numpyarraystorage", "node": "Reservoir 1"},
            "Volume 2": {"type": "numpyarraystorage", "node": "Reservoir 2"},
        },
    )


# pywr v2 -------------------------------------------------------------------------
def _literal(value: float) -> dict:
    return {"type": "Literal", "value": value}


def _v2_model(title: str, description: str, nodes: list, edges: list) -> dict:
    model = {
        "metadata": {
            "title": title,
            "description": description,
            "minimum_version": "2.0",
        },
        "time": {
            "start": "2015-01-01",
            "end": "2015-12-31",
            "timestep": {"type": "Days", "days": 1},
        },
        "network": {"nodes": [], "edges": []},
    }
    for name, node_type, position, props in nodes:
        model["network"]["nodes"].append(
            {
                "meta": {"name": name, "position": {"schematic": list(position)}},
                "type": node_type,
                **props,
            }
        )
    model["network"]["edges"] = [
        {"from_node": source, "to_node": target} for source, target in edges
    ]
    return model


def _v2_single_reservoir() -> dict:
    return _v2_model(
        "Single reservoir",
        "A catchment fills a reservoir that supplies a demand.",
        [
            ("Catchment", "Catchment", (100, 300), {"flow": _literal(8)}),
            (
                "Reservoir",
                "Storage",
                (400, 300),
                {
                    "max_volume": _literal(1000),
                    "initial_volume": {"type": "Absolute", "volume": 800},
                    "cost": _literal(-1),
                },
            ),
            (
                "Demand",
                "Output",
                (700, 300),
                {"max_flow": _literal(10), "cost": _literal(-10)},
            ),
        ],
        [("Catchment", "Reservoir"), ("Reservoir", "Demand")],
    )


def _v2_abstraction() -> dict:
    return _v2_model(
        "River abstraction with a compensation flow",
        "A river supplies an abstraction to a demand. A minimum flow stays in the "
        "river and the rest continues to the sea.",
        [
            ("Catchment", "Catchment", (100, 300), {"flow": _literal(14)}),
            ("Abstraction", "Link", (400, 200), {"max_flow": _literal(15)}),
            (
                "Demand",
                "Output",
                (700, 200),
                {"max_flow": _literal(12), "cost": _literal(-10)},
            ),
            ("Compensation", "Link", (400, 400), {"min_flow": _literal(3)}),
            ("Sea", "Output", (700, 400), {}),
        ],
        [
            ("Catchment", "Abstraction"),
            ("Abstraction", "Demand"),
            ("Catchment", "Compensation"),
            ("Compensation", "Sea"),
        ],
    )


def _v2_two_reservoirs() -> dict:
    return _v2_model(
        "Two reservoirs and a demand",
        "Two reservoirs supply a demand. The storage cost of the first one is lower "
        "(more negative), so water is kept in it and the second one is drawn down "
        "first.",
        [
            ("Catchment 1", "Catchment", (100, 150), {"flow": _literal(8)}),
            ("Catchment 2", "Catchment", (100, 450), {"flow": _literal(5)}),
            (
                "Reservoir 1",
                "Storage",
                (400, 150),
                {
                    "max_volume": _literal(600),
                    "initial_volume": {"type": "Absolute", "volume": 500},
                    "cost": _literal(-2),
                },
            ),
            (
                "Reservoir 2",
                "Storage",
                (400, 450),
                {
                    "max_volume": _literal(400),
                    "initial_volume": {"type": "Absolute", "volume": 400},
                    "cost": _literal(-1),
                },
            ),
            ("Supply", "Link", (700, 300), {}),
            (
                "Demand",
                "Output",
                (1000, 300),
                {"max_flow": _literal(14), "cost": _literal(-10)},
            ),
        ],
        [
            ("Catchment 1", "Reservoir 1"),
            ("Catchment 2", "Reservoir 2"),
            ("Reservoir 1", "Supply"),
            ("Reservoir 2", "Supply"),
            ("Supply", "Demand"),
        ],
    )


EXAMPLES: dict[str, list[Example]] = {
    "v1": [
        Example(
            "single-reservoir",
            "Single reservoir",
            "A catchment, a reservoir and a demand with a monthly profile.",
            _v1_single_reservoir,
        ),
        Example(
            "abstraction",
            "River abstraction",
            "An abstraction to a demand with a compensation flow.",
            _v1_abstraction,
        ),
        Example(
            "two-reservoirs",
            "Two reservoirs",
            "Two reservoirs supplying a demand; the second is drawn down first.",
            _v1_two_reservoirs,
        ),
    ],
    "next": [
        Example(
            "single-reservoir",
            "Single reservoir",
            "A catchment, a reservoir and a demand.",
            _v2_single_reservoir,
        ),
        Example(
            "abstraction",
            "River abstraction",
            "An abstraction to a demand with a compensation flow.",
            _v2_abstraction,
        ),
        Example(
            "two-reservoirs",
            "Two reservoirs",
            "Two reservoirs supplying a demand; the second is drawn down first.",
            _v2_two_reservoirs,
        ),
    ],
}
""" The examples of each dialect key """


def examples(dialect: str) -> list[Example]:
    """
    Returns the examples of a model format.
    :param dialect: The dialect key ("v1" or "next").
    :return: The examples. Empty for an unknown format.
    """
    return list(EXAMPLES.get(dialect, []))


def example_model(dialect: str, key: str) -> dict:
    """
    Returns a new model dictionary of an example.
    :param dialect: The dialect key.
    :param key: The example key.
    :return: A copy of the model, which can be changed.
    """
    for example in EXAMPLES.get(dialect, []):
        if example.key == key:
            return deepcopy(example.build())
    raise KeyError(f"The {dialect} format has no example '{key}'")
