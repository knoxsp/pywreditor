import copy
from typing import Any

from pywr_editor.model.change_log import (
    _ITEM_KEYS,
    _MISSING,
    ADDED,
    CHANGED,
    REMOVED,
    REORDERED,
    ByKey,
    Change,
    _canonical,
    format_path,
    format_value,
)

"""
 Applies the changes of the change log to a model, forwards (redo) or backwards (undo).

 The changes are applied in phases so that the result does not depend on the order of
 the changes: first the values are deleted, then the lists are reordered, the values
 are changed and finally the values are inserted at their original position, from the
 first to the last.
"""


VIEW_SETTINGS: tuple[tuple[str, ...], ...] = (("pywr_editor", "map", "show_basemap"),)
"""
 The settings of the view that are changed without an undo step (see untracked()), but
 are logged. A dictionary that was added or removed by an edit, e.g. the map section
 added by the first GIS layer, can contain them with a value that was changed after
 the edit. They are not compared when the edit is undone or done again.
"""


class PatchError(Exception):
    """Raised when the changes do not match the model, e.g. a node is missing."""


def _find(container: list, key: ByKey) -> int:
    """
    Finds an item of a list.
    :param container: The list.
    :param key: The path item identifying the item.
    :return: The index of the item.
    """
    for index, item in enumerate(container):
        if key.field is not None:
            if isinstance(item, dict) and item.get(key.field) == str(key):
                return index
        elif _canonical(item) == str(key):
            return index
    raise PatchError(f"{key!r} is not in the list")


def _resolve(model: Any, path: tuple) -> Any:
    """
    Returns the value at a path.
    :param model: The model.
    :param path: The path items.
    :return: The value.
    """
    value = model
    for position, item in enumerate(path):
        where = format_path(path[: position + 1])
        try:
            if isinstance(item, ByKey):
                value = value[_find(value, item)]
            else:
                value = value[item]
        except (KeyError, IndexError, TypeError) as error:
            raise PatchError(f"{where} does not exist in the model") from error
    return value


def _without_view_settings(path: tuple, value: Any) -> Any:
    """
    Returns a value without the settings of the view it contains.
    :param path: The path of the value in the model.
    :param value: The value.
    :return: The value, or a copy without the settings.
    """
    names = tuple(str(item) for item in path)
    for setting in VIEW_SETTINGS:
        rest = setting[len(names) :]
        if rest and setting[: len(names)] == names:
            value = copy.deepcopy(value)
            container = value
            for key in rest[:-1]:
                container = container.get(key) if isinstance(container, dict) else None
            if isinstance(container, dict):
                container.pop(rest[-1], None)
    return value


def _check_value(change: Change, current: Any, expected: Any) -> None:
    """
    Checks that a value of the model is the one the change expects. The type is
    compared too, as 1 == True and 1 == 1.0 in Python.
    :param change: The change.
    :param current: The value in the model.
    :param expected: The value that the model had when the change was made.
    :return: None
    """
    if expected is _MISSING:
        return
    current = _without_view_settings(change.path, current)
    expected = _without_view_settings(change.path, expected)
    if _canonical(current) != _canonical(expected):
        raise PatchError(
            f"{change.path_text} is {format_value(current)} instead of "
            f"{format_value(expected)}"
        )


def _delete(model: Any, change: Change, expected: Any) -> None:
    parent = _resolve(model, change.path[:-1])
    key = change.path[-1]
    if isinstance(parent, dict):
        if key not in parent:
            raise PatchError(f"{change.path_text} does not exist in the model")
        _check_value(change, parent[key], expected)
        del parent[key]
    elif isinstance(parent, list) and isinstance(key, ByKey):
        index = _find(parent, key)
        _check_value(change, parent[index], expected)
        del parent[index]
    else:
        raise PatchError(f"{change.path_text} cannot be removed")


def _insert(model: Any, change: Change, value: Any) -> None:
    parent = _resolve(model, change.path[:-1])
    key = change.path[-1]
    value = copy.deepcopy(value)
    if isinstance(parent, dict):
        if key in parent:
            raise PatchError(f"{change.path_text} already exists in the model")
        items = list(parent.items())
        position = len(items) if change.index is None else min(change.index, len(items))
        items.insert(position, (key, value))
        # the dictionary is changed in place, as other objects can refer to it
        parent.clear()
        parent.update(items)
    elif isinstance(parent, list) and isinstance(key, ByKey):
        # the items identified by their name or id are unique. The items identified
        # by their content (e.g. edges) can be repeated
        if key.field is not None and any(
            isinstance(item, dict) and item.get(key.field) == str(key)
            for item in parent
        ):
            raise PatchError(f"{change.path_text} already exists in the model")
        position = (
            len(parent) if change.index is None else min(change.index, len(parent))
        )
        parent.insert(position, value)
    else:
        raise PatchError(f"{change.path_text} cannot be added")


