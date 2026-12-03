# pywr-next dialect work: context for Claude

This is the working record of the work Claude has done in this repository to make the
pywr v1 editor edit pywr-next (pywr 2.x) models. **Read it before starting work, so the
codebase does not have to be re-read.** Update it in every commit (see "Rules for every
commit"). Last updated for the #72 follow-up commits (see the end of section 9). Nothing is pending
unless section 8 says so.

## 1. Goal and approach

One editor, two model formats, switched by a **dialect** (`v1`, `next`). A model is a
pywr-next model when it has a `network` object (or a `networks` list). The v1 code is
unchanged; pywr-next support is added behind `ModelDialect` and a `features` set that
gates the UI. The user chose a dialect switch over a fork.

- Repository: `knoxsp/pywreditor` (PySide6). GitHub milestone "pywr-next dialect
  support", issues #15-#47. PR **#42**: `pywr-next-dialect` into `main` (a draft until 2026-11-10, then marked ready for
  review; two Copilot reviews done and fixed, no third one requested yet).
- Issues stay open until the PR merges ("Closes #N" in commits). #46 was closed by hand.
- `gh issue view` fails (classic Projects GraphQL error): use `gh api repos/knoxsp/pywreditor/issues/N`.

## 2. Branches and worktrees

| Path | Branch | Whose | Notes |
|---|---|---|---|
| `/home/stephen/git/pywr/editor-next` | `pywr-next-dialect` | Claude's work | Based on `main`; includes dark mode (merged at `0ee05c6`). All pywr-next work happens here. |
| `/home/stephen/git/pywr/editor` | `dark-mode` | The user's | Has uncommitted changes (`main_window.py`, `model_config.py`, tests). **Do not touch.** |
| `/home/stephen/git/pywr/dmbase` | detached `867ea7c` | Not from this work | Leave alone. |

`pywr-next-dialect` is the only branch Claude created for this work. Other local branches
(`add-geographic-view`, `editor-sidecar`, `dark-mode`, `fix-ci`, ...) belong to the user's
own work. The geographic view feature has its own memory note.
`main` includes dark mode and the sidecar (`#11`, `#12`).

## 3. Decisions (and who made them)

