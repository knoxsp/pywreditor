import re
from dataclasses import dataclass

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
        "An edge has the wrong number of items. An edge is [source, target], or "
        "[source, target, source slot, target slot].",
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
