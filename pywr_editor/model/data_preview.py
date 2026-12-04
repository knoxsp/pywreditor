import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

"""
 Reads the start of the data files that the tables and time series of a pywr v2 model
 refer to, to show a preview and offer their column names in the forms. A file that
 cannot be read gives a message, never an exception, and only the first rows of a file
 are read. No Qt in this module.
"""

MAX_ROWS = 20
""" The rows read for a preview """
MAX_COLUMNS = 200
""" The columns shown. The names of every column are still returned """
COUNT_LIMIT = 50 * 1024 * 1024
""" The largest file whose rows are counted, in bytes """
CSV_EXTENSIONS = (".csv", ".txt", ".tsv", ".dat", ".gz", ".zip", ".bz2")
PARQUET_EXTENSIONS = (".parquet", ".pq")
ARROW_EXTENSIONS = (".arrow", ".feather", ".ipc")
EXCEL_EXTENSIONS = (".xlsx", ".xlsm", ".xls")
UNSAFE_KWARGS = ("nrows", "chunksize", "iterator", "skipfooter", "engine")
""" The read options that are not passed to the reader of the preview """


@dataclass
class DataPreview:
    """The start of a data file."""

    columns: list[str] = field(default_factory=list)
    """ The names of the columns """
    rows: list[list[str]] = field(default_factory=list)
    """ The first rows, as text """
    message: str | None = None
    """ Why the file cannot be previewed, or a note on the preview """
    error: bool = False
    """ Whether the message is a problem with the file """
    total_rows: int | None = None
    """ The number of data rows, None if the file is too large to count """
    truncated: bool = False
    """ Whether the file has more rows than the preview """
    path: Path | None = None
    """ The file that was read """
    suggestions: list[str] = field(default_factory=list)
    """ The names the form offers as a column, for a table """

    @property
    def ok(self) -> bool:
        """Whether the file was read."""
        return not self.error and bool(self.columns)


def resolve_path(path: Any, model_file: str | None) -> Path | None:
    """
    Resolves the path of a data file.
    :param path: The path in the model, relative to the folder of the model or absolute.
    :param model_file: The path of the model file, None if the model is not saved.
    :return: The path, or None if it is not a local file path.
    """
    if not isinstance(path, str) or not path.strip() or "://" in path:
        return None
    location = Path(path.strip()).expanduser()
    if location.is_absolute():
        return location
    if model_file is None:
        return None
    return Path(os.path.abspath(model_file)).parent / location


def _problem(message: str, path: Path | None = None) -> DataPreview:
    return DataPreview(message=message, error=True, path=path)


def _note(message: str, path: Path | None = None) -> DataPreview:
    return DataPreview(message=message, path=path)


def _text(value: Any) -> str:
    if value is None:
        return ""
    try:
        if value != value:  # NaN
            return ""
    except (TypeError, ValueError):
        pass
    return str(value)


def _count_rows(path: Path) -> int | None:
    """Counts the data lines of a text file (without the header), None if it is too
    large or not plain text."""
    try:
        if path.stat().st_size > COUNT_LIMIT or path.suffix.lower() in (
            ".gz",
            ".zip",
            ".bz2",
        ):
            return None
        count, last = 0, b"\n"
        with open(path, "rb") as file:
            for chunk in iter(lambda: file.read(1 << 20), b""):
                count += chunk.count(b"\n")
                last = chunk[-1:]
        if last != b"\n":
            # the last line has no line break
            count += 1
        return max(count - 1, 0)
    except OSError:
        return None


def _read_kwargs(kwargs: Any, header: Any = "infer") -> dict:
    options = {
        key: value
        for key, value in (kwargs.items() if isinstance(kwargs, dict) else [])
        if key not in UNSAFE_KWARGS and isinstance(key, str)
    }
    if header != "infer":
        options["header"] = header
    return options