def _set(model: Any, change: Change, value: Any, expected: Any) -> None:
    if not change.path:
        raise PatchError("The model cannot be replaced")
    parent = _resolve(model, change.path[:-1])
    key = change.path[-1]
    # the value must exist: it is changed, not created
    try:
        current = parent[key]
    except (KeyError, IndexError, TypeError) as error:
        raise PatchError(f"{change.path_text} does not exist in the model") from error
    _check_value(change, current, expected)
    parent[key] = copy.deepcopy(value)


def _reorder(model: Any, change: Change, order: list[str], expected: list[str]) -> None:
    target = _resolve(model, change.path)
    if not isinstance(target, list):
        raise PatchError(f"{change.path_text} is not a list")
    # items identified by their name or id
    for field in _ITEM_KEYS:
        if all(isinstance(i, dict) and i.get(field) in order for i in target):
            current = [item[field] for item in target]
            if current != expected:
                raise PatchError(f"The order of {change.path_text} is different")
            position = {name: index for index, name in enumerate(order)}
            target.sort(key=lambda item: position[item[field]])
            return

    # items identified by their content. Equal items take the positions in turn
    if [_canonical(item) for item in target] != expected:
        raise PatchError(f"The order of {change.path_text} is different")
    slots: dict[str, list[int]] = {}
    for index, text in enumerate(order):
        slots.setdefault(text, []).append(index)
    positions = []
    for item in target:
        free = slots.get(_canonical(item))
        if not free:
            raise PatchError(f"The items of {change.path_text} cannot be reordered")
        positions.append(free.pop(0))
    target[:] = [item for _, item in sorted(zip(positions, target), key=lambda x: x[0])]


def apply_changes(model: dict, changes: list[Change], reverse: bool = False) -> None:
    """
    Applies changes to the model, in place. The model is not changed if the changes
    do not match it.
    :param model: The model dictionary.
    :param changes: The changes of the change log.
    :param reverse: Whether to undo the changes.
    :return: None
    """
    apply_change_groups(model, [changes], reverse)


def apply_change_groups(
    model: dict, groups: list[list[Change]], reverse: bool = False
) -> None:
    """
    Applies the changes of more edits to the model, in place, one edit after the other.
    The model is not changed if any of the changes does not match it.
    :param model: The model dictionary.
    :param groups: The changes of each edit, in the order the edits were made.
    :param reverse: Whether to undo the changes. The edits are then undone from the
    last to the first.
    :return: None
    """
    ordered = list(reversed(groups)) if reverse else list(groups)
    # try on a copy first, so that the model is not left half-changed
    apply_to = copy.deepcopy(model)
    for target in (apply_to, model):
        for group in ordered:
            _apply(target, group, reverse)


def _apply(model: dict, changes: list[Change], reverse: bool) -> None:
    inserts, deletes, reorders, sets = [], [], [], []
    for change in changes:
        kind = change.kind
        if reverse:
            kind = {ADDED: REMOVED, REMOVED: ADDED}.get(kind, kind)
        # the value after the change is applied, and the one that the model must have
        value = change.old if reverse else change.new
        before = change.new if reverse else change.old
        if kind == REMOVED:
            deletes.append((change, before))
        elif kind == ADDED:
            # the value that is inserted is the one that the change adds, or removes
            inserts.append((change, change.old if reverse else change.new))
        elif kind == REORDERED:
            reorders.append((change, value, before))
        elif kind == CHANGED:
            sets.append((change, value, before))

    for change, expected in deletes:
        _delete(model, change, expected)
    for change, order, expected in reorders:
        _reorder(model, change, order, expected)
    for change, value, expected in sets:
        _set(model, change, value, expected)
    # insert at the original position, from the first to the last
    for change, value in sorted(
        inserts, key=lambda c: -1 if c[0].index is None else c[0].index
    ):
        if value is _MISSING:
            raise PatchError(f"{change.path_text} has no value")
        _insert(model, change, value)
