"""The last error the editor met, kept in memory for the bug report."""

_last_error: str | None = None


def record_error(text: str) -> None:
    """
    Remembers an error (an exception or the error of a run).
    :param text: The error text, with its stack trace if any.
    :return: None
    """
    global _last_error
    _last_error = text


def get_last_error() -> str | None:
    """Returns the last error recorded, or None."""
    return _last_error
