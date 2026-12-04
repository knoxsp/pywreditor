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

- Edge slots (probed 2026-12-03 with `ModelSchema.build`): no node accepts a `to_slot`. A `from_slot` is refused by
  every node type except Reservoir and RiverSplitWithGauge (Abstraction could not be probed). Reservoir: `Storage`
  always; `River` when `outflow_node_type` is `LinkNode` (the default) and spill or compensation feeds it;
  `Spill` / `Compensation` when that part has `connect_to_outflow: false`. RiverSplitWithGauge: `River`; a split
  with a `slot_name` is addressed only by `{"type": "User", "name"}` (its `Split` position is refused), a split
  without one only by `{"type": "Split", "position"}`.
- Counts (probed): an Aggregated virtual node needs `factors` = nodes - 1 for `Proportion`, = nodes for `Ratio` and
  `Coefficients`; a `ConstantScenario` needs as many `values` as its group has scenarios (build error otherwise). A
  metric set that no output saves builds without complaint.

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
own PR into `pywr-next-dialect` (not into `main`) and a Copilot review requested after the push. Every
branch adds an entry here, so these entries conflict at "Next entries" when more than one PR is
merged: resolve by keeping all entries. Order: easy first (#151, #157, #136, #129, #132, #161),
then medium. Decided by the user 2026-12-03: do not wait for review before opening the PRs.

- `7f9463e` (PR #164) #151 v1 consistency checks, and the editor wrote the invalid edge itself.
  Validation (`model/validation.py`): an edge with a length other than 2 or 4 is an error
  (`pywr` does `slot_from, slot_to = edge_data[2:]`, so 3 or 5 items fail with "need more than 1
  value to unpack"; one item is already refused when the model loads); `RiverSplit`,
  `RiverSplitWithGauge` and `MultiSplitLink` with a `factors` list of fewer than two items are
  errors (engine: "extra_slots must be at least 1."); a `MultiSplitLink` whose number of factors is
  not `extra_slots + 1` is an error (engine: "factors must have a length equal to extra_slots",
  which is misleading: 2 factors with `extra_slots` 1 is valid). Factors that are missing or not a
  list are not checked (`RiverSplitWithGauge` without `factors` raises KeyError in the engine, but
  the form calls them optional: left alone). Found while doing it: `Edges.add`, `Edges.set_slot`
  and `EdgeRecord.to_v1` wrote `[source, target, source_slot]` when only the source slot was set,
  which pywr 1.31.1 cannot load. All three now write four items (null for the missing slot) and
  two items when no slot is set; reading a 3-item edge (older models) is unchanged and
  `set_slot` rewrites it as four items. Existing models with 3-item edges are now reported as
  errors and are NOT rewritten on load (that belongs to the normalisation prompt, #157). Tests:
  `TestEdgeLength`, `TestSplitNodes`, `TestRulesMatchThePywrEngine` (real engine, skipped without
  pywr v1) in `tests/model/test_validation.py` and `TestEdgesAreLoadableByPywr` in
  `tests/model/test_edges.py`; 7 existing edge tests and one schematic test changed because they
  asserted the 3-item form. The fixtures `model_dialog_slots.json` and
  `model_dialog_multi_split_link.json` contain 3-item edges on purpose (they now produce the new
  errors; no test asserts they are error free).
  Review follow-up: Copilot noted that an omitted `extra_slots` skipped the MultiSplitLink factor check; pywr defaults it to 1, so the check now uses 1 and the message says it is the default. Test added.
### Functional issues from the 2026-12-03 gap analysis (issues #127-#163)
Each issue is done on its own branch `issue-<n>-<slug>` cut from `origin/pywr-next-dialect`, with its
own PR into `pywr-next-dialect` (not into `main`) and a Copilot review requested after the push
(GraphQL `requestReviewsByLogin` with `botLogins: ["copilot-pull-request-reviewer[bot]"]`; the REST
`requested_reviewers` call returns success but adds nobody). Every branch adds an entry here, so
these entries conflict at "Next entries" when more than one PR is merged: keep all entries.
Order: easy first (#151 PR #164, #157, #136, #129, #132, #161), then medium. Decided by the user
2026-12-03: do not wait for review before opening the PRs. The user's global rule overrides the
attribution trailer in rule 1 of section 10: no Co-Authored-By line, none in PR bodies either.

- `7a73aca` (PR #165) #157 report what opening a pywr v1 model adjusts. `ModelConfig.load_adjustments`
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
### Functional issues from the 2026-12-03 gap analysis (issues #127-#163)
Each issue is done on its own branch `issue-<n>-<slug>` cut from `origin/pywr-next-dialect`, with its
own PR into `pywr-next-dialect` (not into `main`) and a Copilot review requested after the push
(GraphQL `requestReviewsByLogin` with `botLogins: ["copilot-pull-request-reviewer[bot]"]`; the REST
`requested_reviewers` call returns success but adds nobody). Every branch adds an entry here, so
these entries conflict at "Next entries" when more than one PR is merged: keep all entries.
Order: easy first (#151 PR #164, #157 PR #165, #136, #129, #132, #161), then medium. Decided by the
user 2026-12-03: do not wait for review before opening the PRs. The user's global rule overrides
the attribution trailer in rule 1 of section 10: no Co-Authored-By line, none in PR bodies either.

- `0405f56` (PR #166) #136 open the results of a node from the schematic and the tree. The tree builds
  its node menu with `SchematicNode.create_context_menu`, so `add_results_action` covers both.
  `MainWindow.open_node_results(name)` opens the latest run with the recorders selected:
  `model.results.recorders_of_node(model, name)` (pywr v1 recorders that name the node in `node`,
  `nodes`, `storage_node` or `storage_nodes`, also nested in another recorder; the same keys that
  a node rename rewrites) plus a result saved under the node name (pywr-next saves one row for
  each node, named after it). `ResultsDialog(select_recorders=...)` / `show_recorders()` clears
  the filter, selects the names that exist and says so in the run line when none exist. The
  action reads "Open results (no results saved)" and is disabled, with a tooltip, when the output
  folder has no run (`MainWindow.has_saved_results()`); it is not offered for a multi-node
  selection. Decision: the issue's criterion "unavailable while editing is locked" was dropped:
  opening results changes nothing in the model, and a run in progress does not touch the saved
  runs. `open_results_dialog` now returns the dialog. Tests: `tests/test_node_results.py` (17).
  Review follow-up: Copilot noted that (1) a pywr v1 recorder named like the node was selected although it may record another node, so the name match is now only for pywr-next, and (2) a pywr-next node with several attributes is saved as `node (attribute)`, which the bare name did not select. `results_of_node(dialect, model, node, saved_names)` in `model/results.py` now resolves the names against the loaded run (`open_node_results` opens the dialog, then calls `show_recorders`). Tests added, with a converted run that has several attributes.
### Functional issues from the 2026-12-03 gap analysis (issues #127-#163)

One branch and PR per issue, cut from `origin/pywr-next-dialect`. The entries of the branches merge in any order (keep all).

- `907ee25` (PR #167) #129 results viewer: exceedance charts. New `exceedance_curve(values)` in `model/results.py` (NaN
  dropped, values sorted in decreasing order, Weibull plotting positions `i/(n+1)*100`, so no point is at 0 or 100 %).
  The results dialog has a "Time series / Exceedance curve" combo; the exceedance view swaps the `DateAxisItem` for a
  plain axis labelled "Exceedance probability (%)" (`PlotItem.setAxisItems`), plots one line per ticked trace
  and disables the envelope/individual-traces combo (it only applies to time series). Tests in `tests/test_exceedance.py`.
  Review follow-up: switching between the time series and the exceedance curve re-enables auto-range, so a zoom made on one kind of plot (dates, or percentages) no longer hides the lines of the other; test added in tests/test_exceedance.py.
### Functional issues from the 2026-12-03 gap analysis (issues #127-#163)

One branch and PR per issue, cut from `origin/pywr-next-dialect`. The entries of the branches merge in any order (keep all).

- `f839e59` (PR #168) #132 results viewer: save the plot and the plotted data. "Save image..." writes `plot.grab()` (so the
  file is what is on screen: PNG, JPEG or BMP by extension); "Save data..." writes the ticked traces as CSV (index label
  `date`), limited to the time range of the plot via the new `rows_in_range(frame, start, end)` in `model/results.py`.
  While the x axis is in auto range the whole frame is saved: `viewRange()` is only refreshed when the plot is next
  drawn, so it cannot be trusted right after a selection change. Cancelling the file dialog does nothing; nothing ticked
  shows a message; write errors show a warning. Merge note: the exceedance branch (#129) plots probabilities on x, so
  once both are merged `plotted_data` must not apply the x range in exceedance mode (save whole traces there).
  Tests in `tests/test_results_export.py` (the file dialog is monkeypatched).
  Review follow-up: Save data distinguishes an empty selection (no ticked traces) from a time range with no rows (asks the user to zoom out); test added in tests/test_results_export.py.
### Functional issues from the 2026-12-03 gap analysis (issues #127-#163)

One branch and PR per issue, cut from `origin/pywr-next-dialect`. The entries of the branches merge in any order (keep all).

- `8c62fab` (PR #169) #161 Help menu. New `utils/help_links.py`: `HELP_LINKS` (pywr v1 docs, pywr v2 docs, the editor README),
  `help_links(current)` puts the page of the open model's dialect first, `build_help_menu(parent, current)` builds the
  menu, entries open the page with `QDesktopServices.openUrl`. The main window gets its first menu bar (`add_menu_bar`,
  only a Help menu, `window.help_menu`); the start screen (no model open) has a "Documentation" button that pops up the
  same menu in the default order. The editor has no documentation site (pywr-editor.github.io/editor returns 404), so its
  entry points to the README. Tests in `tests/test_help_menu.py` (`openUrl` monkeypatched); main window, schematic and
  dialog test folders pass with the menu bar present.
  Review follow-up: removed the unused `QApplication` and `help_links as module` imports from tests/test_help_menu.py.
### Functional issues from the 2026-12-03 gap analysis (issues #127-#163)

One branch and PR per issue, cut from `origin/pywr-next-dialect`. The entries of the branches merge in any order (keep all).

- `131b411` (PR #170) #128 results viewer: summarise over calendar periods. `summarise_periods(frame, period, statistic)` in
  `model/results.py` (periods month/quarter/year via the pandas rules MS/QS/YS, so rows are labelled with the first day;
  statistics mean/sum/min/max/median; NaN ignored and an all-missing period stays NaN, also for the sum, `min_count=1`).
  The dialog keeps the loaded series in `raw_frame` and derives `frame` from it, so going back to the original
  resolution never rereads a file; the "Summarise" row sits above the tabs and applies to the plot, the time series
  table and the min/mean/max of the trace table. The ticks are kept when the summary changes. Calendar years only, no
  water-year or custom periods. Tests in `tests/test_period_summary.py` (compared with a pandas `groupby` reference).
  Review follow-up: the statistic selector is enabled or disabled with the period choice also when no run is loaded; a result with a single period (one row) is drawn with markers, including the envelope median, because a line of one point is invisible; tests added in tests/test_period_summary.py.
### Functional issues from the 2026-12-03 gap analysis (issues #127-#163)

One branch and PR per issue, cut from `origin/pywr-next-dialect`. The entries of the branches merge in any order (keep all).

- `c2d2012` (PR #171) #153 run errors linked to components. New `model/error_links.py`: `find_components(text, components)`
  finds the (kind, name) pairs of the model named in an error (a quoted name of any length, or a whole unquoted word of
  at least 4 characters; the frames of a Python traceback are ignored, `error_lines`; names not in the model are never
  returned) and `error_hints(text, dialect)` gives guidance for frequent v1 causes (infeasible solution, an edge with
  the wrong number of items, split nodes with too few factors; the infeasible text `no feasible solution exists` was
  checked by running a pywr 1.31.1 model with an unsatisfiable min_flow). `RunWidget.build_error_dialog` (split out of
  `on_model_error`) adds the hint text and a "Go to: name (kind)" button for each component, which closes the dialog
  and calls `show_component`. The component list reuses `SearchModel.model_data`, so it covers both dialects. The date
  of the failed step for pywr v2 was already in the text (`runner_protocol.error_text` adds "Timestep:"), so nothing was
  added for that. Tests in `tests/model_run/test_error_links.py`.
  Review follow-up: the edge hint names the three-item edge as a possible cause; `show_component` centres the schematic on the node (`select_node_by_name(centre=True)`); the components an error can name come from the new light `model_components()` in `model/error_links.py` instead of `SearchModel` (no icons built); v2 local parameters are offered only when the error also names their node (`find_local_parameters`, button opens the node's local parameters through `MainWindow.show_local_parameters`), and virtual nodes are listed in a note without a button as they are not shown anywhere; tests in tests/model_run/test_error_links.py.
### Functional issues from the 2026-12-03 gap analysis (issues #127-#163)

One branch and PR per issue, cut from `origin/pywr-next-dialect`. The entries of the branches merge in any order (keep all).

- `1484576` (PR #172) #152 repair references to components that do not exist (pywr v1 only). `Diagnostic.reference`
  ((kind, missing name), set for a dangling node/parameter/table/scenario reference, `path` is the location of the name).
  New `model/repairs.py`: `similar_name` (a name that differs only by case first, else `difflib` closest match with
  cutoff 0.6), `component_names`, `new_component` (parameter: constant 0; scenario: size 1; nodes and tables cannot be
  created from a name alone, so only the similar-name repair is offered for them), `SetReferenceCommand` and
  `CreateComponentCommand` (one undo step each; creating the component fixes the reference without touching it). The
  validation dialog has a "Repair..." button, enabled for a selected row with a reference; `ask_repair` shows the
  dangling name, the proposed name and the location before anything is applied (the buttons are "Use ...", "Create ..."
  and Cancel); a diagnostic that is stale (the value at the path changed) is not repaired and triggers a validation;
  validation runs again after a repair. pywr v2 diagnostics have no reference yet. Tests in `tests/test_repairs.py`.
  Review follow-up: Repair is refused while editing is locked (a run started with the dialog open); the owner of a reference is found by its node or scenario name (`owner_name`, `locate` in `model/repairs.py`), so a diagnostic whose index now belongs to another node refreshes the validation instead of repairing, and undo/redo of `SetReferenceCommand` follow the owner after deletions and restores (and do nothing if it is gone); a target created since the validation refreshes instead of offering Create; `CreateComponentCommand` keeps the edited definition for redo, does not replace or delete a same-named component it did not create; both commands take a `refresh` callback (the components tree reload) called on redo and undo; tests in tests/test_repairs.py.
### Functional issues from the 2026-12-03 gap analysis (issues #127-#163)

One branch and PR per issue, cut from `origin/pywr-next-dialect`. The entries of the branches merge in any order (keep all).

- `1e8d9c9` (PR #173) #160 start a new model from an example. New `model/examples.py`: three examples for each format
  (single reservoir, river abstraction with a compensation flow, two reservoirs), built as plain dictionaries with the
  nodes placed on the schematic (v1 `position.schematic`, v2 `meta.position.schematic`). `ModelConfig` and `MainWindow` take
  a `template` dict that a model without a file starts from (deep copied); `ask_new_model` (main_window.py) asks for the
  format with the existing `ask_new_model_dialect`, then for "Empty model" (first, so the old behaviour is a choice) or an
  example; used by the ribbon "New" action and the start screen. Every example was run: v1 with pywr 1.31.1 (`Model.load`
  + `run`), v2 with pywr 2.0.0rc1 (`python -m pywr run`; an early version of the v2 single reservoir was infeasible because
  the catchment filled a reservoir that cannot spill, so the catchment flow is below the demand). Tests in
  `tests/test_examples.py`: schema + editor validation have no diagnostics, nodes placed, v1 runs always, v2 runs when
  `PYWR_NEXT_PYTHON` is set, the window opens each example, the chooser (empty, cancel).
  Review follow-up: a window opened from an example calls `model_config.has_changed()` so Save is enabled and closing asks whether to save (tested for both dialects; the tests failed without it); the two-reservoir descriptions now say the second reservoir is drawn down first (the first has the lower, more negative, storage cost and keeps its water), with a test comparing the description with the costs.
### Functional issues from the 2026-12-03 gap analysis (issues #127-#163)

One branch and PR per issue, cut from `origin/pywr-next-dialect`. The entries of the branches merge in any order (keep all).

- `6156035` (PR #174) #156 promote a parameter defined in place to a model parameter (pywr v1 forms). The parameter line
  edit widget (`AbstractModelComponentLineEditWidget`, parameters only) has a "Make reusable" button, visible while the
  field holds a definition in place (a dict or a number). It names the new parameter `<owner> <field label>` made unique
  by `model/promote.unique_parameter_name` and keeps the definition as a deep copy, so the new parameter is identical to
  the nested one and anything nested in it moves with it unchanged (nested definitions are NOT turned into top-level
  parameters of their own). Decision: the parameter is created when the form is saved (`commit_pending`, called by
  `ModelComponentForm.save` after validation) and not when the button is clicked, so a form that is cancelled or cleared
  leaves nothing behind. The dialogs of the components are not on the editor's undo stack (a save of a form is not an
  undo step anywhere), so "one undo step" is met as one atomic save of the form; undoing is not available, as for every
  form edit. `ParametersDialog.register_parameter` was split out of `add_parameter` to add the page and the list entry of
  the new parameter; the components tree is reloaded through the dialog's `app`. Not done: pywr v2 (its metrics are
  edited by `MetricWidget`, which was left alone). Tests in `tests/widgets/test_promote_parameter.py` (the fixture forms
  lack the storage node, so the test fixture adds it; a form that fails validation opens a modal box, monkeypatch it).
### Functional issues from the 2026-12-03 gap analysis (issues #127-#163)

One branch and PR per issue, cut from `origin/pywr-next-dialect`. The entries of the branches merge in any order (keep all).

- `883fc47` (PR #175) #155 dependencies of a component. New `model/dependencies.py`: `dependencies(model_config, kind, name)`
  returns what the component uses and what uses it, `used_by` and `describe` for messages. pywr v1: a string anywhere in a
  node, parameter or recorder definition (nested definitions included) is a reference when it equals the name of a component
  and its key allows the kind (node keys -> nodes, `table`, `scenario`, keys with "recorder" -> recorders, others ->
  parameters); the keys `name type comment description position url` and any key ending in `func` (agg_func, ... "sum" is a
  function, not a parameter) are skipped; a component is never its own dependency; edges are not references. pywr v2 uses
  `dialects/next/references.find_references`. UI: "Show dependencies..." in the context menus of the components tree
  (tables, parameters, recorders, v2 components) and of a single node on the schematic, opening `DependenciesDialog` (Uses /
  Used by lists, double click shows the component, an unused component says so); the delete prompts (`maybe_delete_component`
  got `used_by`, all 7 callers pass it) list up to 8 users. Renaming already rewrites the references, so the rename dialogs
  were not changed. Not done: the delete prompt of nodes on the schematic. Tests in `tests/test_dependencies.py`.
### Functional issues from the 2026-12-03 gap analysis (issues #127-#163)

One branch and PR per issue, cut from `origin/pywr-next-dialect`. The entries of the branches merge in any order (keep all).

- `8c224c2` (PR #176) #131 results viewer: overlay a second run. `compare_runs(first, second)` in `model/results.py` returns a
  `Comparison`: the traces (matched by label) of both runs on their common dates (`first`, `second`, `difference` =
  second - first) and the labels that are in one run only (`only_first`, `only_second`). The dialog has a "Compare with"
  row (a second run chosen from the runs of the folder, "No second run" first; a "Show the difference" check box); the
  recorders selected for the first run are looked up in the second one (`update_comparison`), the info label counts the
  traces in both runs, in one run only and the recorders missing from the second run, with the labels in its tooltip. In
  individual mode `plot_comparison` draws the ticked traces of both runs (first solid, second dashed) or the difference;
  ticked traces that are only in the first run are not drawn and the plot message says so. Only the individual plot mode is
  compared (the envelope mode shows the first run), the time series table and the trace statistics show the first run, and
  traces present only in the second run are listed but not tickable (they have no row in the trace table). The second
  run is reset when the run list is reloaded. `tests/test_results.py::make_model` got an `end` argument. Tests in
  `tests/test_compare_runs.py`.
### Functional issues from the 2026-12-03 gap analysis (issues #127-#163)

One branch and PR per issue, cut from `origin/pywr-next-dialect`. The entries of the branches merge in any order (keep all).

- `230adc5` (PR #177) #127 bug report from the editor. New package `pywr_editor/bug_report/`: `report.py` (snapshot, redaction,
  Markdown text, `issue_url`), `screenshot.py`, `dialog.py` (`BugReportDialog`), `last_error.py`; a bug button
  (`widgets/bug_report_button.py`) next to About in the status bar, `MainWindow.open_bug_report`. Decisions: (1) the
  repository is the single constant `BUG_REPORT_REPOSITORY = "knoxsp/pywreditor"` (the fork where the dialect work is
  tracked; change it to `pywr-editor/editor` when the work is upstream); (2) the report has the environment, counts only
  for the model structure (node and parameter types are counted by core type, anything else is "custom" so class names
  of the user never appear; the solver is only named if it is a known one), the validation diagnostics grouped by message
  with the quoted names, paths and numbers replaced (`sanitise_message`), and the last error: frames reduced to
  `pywr_editor/...` or the package path (`<path>` otherwise), source lines dropped (they can be user code), messages
  sanitised; `redact` then removes the user, host, home and current folders, the model path, folder and stem and every
  component name of at least 3 characters (shorter ones would match ordinary words) from all the free text including the
  description, which also loses file paths; (3) the screenshot hides the names by default: the text items of the schematic
  are hidden during `grab()` and restored, and the docks and status bar are painted over; (4) confirming copies the
  screenshot to the clipboard and opens the new-issue page with title and body, or, when the address would be over 7000
  characters, copies the text and opens an empty form (the screenshot is then saved to the temporary folder and its path
  is shown); `notify` and `open_url` are the only points that talk to the user or browser, so nothing is opened before the
  button is clicked; (5) the last error is recorded by the uncaught exception hook and `RunWidget.on_model_error`;
  temporary screenshots are in one folder that is removed by `QApplication.aboutToQuit` and `atexit`. Works with v1, v2
  and no model (`BugReportDialog(None, None)`). The button is in the status bar, which stays enabled while a model runs
  or editing is locked. Tests in `tests/test_bug_report.py` (distinctive names, user, host, home and paths asserted absent;
  `QUrl.toString()` decodes the address, compare `toEncoded()`; a dialog with WA_DeleteOnClose must not be given to
  `qtbot.addWidget`).
- `916c6f9` (PR #178) #150 further consistency checks for pywr v2 models. New `dialects/next/consistency.py` (no Qt),
  called from `validate_network()`; every finding is a warning with a path and a component, so the validation
  dialog leads to it, and none marks the model invalid. Rules: (1) an edge slot the node does not offer
  (`check_edge_slots`); (2) a metric set no output saves; (3) an Aggregated virtual node whose relationship has the
  wrong number of factors, and a `ConstantScenario` whose literal `values` differ from its group size (network and
  local parameters); (4) the scenario domain problems of `scenarios.validate_domain` (labels, subset, size).
  Decisions: each rule was probed against the real pywr 2.0.0rc1 (`Model build`) before coding, not taken from the
  upstream source, which is an older revision (the upstream Reservoir has a different spill model). Verified facts
  are in section 5. Node types whose slots could not be probed (Abstraction, which does not build alone) are not
  checked, so no false positive. A test runs the rules over every pywr-next test model that builds and expects no
  warning (it found the converted v1 RiverSplitWithGauge example, which rc1 refuses, as a real case). Not done:
  the Coefficients relationship also needs exactly two nodes (unprobed edge cases), table-based `values`.
- `709031d` (PR #179) #149 keep the bundled pywr v2 schema current. (1) `validation.unknown_types()`: a node, virtual
  node, parameter, table, time series or output whose type is not in the bundled schema gets one warning ("not in
  the schema of pywr-next X bundled with the editor, so its settings are not checked") instead of the confusing
  `'Input' was expected` schema errors, which are dropped for that component; other errors of the model remain.
  Opening and round trip were already fine (the model opens, the schematic draws a generic shape, the node dialog
  shows the unknown settings as JSON); tests now pin it (`ModelConfig` -> `clean_json` == file, and save). (2)
  `utils/pywr_version.py`: `compare_versions` (PEP 440 pre-releases), `pywr_next_versions()` (the editor's Python
  if it is pywr-next, and the managed environments) and `schema_version_notice()`, shown in the validation
  dialog note (`NextDialect.validation_note`) for a version newer or older than the schema. The handshake of the
  runner service carries no pywr version, and the run always uses the environment pinned to the schema version,
  so the notice cannot come from a run. (3) The routine: `docs/updating-the-pywr-next-schema.md`,
  `dialects/next/coverage.py` (`python -m pywr_editor.dialects.next.coverage` lists node types missing from
  `NODE_GROUPS`, `node_roles` and the shapes) and `tests/dialects/test_schema_coverage.py`, which fails until a
  new type is handled or added to `KNOWN_GAPS` (now Placeholder, and Abstraction's role). Not done: types nested in
  metrics or inside other components are not checked for being unknown.
- `397a8ff` (PR #180) #148 conversion to pywr v2: a script that adjusts the converted model. `conversion.convert_model(...,
  script=, cwd=)`: the conversion program (run with the pywr-next environment's Python) loads the script with
  `runpy` after converting and calls `adjust(model, errors)`; `model` is the converted model dict (changed in
  place, or returned), `errors` the rows that did not convert. The script's folder is on `sys.path`, the process
  runs in the model folder. A failure (exception, no `adjust`, a return that is not a dict/None, a model that is
  not JSON) exits with code 3 and the traceback, and raises `ConversionScriptError` (a `RuntimeError`) that
  aborts the conversion; the dialog shows it in the detail of the warning box. Any other failure is not blamed on
  the script. After the script, `unresolved()` decides what is "still unconverted": an error without an attribute
  about a node, parameter, table (or a recorder, as a metric set or output) is resolved when the model has a
  component of that kind and name; attribute errors, edges, scenarios and the time cannot be matched by name and
  stay. `ConversionResult` has `resolved` and `script`. UI: `ConvertDialog` has a Script row (path, Browse,
  "Convert again" which replaces the dialog); the script path is kept per model in the settings
  (`convert/script`) and used by the next conversion, forgotten when the field is emptied, not saved when the
  script fails. Without a script nothing changes (tests). Tested against the real pywr 2.0.0rc1 (parameter of an
  unknown type resolved by a script, traceback, helper module and relative file found, printing in the script).
- `d7d150f` (PR #181) #146: choose the scenarios of a run without editing the model. New `model/scenario_selection.py`
  (no Qt) and `dialogs/run_scenarios/run_scenarios_dialog.py`; ribbon button "Scenarios" in the Run tab
  (`run-scenarios`, disabled without scenarios or during a run, tooltip shows the choice). Decisions: (1) the
  choice is kept in the per-model QSettings key `run/scenarios` (JSON, name -> indexes) and applied to a COPY of
  `clean_json` by `run_model()`; the model file and the editor model never change; (2) v1: the product of the
  chosen indexes (other scenarios: the indexes the model runs, honouring `slice`) becomes
  `scenario_combinations`, or the model's own combinations are filtered; v2: the chosen indexes become the
  group's `subset` (`Indices`), and `combinations` are filtered (label or index values); (3) `prune()` drops
  deleted scenarios, indexes no longer run, choices that restrict nothing, so a stale choice never breaks a run;
  (4) at least one scenario per set must be ticked (Save is disabled otherwise); (5) the choice is recorded as
  `scenario_selection` in `metadata.json` of the run (v1 `export_results`, v2 `convert_run`), empty when the run
  used everything; (6) v1 worker keeps the dict as `model_config`, the v2 worker as `model_dict`. Verified: real
  pywr v1 loads 2 combinations for {"a": [0, 2], "b": [1]}; real pywr 2.0.0rc1 builds and runs a model with the
  subsets (the Python API has no scenario-count accessor, so the count itself is only checked with the editor's
  own `total_scenarios`). Not done: showing `scenario_selection` in the results viewer run info.
- `fc24a6f` (PR #182) #159: preview of the data files of v2 tables and time series. New `model/data_preview.py` (no Qt:
  `read_file`, `preview_table`, `preview_time_series`, `cached_preview`, `columns_of`),
  `dialogs/next_components/data_preview_panel.py`; `NextTablesDialog`/`NextTimeSeriesDialog` set
  `previews_data = True` and show the panel below the form, refreshed 300 ms after the path or read options change
  (`refresh_preview`). Decisions: (1) only the first 20 rows are read (`pandas.read_csv(nrows=21)`); the row
  count comes from counting line breaks and only below 50 MB, else `total_rows` is None; `nrows`, `chunksize`,
  `iterator`, `skipfooter` and `engine` in `kwargs` are ignored; (2) CSV, text, Parquet (needs pyarrow), Arrow/Feather
  and Excel are read, other types, Python-function series, placeholders, URLs and relative paths of an unsaved
  model give a note, a missing, unreadable or empty file gives a red message, never an exception; (3) `time_col`
  is now a `NamePickerWidget` (`COLUMN_FIELDS` in `form/schema_form.py`) whose names are the columns of the file
  (`set_names` blocks the signals of the combo box AND its line edit, which the form also listens to, else the Save
  button is enabled by the refresh); (4) a table is previewed with `header=None` (the lookup says which lines and
  columns are labels): `Row`/`Both` offer the header cells after the first `cols` columns, `Col` offers the first
  column after the first `rows` lines. This reading of the lookup is an assumption, the names are only choices;
  (5) the `column` of a `Table` metric in `MetricWidget` is an editable combo box of the columns of the picked table
  (`COLUMN_CHOICES`), a value that is not in the file or is a list is kept. Not done: columns for the `columns` of a
  `TimeSeries` metric (a Column/Scenario object), previews of Python-parameter files. Tests:
  `tests/dialects/test_next_data_preview.py` (the Parquet test is skipped without pyarrow).

### Next entries
Add a row here with every new commit: hash, issue, decisions. A commit cannot contain its
own hash, so write the entry as "(this commit)" and fill in the hash in the next commit.

## 10. Rules for every commit

1. One commit per issue where possible; title ends with `(#N)`; body says what and why.
   Commits and pull requests carry no author or attribution lines.
2. Do not add the commit to section 9 in the feature commit: entries from several branches
   all go at the same place and conflict when the pull requests are merged. Keep the
   decisions of each commit in a list while working and add them all to section 9 in one
   separate commit (update sections 3, 7 and 8 in that commit too).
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
