import getpass
import os
import platform
import re
import socket
import sys
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING
from urllib.parse import quote

if TYPE_CHECKING:
    from pywr_editor.model import ModelConfig

"""
 The text of a bug report. A report contains the environment, the structure of the
 model (counts, without names) and the diagnostics and last error with the names,
 values and paths replaced by placeholders. It never contains the model or its
 content. Everything that is free text goes through redact(), which removes the
 names of the components, the model file path, the user, the machine and the home
 folder wherever they appear.
"""

BUG_REPORT_REPOSITORY = "knoxsp/pywreditor"
""" The GitHub repository that receives the reports, as "owner/name" """
MAX_URL_LENGTH = 7000
""" The longest address that is opened. Longer reports are copied instead """
MIN_REDACTED_NAME_LENGTH = 3
""" Shorter component names are not searched for in the text: they would match
words and the text would become unreadable """
KNOWN_SOLVERS = ("glpk", "glpk-edge", "cbc", "clp", "highs", "ipm-simd", "ipm-ocl")


@dataclass
class Snapshot:
    """What the report says about the editor and the model."""

    environment: dict[str, str] = field(default_factory=dict)
    structure: dict[str, str] = field(default_factory=dict)
    diagnostics: list[str] = field(default_factory=list)
    error: str | None = None


# redaction -----------------------------------------------------------------------
def secrets_of(model_config: "ModelConfig | None") -> list[str]:
    """
    Returns the strings that must not be in a report: the user, the machine, the home
    and current folders, the model file and the names of its components.
    :param model_config: The model configuration, if a model is open.
    :return: The strings, longest first.
    """
    found: set[str] = set()

    def add_path(path: str | Path | None) -> None:
        if not path:
            return
        text = str(path)
        for variant in {text, text.replace("\\", "/"), text.replace("/", "\\")}:
            found.add(variant)

    for getter in (getpass.getuser, socket.gethostname):
        try:
            found.add(getter())
        except Exception:
            pass
    add_path(Path.home())
    add_path(os.getcwd())
    if model_config is not None:
        if model_config.json_file:
            file = Path(model_config.json_file)
            add_path(file)
            add_path(file.parent)
            found.add(file.stem)
            found.add(file.name)
        found.update(component_names(model_config))
    found = {s for s in found if s and len(s) >= MIN_REDACTED_NAME_LENGTH}
    return sorted(found, key=len, reverse=True)


def component_names(model_config: "ModelConfig") -> set[str]:
    """Returns the names of the components of the model, of any kind."""
    names: set[str] = set()
    model = model_config.json if isinstance(model_config.json, dict) else {}

    def collect(value) -> None:
        if isinstance(value, dict):
            for key in ("name",):
                if isinstance(value.get(key), str):
                    names.add(value[key])
            meta = value.get("meta")
            if isinstance(meta, dict) and isinstance(meta.get("name"), str):
                names.add(meta["name"])
        elif isinstance(value, str):
            names.add(value)

    for section in ("nodes", "scenarios"):
        for item in model.get(section) or []:
            collect(item)
    for section in ("parameters", "recorders", "tables"):
        value = model.get(section)
        if isinstance(value, dict):
            names.update(k for k in value if isinstance(k, str))
    network = model.get("network")
    if isinstance(network, dict):
        for items in network.values():
            if isinstance(items, list):
                for item in items:
                    collect(item)
    return names


def redact(text: str, secrets: list[str]) -> str:
    """Replaces every secret found in a text with a placeholder."""
    for secret in secrets:
        text = text.replace(secret, "<removed>")
    return text


QUOTED = re.compile(r"\"[^\"\n]*\"|'[^'\n]*'|`[^`\n]*`")
PATH = re.compile(r"(?:[A-Za-z]:)?[\\/][^\s\"'`,;)]+")
NUMBER = re.compile(r"(?<![\w.])-?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?(?![\w.])")


def sanitise_message(text: str) -> str:
    """
    Replaces what can be user data in a message: quoted names and values, file paths
    and numbers.
    :param text: The message.
    :return: The message with placeholders.
    """
    text = QUOTED.sub('"<name>"', text)
    text = PATH.sub("<path>", text)
    return NUMBER.sub("<n>", text)


