from typing import TYPE_CHECKING, Iterable

if TYPE_CHECKING:
    from pywr_editor.model import ModelConfig


def unique_parameter_name(
    model_config: "ModelConfig", base: str, reserved: Iterable[str] = ()
) -> str:
    """
    Returns a parameter name that no parameter of the model uses.
    :param model_config: The model configuration.
    :param base: The name to start from. It is used as it is if it is free.
    :param reserved: Other names to avoid, such as the name of the parameter being
    edited, which is not in the model yet.
    :return: The base name, or the base name followed by the first free number.
    """
    taken = set(model_config.parameters.names or []) | set(reserved)
    base = base.strip() or "Parameter"
    if base not in taken:
        return base
    number = 2
    while f"{base} {number}" in taken:
        number += 1
    return f"{base} {number}"