| Decision | Made | Where it shows |
|---|---|---|
| One editor with a dialect switch, not a fork | User, 2026-11-06 | `pywr_editor/dialects/` |
| Positions live in `meta.position` (`schematic`, `geographic`). Put as much as possible in the pywr-next schema; only application data (shapes, map, GIS layers, GeoJSON footprint) stays in the sidecar (#21) | User | `dialects/next/model.py`, `model/sidecar.py` |
| Multi-network models: refused first, then opened read-only, one network at a time (#24) | User | `NextDialect.show_network`, `ModelConfig.read_only` |
| The editor installs pywr-next into its own environment after a consent prompt that shows the location (#36) | User | `environments.py`, `dialogs/environments/` |
| Python parameter code goes in an editor-managed `.py` file next to the model (`<model>_parameters.py`); inline code is to be proposed upstream (#39) | User | `dialects/next/python_code.py` |
| Node colour, size and style go in `meta.tags` as `editor:*` keys (#44) | User | `model/editor_tags.py` |
| Running is via the stepping runner service, and the editor must be able to step (#37) | User | `dialects/next/runner.py` |
| Priorities order: #39, #32, "#53", #38, #31, #40. "#53" does not exist; Claude took it as #35 and said so | User, 2026-11-09 | commits below |
| Results of pywr-next runs are converted to the v1 results folder format so the existing viewer reads them | Claude | `dialects/next/results.py` |
| The runner service ends with the editor on every platform through a stdin watchdog (the editor keeps the pipe open) plus `PR_SET_PDEATHSIG` on Linux | Claude, with the user's go-ahead 2026-11-10 | `runner_protocol.SERVER_SNIPPET` |
| Prevent invalid input using the schemas, in both versions: **block** only what is certain to break the schema or can never work; **warn** in the validation step on what is merely likely to cause trouble. Stricter than pywr v1 where needed; **dead links are not allowed**. Order: connections (#48), pywr-next forms (#49), v1 forms (#50) | User, 2026-11-10 | issues #48-#50 |
| Branch for all new work, including #48-#50: `pywr-next-dialect`, not branches off `dark-mode` (an earlier plan to build the v1 parts off `dark-mode` was dropped to avoid conflicts) | User, 2026-11-10 | issues #48-#50 |
| Unplaced nodes use their geographic position, projected like the geographic view | Claude (issue #46 proposal) | `schematic/schematic.py` `draw()` |

Still open: #24 (editing multi-network models, option 3), #43 (crash root cause), #45 (bundle uv),
#47 (service lifetime on Windows/macOS), style profiles and model kinds from #44.

## 4. Architecture map

Dialects (`pywr_editor/dialects/`)
- `base.py`: `ModelDialect` (abstract) with `key`, `features` (frozenset), `node_types()`,
  `node_shape_name()`, `create_node()`, `create_run_worker()`, `simple_time()`,
  `setup_model()`, and `ComponentKind` (`key`, ribbon button, dialog, optional `panel`).
- `registry.py`: `detect_dialect()`, `get_dialect()`. `v1/__init__.py`, `next/__init__.py`.
- Features used in `next`: `node-dialog`, `run`, `run-results`, `metric-sets`.
  `v1` also has `convert-to-next`, `node-data-panel`, imports, slots, etc.
- `next/` modules: `model.py` (NextNodes, NextNodeConfig, NextEdges, VirtualNodes),
  `schema.py` (reads the bundled JSON Schema), `validation.py`, `references.py`
  (typed find/rename), `time_domain.py`, `scenarios.py`, `metric_sets.py`,
  `python_code.py`, `runner_protocol.py`, `runner.py`, `results.py`, `conversion.py`.

Connection rules (#48): `model/connection_rules.py` is shared by both dialects and knows no
format: `Role` (SOURCE, SINK, THROUGH, STORAGE), `Endpoint`, `check_connection()`,
`find_edge_issues()`, `find_unrouted()`. Each dialect has a `node_roles` table (by lowercase
type without the "node" suffix; a type not in it is not restricted) and
`edge_issue_severity` (v1 "warning", next "error"); `ModelDialect.check_connection(model,
source, target)` is used by the schematic (`SchematicNode.is_connectable()` and
`connection_issue()`, `Schematic.on_connect_node_start/end()`); validation uses the same
functions (`model/validation.py` `validate_connections()` and
`dialects/next/validation.py` `validate_connections()`).

Schema checks for forms (#49): `model/schema_check.py` is format-free: `SchemaChecker(defs)`
checks a value against a schema fragment and returns `SchemaIssue`s with readable messages
(one issue per unexpected property; for a choice between types only the closest branch,
using `_leaf_error` in `model/validation.py`, which now prefers the branch whose type tag
matches). `Validation` has a `warning_message` (shown with `set_warning`, never blocks).
`form/schema_form.py`: every generated field gets `schema_validation(spec, model)` as its
`validate_fun` (error if the schema rejects the value; warning for a reference to a
component that does not exist or a data file that does not exist), and
`introduced_issues()` is the last check in the node and components dialogs. Missing
references/files are also warnings in the validation dialog
(`dialects/next/validation.py` `validate_references()`, `validate_files()`;
`dialects/next/references.py` `existing_names()`, `missing_references()`).

pywr v1 forms and the schema (#50): `dialects/v1/schema_check.py` `check_component(kind, old, new)`
returns (errors, warnings) for "node", "parameter", "table" or "scenario". Errors = what the
*standard* v1 schema rejects (certain: it reads a core node/parameter that does not match
its type as a custom one, so it only finds what cannot be custom); warnings = what only
the *strict* schema finds. Both only for what the edit introduced. `Form` has `schema_kind`,
`schema_component(form_data) -> (before, after)` and `check_schema()`, run at the end of
`Form.validate()` (before the dialogs' rename side effects); v1 `NodeDialogForm`,
`ParameterForm`, `TableFormWidget` and `ScenarioFormWidget` set them. Issues are shown under
the field named by `issue.path[0]`. Recorders are not checked (the v1 schema has none).

Models: `model/model_config.py` (asks the dialect to `setup_model`),
`model/schemas/pywr-next-model.schema.json` + `SOURCE-pywr-next.json` (bundled from pywr
2.0.0rc1; refresh with `scripts/update_pywr_next_schema.py`), `model/sidecar.py`
(`split_model`, `merge_editor_data`, `write_sidecar`), `model/editor_tags.py`.

UI: `form/schema_form.py` (forms from the schema), `form/widgets/metric_widget.py`,
`dialogs/next_components/` (components dialog for parameters, tables, time series, metric
sets, outputs; Python panel; add-to-metric-set), `dialogs/next_domain/` (time, scenarios),
`dialogs/node/next_node_dialog.py`, `dialogs/convert/convert_dialog.py`,
`dialogs/environments/install_dialog.py`, `node_shapes/pywr/next_nodes.py`,
`toolbar/run_controls/` (`run_widget.py`, `timestepper.py`), `schematic/schematic.py`.
Read-only multi-network view: `NextDialect.show_network`, `MainWindow.lock_read_only` /
`editing_locked`, `LockableUndoStack`. uv bundling: `scripts/bundle_uv.py`, `build.py uv`,
`main.spec`, `windows_setup.iss`.

Environments (`pywr_editor/environments.py`): pywr-next installs the same `pywr` package
as v1, so it gets its own environment (uv, extras `pandas,excel`). Helper programs (the
Python parameter dry run, Arrow-to-CSV conversion, v1-to-next conversion) run in that
environment's Python in subprocesses; the editor never imports pywr-next.

## 5. pywr-next 2.0.0rc1 facts (verified against the real package)

- Python parameter: function called as `func(info, *args, **kwargs)`; class built as
  `Class(*args, **kwargs)` and needs `before(info)` or `after(info)`, optional
  `after_hook(info)` (not with `after`). `info` has `timestep`, `scenario_index`,
  `get_metric(name)`, `get_index(name)`.
- Metric literal: `{"type": "Literal", "value": ...}`. Time: `time` with a `timestep` of
  Days, Hours or Frequency (jiff friendly format: "7d", "1 month", "P7D"; no "and").
- CSV output rounds to 2 decimals (`decimal_places` ignored for Wide); ArrowStream is
  exact (needs `batch_size`) and carries `PYWR_SCENARIOS`/`PYWR_SCENARIO_GROUPS`.
  A cancelled run flushes the partial batch.
- Scenarios: groups of `name`, `size`, `labels`, `subset`; `combinations`.
- Converter: `pywr.convert_model_from_v1_json_string` returns `(ModelSchema, errors)`.
- Edges (tested 2026-11-10): neither JSON Schema constrains connections (edges are names
  only). pywr-next refuses, when it builds the network, an edge into an `Input`, out of an
  `Output`, a self-loop and a duplicate (`Duplicate edge found`); its Python error only says
  "Network schema validation failed. The network has 1 problem(s)". It accepts Link->Link,
  Storage->Output, Input->Storage. pywr v1 1.23.0 accepts all of these without error at
  `connect()`, `setup()` and `run()` (the edges are dead); its structural errors are
  network-wide: "not part of any routes", "no valid routes". Probe scripts: the
  `next_probe.py`/`next_probe2.py` approach (build a valid Input->Link->Output chain, add
  one edge, `pywr.ModelSchema.from_json_string(...).build(".", None)`).
- Node roles checked against the real packages (2026-11-10): pywr-next 2.0.0rc1 refuses an
  edge into Input and Catchment and out of Output; Delay, Link, LossLink, PiecewiseLink,
  PiecewiseStorage, Reservoir, River, RiverGauge, RiverSplitWithGauge, Storage, Turbine and
  WaterTreatmentWorks accept both. Abstraction is not in a model that builds on its own, so
  it is not in the role table (not restricted). For pywr v1 1.23.0 the 15 types of the table
  match the classes (BaseInput, BaseOutput, Storage, others pass flow through).
- Constraints on real pywr-next form fields (checked by the generated tests): `type`, `enum`,
  `minimum`, `maximum`, `minItems`, `maxItems`. A pywr-next Table metric uses `row` and
  `column` (not `index`); a CSV table needs `lookup` (and `cols` for a Row lookup).
- Schema constraint counts: pywr-next has 41 `minimum`, 9 `maximum`, 14 `enum`, 177 `const`;
  pywr v1 has 20 `minimum`, 66 `enum` and, in the strict schema only, 41 `pattern`.
  The pywr-next forms use only `required`, enum and `minimum` today; the v1 forms are
  hand-written and do not use the schema.
- Runner service: `pywr._pywr.run_server(name)`; abstract local socket on Linux; frames of
  a 4-byte length plus JSON; commands step, run_until, run_to_end, cancel. It stays
  listening after a run and does not exit when its client disconnects. A stdin watchdog
  thread does stop it, also mid-run (the earlier belief that the GIL prevents this was
  wrong).

## 6. How to test

- Always `QT_QPA_PLATFORM=offscreen` (otherwise GUI tests take over the desktop).
- Real-service tests need `PYWR_NEXT_PYTHON=<python of an env with pywr==2.0.0rc1[pandas,excel]>`.
- Forms that fail validation open a modal `QMessageBox`: patch
  `pywr_editor.form.form.QMessageBox.critical` or the test hangs.
- Do not pipe a full-suite run through `tail` when hunting a crash: the traceback is lost.
  Crashes are kept by systemd: `coredumpctl list`, `coredumpctl dump <pid> -o file`, then
  `pystack core <file> <python>` for Python frames and `gdb -batch -ex "thread 1" -ex bt`.
- Do not `pkill -f` with a pattern that matches your own shell command.
- isort on explicit file paths reorders `__init__.py` and breaks imports: use
  `--filter-files`.
- Real test model: `/home/stephen/git/models/thames-adaptive/v2/` (62 nodes, only
  geographic positions). Use copies; do not commit it.
- Current result (2026-11-10, at 6166109): 3540 passed, 14 skipped (full suite,
  real-service tests on, `PYWR_EDITOR_NETWORK_TESTS=1` for the uv download test; about
  4.5 minutes). Run it in the background with the output in a file.

## 7. Known issues and open threads

- **#43 crash (unexplained part).** Rare SIGSEGV in `tests/conftest.py`
  `delete_windows_after_test` at `app.topLevelWidgets()` (freed widget still registered;
  the first widget walk after a test is probably where earlier heap damage shows up).
  Seen 2026-11-09 12:01 and 2026-11-10 14:54, both in full runs. Across the 15 full runs
  since the thread fix (6 + 1 crashed + 8 verbose) it happened once; the 8 verbose runs
  (`-v`, so a crash names its test) were all clean. If it happens again, keep the whole
  log (no `tail`) and the dump, and look at the test named on the last line and the one
  before it. The QThread-deletion abort part is fixed (`caba1b8`). Issue #43 stays open.
- Planned (decided 2026-11-10): #48, #49 and #50 are implemented (see section 9; the issues
  close when PR #42 merges). Nothing else is planned from the schema work. Severity rule for existing models: dead/invalid edge = error for pywr-next,
  warning for v1. No-route problems are warnings.
- Read-only multi-network view (#24): the window of a multi-network model shows ONE network
  (`ModelConfig.read_only`). Any new code that edits the model or saves must respect
  `MainWindow.editing_locked` (running or read-only) and never write when
  `ModelConfig.read_only`. Shapes can still be dragged in memory (never saved).
- Not tested anywhere but Linux: the runner service lifetime (#47) and the bundled uv /
  PyInstaller build / Windows installer (#45).
- Left undone on purpose: Python aggregation functions in outputs are not editable;
  virtual nodes cannot be added from the node library; live node values are not shown
  while stepping; recorders are not converted to metric sets; removing a node from a
  metric set has no UI.

## 8. Pending (uncommitted) work

**ON HOLD (user decision 2026-11-11): the pywr-next projects milestone (#51-#69, tracking #68;
label `on-hold`) is kept but not started until the upstream project work is merged to pywr-next
`main`** (PRs #933, #934, #936, #937, #938, #939; all open on 2026-11-11). State of `main` and
the rc1 tag: an early `pywr-project` crate (manifest: `base_model`, `network_sets`,
`definitions`; `run-project`), without network definitions, sub-networks, multi-models,
dependencies; the PRs rename `definitions` to `models` (no alias found). To resume: check
those PRs' state, re-read the book chapter and `pywr-project/src/manifest/v1.rs` on main,
update #69, remove `on-hold`, start with #69. Notes kept from the planning:

The plan: the **pywr-next projects** milestone, issues
#51-#69 (tracking issue #68). Source: pywr-next PR #939 (book chapter) and the stacked
`pywr-project` PRs #933-#939. **Decided 2026-11-11 (user constraint: new pywr-next features
cannot be requested):** the editor composes and validates projects itself, in Python,
following the book (#69, the foundation; #51 closed). Facts behind it: released pywr
2.0.0rc1 has no project functions (Python CLI: `run`, `runner-service`); upstream project
code is only in the unreleased Rust crate, `run-project` (Rust CLI) only runs and panics on
errors, the Python binding and `InitProject` are commented out. A project is run by composing
to an ordinary model and using the existing runner service (#63). Risk: the upstream PRs are
open, so the rules can change; #69 limits it with a `ProjectBackend` interface, fixtures from
the upstream examples and an optional local comparison with the Rust tool (cargo is
installed). Not verified by running anything. The editor already reads `meta.provenance` and
hides `Placeholder` from type pickers (#57 changes that).

Nothing uncommitted. Open and waiting on the user or another machine: #47 (Windows/macOS
check), #45 (run the PyInstaller build and the installer), #43 (crash root cause), #24 option
3 (editing networks and transfers), style profiles and model kinds from #44. Offered, not
done: a third Copilot review, PR #42's description needs the 2026-11-10 work added.

## 9. Commit log with decisions

Every commit on `pywr-next-dialect` is listed in order. Format: hash, issue, what, and
the decisions or facts that are not obvious from the diff.

### Foundations
- `d6bd654` #15: `EdgeRecord`/`Edges.records()` so code outside the model layer does not
  index v1 edge lists. Also fixed `Schematic.delete_edge()` (passed the whole edge list as
  the node name and deleted nothing).
- `cf6772e` #16: pywr v1 imported lazily; the editor starts with neither pywr installed.
  `assets/utils.py` imports remain only for `build.py`.
- `b277cc8` #17: dialects and `detect_dialect()`. Anything without `network`/`networks`
  is read as v1 so v1 validation still explains it. Added one pywr-next example model
  (MIT licence).
- `5052d81`: bug fix: deleting a recorder in the components tree deleted a parameter of the
  same name instead.
- `898c167` #18: `ComponentKind`; ribbon, tree and search follow the dialect's kinds.
  Imports, slots, Python paths stayed fixed buttons for later.
- `eb50e1a` #19: bundled the pywr 2.0.0rc1 JSON Schema; validation adds checks the schema
  cannot express (unique names, edges between existing non-virtual nodes). Other invalid
  models are left to fail when run.
- `dea9f45` #30: typed reference find/rename. Local parameter references are listed but
  not renamed (names unique only within a node).
- `cd8f0c0` #20: pywr-next model layer (`NextNodes`, `NextEdges`, `VirtualNodes`).
  Multi-network models are refused. The "cannot open yet" check moved to the window.
- `aa2ca71`, `9c6c4cc`: test hygiene for #43: close/delete leftover widgets
  (`delete_windows_after_test` autouse fixture). It mitigates the crash, it is not the
  root cause.
- `2995a27` #23: every pywr-next test model round-trips; sidecar moves node style,
  colour, size, geometry out of `meta.position` (pywr-next silently ignores it).
- `e11c2b3` #25: forms generated from the schema; unknown values editable as JSON; forms can
  keep an empty list/dict (`"spill": {}` has meaning).
- `9ac99e8` #26: `MetricWidget` follows the schema, so it follows the pywr-next version.
- `0ee05c6`: merged `main` (dark mode) into the branch; one conflict in the about dialog.

### Opening and editing
- `db7fd79` #22: pywr-next models open on the schematic; each dialect lists features;
  disabled v1-only actions say why; all node dialog entry points use
  `MainWindow.open_node_dialog()`. Positions saved in `meta.position` (#21). Checked on the
  Thames model.
- `d7a221a` #27: node dialog from the schema. The node data panel stays v1 (separate
  feature `node-data-panel`).
- `84c1908` #28: `NamedComponents` and `NextComponentsDialog` for parameters; local
  parameters opened from the node dialog.
- `fd23ac6` #29 #33 #34: tables (tagged by `format`), time series, metric sets (single
  shape, no type picker) and outputs through the same dialog. Metric sets' metrics,
  aggregator and filters are JSON for now.
- `1b69948` #41: "New model" asks for v1 or pywr-next.
- `b1ebf7e` #36: managed environment and consent dialog. Version installed = version of the
  bundled schema. uv from the bundle or the PATH. Bundling uv is #45.
- `d624d9b` #44: appearance in `meta.tags` as `editor:*`; shapes, map, GeoJSON stay in the
  sidecar; older locations are migrated on load.
- `2c45ba2` #37: runner service client (`runner.py`, `runner_protocol.py`), same signals as
  the v1 worker. Service ended with the editor (shutdown, terminate, `PR_SET_PDEATHSIG`
  on Linux). Environment installs the `pandas` and `excel` extras.

### Work ordered on 2026-11-09 (priority order #39, #32, #35, #38, #31, #40)
- `d7d351d` #39: Python parameter editor with checks and a separate-process dry run.
  Calling conventions verified on the real package.
- `72f9f2c` #32: time and scenarios dialogs; own ribbon panel (`ComponentKind.panel`)
  because the settings panel allows only three small buttons. The toolbar date/timestep
  fields are disabled for models they cannot show. Also stopped writing starter code for a
  missing Python function unless the user edits or tests it (it created files next to
  models and one in the test models folder).
- `7bfc329` #35 (read from "#53"): "Add to metric set..." on nodes and parameters; node
  dialog lists the metric sets of the node. Feature `metric-sets`.
- `a0021be` #38: results opened in the v1 results viewer. The service writes an Arrow
  stream (CSV output rounds to 2 decimals); the environment's Python converts it to the v1
  results folder format. A stopped run keeps results up to its last step.
- `ad8c391` #31: grouped node library; shapes for Delay, WaterTreatmentWorks, Turbine,
  Abstraction, PiecewiseStorage (`NODE_SHAPES`, `node_shape_name()`).
- `a36655f` #40: File > "Convert to pywr-next" (feature `convert-to-next`) using pywr-next's
  converter in the environment; dialog lists what could not be converted; shapes, map,
  GIS layers and node appearance carry over. Recorders are not converted.

### After the list
- `eb8d8b7` #46: nodes without a schematic position are placed at their geographic position
  (same projection as the geographic view); nodes with neither are centred as before.
  Applies to v1 models too. Thames: 62 distinct positions, in a thin vertical strip.
- `caba1b8` (#43): `RunWidget` deleted its thread right after `exit()`, and Qt aborts with
  "QThread: Destroyed while thread is still running" if the worker is still in the thread.
  The thread is now deleted from its own `finished` signal. Regression test runs a real
  `RunWidget` with a slow worker in a subprocess.

- `5b1f587` docs: this file and `CLAUDE.md`. Decided with the
  user: the log lives in the repo on the branch (so it travels with the work and is loaded
  through `CLAUDE.md`), with a pointer in Claude's memory; every commit must update it.
  The stdin watchdog (section 8) was deliberately left out of this commit.

- `a446587` #47: the runner service stops when the editor
  dies. `SERVER_SNIPPET` starts a daemon thread that reads stdin and calls `os._exit(0)` on
  end-of-file; QProcess keeps the service's stdin pipe open and the OS closes it when the
  editor ends, so it needs no OS-specific call (Windows and macOS are untested here;
  Linux keeps `PR_SET_PDEATHSIG` as well). Tested on the real service, idle and while it
  runs a long model: a plain `run_server` survives the editor being killed, the snippet
  does not. This corrects the earlier claim in #47 that the GIL prevents a watchdog thread
  (it does not, also mid-run). The old lifetime test let the service inherit pytest's
  stdin (immediate end-of-file), so it could pass without proving anything; the new tests
  hold a real pipe. Stray `run_server` processes found earlier were from probe scripts
  that bypassed the snippet, not from the editor.

- `3ec0032` docs: recorded the decisions for #48-#50
  (blocking vs warning policy, order, branch plan), the tested edge rules of pywr v1 and
  pywr-next, and the schema constraint counts. No code changed.

- `b913079` #48: dead and invalid connections.
  `model/connection_rules.py` (shared, format-free) plus a role table and
  `edge_issue_severity` per dialect and `ModelDialect.check_connection()`. Blocked (never
  created): out of an Output, into an Input/Catchment, self-loop, virtual end point,
  duplicate. The schematic's connect mode only offers valid targets and explains when a node
  can connect to nothing. Validation reports the same edges in existing models (error for
  pywr-next, warning for v1) and warns about nodes that have edges but are on no route; nodes
  with no edge are left to the existing "not connected" check. Decided while doing it:
  Abstraction is not in the pywr-next table because no model with it builds on its own, so it
  is unrestricted; a reverse edge (B->A when A->B exists) is not a duplicate, but the connect
  mode still hides it as before. Contract tests: v1 roles against the pywr classes, pywr-next
  roles against a real build (needs `PYWR_NEXT_PYTHON`; breaking a role makes it fail).
  Single-branch decision recorded in section 3.

- `312b473` #49: pywr-next forms use the schema. Every
  generated field refuses (error, blocks Save) a value the bundled schema rejects, with a
  message in words ("The value must be at least 1"); a reference to a component that does
  not exist and a data file that does not exist are warnings (do not block), in the form
  and in the validation dialog. Decisions: the last check of the whole component (node and
  components dialogs) blocks only problems the edit *introduced*, so a component with a
  value the form does not show (already invalid) can still be saved; unexpected
  properties are one issue each so that adding one does not change the others; missing
  files are checked only for `url`/`path` at the top level of tables, time series and
  parameters (a Python parameter's source is not, the Python panel creates it); files
  cannot be checked before the model is saved. `_leaf_error` now prefers the branch of a
  choice whose type tag matches (it picked "must be Square" for a Circle). Tests are
  generated from the schema (every constraint keyword on a real field: violating value
  refused, conforming accepted), plus a sweep of the 583 components of the Thames v2 model
  through their forms: no refusal, no warning.

- `d3ff1c9` #50: pywr v1 forms use the v1 schema. At the end of
  `Form.validate()` the node, parameter, table and scenario forms check the component as it
  will be stored. Decisions: only problems the edit *introduced* are reported; the standard
  schema's errors block Save (shown under the field, plus a message box), the strict
  schema's findings are warnings under the field and do not block; a node or parameter
  without a `type` is not checked (partial forms in tests; real forms always have it);
  scenarios keep their name in the component (the schema requires it), parameters and tables
  do not (the name is the key); recorders have no schema so they are not checked. The
  choice of the closest branch of an anyOf/oneOf (`_leaf_error`) is now recursive and also
  treats a failed `not` or enum on the type tag as "wrong branch", so messages are about
  the real problem ("agg_func must be one of: sum, product, max, min", "The list must have
  at least 12 items") instead of "type must be one of ...". "required" errors say
  `"size" is required`. A limit: one issue is reported per choice, so an old deep problem can
  hide a new shallow one (it errs on the side of not blocking). Checked: a sweep of every
  node, parameter and table of the 75 v1 test models through their real forms: the new check
  refused none (the forms' own validation refuses the deliberately broken test components,
  as before).

- `0bce2cb` Fixes for the Copilot review of PR #42 (7 comments,
  all verified before fixing; all were mistakes of this work):
  1. `EdgeRecord` has an `extra` field (compare/hash off) with the rest of the stored edge
     (the "meta" of a pywr-next edge); `NextEdges._record` fills it and `add_record` restores
     it, so undoing a node deletion or a disconnect keeps the comment, tags and provenance.
     The restored edge is still appended at the end of the list (the order has no meaning).
  2. (#50) The scenario `size` field no longer has `default_value=1`: the form dropped a size
     of 1 and the schema requires it, so a scenario of size 1 could not be saved. A scenario
     is now always saved with its size (an existing test was changed for this).
  3. (#48) `check_connection()` takes the slots: edges between the same nodes that use
     different slots are not duplicates; `find_edge_issues()` passes the slots of each edge.
  4. (#32) `validate_timestepper()` checks the real start and end, with the time of day, for
     the models the toolbar cannot show completely (new `ModelDialect.time_bounds()`), and
     Run-to only has to be a day of the run (first and last included). v1 is unchanged.
  5. (#32) Run-to starts at the date of the end (an end with a time of day made it 2000-01-01
     and blocked every run), and follows the end when no date was saved.
  6./7. The tests that run a child process (`test_run_thread_lifetime`, `test_without_pywr`)
     use temporary INI settings on every platform (`tests/utils.py` `ISOLATE_SETTINGS`,
     `child_process_env()`); the HOME override only worked on Linux and the first one did
     not isolate at all (it had added `model_to_run.json` to the real recent files). Each
     test asserts that the child wrote its settings in the temporary folder.
  Tests: `tests/dialects/test_next_review_fixes.py` and a scenario test; with the source
  fixes undone the 14 new tests fail. Lesson: do not `pkill -f` a pattern that is in your
  own command line (it killed the shell once more).

- 11c76a7 Fixes for the second Copilot review (on 0bce2cb: 5
  resolved, 3 open). Cause: the editor treated two nodes as joined by one edge, but pywr
  allows several (different slots), which my slot fix (#3 above) made legitimate.
  `Edges.find_records(source, target)` returns all the edges of a pair; `DisconnectNodeCommand`
  captures and restores all of them (`edge_configs`; `edge_config` is still the first, for
  the existing tests); `Schematic.delete_edge()` returns a list, so `delete_node()` no
  longer collects a `None` for the second graphic edge. The schematic now draws one edge
  per pair (`draw()` deduplicates the targets), so the drawing and the model agree, and
  deleting that edge deletes every connection between the two nodes (as before). Also the
  thread-lifetime test delivers the deferred deletes itself (`sendPostedEvents(None,
  DeferredDelete)`), instead of relying on `processEvents()`; with the old deletion code
  put back it fails (checked), which answers the remark that it did not exercise the
  deferred deletion. Tests: `TestEdgesThatUseDifferentSlots` (5, fail without the fix).

- d0756a0 Closing the window during a pywr v1 run waits
  for the worker thread (#43, the exit-time race named there). `RunWidget.wait_for_thread()`
  (quit + wait, at most 10 s, tolerates a thread Qt already deleted) is called by
  `MainWindow.closeEvent` after `worker.kill()`/`shutdown()`; before, only pywr-next runs
  waited, so a v1 run could be deleted with the window while running ("QThread: Destroyed
  while thread is still running"). Decision: bounded wait, log an error if it times out and
  close anyway (never hang the exit). Test: `test_closing_the_window_waits_for_the_run_thread`
  (child process; fails with the wait removed, checked). The user's real recent-files list
  (`~/.config/pywr-editor.conf`) was cleaned by hand on 2026-11-10: tmp/test paths removed,
  backup in `~/pywr-editor.conf.bak-2026-11-10`; this is not part of the code.

- 6026f68 Bundle uv with the editor (#45), code and tests
  only. `scripts/bundle_uv.py` downloads a pinned uv (0.13.7) for the platform, checks the
  SHA-256 written in the file (all six targets were downloaded and checked on 2026-11-10)
  and extracts the executable; `python build.py uv` puts it in `build/uv/`; `main.spec`
  adds it as a binary next to the executable (where `find_uv()` looks, `contents_directory
  = "."`) and warns if it is missing; `windows_setup.iss` lists it (`skipifsourcedoesntexist`,
  as the installer lists files one by one); `LEGAL NOTICES.md` has a uv entry (MIT or
  Apache-2.0). Decisions: pin the checksums in the source (a changed download is refused,
  not just compared with the file next to it on the same server); uv is not required for
  the build to run (warning only), as the editor falls back to `uv` on the PATH. NOT done:
  the PyInstaller build and the Windows installer were not run (Linux only, and a build is
  slow), so "the install works on a machine without uv" is untested: #45 stays open for it.
  Tests: `tests/test_bundle_uv.py` (15; the download test needs `PYWR_EDITOR_NETWORK_TESTS=1`).

- 6166109 Open multi-network pywr-next models read-only
  (#24, option 2 of the issue; replaces the refusal). `NextDialect.show_network()` replaces
  the loaded dictionary with a single-network view (`metadata`, `time`, `scenarios` and the
  chosen network, read from its file or inline) and sets `ModelConfig.read_only`,
  `network`, `network_names` and `read_only_note` (the transfers into the network).
  `MainWindow(network=...)` asks which network with a `QInputDialog` when it is not given
  (cancel = first). Decisions: (1) safety first: `ModelConfig.save()` refuses when
  read-only, so the view can never overwrite the model or network files (tests fail
  without it, checked); no unsaved-changes prompt on close; the external-change timer is
  off (the view never equals the file). (2) Locking reuses the run-mode guards:
  `MainWindow.editing_locked` (= running or read-only) replaces `is_model_running` in the
  schematic context menus, legend, node menu, auto-layout, geo estimate and the tree menu;
  `LockableUndoStack` drops commands; edit actions, node library, run widget, map settings
  and time stepper are disabled; nodes are not movable. (3) Not done: editing the networks
  or transfers (option 3), a switcher inside the open window (reopen the file to choose
  another network), the sidecar positions of the multi-network file are carried over but
  not network-specific, running the model, and shapes can still be dragged in memory
  (never saved). Tests: `tests/dialects/test_next_multi_network.py` (14); the old
  "multi-network is refused" test now only checks the network file.

- 40f3d54 Work log only: status brought up to date
  (hash of 6166109, test count 3540/14, PR no longer a draft, section 7 and 8 rewritten,
  architecture lines for the read-only view and the uv bundling). No code change.

- 673c5e3 Enforce the commit rules (user request
  2026-11-11: "ensure memory and config files are updated on every commit with the
  decisions"). Decision: a PreToolUse hook rather than a git hook, because `.git/hooks` is
  shared with the user's `dark-mode` checkout (it would change their commits) and a hook in
  this repo's `.claude/` is not loaded (the session starts in the user's checkout). The hook
  blocks `git commit` (also `-C path`, `cd path && ...`, `git add -A && git commit`,
  `commit -a`) when the work log is neither staged nor about to be staged, or the memory
  note is not newer than the previous commit. Tested by piping cases to the script and by
  a real `git commit --dry-run` (blocked). Overrides for tests: `WORKLOG_GUARD_REPO`,
  `WORKLOG_GUARD_MEMORY`. The hook cannot tell whether the entries are good, only that
  they were touched: write them properly. CLAUDE.md and rule 5 above say so.

- 8c6f040 Work log only: records the new milestone
  "pywr-next projects" (#51-#68, label `projects`) made from the book chapter of pywr-next
  PR #939. Decisions behind the issue set: (1) the first issue is a decision (#51, label
  needs-decision) because the composition code is not reachable from Python or a CLI
  command that writes the composed model; the other issues assume the recommended option
  (ask upstream for commands) and say where that matters; (2) edits in a project are routed
  to the file in `meta.provenance.origin` (#55), components of dependencies are read-only;
  (3) the project view of a model reuses the read-only machinery of #24 (#54); (4) blocking
  vs warning in manifest forms follows the #48-#50 policy (#62); (5) editor data for a
  project: one sidecar for the project, `editor:*` tags stay in the fragment (#67, to be
  confirmed there). No code change. Note: the commit guard checks before the command runs,
  so edit the work log and memory in an earlier command than `git commit`.

- 2566776 Work log only: decision on #51. The user ruled
  out asking pywr-next for new features, which removes the "upstream commands" option and
  the Python-binding option (also an upstream change), so the editor re-implements project
  composition (new issue #69; #51 closed with the decision). Reasoning checked on
  2026-11-11: rc1 Python package has no project API; the Rust `run-project` cannot write the
  composed model. Consequences recorded on the issues: manifest schema is hand-written from
  the book's tables, validation is the editor's, running composes to a temporary ordinary
  model and uses the runner service, a backend interface keeps a later upstream tool
  swappable. No code change.

- (this commit, hash to be added next time) Work log only: the projects milestone is put on
  hold by the user ("keep the milestone but wait until it's on main"). Done on GitHub:
  label `on-hold` on #52-#69 and #68, milestone description starts "ON HOLD", resume
  instructions in a comment on #68. Facts checked first: `main` has only the early crate
  (see section 8) and the manifest key changes from `definitions` to `models` in the PRs.
  Decision recorded: do not start any project issue before the upstream PRs are on main;
  when resuming, follow the book as merged, not the branches. No code change.

- 42b6da3 Fix the CI release build for the first development release (tag
  2.1.1-dialect-dev.1, 2026-11-12). Findings from the first tag run (Release workflow): Linux
  built and passed the smoke test; Windows failed in `main.spec` (`shutil.copytree` of the
  pywr `.dist-info` into `dist/main` raised FileExistsError: the folder is already there with
  PyInstaller 6.4.0 on the runner) -> `dirs_exist_ok=True`; macOS was cancelled before any
  step ran (runner never started, not a code failure) -> rerun. Also `build.yaml` never ran
  `python build.py uv`, so no CI build would have bundled uv (#45): added a "Download uv" step
  before "Freeze editor" in the three jobs (the download is checksum verified). Decision:
  the fix is committed on `pywr-next-dialect` locally and only the new tag is pushed, so PR #42
  is not changed without the user looking; the tags .1 and .2 failed and were deleted, so no release was made from them. Not tested here: the Windows/macOS build and the
  installer including uv.exe (only the workflow run shows it). Releases are drafts
  (`draft: true`) and the changelog is the body; mark the release as pre-release by hand.

- d92ad2a Second CI fix for the development release (tag run of 2.1.1-dialect-dev.2).
  Result of that run: Linux ok; Windows now froze and bundled uv but the Inno Setup step
  failed (ISPP access violation in `FindFolderWithWildcard`, line for `wheel-*.dist-info`: no
  such folder in a clean CI build); macOS again never got a runner ("job was not acquired by
  Runner of type hosted"; GitHub notes macOS arm64 capacity limits), a runner problem, not code.
  Decision: `windows_setup.iss` listed ~100 DLLs/folders by hand from the 2023 developer
  machine (e.g. `libssl-1_1.dll`, which Python 3.11 does not have), so it could not match a
  clean build; replaced with one line `dist\main\*` (recursesubdirs) and removed the unused
  wildcard macros. Everything it listed came from `dist\main`, so the installed files are the
  same set for a correct build (and uv.exe, the pywr dist-info and the `.pyd` files are
  picked up by the wildcard). Not tested locally (Windows only). macOS is rerun with
  `gh run rerun --failed`; the workflow was not changed for it. Tag `2.1.1-dialect-dev.3` then built Linux and Windows (with the installer) fine.

- 837701f macOS build fix. Run of tag .3: Linux and Windows green (installer built);
  macOS got a runner only on `gh run rerun --failed` and then failed at "Install Dependencies":
  `tables==3.9.2` (pinned in requirements.txt) has no macOS arm64 wheel and its source build needs
  HDF5 headers. Decision: in the macOS job only, install requirements without the tables pin and
  then `tables==3.10.0` (first release with a cp311 macOS arm64 wheel, same numpy/numexpr/blosc2
  needs); `requirements.txt` is not changed, so Linux/Windows and the dev setup stay on 3.9.2.
  Rejected: brew hdf5 + HDF5_DIR (current brew HDF5 is probably newer than tables 3.9.2 supports;
  source build is slow). Untested: that editor code works with tables 3.10.0 on macOS (the smoke
  test in the job opens a model only). The macOS "Freeze", smoke test and dmg steps have never
  run yet. Tag `2.1.1-dialect-dev.4` then got past tables.

- c8cc02c macOS build fix 2. Run of tag .4: tables fine; `pip install pywr==1.23.0`
  (requirements.txt) has no macOS arm64 wheel, so it compiled from source and stopped at
  `glpk.h: file not found`. Decision: in the macOS job `brew install glpk`, point the compiler
  at it with CPATH/LIBRARY_PATH and build arm64 only (`ARCHFLAGS="-arch arm64"`: the python.org
  Python builds universal2 by default and the brew library is arm64 only, so the x86_64 half
  would fail to link). Consequence: the dmg is arm64 (Apple silicon) only, Intel Macs are not
  covered by this dev build. Untested: that PyInstaller finds libglpk.dylib for the frozen
  pywr extension (the smoke test opens a model, so it would show only if the solver is used at
  startup). Tag `2.1.1-dialect-dev.5`: glpk compiled and linked, then the build stopped at lpsolve.

- fd7948d macOS build fix 3. Run of tag .5: pywr compiled `cython_glpk` against the brew
  glpk, then failed on `lpsolve/lp_lib.h`. Decision: set `PYWR_BUILD_LPSOLVE=false` (pywr
  1.x `setup.py` reads it; lpsolve is an optional solver the editor never selects, GLPK is the
  default) instead of installing lpsolve. Consequence: the macOS build's pywr has no lpsolve
  solver (a model that asks for it would fail there). New tag `2.1.1-dialect-dev.6`; .5 deleted.

- 517fc9e Release job permission. Run of tag .6: Windows, Linux and macOS all green, but the
  "Release" job got HTTP 403 ("Resource not accessible by integration"): the repository's
  default GITHUB_TOKEN is read-only. Fix: `permissions: contents: write` on that job. For
  this release the draft was created by hand with `gh release create --draft --prerelease` from
  the run's artifacts (tag `2.1.1-dialect-dev.6`, 4 files, body = short notes + CHANGELOG.md), so
  the permission fix is NOT in the tag; it is only on the branch (local, not pushed). First
  release summary: builds went through after 5 tag attempts (.1-.5 deleted, no releases from
  them); the macOS dmg is arm64-only and without lpsolve; only the Linux and macOS builds
  have a smoke test, the Windows installer was never run. The draft is not published: the user decides.

- 770ea09 Review issues of PR #42, #71-#80 (found by a review of the PR; all "not
  reproduced" when filed, so each was reproduced with a failing test first). Fixed #71-#78,
  declined #79 and #80 with evidence. One commit because the fixes share files.
  - #71 `listen_for_changes` reloaded legacy models in a loop. Cause was wider than the issue:
    the file text was compared with `as_string` (the model in memory, re-serialised), which
    never equals the file for any model the editor normalises on load. Decision: compare the
    file with ITSELF. `ModelConfig.file_signature` (mtime_ns, size, sha256) is set when the
    file is loaded and saved; `file_changed_externally()` stats the file on each poll and hashes
    it only when the stat changed (a touch without a change updates the signature). `as_string`
    is kept (used by tests and nothing else). A model that is not opened clean (`has_changes`
    True after load, e.g. missing `parameters`/`recorders`/`tables`) is never reloaded: this was
    already the case.
  - #72 a sidecar that cannot be written (read-only folder, a file named `.pywr-editor`) no
    longer blocks saving the model. Decision: the old rule "do not write the model, so the data
    is not lost" was right for legacy models (their editor data lives in the model file), so the
    model is written WITH the editor data inline (`pywr_editor` key, `sidecar.inline_editor_data`,
    node data under `pywr_editor.nodes`), as old editor versions did; `read_into_model` reads
    `pywr_editor.nodes` back when there is no sidecar data (the sidecar still wins). pywr-next
    accepts the extra top-level key (checked against 2.0.0rc1); a Polygon in `meta.position` it
    does NOT accept, which is why the split model (centroids) is written and not the in-memory
    one. `ModelConfig.sidecar_save_error` holds the message; `MainWindow.save_model` shows a
    warning box. `write_sidecar` removes its `.tmp` file on failure.
  - #73 `find_uv` searched `Path("")` (the working directory) outside a frozen build. Now the
    bundle folders are searched only when `sys._MEIPASS` is set or `sys.frozen`; otherwise
    `shutil.which`. Also fixed `test_the_build_files_bundle_uv`, which failed before this work
    (it still expected the per-file Windows installer list changed in d92ad2a).
  - #74 malformed GeoJSON coordinates: `_flatten` ignores geometries whose nesting is wrong,
    `_xy` ignores positions that are not lists of two numbers, and `GisOverlay.inspect` turns any
    other exception of a layer into that layer's error (the other layers still draw).
  - #75 limits before the parse: `MAX_FILE_SIZE` (256 MiB, checked with `stat` before the file is
    read) and the Shapefile shape count (`len(reader)`) before the shapes are read. Layer vertices
    outside Web Mercator are dropped with `GeoTransform.is_finite`, as for nodes. NOT done: the
    load still runs on the GUI thread (a worker thread is a larger change); the size limit is
    what bounds the freeze.
  - #76 layer IDs: `GisLayerConfig.generate_id(existing)` retries until the ID is unused (8
    characters, was 6); `GisLayers.__post_init__` gives a new ID to the later layers of a model
    that share an ID (the first keeps it; not marked as a change).
  - #77 a geometry without centroid (e.g. an empty polygon) is still taken out of the model
    file, but `merge_editor_data` now restores it from the sidecar when the model has no
    `geographic` point for the node (a point set outside the editor still wins).
  - #78 `runner_protocol.parse_date` drops the time zone of the dates of the service (wall-clock
    kept) so they can be compared with the naive dates of the model; `FakeRunner(date_suffix=)`.
  - #79 NOT changed. (1) The run buttons cannot stay disabled: `_finish()` always emits
    `finished`, which `RunWidget.worker_has_finished` turns into "all enabled". (2) Results after
    a cancel are by design: stopping a run keeps its partial results (`completed=False` in the
    metadata), as the v1 worker does and `test_stop_cancels_a_run_in_progress` asserts. Not
    reproduced with a real service that answers `step` with `completed`.
  - #80 NOT changed, test added. With the real converter (pywr 2.0.0rc1) the schematic and
    geographic positions reach `meta.position`; the style goes to the tags; the footprint is
    restored when the point equals the centroid and the saved model has only the centroid
    (`test_positions_and_styles_survive_the_conversion`, gated by `PYWR_NEXT_PYTHON`).
  - Not done: posting comments on #71-#80, pushing, PR #42 body (the user decides).
  - Test recipe used: a pywr-next venv in the scratchpad (`uv venv`, `uv pip install
    pywr==2.0.0rc1 pandas openpyxl`) as `PYWR_NEXT_PYTHON`; tests run with `~/venv/bin/python`.
- 3297798 #72 follow-up 1 (that commit did not update this log; added in the next one). If a
  sidecar from an earlier save existed and the next sidecar write failed, the model was saved
  with the newer data inline, but `read_into_model` merged the OLDER sidecar over it and the
  newer data was lost silently. Decision: `inline_editor_data` adds `sidecar.INLINE_MARKER_KEY`
  (`saved_inline`: True) to the inline `pywr_editor` block. On load a block with the marker wins
  and the sidecar is ignored; the marker (and `nodes`) is removed on load, so it is never in
  `editor_config`. The next successful save writes a new sidecar and drops the inline block.
  Inline data WITHOUT the marker (older editors) is unchanged: the sidecar still wins. Tests:
  `TestInlineDataNewerThanSidecar` in `tests/model/test_sidecar.py`.
- bb4e8f8 #72 follow-up 2: cleared data. If the user removes ALL the editor data and the
  sidecar write fails, `write_sidecar` cannot remove the old sidecar, and `inline_editor_data`
  returned the model without a block, so the old sidecar brought the removed data back on load.
  Decision: `inline_editor_data(model, data, sidecar_exists)` writes a block with only the
  marker when there is no data but a sidecar is in place (`model_config.save` passes
  `sidecar_path(...).exists()`); with no data and no sidecar nothing is written, as before. On
  load the marker block wins, so the old sidecar is ignored; the next successful save removes
  it. Tests: `test_cleared_data_is_not_brought_back_by_an_older_sidecar` (fails without the
  fix) and `test_no_block_is_written_without_data_or_sidecar`. Comments on #71-#80 and the push
  of 770ea09 were done at the user's request on 2026-11-18; this commit is not pushed yet.

- 0b0a73d Release notes for the tag `2.1.1-dialect-dev.7`: README rewritten for the current editor (both
  dialects, pywr-next features, dev-build note), new `screenshots/main_window.png`, and CHANGELOG.md with a
  `2.1.1-dialect-dev.7 - 2026-11-23` section that covers the pywr-next work; the old "Unreleased" section is kept
  under it as "Also in 2.1.1-dialect-dev.7" (geographic view, sidecar etc.). Decisions: (1) tag name continues the
  `2.1.1-dialect-dev.N` series, version in pyproject.toml NOT bumped; (2) the tag is created locally on this commit
  and not pushed (a push starts the release workflow, outward-facing: the user decides); (3) the screenshot shows
  a small example model built for it (not the user's Thames model, not committed), rendered offscreen with
  `QT_QPA_FONTDIR=C:/Windows/Fonts` (without it Qt on Windows draws boxes for text); pywr-next positions are
  `meta.position.schematic = [x, y]`; (4) the uncommitted changes to runner.py, runner_protocol.py and
  test_next_runner.py were the user's and are NOT in this commit or the tag.

### Functional issues from the 2026-12-03 gap analysis (issues #127-#163)
Each issue is done on its own branch `issue-<n>-<slug>` cut from `origin/pywr-next-dialect`, with its
own PR into `pywr-next-dialect` (not into `main`) and a Copilot review requested after the push
(GraphQL `requestReviewsByLogin` with `botLogins: ["copilot-pull-request-reviewer[bot]"]`; the REST
`requested_reviewers` call returns success but adds nobody). Every branch adds an entry here, so
these entries conflict at "Next entries" when more than one PR is merged: keep all entries.
Order: easy first (#151 PR #164, #157, #136, #129, #132, #161), then medium. Decided by the user
2026-12-03: do not wait for review before opening the PRs. The user's global rule overrides the
attribution trailer in rule 1 of section 10: no Co-Authored-By line, none in PR bodies either.

- (this commit) #157 report what opening a pywr v1 model adjusts. `ModelConfig.load_adjustments`
  (list of sentences) is filled by `check_missing_keys` and `migrate_legacy_positions`: sections
  added (nodes, edges, includes, scenarios, parameters, recorders, tables, timestepper, metadata;
  NOT the `pywr_editor` key, which every model gets), metadata values defaulted (title
  "Untitled", description, minimum_version), nodes whose `editor_position` moved to `schematic`.
  A new model (no file) reports nothing. `LoadAdjustmentsButton` (status bar,
  `widgets/load_adjustments_button.py`) shows "Adjusted on opening (N)" only when there is
  something to report; its tooltip and a click show the list and say the file is unchanged until
  Save. Decisions: (1) a notice, not a modal prompt at open: a modal dialog would block every
  test and script that opens a sparse model, and the user can already decline by closing and
  choosing Discard, which leaves the file untouched (tested); (2) `has_changes` is NOT changed:
  a sparse model still opens as modified (the #71 reload rule depends on it); the notice only
  explains it; (3) the `includes`/`scenarios`/`nodes`/`edges` sections are listed although adding
  them never set the change flag, because they are written on save. v2 models are not affected
  (`check_missing_keys` is v1 only). Tests: `tests/model/test_load_adjustments.py` (10, all fail
  without the change) and `TestLoadAdjustmentsButton` in `tests/test_main_window.py`. A window
  test that closes a model with the change flag set blocks on the Save prompt: reset the flag
  first.
  Review follow-up: Copilot noted two inaccuracies: the status bar notice kept saying the file was unchanged after a save (it now reads "saved" and its text says the adjustments were written; `LoadAdjustmentsButton.mark_saved`, called from `on_save`), and an invalid legacy `editor_position` that was discarded was counted as moved (it is now reported as removed). Tests added.

### Next entries
Add a row here with every new commit: hash, issue, decisions. A commit cannot contain its
own hash, so write the entry as "(this commit)" and fill in the hash in the next commit.

## 10. Rules for every commit

1. One commit per issue where possible; title ends with `(#N)`; body says what and why.
   Trailer: `Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>` (use the attribution the
   session gives).
2. Add the commit to section 9 with its decisions, and update sections 3, 7 and 8 if they
   change. This file is part of the same commit.
3. Run the relevant tests, and the full suite before a push that closes an issue.
4. Comment on the issue with what was built and what was not; update PR #42's body.
5. Update the memory note `project_pywr_next_dialect.md` with every commit (decisions and
   status), and keep its line in `MEMORY.md` current. This is enforced: a Claude Code hook
   (`~/.claude/hooks/worklog-commit-guard.sh`, registered as a PreToolUse hook on Bash in
   `~/.claude/settings.json`) refuses any `git commit` in this worktree unless this work
   log is part of the commit and the memory note was modified after the previous commit.
   It ignores every other repository, including the user's checkout.
6. Never touch `/home/stephen/git/pywr/editor` (the user's `dark-mode` checkout).
7. Confirm with the user before hard-to-reverse or outward-facing actions.