FRAME = re.compile(r'^\s*File "(?P<path>.+)", line (?P<line>\d+), in (?P<func>.+)$')


def reduce_path(path: str) -> str:
    """
    Reduces the file of a stack frame to a path inside the editor or a package.
    :param path: The file path.
    :return: The part from site-packages or from the editor package, otherwise a
    placeholder.
    """
    path = path.replace("\\", "/")
    for marker, prefix in (("site-packages/", ""), ("pywr_editor/", "pywr_editor/")):
        if marker in path:
            return prefix + path.split(marker, 1)[1]
    return "<path>"


def sanitise_error(text: str, secrets: list[str]) -> str:
    """
    Cleans an error and its stack trace: the paths are reduced to the ones inside the
    editor and packages, the source lines are dropped (they can be the code of the
    user) and the messages lose their names, values and paths.
    :param text: The error text.
    :param secrets: The strings to remove, see secrets_of().
    :return: The cleaned text.
    """
    lines = []
    for line in text.splitlines():
        frame = FRAME.match(line)
        if frame:
            lines.append(
                f'  File "{reduce_path(frame["path"])}", line {frame["line"]}, '
                f'in {frame["func"]}'
            )
        elif line.startswith((" ", "\t")) and not line.strip().startswith("caused"):
            # the source line of a frame
            continue
        else:
            lines.append(sanitise_message(line))
    return redact("\n".join(lines).strip(), secrets)


# snapshot ------------------------------------------------------------------------
def environment() -> dict[str, str]:
    """The editor and system versions."""
    from PySide6 import QtCore

    from pywr_editor import __version__
    from pywr_editor.utils import installed_pywr_version

    return {
        "Editor version": str(__version__),
        "Build": "frozen" if getattr(sys, "frozen", False) else "source",
        "Operating system": f"{platform.system()} {platform.release()}",
        "Python": platform.python_version(),
        "Qt": QtCore.qVersion(),
        "Installed pywr": installed_pywr_version() or "not installed",
    }


def known_types(model_config: "ModelConfig", kind: str) -> set[str]:
    """The core types of a kind of component ("node" or "parameter")."""
    if model_config.dialect.key == "next":
        from pywr_editor.dialects.next.schema import bundled_schema

        return set(bundled_schema().types("Node" if kind == "node" else "Parameter"))
    from pywr_editor.model import PywrNodesData, PywrParametersData

    data = PywrNodesData() if kind == "node" else PywrParametersData()
    return {key for key in data.keys}


def count_types(items: list, known: set[str], v1: bool) -> dict[str, int]:
    """Counts the items by type. A type that is not a core type counts as custom."""
    lowered = {k.lower() for k in known}
    counter: Counter = Counter()
    for item in items:
        kind = item.get("type") if isinstance(item, dict) else None
        if not isinstance(kind, str):
            counter["unknown"] += 1
        elif kind in known or (v1 and kind.lower() in lowered):
            counter[kind] += 1
        else:
            counter["custom"] += 1
    return dict(sorted(counter.items()))


def model_structure(model_config: "ModelConfig | None") -> dict[str, str]:
    """
    Describes the structure of the model with counts. No name, value or path is used.
    :param model_config: The model configuration, or None if no model is open.
    :return: The description.
    """
    if model_config is None or not isinstance(model_config.json, dict):
        return {"Model": "none open"}
    model = model_config.json
    is_next = model_config.dialect.key == "next"
    structure = {"Format": model_config.dialect.label}
    if is_next:
        network = model.get("network") if isinstance(model.get("network"), dict) else {}
        nodes = network.get("nodes") or []
        parameters = network.get("parameters") or []
        for key, value in sorted(network.items()):
            if isinstance(value, list) and key not in ("nodes", "parameters"):
                structure[key.replace("_", " ").capitalize()] = str(len(value))
        structure["Solver"] = "pywr-next"
    else:
        nodes = model.get("nodes") or []
        parameters = list((model.get("parameters") or {}).values())
        structure["Edges"] = str(len(model.get("edges") or []))
        structure["Tables"] = str(len(model.get("tables") or {}))
        structure["Recorders"] = str(len(model.get("recorders") or {}))
        structure["Scenarios"] = str(len(model.get("scenarios") or []))
        solver = (model.get("solver") or {}).get("name")
        structure["Solver"] = solver if solver in KNOWN_SOLVERS else "default or custom"
    if is_next:
        structure["Edges"] = str(len((model.get("network") or {}).get("edges") or []))
    structure["Nodes"] = str(len(nodes))
    structure["Nodes by type"] = str(
        count_types(nodes, known_types(model_config, "node"), not is_next)
    )
    structure["Parameters"] = str(len(parameters))
    structure["Parameters by type"] = str(
        count_types(parameters, known_types(model_config, "parameter"), not is_next)
    )
    return structure


