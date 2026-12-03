from pywr_editor.dialects.next.schema import NextSchema, bundled_schema

"""
 What the editor knows about the types of the bundled pywr-next schema. A new release
 of pywr-next can add types of nodes, parameters or outputs. Forms, the validation and
 the node library follow the schema, so a type that is added needs no code, but the
 editor keeps a few tables by node type that a new type has to be added to. This module
 finds the node types that are missing from them, for the update routine in
 docs/updating-the-pywr-next-schema.md, and a test fails until they are handled.
"""

KNOWN_GAPS = {
    "ungrouped": {"Placeholder"},
    "no_role": {"Placeholder", "Abstraction"},
    "no_shape": {"Placeholder"},
}
""" The gaps that are intended: a placeholder stands for a node that another tool fills
in and is not offered; the role of Abstraction was not checked, as it does not build in
a model of its own, so an edge to or from it is not restricted """


def schema_gaps(schema: NextSchema | None = None) -> dict[str, list[str]]:
    """
    Lists the node types of the schema that are missing from the tables of the editor.
    :param schema: The schema. Defaults to the bundled one.
    :return: The types without a place in the node library groups ("ungrouped"),
    without a role for the connection checks ("no_role") and without a shape of their
    own on the schematic, which then use the generic shape ("no_shape").
    """
    from pywr_editor.dialects.next import NODE_GROUPS, NODE_SHAPES, NextDialect
    from pywr_editor.node_shapes.utils import get_node_icon_classes

    types = (schema or bundled_schema()).types("Node")
    grouped = {t for _, members in NODE_GROUPS for t in members}
    shapes = {name.lower() for name in get_node_icon_classes()}
    return {
        "ungrouped": [t for t in types if t not in grouped],
        "no_role": [t for t in types if t.lower() not in NextDialect.node_roles],
        "no_shape": [t for t in types if NODE_SHAPES.get(t, t).lower() not in shapes],
    }


def unexpected_gaps(schema: NextSchema | None = None) -> dict[str, list[str]]:
    """
    Lists the gaps that are not in KNOWN_GAPS: the node types a new schema added that
    the tables of the editor do not cover yet.
    :param schema: The schema. Defaults to the bundled one.
    :return: The types, by kind of gap. Only the kinds with a type are returned.
    """
    gaps = schema_gaps(schema)
    unexpected = {
        kind: [t for t in types if t not in KNOWN_GAPS[kind]]
        for kind, types in gaps.items()
    }
    return {kind: types for kind, types in unexpected.items() if types}


def main() -> None:
    """Prints the gaps and the versions, for the update routine."""
    from pywr_editor.dialects.next.validation import schema_info
    from pywr_editor.utils.pywr_version import schema_version_notice

    version = schema_info()["pywr_version"]
    print(f"Bundled schema: pywr {version}")
    gaps = unexpected_gaps()
    if not gaps:
        print("Every node type is in the tables of the editor.")
    for kind, types in gaps.items():
        print(f"{kind}: {', '.join(types)}")
    notice = schema_version_notice(version)
    if notice:
        print(f"Note: {notice}")


if __name__ == "__main__":
    main()