def read_file(
    path: Path,
    kwargs: dict | None = None,
    max_rows: int = MAX_ROWS,
    header: Any = "infer",
) -> DataPreview:
    """
    Reads the first rows of a data file.
    :param path: The full path of the file.
    :param kwargs: The options of the reader, such as the "sep" of a CSV file. Options
    that read the whole file are ignored.
    :param max_rows: The rows to read.
    :param header: Set to None to read a CSV file without column names (every row is
    data).
    :return: The preview. Its message says what is wrong with a file that cannot be read.
    """
    if not path.exists():
        return _problem(f'The file "{path}" does not exist', path)
    if path.is_dir():
        return _problem(f'"{path}" is a folder, not a file', path)
    suffix = path.suffix.lower()
    try:
        import pandas as pd
    except ImportError:  # pragma: no cover
        return _note("pandas is not installed, so the file cannot be previewed", path)

    try:
        if suffix in PARQUET_EXTENSIONS:
            frame = _read_parquet(path, max_rows)
            if isinstance(frame, DataPreview):
                return frame
            total = None
        elif suffix in ARROW_EXTENSIONS:
            frame = pd.read_feather(path)
            total = len(frame)
            frame = frame.head(max_rows)
        elif suffix in EXCEL_EXTENSIONS:
            options = _read_kwargs(kwargs, header)
            frame = pd.read_excel(path, nrows=max_rows + 1, **options)
            total = None
        elif suffix in CSV_EXTENSIONS or not suffix:
            options = _read_kwargs(kwargs, header)
            frame = pd.read_csv(path, nrows=max_rows + 1, **options)
            total = _count_rows(path)
        else:
            return _note(f'Files of type "{suffix}" cannot be previewed', path)
    except Exception as error:  # the reader raises many kinds of errors
        text = " ".join(str(error).split())
        return _problem(
            f"The file cannot be read: {text[:300] or type(error).__name__}", path
        )

    frame = frame.reset_index() if _has_named_index(frame) else frame
    truncated = len(frame) > max_rows or (total is not None and total > max_rows)
    frame = frame.head(max_rows)
    columns = [_text(c) for c in frame.columns]
    rows = [
        [_text(v) for v in row][:MAX_COLUMNS]
        for row in frame.itertuples(index=False, name=None)
    ]
    if total is not None and header is None:
        total += 1
    return DataPreview(
        columns=columns,
        rows=rows,
        total_rows=total if total is not None else (None if truncated else len(rows)),
        truncated=truncated,
        path=path,
    )


def _has_named_index(frame: Any) -> bool:
    names = [n for n in frame.index.names if n is not None]
    return bool(names)


def _read_parquet(path: Path, max_rows: int) -> Any:
    try:
        import pyarrow.parquet as pq
    except ImportError:
        return _note(
            "pyarrow is not installed, so a Parquet file cannot be previewed", path
        )
    file = pq.ParquetFile(path)
    for batch in file.iter_batches(batch_size=max_rows + 1):
        return batch.to_pandas()
    return file.schema_arrow.empty_table().to_pandas()


def preview_table(component: dict, model_file: str | None) -> DataPreview:
    """
    Previews the file of a table of the model.
    :param component: The table dictionary ("url" and "lookup").
    :param model_file: The path of the model file.
    :return: The preview, with the lines of the file as rows. The names the form
    offers are the labels of the values (see _lookup_names()).
    """
    url = component.get("url")
    if component.get("format", "CSV") != "CSV":
        return _note("Only CSV tables can be previewed")
    if not isinstance(url, str) or not url.strip():
        return _note("Set the file of the table to see a preview")
    path = resolve_path(url, model_file)
    if path is None:
        if "://" in str(url):
            return _note("A file at an address is not previewed")
        return _note("Save the model to preview a file with a relative path")
    preview = read_file(path, header=None)
    if not preview.ok:
        return preview
    # every line is data: the lookup says which lines and columns are labels
    preview.suggestions = _lookup_names(preview.rows, component.get("lookup"))
    preview.columns = [str(n + 1) for n in range(len(preview.columns))]
    return preview


