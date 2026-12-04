from importlib.metadata import PackageNotFoundError, version


def installed_pywr_version() -> str | None:
    """
    Returns the version of the pywr package installed in the editor's environment,
    without importing it. pywr v1 and pywr-next both install a package called "pywr",
    so this is either a 1.x or a 2.x version.
    :return: The version or None if pywr is not installed.
    """
    try:
        return version("pywr")
    except PackageNotFoundError:
        return None


def is_pywr_v1_installed() -> bool:
    """
    Checks whether pywr v1 is installed in the editor's environment.
    :return: True if pywr 1.x is installed, False otherwise.
    """
    installed = installed_pywr_version()
    return installed is not None and installed.split(".")[0] in ("0", "1")


def version_key(version: str) -> tuple:
    """
    Returns a key to order pywr versions, such as "2.0.0rc1", "2.0.0" and "2.1.0".
    A pre-release (alpha, beta, rc, dev) is older than the release it leads to.
    :param version: The version string.
    :return: A tuple to compare. Unreadable parts sort last.
    """
    import re

    match = re.match(
        r"^(\d+(?:\.\d+)*)(?:[.-]?(a|b|rc|dev|alpha|beta|c)\.?(\d*))?", version
    )
    if not match:
        return ((), 1, 0)
    release = tuple(int(n) for n in match.group(1).split("."))
    # trailing zeros do not change a release: 2.0 equals 2.0.0
    while release and release[-1] == 0:
        release = release[:-1]
    stage = match.group(2)
    if stage is None:
        return release, 1, 0
    order = {"dev": -3, "a": -2, "alpha": -2, "b": -1, "beta": -1, "rc": 0, "c": 0}
    return release, 0, order[stage] * 1000 + int(match.group(3) or 0)


def compare_versions(first: str, second: str) -> int:
    """
    Compares two pywr versions.
    :param first: The first version.
    :param second: The second version.
    :return: -1 if the first is older, 0 if they are the same, 1 if it is newer.
    """
    a, b = version_key(first), version_key(second)
    return (a > b) - (a < b)


def pywr_next_versions() -> dict[str, str]:
    """
    Lists the pywr-next versions the editor can find: the one installed next to the
    editor, if it is pywr-next and not pywr v1, and the environments the editor
    installed.
    :return: The versions, by where they are.
    """
    from pywr_editor.environments import installed_environments

    versions = {}
    installed = installed_pywr_version()
    if installed is not None and not is_pywr_v1_installed():
        versions["the Python of the editor"] = installed
    for environment in installed_environments():
        versions[f"the environment {environment.path.name}"] = environment.pywr_version
    return versions


def schema_version_notice(
    schema_version: str, installed: dict[str, str] | None = None
) -> str | None:
    """
    Describes the pywr-next versions that differ from the version of the bundled
    schema. A newer version can have types of nodes, parameters or outputs that the
    editor does not know; an older one can lack types of the schema.
    :param schema_version: The version of the bundled schema.
    :param installed: The versions found, by where they are. Defaults to the ones
    pywr_next_versions() finds.
    :return: The text, or None if every version is the one of the schema.
    """
    installed = pywr_next_versions() if installed is None else installed
    parts = []
    for where, version in installed.items():
        order = compare_versions(version, schema_version)
        if order > 0:
            parts.append(
                f"pywr {version} in {where} is newer than the schema bundled with "
                f"the editor ({schema_version}): a model may use types that the "
                "editor does not know, and those are not checked"
            )
        elif order < 0:
            parts.append(
                f"pywr {version} in {where} is older than the schema bundled with "
                f"the editor ({schema_version}): it may not run every type of the "
                "schema"
            )
    return "; ".join(parts) or None
