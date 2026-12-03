# Updating the bundled pywr-next schema

The editor checks pywr-next models, builds their forms and fills the node library from the
JSON Schema bundled in `pywr_editor/model/schemas/` (`pywr-next-model.schema.json`, with its
version in `SOURCE-pywr-next.json`). The editor also installs the pywr-next version of that
schema in its own environment to run models. Follow these steps when a release of pywr-next
adds node, parameter, table, time series or output types.

1. Create an environment with the new release (`uv venv` and `uv pip install "pywr==<version>"`)
   and refresh the schema with the Python of that environment:

       path/to/env/bin/python scripts/update_pywr_next_schema.py

2. In the Python of the editor, list what the new schema needs from the editor:

       python -m pywr_editor.dialects.next.coverage

   It names the node types that are missing from the tables of the editor and warns of any pywr
   version found that differs from the schema. A test (`tests/dialects/test_schema_coverage.py`)
   fails until they are dealt with:

   - *ungrouped*: add the type to `NODE_GROUPS` in `dialects/next/__init__.py`, which sets its
     group in the node library.
   - *no_role*: probe how the new node behaves as a source, a sink, a storage or a through node
     (build a small model with the Python of the new environment, as `tests/dialects` does) and
     add it to `NextDialect.node_roles`. Leave a type out, and add it to `KNOWN_GAPS` in
     `dialects/next/coverage.py` with the reason, only if its role cannot be checked.
   - *no_shape*: add a shape to `node_shapes/` (or map the type to an existing one in
     `NODE_SHAPES`). Without one the schematic draws the generic shape, which is acceptable.

3. Forms need no code: they are generated from the schema. Check a new parameter, table or
   output in the dialog that edits it, and a new node in its dialog.

4. The results viewer reads the results that the editor asks pywr-next to record itself, so a
   new output type does not need changes there. A new *metric* kind the viewer should offer
   does.

5. The consistency checks in `dialects/next/consistency.py` were probed against 2.0.0rc1 (slots,
   number of factors and values). Probe them again against the new release, as a node can gain
   slots, and change the rule where the release differs.

6. Run `tests/dialects`, update the version in the README if it is named there, and record the
   update in `docs/claude/pywr-next-dialect.md`.

A model that uses a type the bundled schema does not have still opens and is saved unchanged. The
validation reports the component with a warning ("not in the schema of pywr-next X bundled with
the editor"), does not check its settings, and its dialog shows the settings as JSON. The
validation dialog also reports a pywr version found in the editor's Python or in an environment
the editor installed that is newer or older than the schema.