def _lookup_names(lines: list[list[str]], lookup: Any) -> list[str]:
    """
    Lists the labels a table offers as columns: the header row, past the columns that
    identify the rows ("Row", "Both"), or the first column, past the header rows
    ("Col"). This is the reading of the lookup that the editor assumes, and the names
    are only offered as choices.
    """
    kind = lookup.get("type") if isinstance(lookup, dict) else None
    rows = lookup.get("rows") if isinstance(lookup, dict) else None
    cols = lookup.get("cols") if isinstance(lookup, dict) else None
    if not lines:
        return []
    if kind in ("Row", "Both") and isinstance(cols, int) and cols >= 0:
        return _unique(lines[0][cols:])
    if kind == "Col" and isinstance(rows, int) and rows >= 0:
        return _unique([line[0] for line in lines[rows:] if line])
    return []


def _unique(names: list[str]) -> list[str]:
    seen: dict[str, None] = {}
    for name in names:
        if name.strip():
            seen.setdefault(name, None)
    return list(seen)


def preview_time_series(component: dict, model_file: str | None) -> DataPreview:
    """
    Previews the file of a time series of the model.
    :param component: The time series dictionary.
    :param model_file: The path of the model file.
    :return: The preview. If the time column is not in the file, the message says so.
    """
    kind = component.get("type")
    if kind == "Placeholder":
        return _note("A placeholder has no file")
    if kind == "Python":
        return _note("A file read by a Python function cannot be previewed")
    path_value = component.get("path")
    if not isinstance(path_value, str) or not path_value.strip():
        return _note("Set the file of the time series to see a preview")
    path = resolve_path(path_value, model_file)
    if path is None:
        if "://" in path_value:
            return _note("A file at an address is not previewed")
        return _note("Save the model to preview a file with a relative path")
    kwargs = component.get("kwargs") if kind in ("Pandas", "Polars") else None
    preview = read_file(path, kwargs)
    if not preview.ok:
        return preview
    time_col = component.get("time_col")
    if isinstance(time_col, str) and time_col and time_col not in preview.columns:
        preview.message = f'The file has no column "{time_col}"'
        preview.error = True
    preview.suggestions = list(preview.columns)
    return preview


def preview_component(
    definition: str, component: dict, model_file: str | None
) -> DataPreview:
    """
    Previews the file of a table or time series.
    :param definition: "DataTable" or "TimeSeries".
    :param component: The component dictionary.
    :param model_file: The path of the model file.
    :return: The preview.
    """
    if definition == "DataTable":
        return preview_table(component, model_file)
    return preview_time_series(component, model_file)


_cache: dict[tuple, DataPreview] = {}


def cached_preview(
    definition: str, component: dict, model_file: str | None
) -> DataPreview:
    """
    Previews a table or time series, reusing the preview while the file and the options
    do not change, so the form can ask on every change.
    """
    import json

    source = component.get("url" if definition == "DataTable" else "path")
    path = resolve_path(source, model_file)
    try:
        stat = path.stat() if path is not None else None
        stamp = (stat.st_mtime_ns, stat.st_size) if stat else None
    except OSError:
        stamp = None
    key = (
        definition,
        str(path),
        stamp,
        json.dumps(component, sort_keys=True, default=str),
    )
    if key not in _cache:
        if len(_cache) > 64:
            _cache.clear()
        _cache[key] = preview_component(definition, component, model_file)
    return _cache[key]


def columns_of(
    model_json: dict, model_file: str | None, kind: str, name: str | None
) -> list[str]:
    """
    Lists the columns of a table or time series of the model by name.
    :param model_json: The model dictionary.
    :param model_file: The path of the model file.
    :param kind: "tables" or "time_series".
    :param name: The name of the table or time series.
    :return: The names, empty if the component or its file cannot be found or read.
    """
    network = model_json.get("network")
    items = network.get(kind) if isinstance(network, dict) else None
    for item in items if isinstance(items, list) else []:
        meta = item.get("meta") if isinstance(item, dict) else None
        if isinstance(meta, dict) and meta.get("name") == name:
            definition = "DataTable" if kind == "tables" else "TimeSeries"
            return cached_preview(definition, item, model_file).suggestions
    return []