def diagnostics_lines(
    model_config: "ModelConfig | None", secrets: list[str]
) -> list[str]:
    """
    Runs the checks of the editor and describes each kind of problem once, with its
    count, without the names, values and paths.
    :param model_config: The model configuration.
    :param secrets: The strings to remove.
    :return: The lines.
    """
    if model_config is None or model_config.load_error is not None:
        return []
    try:
        diagnostics = model_config.dialect.validate_model(model_config)
    except Exception as error:
        return [f"The checks failed: {sanitise_message(type(error).__name__)}"]
    counter = Counter(
        (d.severity, redact(sanitise_message(d.message), secrets)) for d in diagnostics
    )
    return [
        f"{severity}: {message} (x{count})"
        for (severity, message), count in sorted(counter.items())
    ]


def build_snapshot(
    model_config: "ModelConfig | None", last_error: str | None = None
) -> Snapshot:
    """
    Builds what the report says about the editor and the model.
    :param model_config: The model configuration, or None if no model is open.
    :param last_error: The last error of the editor, if any.
    :return: The snapshot.
    """
    secrets = secrets_of(model_config)
    return Snapshot(
        environment=environment(),
        structure=model_structure(model_config),
        diagnostics=diagnostics_lines(model_config, secrets),
        error=sanitise_error(last_error, secrets) if last_error else None,
    )


def build_report(
    snapshot: Snapshot, description: str = "", secrets: list[str] | None = None
) -> str:
    """
    Builds the text of the report.
    :param snapshot: The snapshot.
    :param description: What the user wrote. It is kept as written, apart from the
    secrets and the file paths, which are removed.
    :param secrets: The strings to remove from the description.
    :return: The report, in Markdown.
    """
    parts = [
        "## Description",
        redact(PATH.sub("<path>", description.strip()), secrets or [])
        or "_Not provided_",
    ]
    parts += ["", "## Environment"]
    parts += [f"- {k}: {v}" for k, v in snapshot.environment.items()]
    parts += ["", "## Model structure (counts only, no names)"]
    parts += [f"- {k}: {v}" for k, v in snapshot.structure.items()]
    parts += ["", "## Validation (names, values and paths removed)"]
    parts += [f"- {line}" for line in snapshot.diagnostics] or ["- No problems found"]
    parts += ["", "## Last error (paths reduced, names and values removed)"]
    parts += ["```", snapshot.error, "```"] if snapshot.error else ["None"]
    return "\n".join(parts) + "\n"


def issue_url(title: str, body: str, repository: str | None = None) -> str | None:
    """
    Returns the address of the new-issue page of the repository with the title and body
    filled in.
    :param title: The issue title.
    :param body: The issue text.
    :param repository: The repository, "owner/name". Default: BUG_REPORT_REPOSITORY.
    :return: The address, or None if it would be too long to open.
    """
    repository = repository or BUG_REPORT_REPOSITORY
    url = (
        f"https://github.com/{repository}/issues/new"
        f"?title={quote(title, safe='')}&body={quote(body, safe='')}"
    )
    return url if len(url) <= MAX_URL_LENGTH else None


def empty_issue_url(title: str = "", repository: str | None = None) -> str:
    """The address of the new-issue page with only the title filled in."""
    repository = repository or BUG_REPORT_REPOSITORY
    url = f"https://github.com/{repository}/issues/new"
    return f"{url}?title={quote(title, safe='')}" if title else url
