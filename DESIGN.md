# arras-energy/arras-climate — package design (draft 2)

Status: decisions 9.1 to 9.9 agreed for the `climate` package in
`arras-energy/arras` (#51), 2026-11-24, and moved here with the package
(arras-energy/arras#93); package decisions (group 1) recorded 2026-11-28;
the model editor (1.9 to 1.12, 1.1 edited) proposed 2026-11-30.

## Purpose

`arras-climate` is the gridlabd `climate` module for the `arras` engine of
Arras Energy (HiPAS GridLAB-D), as a distribution of its own. It provides
the top-level package `climate`, which registers the classes `climate`,
`weather`, and `csv_reader`, the seven class functions of `climate`, and
the `climate::message_flags` and `climate::library_path` globals when a
model loads the module (`module climate;`), and gives their objects the
behavior of gridlabd's `module/climate` in `arras.runner.Runner`
simulations: the weather of a site at each time step, read from TMY2,
TMY3, or CSV weather files or set by the model, with the solar position,
the solar flux on surfaces facing nine directions, the heat index, and an
optional fractal cloud model.

Excluded: the `arras` engine itself (models, classes, units, folders, the
runner), which is in
[arras-energy/arras](https://github.com/arras-energy/arras); the modules
that read climate objects (`generators`, `residential`, `commercial`, and
`powerflow`, in `arras`); downloading weather files (gridlabd's `#weather
get`): files are found on `climate::library_path` and through
`arras.folders`.

Reference version: gridlabd `master` at 076e78a (2026-08-16). Every
"Differences from gridlabd" section in the module docstrings is stated
against that commit.

## Decisions settled

Decisions are numbered `MAJOR.MINOR`, as in `arras`. Group 9 keeps the
numbers it had in `arras/DESIGN.md`, so citations of "decision 9.9" in the
code and documentation of both repositories name the same decision; group
1 holds the decisions about this distribution. Numbers are permanent: a new
decision takes the next minor number in its group, and a reversed decision
is edited in place with the date noted rather than deleted. The package
docstrings cite `arras` decisions as "`arras` decision N".

### 1. Package

| # | Decision |
|---|---|
| 1.1 | The distribution `arras-climate`, in the repository `arras-energy/arras-climate`, holds the top-level package `climate` in `src/climate/` and registers it as the `arras.modules` entry point `climate = "climate:load"` (`arras` decisions 1.13, 1.14). It depends on `arras` (`arras @ git+https://github.com/arras-energy/arras`, in `requirements.txt`) and, for the model editor (1.9), Flask (which `arras` also depends on for `arras --edit`); the module itself uses only the standard library. It uses only public `arras` modules (`editor`, `exceptions`, `exitcodes`, `folders`, `globals`, `model`, `module`, `oclass`, `runner`, `units`). (Edited 2026-11-30: Flask and `arras.editor` added for the editor.) |
| 1.2 | `arras` installs the distribution when a model loads `climate` and no installed package provides it (`arras.model.install_module()`, `arras` decision 6.17); users may install it ahead of time with `pip`. Nothing in this package installs other packages. The `arras` packages `generators`, `residential`, and `commercial` import `climate` only for models that have climate objects (`arras` decision 1.17), so the names they use (`climate.solar_flux()`, `climate.climate.FLUX`, and the private `climate._common.get_state()`) are kept; a change to one of them goes with a change in `arras`. |
| 1.3 | Tests are fast and self-contained: no network, no credentials, no gridlabd install; the suite finishes in under a minute. The repository `conftest.py` turns `arras` module installs off. Coverage is reported but has no threshold. The README examples and the module docstring examples run as doctests. Two ported autotests (`test_WA-Yakima-tmy3.glm`, `test_solar_opt.glm`) load `module assert;`, so `arras-assert` is a test dependency, installed by CI with `--no-deps` and not listed in `requirements.txt`; the autotests that use `tape`, `residential`, or `generators` classes declare GLM stand-ins instead (`src/climate/_test/data/README.md`). |
| 1.4 | Python 3.12 only (`requires-python = "== 3.12.*"`), as `arras`. CI pins `ubuntu-24.04` and Python 3.12, installs the package non-editable (with `arras` from its `main`), checks `MANIFEST.md`, runs pylint (informational) and the tests with coverage, and runs weekly as well, because `arras` changes without a push here. |
| 1.5 | Documentation is pdoc from the docstrings, published with the coverage report at https://arras-energy.github.io/arras-climate after Validation passes on `main`. The docstring style is `arras`'s (decision 1.7 there): Syntax, a spec-style Description, Examples with real output, Caveats, Differences from gridlabd, References. |
| 1.6 | Validation compares every value of the gridlabd reference files (`src/climate/_test/data/reference/`, 9.8) with the package's and reports error metrics per case (`src/climate/_validate/validate_reference.py`); the results are recorded in `src/climate/_validate/README.md`, and a test runs every case, so a value that moves off gridlabd's shows up as a test failure. The class definitions are validated against `gridlabd --modhelp climate` and `--modhelp=json climate` by the tests (9.1). There is no threshold other than the 6 significant digits of the reference. |
| 1.7 | The package moved from `arras` (`src/climate/` at `arras` commit b14ce00, 2026-11-28, arras-energy/arras#93) without its git history, which stays in `arras`. The code moved unchanged, except the one citation of an `arras` decision in a docstring, which now names `arras`. The weather and reference files that the `arras` tests of `generators`, `residential`, and `commercial` read were copied to `arras` (`src/generators/_test/data/`); the originals are here. |
| 1.8 | The data dictionary of the module's classes is generated, not written: `.github/datamodel.py` loads the module named by the `arras.modules` entry point into an empty `arras.model.Model` and writes `DATAMODEL.json` (the module globals and, for each class in registration order, its parent, Python class, summary from its module docstring, pass configuration, TRL, event handlers, and published properties with type, unit, keywords, access, flags, default, description, and, for `object` properties, the classes referred to) and `DATAMODEL.md` (Mermaid class diagrams: an overview of inheritance and references, then the classes with their properties, split by `GROUPS` when a diagram would exceed Mermaid's default 50,000-character limit). gridlabd does not publish the class an `object` property refers to, so `REFERENCES` in the script lists it for every `object` property (`module:class` for another module's class, an empty list for any object); the script fails when an `object` property has no entry, an entry names no `object` property, or a diagram is too large. A default under the user's home folder is written with `~`, so that the files do not depend on the machine that writes them. CI runs it with `--check`, which fails when either file differs from what the script writes, so a class change is merged with its data dictionary. Only `REFERENCES` and `GROUPS` are specific to a module; the rest of the script is the same in every module repository (arras-energy/arras-climate#2, from arras-energy/arras-module-template#1). |
| 1.9 | The module has a model editor, Arras Climate (`climate.editor`), registered as the `arras.editors` entry point `climate = "climate.editor:EDITOR"` (`arras` decision 16.6), so `arras --edit` opens models that use `module climate;` in it. Its page follows Arras PyPower (`pypower.editor` in `arras-energy/arras-pypower`, from eudoxys/ppedit): the same top bar, with *Initialize* and *Run ▾* in place of *Run PF ▾* and *Run OPF ▾*; one tab per class of the module (`climate`, `weather`, `csv_reader`) in place of its *Network*, *Case*, and *Multistep* tabs, each a table of the class's objects with an editor sidebar for the object clicked; and its *Results*, *Issues*, *Agent*, and *Settings* tabs, the Settings tab holding the module globals (in place of the case settings) and the display precision of the units the module's classes use. The page, its style, and its server protocol (session token, request header, undo history, background runs, folder chooser, Agent sessions) are adapted from Arras PyPower, not imported from it: `arras-climate` does not depend on `arras-pypower`. |
| 1.10 | The editor reads a model with `arras.model.Model` in a separate process (`climate.editor._read`), as `arras.editor.save_model()` does (`arras` decision 16.10), keeps the module's objects and globals as the model text gives them, checks each edit with `arras.model.Model` (an in-process model that loads only this module), and saves with `arras.editor.save_model()`, which keeps the other objects of the model and their references by name (`arras` decision 16.13). Objects renamed in the editor are renamed in a copy of the source model first (`arras.model.Model.rename()`, `climate.editor._rename`), so that the references other objects make to them follow. |
| 1.11 | *Initialize* and *Run ▾* run the whole model (other modules included) with `arras.runner.Runner` in a separate process (`climate.editor._run`) that *Stop* ends, from `starttime` to `stoptime` or for a day, week, month, or year. The result keeps the values of the module's objects at the end and the climate objects' weather properties at each step (at most 5000 steps per object; a longer run keeps every n-th step); an edit made during a run discards its result. |
| 1.12 | The editor's tests are in `src/climate/editor/_test/`, use copies of the module's test data, no network, and a fake Messages API client for the Agent sessions. |

### 9. The `climate` module

Inside this group, numbers of other groups (1.3, 1.4) are `arras`
decisions, as they were when the group was written; they are written
"`arras` decision N" below.

| # | Decision |
|---|---|
| 9.1 | The package reproduces gridlabd's `module/climate` (`init.cpp`, `climate.cpp`, `csv_reader.cpp`, `weather.cpp`, `solar_angles.cpp`): the classes `climate`, `weather`, and `csv_reader` in registration order, with the published property names, types, units, keywords, defaults, flags, access, descriptions, pass configurations (`PC_PRETOPDOWN|PC_AUTOLOCK`, `PC_NOSYNC`), and readiness levels, checked against `gridlabd --modhelp climate` and `--modhelp=json`; the seven class functions of `climate`; and the globals `climate::message_flags` and `climate::library_path`. One module per class (`climate.py`, `weather.py`, `csv_reader.py`), with the file reader (`tmy.py`), solar position (`solar_angles.py`), and cloud model (`cloud.py`) in their own modules, and private helpers in `_common.py`. |
| 9.2 | Where the code and gridlabd's documentation disagree, the package follows the code: the documentation pages (`docs/Module/Climate/*.md`) were generated by an older `modhelp` (`city` as `char32`, `solar_dir` and `solar_diff` in `weather`) and do not describe behavior. This reverses `arras` decision 1.3 for this module; see open question 1 (was `arras` open question 7). |
| 9.3 | Behavior is reproduced value for value, including quirks that change results: the day of the year counted from 0 in the CSV solar flux, the quadratic interpolation's `/2*h*h`, and `fgets()` line parts. Weather files are read with a `sscanf()` work-alike and gridlabd's own formats. The exceptions are in 9.4 and 9.9. |
| 9.4 | Where gridlabd's behavior is undefined, the package defines it and lists it under Differences from gridlabd (`arras` decision 1.4): reads past the end of the TMY records (the hours after the last of the year wrap to the first), `record.low_day` and `record.high_day` (`double` members published as `int32`), uninitialized TMY values and records, the shared TMY2 flag and cloud pattern (per object here), `solar` objects without a location, locations outside the cloud pattern, the endless cut search, and an empty CSV file. |
| 9.5 | The cloud model uses a Python `random.Random` per climate object seeded with `randomseed` and the object id, so cloud patterns differ from gridlabd's; `climate.cloud.TILE_SIZE` is a module constant (512, as gridlabd's) so that tests can use smaller tiles. |
| 9.6 | The class functions take the model and the name of a climate object, return the irradiance or `None` where gridlabd returns 0, and use the clock of the running simulation (gridlabd sets an object's clock when it synchronizes; `arras` at the commit). |
| 9.7 | The records of a TMY file depend only on the file, so the last two files read are kept (keyed on path, modification time, and size) and their messages written again when another object or run reads them. |
| 9.8 | The tests port every gridlabd autotest in `module/climate/autotest/` to `src/climate/_test/data/`, with the changes listed in `src/climate/_test/data/README.md`, and compare `arras` with values written by a gridlabd build (master 076e78a) for TMY2, TMY3, and CSV files, the three interpolation modes, daylight saving time, the new year, leap days, and the class functions, within the 6 significant digits of gridlabd's recorders. The Yakima TMY3 file (1.7 MB) is checked in because the autotests need a full year and the tests use no network. |
| 9.9 | Four gridlabd defects are fixed in `arras` only, not in gridlabd (2026-11-24), and listed under Differences from gridlabd (`arras` decision 1.4): `wind_dir` is published in degrees, the unit of the values it holds (gridlabd publishes radians); CSV values are converted from the `weather` units to the `climate` units (gridlabd copies the numbers, so its `humidity` from a file in % is 100 times too large and its `wind_speed` is mph labeled m/s); a CSV run that starts after the last sample of the year moves to the first sample of the next year (gridlabd's next event is in the past, a run error); and the cloud model without a weather file asks for an event every minute (gridlabd's presync returns 0, a run error). The tests compare with gridlabd's values converted accordingly and check the two runs that gridlabd fails. |

## Conventions inherited

From `arras` ([DESIGN.md](https://github.com/arras-energy/arras/blob/main/DESIGN.md),
"Conventions inherited"), and through it the Eudoxys package guidelines
([eudoxys/claude](https://github.com/eudoxys/claude), `skills/eudoxys-package`):

- `src/` layout with the tests in `src/climate/_test/` and their data in
  `src/climate/_test/data/`, each with a README (`arras` decision 1.11);
- one module per class with one public class; private helpers start
  with `_`;
- behavior from class event handlers `python:climate.EVENT` (`arras`
  decisions 1.13, 2.6); messages through `Runner.current()`;
- exceptions derived from `arras.exceptions.ArrasException`
  (`ClimateError`), arguments checked early;
- "Differences from gridlabd" numbered in each module docstring with the
  reference commit (`arras` decision 1.4);
- pinned runner and Python in CI; pylint informational; coverage
  informational;
- one concern per PR, each PR referencing an approved issue
  (`CONTRIBUTING.md`); every issue assigned (`assign-issues.yaml`).

Departures from the Eudoxys guidelines, as in `arras`: the `src/` layout,
the documentation at `arras-energy.github.io` rather than `eudoxys.com`,
and no `"eudoxys"` keyword (not a Eudoxys package; not installed with
`epm`).

## Module layout

```
src/climate/       gridlabd climate module (group 9), entry point climate:load
  __init__.py      package docs; load(model), classes(), init/presync/reader_init(name,t)
  climate.py       Climate: class climate; heat_index(), solar_flux(), class functions
  weather.py       Weather: class weather
  csv_reader.py    CsvReader: class csv_reader (CSV weather files)
  tmy.py           TmyReader: TMY2 and TMY3 weather files
  solar_angles.py  SolarAngles, SolposData: solar position, SOLPOS, Perez model
  cloud.py         CloudPattern: cumulus cloud model
  _common.py       messages, per-object state, sscanf(), local time, interpolation
  _test/           pytest tests; climate_test_files.py, climate_test_solar.py (helpers)
    data/          gridlabd climate autotests ported to arras; weather files
      reference/   values written by gridlabd, and the script that made them
  _validate/       values compared with the gridlabd reference files (1.6)
  editor/          Arras Climate, the model editor (1.9), entry point climate.editor:EDITOR
    __init__.py    package docs; ClimateEditor, EDITOR (arras.editor.Editor)
    model.py       ClimateModel: the module's objects and globals of a model; checks, save
    server.py      create_app(): Flask server and JSON API; Editor (undo history, runs)
    runjob.py      RunJob: a run of the model in a separate process
    claude.py      Sessions: Agent sessions (Anthropic Messages API)
    cli.py         main(): serve, check, new
    _read.py, _rename.py, _run.py   the separate processes (1.10, 1.11)
    static/        the page (index.html, app.js, style.css; vendored Plotly)
    _test/         editor tests (1.12)
```

Dependencies on `arras`:

```mermaid
graph LR
  climate --> arras.folders
  climate --> arras.globals
  climate --> arras.model
  climate --> arras.module
  climate --> arras.oclass
  climate --> arras.runner
  climate --> arras.units
  climate --> arras.exceptions
  climate --> arras.exitcodes
  climate.editor --> arras.editor
  climate.editor --> arras.model
  climate.editor --> arras.runner
```

Packages in `arras` that use this one, only for models with climate
objects (`arras` decision 1.17):

```mermaid
graph LR
  generators -.-> climate
  residential -.-> climate
  commercial -.-> climate
```

## Contracts

| function | called by | does |
|---|---|---|
| `load(model)` | `arras.model.Model.load_module("climate")` (entry point) | loads the module in `Module.registry`; registers the three classes and the class functions of `climate` (once per process); creates the `climate::` globals in the model |
| `init`, `presync` `(name, t)` | the event handlers of class `climate` | initializes the object (weather file, location, records) and updates its weather at each time; raises `ClimateError` outside a run or for an object of another class |
| `reader_init(name, t)` | the `init` handler of class `csv_reader` | reads the CSV file |
| `classes()` | users | the registered classes of module `climate`, in registration order |
| `climate.editor.EDITOR` | `arras --edit` (`arras.editors` entry point) | starts the editor server for one model file (`python -m climate.editor serve`) |
| `solar_flux(model, name)` | users; `residential.house` in `arras` | the nine solar fluxes (W/sf) of a climate object, in compass point order |
| `heat_index(temperature, humidity)` | users | the heat index (degF) of a temperature (degF) and a relative humidity |
| class functions (9.6) | `generators.solar` in `arras`, users | the irradiance on a surface; `None` where gridlabd returns 0 |

## Data sources and method

| output | source |
|---|---|
| hourly weather, location, records | TMY3 or TMY2 file (`tmy.py`, gridlabd's `tmy2_reader`), interpolated `NONE`, `LINEAR`, or `QUADRATIC` |
| samples | CSV file (`csv_reader.py`), with `$` properties for the location and the `timefmt` and `columns` options |
| solar position and flux | `solar_angles.py` (gridlabd's `SolarAngles`, SOLPOS, Perez model) |
| cloud cover | `cloud.py` (gridlabd's fractal cloud model, seeded per object, 9.5) |

The values are reproduced, not reconciled: the tests compare them with
gridlabd's (9.8) and the validation reports the differences (1.6).

## Files and formats

| format | read | reference |
|---|---|---|
| TMY3, TMY2 | `climate.tmy.TmyReader` | gridlabd `module/climate/climate.cpp`, `climate.h` |
| CSV weather | `climate.csv_reader.CsvReader` | gridlabd `module/climate/csv_reader.cpp` |

## Dependencies

| need | status |
|---|---|
| `arras` | ✔ `arras-energy/arras` `main`: public modules only (1.1), and `Model.module_installer` (`arras` decision 6.17) for the tests |
| `arras-assert` | test only: two autotests load `module assert;` (1.3) |
| third-party packages | Flask, for the editor (1.1, 1.9); none for the module |
| `arras.editor` | ✔ `arras-energy/arras` `main` (arras-energy/arras#115): `Editor`, `save_model()` |
| `Runner` progress `stage` | ✔ `arras-energy/arras` `main` (arras-energy/arras#117); without it the editor's runs record one more sample at the end |
| `gridlabd` install | not needed; the reference values were written by a gridlabd build and are committed (9.8) |

## Known issues to handle

- The GLM clock block does not read `timestamp` and object names may not
  contain spaces in `arras`; the ported autotests are changed for both
  (`src/climate/_test/data/README.md`; `arras` open question 8).
- The autotests declare GLM stand-ins for the `tape`, `residential`, and
  `generators` classes they use (1.3); loading those modules would make
  the tests depend on `arras-tape` and on `arras`'s module packages.
- The package fails runs only by its handler results; it does not call
  `Runner.setexitcode()` where gridlabd writes an error and goes on
  (`arras` open question 10).
- `generators`, `residential`, and `commercial` in `arras` use names of
  this package (1.2), including the private `climate._common.get_state()`;
  renaming them breaks those packages, and `arras` CI tests them only
  against this repository's `main`.
- The Yakima TMY3 file and the three `solar_*.csv` reference files have
  copies in `arras` (`src/generators/_test/data/`, 1.7); a change to one
  of them is made in both repositories.

## Open questions

1. Should gridlabd's climate documentation be regenerated from the code
   (9.2), and the undefined behaviors of 9.4 be fixed in gridlabd, as was
   done for `assert` (`arras-assert` 8.4, 8.5)? Until then the package
   follows the code and defines what the code leaves undefined. The
   defects of 9.9 stay in gridlabd by decision. (Was `arras` open
   question 7.)
