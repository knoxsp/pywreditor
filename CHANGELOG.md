# Changelog

All notable changes to this project will be documented in this file.
All issue numbers are relative to <https://github.com/pywr-editor/editor>

## Unreleased

### Added

- Validation of pywr v1 models reports an edge that does not have two items (the nodes) or four (the nodes and
their slots), and a `RiverSplit`, `RiverSplitWithGauge` or `MultiSplitLink` with fewer than two factors or, for a
`MultiSplitLink`, a number of factors that is not `extra_slots` plus one. pywr cannot load these models
- A pywr v1 model that is adjusted in memory when it is opened (missing sections added, metadata defaults, schematic
positions moved from `editor_position`) shows "Adjusted on opening" in the status bar. It lists what changed and
says that the file is not changed until the model is saved
- "Open results" in the context menu of a node, on the schematic and in the components tree, opens the results
viewer on the latest run with the results of that node selected: the recorders of a pywr v1 node and the results
saved under the name of a pywr-next node. The action is disabled when the model has no saved results
- **Results viewer: exceedance curves.** The plot can switch from the time series to the exceedance curve of each ticked trace (issue #129).
- **Results viewer: save the plot and its data.** The plot can be saved as an image, and the ticked traces over the time range shown as a CSV file.
- **Help menu.** Links to the pywr v1, pywr v2 and editor documentation, with the page of the open model's format first. The start screen has a Documentation button for the same links.
- **Results viewer: summaries over calendar periods.** Series can be summarised by month, quarter or year (mean, sum, min, max or median), and restored to the original resolution.
- **Run errors link to the components they name.** The error dialog of a failed run has a button for each node, parameter, recorder or table named in the message, and guidance for frequent causes of pywr v1 errors.
- **Repair references to missing components.** In the validation dialog a reference to a node, parameter, table or scenario that does not exist can be pointed at the most similar existing name, or the missing parameter or scenario can be created. Each repair is one undo step.
- **New model from an example.** "New model" offers an empty model or one of three example networks for each format.
- **Make a nested parameter reusable.** A parameter defined in place in a pywr v1 form can be moved to a new model parameter with a unique name, which is created when the form is saved.
- **Dependencies of a component.** "Show dependencies..." lists the components a node, parameter, recorder or table uses and the ones that use it, including references inside nested definitions. The delete prompts name the components that use the item.
- **Results viewer: compare two runs.** A second run can be drawn next to the first on the dates both have, or as the difference between them. Traces in one run only are listed.
- **Report a bug from the editor.** A bug button in the status bar prepares a report with the environment, the structure of the model as counts, the validation problems and the last error, without names, values or paths, and an optional screenshot that hides names. The whole report is shown first. Confirming opens a new GitHub issue in the browser with the report filled in.
- Choose the scenarios of the next runs without changing the model file. A "Scenarios" button in the Run tab lists
the scenarios (pywr v1) or scenario groups (pywr-next) and shows how many combinations will run. The choice is saved
with the model's settings, applied to a copy of the model when a run starts, and recorded in the results of the run
- The tables and time series dialogs of pywr-next models show the first rows of the data file, with the number of
rows and columns, and a message when the file is missing or cannot be read. The time column of a time series and the
column of a table metric are picked from the columns of the file
- Validation of pywr-next models reports an edge slot that the node does not offer, a metric set that no output
saves, an aggregated node with the wrong number of factors, a constant scenario parameter whose values do not match
the size of its scenario group, and scenario group problems (labels, subset, size)
- Validation of pywr-next models reports a component whose type is not in the bundled schema as one warning, instead of
a list of schema errors, and says in the validation dialog when the installed pywr-next is newer or older than the
bundled schema. `docs/updating-the-pywr-next-schema.md` describes how to update the schema, and a test lists the node
types that are not handled yet
- File -> "Convert to pywr-next" accepts a Python script with an `adjust(model, errors)` function that changes the
converted model. Components that the script supplies are no longer reported as not converted, and a script that fails
stops the conversion with its traceback. The script is remembered for the model

### Fixed

- Setting only the source slot of an edge wrote an edge with three items, which pywr v1 cannot load. Both slots
are written now, with null for the one that is not set. Models that already have such edges are reported by the
validation

## 2.1.1-dialect-dev.7 - 2026-11-23

Development build of the `pywr-next-dialect` branch. It adds pywr-next (pywr 2.x) support and collects everything
done since v2.1.1. It is a pre-release: the Windows installer and the macOS build are less tested than the Linux one.

### Added

- **pywr-next (pywr 2.x) support.** The editor now has two dialects, `v1` and `next`, and detects the format of a
model when it is opened (a model with a `network` is pywr-next). The pywr v1 code path is unchanged. "New model"
asks which format to create
- pywr-next models open on the schematic. Nodes, parameters, tables, time series, metric sets and outputs are edited
in forms generated from the bundled pywr-next JSON Schema (2.0.0rc1), so the forms follow the schema. Unknown values
can be edited as JSON. The metric widget, the node library (grouped, with new shapes for Delay, WaterTreatmentWorks,
Turbine, Abstraction and PiecewiseStorage), local parameters and the search and rename of references work for both
dialects
- Time domain and scenarios dialogs for pywr-next models, with their own ribbon panel
- A Python code editor for Python parameters with syntax checks and a dry run in a separate process. The code is kept
in a `<model>_parameters.py` file next to the model
- "Add to metric set..." on nodes and parameters, from the schematic and the components tree
- pywr-next models can be run from the toolbar (run, step, run to a date, stop). The editor starts the pywr-next
runner service, which stops when the editor closes. The results are opened in the existing results viewer
- File -> "Convert to pywr-next" converts a pywr v1 model with pywr-next's own converter. A dialog lists what could
not be converted. Shapes, the map, GIS layers and node appearance carry over
- The editor installs pywr-next in its own managed environment (using uv) after a consent prompt that shows where it
will be installed. uv is bundled with the editor builds. pywr v1 and pywr-next can be installed side by side
- Models with several networks open read-only, one network at a time
- Connections are checked in both dialects. The schematic only offers valid targets (no connection out of an Output,
into an Input or Catchment, to itself, or duplicated), explains why a node cannot be connected, and the validation
dialog reports invalid edges and nodes that are on no route
- The forms of both dialects check the values against the schemas. A value the schema rejects blocks Save with a
message in words; a reference to a missing component or file is a warning
- Nodes with no schematic position are placed at their geographic position, and auto layout keeps unconnected nodes
near the cluster
- The Linux and macOS (Apple silicon) builds, and a CI release workflow that builds the Windows installer, a Windows zip,
a Linux archive and a macOS disk image

### Changed

- The editor data in the model file is moved to the sidecar. If the sidecar cannot be written (read-only folder), the
model is still saved, with the data inline, and a warning is shown. The newer inline data wins over an older sidecar
- The editor reloads a model changed outside the editor by comparing the file with itself, so models that the editor
normalises on load are no longer reloaded in a loop
- The Windows installer installs the whole PyInstaller folder instead of a hand-maintained list of files
- Node colour, size and style of pywr-next nodes are stored in `editor:*` tags in `meta.tags`, and the positions in
`meta.position`

### Fixed

- Deleting a recorder from the components tree deleted a parameter with the same name
- Connections with different slots between the same two nodes are kept when a node is deleted or a connection is
disconnected and the action is undone
- The editor no longer aborts with "QThread: Destroyed while thread is still running" when a run ends or when the
window is closed during a run
- Malformed GeoJSON and shapefile layers, very large GIS files and duplicated GIS layer IDs no longer break the map
- Run-to dates, the end date with a time of day and time zones of the runner service are handled correctly
- A scenario of size 1 can be saved

## Also in 2.1.1-dialect-dev.7: changes since v2.1.1 before the pywr-next work

### Added

- Geographic view: nodes can be placed by their geographic position and shown on top of OpenStreetMap tiles. A toggle
switches between the schematic and the geographic coordinate systems, nodes can be moved in either, and a minimap
gives an overview. The map CRS, GIS layers (shapefiles) and other options are managed from the Schematic -> Map
settings panel, and the CRS is stored in the model metadata. Nodes with polygon geometries are drawn as footprints
on the map. Panning large models is faster
- Colour, size and visibility can be set for individual nodes and for all the nodes of a type, from the node and
legend context menus. The changes can be undone
- A schematic legend to hide nodes by type, a snap-to-grid option and a Settings tab with the zoom direction and
legend placement options
- A dockable node data panel, opened by double-clicking a node, to edit the node configuration. The components tree
is dockable too, and nodes in it can be searched and selected with Ctrl/Shift to be selected together on the schematic
- A Validate model button in the Model tab. It lists the structural problems found by the bundled pywr-v1-schema,
the references to missing nodes, parameters, tables and scenarios, missing files and orphaned components, with
the location of each problem (double-click to go to the component). The Check with Pywr button loads and sets up the
model with the Python paths, imports and solver of a run, without stepping it. A run does not start when the model
refers to components that do not exist
- A Copy file path button in the Model tab, and the window title shows the parent folder of the model file, to tell
apart files with the same name
- A table data editor
- A dockable IPython console to run the model and read the results. The Python paths and modules, the solver and
whether to save results can be configured, and the schematic can be laid out automatically
- The editor can run on Linux and macOS. The unit tests run on Windows, Linux and macOS, and the release workflow
builds the Windows installer and zip file, a Linux archive and a macOS disk image. The Linux and macOS builds are
new and less tested than the Windows one

### Changed

- The model file only has what Pywr defines. The data of the editor (the shapes, the schematic size, the node styles,
the map settings and the GIS layers, and the footprints of the nodes) is stored in a `.pywr-editor` folder next to the
model file, in `<model file name>.json`, which names the model it belongs to. The positions stay in the `position` of the
nodes (`schematic` and `geographic`, as defined by Pywr). A footprint is saved as its centroid. Models with the data
inside are read as before and are saved without it, the first time they are saved. Keep the folder with the model to
keep the shapes and styles

- Finding the orphaned parameters and recorders is much faster on large models
- The schematic position of a node is stored in the `schematic` key of its `position`, as defined by the pywr
specification, instead of the editor-only `editor_position` key. Models using `editor_position` are migrated when loaded.
The schematic position is no longer converted from pywr coordinates and is shown as stored
- Model errors are shown in a resizable dialog with a monospace stack trace
- The Value column of the components tree fills the width of the panel
- Schematic zoom is anchored on the cursor and the canvas is unbounded
- A fixed light palette is used so dialogs are readable on dark desktop themes
- "Export to Excel" writes an `.xlsx` file with `openpyxl` and opens it with the default application instead of
using Excel via COM. It no longer requires Microsoft Excel and works on all platforms. The Excel buttons are
displayed on all platforms
- Files and URLs are opened with `QDesktopServices` instead of `os.startfile`
- The Windows jump list is only used on Windows. Other platforms use a no-op implementation
- `pywin32` is only installed on Windows, and `scipy` and `openpyxl` are now explicit requirements. The `build.py`
script calls `pyside6-rcc` instead of `pyside6-rcc.exe`

### Fixed

- The editor keeps running when a model fails to load, and windows opened from the start screen are no longer
garbage collected
- Errors logged with `traceback.print_exc()` showed "None" in the log message. When exporting an annual profile to
Excel this also raised a `TypeError` that hid the error dialog. `traceback.format_exc()` is now used
- The model run worker forced a garbage collection from its own thread, which could crash the editor when Qt objects
were destroyed outside the GUI thread
- Actions without a connected slot are no longer connected, as PySide6 6.11 and later reject `None`

## v2.1.1 - 2025-12-16

### Fixed

- Added more plain node colours ([#228](https://github.com/pywr-editor/editor/issues/228))
- Fixed detection of some node styles ([PR#230](https://github.com/pywr-editor/editor/pull/230))
- Freeze multiprocessing on Windows to prevent infinite loop bug in some scenarios. The timer checking for file changes was also fixed when the model is modified before the window loads ([PR#237](https://github.com/pywr-editor/editor/pull/237))

### Changed

- Added toggle to enable file synchronisation ([PR#232](https://github.com/pywr-editor/editor/pull/232))
- Do not close the dialog if the form validation fails ([PR#231](https://github.com/pywr-editor/editor/pull/231))

## v2.1 - 2024-02-18

### Fixed

- Disable action buttons (move and delete) after adding a new control curve. This prevents the editor from
crashing when no item is selected in the widget ([#202](https://github.com/pywr-editor/editor/issues/202))
- If the model has changes and is reloaded, two save prompts used to be displayed ([#212](https://github.com/pywr-editor/editor/issues/212))
- When user clicks on a searched item in the global search, no action is triggered ([#214](https://github.com/pywr-editor/editor/issues/214))
- Scroll with the mouse wheel was too slow in the panel used to add new nodes and shapes ([#216](https://github.com/pywr-editor/editor/issues/216))

### Changed

- Updated dependencies ([#197](https://github.com/pywr-editor/editor/issues/197))
- The list of model parameters are now alphabetically sorted in the UI dropdown menus ([#205](https://github.com/pywr-editor/editor/issues/204))
- To improve user experience dialogs are automatically closed after a form is saved ([#208](https://github.com/pywr-editor/editor/issues/208))

### Added

- Added ability to clone a node from the schematic. By right-clicking on a node and pressing "Clone" the node and 
its model is configuration are cloned. The new node is assigned a random name ([#205](https://github.com/pywr-editor/editor/issues/204))
- Updated support for pywr to 1.23. The `loss_factor`in `LossLink`can now be provided as a parameter ([#210](https://github.com/pywr-editor/editor/issues/210))
- Users can now double click on a schematic item (node or shape) to edit it ([#214](https://github.com/pywr-editor/editor/issues/214))
- When selecting a named parameter or recorder from a dropdown, display its configuration in a tooltip ([#220](https://github.com/pywr-editor/editor/issues/220))
- Double click on a model component (recorder or parameter) to edit it in a list or table widget ([#222](https://github.com/pywr-editor/editor/issues/222))
- Listen for changes to the JSON file made externally (for example using a text editor). If there are any, the 
 editor will be reloaded to include the new changes ([#224](https://github.com/pywr-editor/editor/issues/224))

## v2.0.3 - 2023-08-19

### Fixed

- Negative costs could not be input for a `ControlCurvePiecewiseInterpolatedParameter`([#191](https://github.com/pywr-editor/editor/issues/191))
- Allow floats in the RBF bounds in the optimisation section ([#193](https://github.com/pywr-editor/editor/issues/193))
- When pywr is running and the inspector tree is open, the editor crashed due to a wrong function signature ([#195](https://github.com/pywr-editor/editor/issues/195))

### Changed

- Distributed application will now contain `pywr-1.21.0` and `Qt-6.5.2` ([#197](https://github.com/pywr-editor/editor/issues/197))

## v2.0.2 - 2023-07-29

### Fixed

- Fixed import of `tables` module in the GitHub pipeline ([#186](https://github.com/pywr-editor/editor/issues/186))
- Some dictionary keys of a nested `ConstantParameter` were dropped when the parameter configuration was saved ([#188](https://github.com/pywr-editor/editor/issues/188))
- The editor version in the Windows installer setup is updated during a release

## v2.0.1 - 2023-05-31

### Fixed

- The frozen application and installer did not include some imports needed by pywr ([#183](https://github.com/pywr-editor/editor/issues/183)).

## v2.0.0 - 2023-05-29

### Added

- Pywr is now bundled with the editor, and you can run and debug your model using the new Toolbar `Run` tab. You can also change the start, end date, timestep as well as run and pause the model to a specific date ([#122](https://github.com/pywr-editor/editor/issues/122))

### Changed

- The code of some classes have been improved ([PR #176](https://github.com/pywr-editor/editor/pull/176), [PR #177](https://github.com/pywr-editor/editor/pull/177), [PR #181](https://github.com/pywr-editor/editor/pull/181)) 
- Qt 6.5 is now required ([PR #175](https://github.com/pywr-editor/editor/pull/175))

### Fixed

- When values in `ControlCurvePiecewiseInterpolatedParameter` were provided as nested lists, the values were not transposed and were assigned to the wrong control curve. The parameter form now also shows a new column in the control curve and value fields to easily map and assign the values to each area defined by the control curves ([#173](https://github.com/pywr-editor/editor/issues/173)).
- If one or more nodes did not have the `position` attribute, the editor showed a warning message every time the schematic was reloaded. The message is now shown only when the schematic is first initialised. ([#178](https://github.com/pywr-editor/editor/issues/178)).

## v1.6.0 - 2023-04-02

### Added

- Added support to multi-line comments ([#146](https://github.com/pywr-editor/editor/issues/146)).
- Add icons to contextual menu actions and fixed menu style on right-click menu on form inputs ([#159](https://github.com/pywr-editor/editor/issues/159)).
- Added node icons in contextual menu. When you right-click on a node to change an edge, the contextual menu now shows the node icons to easily identify the node to connect or disconnect ([#166](https://github.com/pywr-editor/editor/issues/166)).

### Changed

- The window title now shows the model name first  ([#170](https://github.com/pywr-editor/editor/issues/170)).
- Open the start screen when user click on the "Open model file" button in the toolbar ([#153](https://github.com/pywr-editor/editor/issues/153)).
- The message box, after a validation tool is run, displays a different icon if the model validation is successful ([#155](https://github.com/pywr-editor/editor/issues/155)).
- The fields to select multiple nodes and parameters are now disabled if there are no nodes or parameters in the model ([#163](https://github.com/pywr-editor/editor/issues/163)).

### Fixed

- Fixed an exception when a H5 file has columns cast as integers ([#157](https://github.com/pywr-editor/editor/issues/157)).
- Fixed exception file logging when the exception hook creates a string instead of an Exception object ([#165](https://github.com/pywr-editor/editor/issues/165)).
- The metadata field in the table recorder is now optional ([#160](https://github.com/pywr-editor/editor/issues/160)).

## v1.5.1 - 2023-03-29

### Added

- A new reload button was added to the toolbar to reload the JSON file in case it was externally edited ([#148](https://github.com/pywr-editor/editor/issues/148)).
- Added comment field in the form of RBF parameter ([#126](https://github.com/pywr-editor/editor/issues/126)).

### Changed

- The width of form widgets handling float numbers have been shrank. Some fields also now restrict the value to a specific range (for ex `initial_volume_pc` is now constrained between 0 and 1) ([#144](https://github.com/pywr-editor/editor/issues/144)).
- When cloning a recorder or parameter, the latest saved configuration is now used ([#138](https://github.com/pywr-editor/editor/issues/138)).
- Integers are now allowed in the upper and lower bounds of a RBF parameter. Previously only a list of integers was allowed ([#136](https://github.com/pywr-editor/editor/issues/136)). 
- Increased the minimum width of the parameter dialog to hide the horizontal scrollbar in the scrollable area of the form. Some forms are too large to properly fit into the child widget. ([#127](https://github.com/pywr-editor/editor/issues/127)).

### Fixed

- When a parameter or recorder, sharing the same name of a node, was renamed, the node name was being replaced in 
  the `edges` as well ([#142](https://github.com/pywr-editor/editor/issues/142)).  
- To prevent duplicated entries, the paths in the recent projects are now normalised ([#140](https://github.com/pywr-editor/editor/issues/140)).
- Fixed appearance of ComboBox icon with tables. The icon appeared too large on some screens ([#134](https://github.com/pywr-editor/editor/issues/134)).
- Fixed validation of custom parameters when user attempted to add a table in the dictionary ([#132](https://github.com/pywr-editor/editor/issues/132)).
- Fixed validation of RBF parameter when the day field is empty or invalid. The form used to throw a TypeError exception ([#128](https://github.com/pywr-editor/editor/issues/128)).

## v1.5 - 2023-03-27

### Added

- The configuration of a selected recorder or parameter can now be copied as a new recorder or parameter by using the 
  "Clone" button in the dialogs ([#115](https://github.com/pywr-editor/editor/issues/115)).
- New icons (QtAwesome) have been added to all buttons to improve design and UI accessibility
  ([#117](https://github.com/pywr-editor/editor/issues/117)).
- Tables in the tree widget now display an icon depending on the table type ([#119](https://github.com/pywr-editor/editor/issues/119)).
- A new search functionality was added. Users can now search and quickly edit nodes, parameters, tables and recorders 
  by clicking on the "Search" button in the toolbar or pressing `CTRL+F` ([#123](https://github.com/pywr-editor/editor/issues/123)).

## v1.4.3 - 2023-03-25

### Changed

- Parameter, recorder, scenarios and tables are now sorted by name in the setting dialogs
  The components can now be easily identified in the left-hand side widget in the modal dialogs.
  ([#107](https://github.com/pywr-editor/editor/issues/107)). 
- Improve description of threshold parameters ([#109](https://github.com/pywr-editor/editor/issues/109)).
- Colour contrasts and some layouts have been changed to improve accessibility. 
  Tables also display an icon next to their names to identify the file extension
  ([#111](https://github.com/pywr-editor/editor/issues/111)).

### Fixed

- Fixed the form attribute name identifying the storage node in `MinimumVolumeStorageRecorder`. The recorder uses `node`
  instead of `storage` ([#105](https://github.com/pywr-editor/editor/issues/105)).

## v1.4.2 - 2023-03-20

### Changed

- Recent projects in the start screen are now sorted by date ([#89](https://github.com/pywr-editor/editor/issues/89)).
- Node names are now sorted alphabetically in any drop-down menus ([#90](https://github.com/pywr-editor/editor/issues/90)).
- The `mrf`, `mrf_cost` and `cost` attributes of a`RiverGauge` node are now optional
  ([#94](https://github.com/pywr-editor/editor/issues/94)).
- Some component types (nodes and recorders) were not detected correctly in tree widget
  ([#100](https://github.com/pywr-editor/editor/issues/100)).
- Improved release of Windows binary files using GitHub Actions
  ([#102](https://github.com/pywr-editor/editor/issues/102)).

### Fixed

- `NodesAndFactorsTableWidget` was not loading correctly when the flow factor list was
 empty or did not save the form data for certain node types
 ([#93](https://github.com/pywr-editor/editor/issues/93)).
- Pandas `read_excel` only supports integers as `index_col`. The editor now stores the index as integers
  instead of strings ([#98](https://github.com/pywr-editor/editor/issues/98)).

## v1.4.1 - 2023-03-18

### Added

- A red, purple or pink circle can now be set to customise the appearance of a schematic node
  ([#86](https://github.com/pywr-editor/editor/issues/86)).

### Changed

- Improved label and description of relative storage field in nodes. The editor now checks that the provided storage
  is between 0 and 1 ([#77](https://github.com/pywr-editor/editor/issues/77)).
- If the model title is changed, the window title is now updated to use the new
  model name ([#83](https://github.com/pywr-editor/editor/issues/83)).

### Fixed

- Fixed `TableValuesWidget` initialisation when widget uses multiple variables and the provided value is `None` 
  ([#79](https://github.com/pywr-editor/editor/issues/79)).
- When a node, with an already-set edge colour, is connected, the edge color is set to gray instead of the 
  preferred colour ([#81](https://github.com/pywr-editor/editor/issues/81)).
- Fixed Inno Setup installation script

## v1.4.0 - 2023-03-11

### Added

- Custom shapes can now be added onto the schematic (text, arrow and rectangle) using the node panel in the toolbar. Their
  appearance can also be customised and all shapes are stored in the JSON file
  ([#44](https://github.com/pywr-editor/editor/issues/44)).

### Changed

- Only unique values from a DataFrame index are not provided when setting up a table   
  ([#61](https://github.com/pywr-editor/editor/issues/61)).

### Fixed

- The Windows installer release did not build on GitHub actions due to a wrong file 
  pattern in the `.iss` config file ([#58](https://github.com/pywr-editor/editor/issues/58)).
- Fixed an exception when the dialog to open a new JSON file was disregarded   
  ([#59](https://github.com/pywr-editor/editor/issues/59)).
- Custom nodes could not be added on the schematic when dragged from the node panel   
  ([#64](https://github.com/pywr-editor/editor/issues/64)).
- When changing a nested parameter for a node, the "Save button" in the main form did not get enabled.
  Users were not able to save the node form ([#66](https://github.com/pywr-editor/editor/issues/66)).
- A tooltip in the parameter dialog was not rendering the node name ([#68](https://github.com/pywr-editor/editor/issues/68)).
- Allow users to input negative numbers when setting up a control curve ([#70](https://github.com/pywr-editor/editor/issues/70)).
- Fixed an exception when validating the form for `ControlCurvePiecewiseInterpolatedParameter` 
  ([#72](https://github.com/pywr-editor/editor/issues/72)).
- Fixed an exception when saving a recorder form ([#74](https://github.com/pywr-editor/editor/issues/74)).

## v1.3.0 - 2023-02-06

### Added

- Added support for pywr-1.20.0. The editor (1) recognises the new `RollingMeanFlowNodeParameter`; (2) it makes the relative and 
  absolute initial volume optional when the maximum volume of a storage node is constant; and (3) it adds support for the 
  timestep offset in the `DataFrameParameter` and `TablesArrayParameter` ([#55](https://github.com/pywr-editor/editor/issues/55)).

### Changed

- The toolbar save button is not enabled using a Slot when a change is applied to the model. This was previously 
  implemented using a `QTimer` object ([#47](https://github.com/pywr-editor/editor/issues/47)).
- Properly style tooltips ([#51](https://github.com/pywr-editor/editor/issues/51)).

### Fixed

- The parameter and recorder icons are now properly scaled on any screen when used in `QlineEdit` or `QComboBox` 
  widgets ([#5](https://github.com/pywr-editor/editor/issues/5)).
- Any `Storage` node was recognised as `Reservoir` node. The node type is now visible in the node library and 
  properly identified in all widgets ([#53](https://github.com/pywr-editor/editor/issues/53)).

## v1.2.0 - 2023-01-02

### Added

- Added support for `WeightedAverageProfileParameter` (added in pywr-1.19.0) ([#3](https://github.com/pywr-editor/editor/issues/3)).
- The schematic now supports undo/redo operations of the following actions: add node, connect node, delete nodes, disconnect 
  node and move nodes ([#41](https://github.com/pywr-editor/editor/issues/41)). The undo/redo actions can be triggered by 
  clicking on the new toolbar buttons or using the keyword shortcuts for undo operations in your OS (`CTRL+Z` or `CTRL+Y` in Windows)
- The nodes on the schematic show a tooltip summarising all the node's properties ([#45](https://github.com/pywr-editor/editor/issues/45))

### Fixed

- Fixed item manipulation in `TableView` and `ListView` widgets. Selection in clear after an item is deleted or moved to
  prevent unexpected behaviours ([#30](https://github.com/pywr-editor/editor/issues/30))

### Changed

- When a modal dialog is open, inputs to the `MainWindow` are now blocked ([#36](https://github.com/pywr-editor/editor/issues/36))
- The save button in the toolbar is now enabled using a Slot instead of a `QTimer` object ([#47](https://github.com/pywr-editor/editor/issues/47))

## v1.1.0 - 2022-12-17

### Fixed

- Prevent the editor from crashing when user was asked to save the model file on exit ([#11](https://github.com/pywr-editor/editor/issues/11))
- Check if Microsoft Excel is installed. If it is not, the import/export buttons, available in some widgets, will now be hidden ([#15](https://github.com/pywr-editor/editor/issues/15))
- The file names, in the recent project list in the welcome screen, were clipped ([#17](https://github.com/pywr-editor/editor/issues/17))
- When the editor was launched with the option to generate the debug/log file, the file was saved in the wrong path ([#19](https://github.com/pywr-editor/editor/issues/19))
- Prevent the editor from crashing when the model dictionary, loaded from a JSON file, does not have the "table" key ([#21](https://github.com/pywr-editor/editor/issues/21))

## v1.0.0

- This is the first release of pywr editor
