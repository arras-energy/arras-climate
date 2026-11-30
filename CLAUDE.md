# CLAUDE.md

Guidance for Claude when working in the `arras-energy/arras-climate`
repository. General package conventions are in the `eudoxys-package` skill
([eudoxys/claude](https://github.com/eudoxys/claude)) and in `arras`'s
`DESIGN.md`; this file records only what is specific to this package.

## What this is

The gridlabd `climate` module for the `arras` engine, as its own
distribution (`arras-climate`, top-level package `climate`,
`arras.modules` entry point `climate`). Python 3.12 only, alpha. Input:
models that load `module climate;` and the TMY2, TMY3, or CSV weather
files their objects read; output: the weather, solar position, solar
flux, and heat index properties of climate objects at each time step of
an `arras.runner.Runner` simulation, the class functions' irradiance, and
error and warning lines. `arras` installs this package on demand when a
model loads the module (`arras` decision 6.17).

- Docs site: https://arras-energy.github.io/arras-climate (pdoc from docstrings)
- Maintainer: David P. Chassin
- No console script; the `arras` command runs models that use the module, and
  `arras --edit` opens the module's model editor, Arras Climate
  (`climate.editor`, `python -m climate.editor`).

## Where things are

- `MANIFEST.md`: map of every file, a task index, and what not to read.
  Read it first instead of listing folders.
- `DESIGN.md`: numbered decisions. Group 9 keeps its `arras` numbers
  (9.1 to 9.9), so "decision 9.9" in code means the same here and in
  `arras`. Group 1 is this distribution. Follow the decisions; ask before
  departing from one.

Depends on `arras` (`arras-energy/arras`), through public modules:
`arras.folders`, `globals`, `model`, `module`, `oclass`, `runner`,
`units`, `exceptions`, `exitcodes`, and `arras.editor` for the editor,
which also needs Flask (decision 1.1).

## Core conventions

- One module per class (`climate.py`, `weather.py`, `csv_reader.py`),
  each with one public class whose `NAME` is the gridlabd class name; the
  file reader (`tmy.py`), solar position (`solar_angles.py`), and cloud
  model (`cloud.py`) in their own modules; shared helpers in `_common.py`.
- Behavior comes from the class event handlers `python:climate.EVENT`;
  per-object state is kept per model and object name
  (`_common.get_state()`), not in the model.
- Values are reproduced value for value against gridlabd (decision 9.3).
  A change in a value is a difference from gridlabd: list it in the module
  docstring's numbered "Differences from gridlabd", and re-run the
  validation.
- Errors raise `ClimateError` (an `arras.exceptions.ArrasException`).
- `arras` imports `climate.solar_flux()`, `climate.climate.FLUX`, and
  `climate._common.get_state()` (in `generators`, `residential`, and
  `commercial`, decision 1.2); keep them, or change `arras` with them.

## Model editor (`src/climate/editor/`)

Arras Climate (decisions 1.8 to 1.11) follows the page of Arras PyPower
(`pypower.editor` in `arras-energy/arras-pypower`): its top bar, Results,
Issues, Agent, and Settings tabs and its server protocol are adapted from
there (record what was taken in the editor's `README.md`); keep them in
step when Arras PyPower changes. Its Python code keeps this package's
house style (spaces after commas), not ppedit's. `climate.editor`'s
`__init__.py` must not import the server or Flask: `arras.editor.editors()`
loads the entry point to list editors (`test_editor_arras.py` checks it).
The model is read, renamed, and run in separate processes (`_read.py`,
`_rename.py`, `_run.py`); values are checked with an in-process
`arras.model.Model` that loads only this module.

## Build, test, docs

```bash
python3.12 -m venv .venv && . .venv/bin/activate
pip install --upgrade pip && pip install -e . pytest pytest-cov
pip install --no-deps "arras-assert @ git+https://github.com/arras-energy/arras-assert"
pytest --cov
python3 src/climate/_validate/validate_reference.py
python3 .github/check_manifest.py
make docs
```

`pip install -e .` installs `arras` from its `main` unless one is installed;
install an `arras` working copy first (`pip install -e ../arras`) to test
against it. Tests take under a minute (most of it the cloud model), need
no network, and turn `arras` module installs off (`conftest.py`). The
validation takes a few seconds and a test runs it. The editor tests
(`src/climate/editor/_test/`) take a few seconds more; they start
subprocesses and Flask test clients, and use no network. CI installs
non-editable and also runs weekly, because `arras` `main` changes without
a push here.

## Known rough edges (don't "fix" silently; mention or ask)

- The ported autotests declare GLM stand-ins for the `tape`,
  `residential`, and `generators` classes (`_test/data/*.glm`); two
  autotests load `module assert;`, so the tests need `arras-assert`
  (decision 1.3).
- `arras` reads only `starttime` in a clock block and refuses object
  names with spaces; the autotests are changed for both (`arras` open
  question 8).
- The package does not call `Runner.setexitcode()` after error messages
  (`arras` open question 10).
- `_test/data/reference/*` were written by a gridlabd build with
  `make_reference.py`; regenerate them with gridlabd rather than editing
  them. The Yakima TMY3 file and `solar_*.csv` also have copies in
  `arras` (`src/generators/_test/data/`); change both together.
- `_validate/validate_reference.py` repeats the cases of
  `_test/test_climate_reference.py`; `_test/test_validate_reference.py`
  checks that they are the same.

## Working rules

- Don't commit generated output (`docs/`, `htmlcov/`, `.coverage`, files
  the tests write).
- `src/climate/_test/data/` is curated: ported gridlabd autotests, weather
  files, and gridlabd's outputs, with the changes and provenance in its
  README.
- When a class, property, or output changes: update the module docstring
  and its example output, the package docstring, the README, `DESIGN.md`,
  and, if values move, the validation results in `_validate/README.md`.
- Update `MANIFEST.md` when adding, moving, or deleting files.
- A change that needs a change in `arras` goes to `arras` first; this
  repository's CI uses `arras` `main`.
