# MANIFEST

Map of the `arras-energy/arras-climate` repository. Every tracked file is
covered by one row or glob below; check with
`python3 .github/check_manifest.py`. Update this file in the same PR that
adds, moves, or deletes a file.

## Start here

1. `CLAUDE.md` — conventions and working rules
2. `DESIGN.md` — decisions (group 9 keeps its `arras` numbers)
3. `src/climate/__init__.py` — package docs, `load()`, the event handlers
4. `src/climate/climate.py` — the `climate` class, its class functions, `solar_flux()`
5. `src/climate/_common.py` — shared helpers and per-object state

## Task index

- Change a class's properties: the class module (`src/climate/<class>.py`), its docstring, `src/climate/_test/test_climate_module.py` (against `data/reference/modhelp.*`; differences listed in decision 9.9)
- Change how weather files are read: `src/climate/tmy.py` (TMY2, TMY3) or `src/climate/csv_reader.py`; tests in `src/climate/_test/test_climate_readers.py`, `test_climate_reference.py`
- Change solar position or flux: `src/climate/solar_angles.py`, `src/climate/climate.py`; tests in `src/climate/_test/test_climate_parts.py`, `test_climate_reference.py`
- Change the cloud model: `src/climate/cloud.py`; tests in `src/climate/_test/test_climate_class.py`, `test_climate_parts.py`
- Change a name that `arras` imports (`solar_flux()`, `FLUX`, `_common.get_state()`): also change `generators`, `residential`, `commercial` in `arras-energy/arras` (decision 1.2)
- Port or change an autotest: `src/climate/_test/data/` and its `README.md`; `src/climate/_test/test_climate_autotest.py`
- Regenerate the gridlabd reference values: `src/climate/_test/data/reference/make_reference.py` with a gridlabd build; then the validation
- Re-run the validation: `src/climate/_validate/validate_reference.py`; results in `src/climate/_validate/README.md`
- Change the model editor (Arras Climate): `src/climate/editor/` (the objects and checks in `model.py`, the API in `server.py`, the page in `static/`); tests in `src/climate/editor/_test/`; the `arras --edit` API is `arras.editor` in `arras-energy/arras`; the page follows Arras PyPower (`src/pypower/editor/static/` in `arras-energy/arras-pypower`)
- Update docs: the docstrings (pdoc), `README.md` (its examples are doctests)
- Update the data dictionary after a class, property, or global changes: `python3 .github/datamodel.py` (writes `DATAMODEL.json` and `DATAMODEL.md`; `REFERENCES` in it names the classes each `object` property refers to, `GROUPS` splits the class diagram)
- Release: `pyproject.toml` version; see the eudoxys-package checklist

## Package

| Path | Purpose | Notes |
|---|---|---|
| `src/climate/__init__.py` | package docs, `load()`, `classes()`, the event handlers | pdoc landing page; entry point `climate:load`; tested by `_test/test_climate_module.py` |
| `src/climate/climate.py` | `Climate`: class `climate`; `heat_index()`, `solar_flux()`, class functions | tested by `_test/test_climate_class.py`, `test_climate_reference.py` |
| `src/climate/weather.py` | `Weather`: class `weather` | tested by `_test/test_climate_module.py` |
| `src/climate/csv_reader.py` | `CsvReader`: class `csv_reader` | tested by `_test/test_climate_readers.py` |
| `src/climate/tmy.py` | `TmyReader`: TMY2 and TMY3 files | tested by `_test/test_climate_readers.py` |
| `src/climate/solar_angles.py` | `SolarAngles`, `SolposData`: solar position, SOLPOS, Perez model | tested by `_test/test_climate_parts.py` |
| `src/climate/cloud.py` | `CloudPattern`: cumulus cloud model | tested by `_test/test_climate_parts.py`, `test_climate_class.py` |
| `src/climate/_common.py` | messages, per-object state, `sscanf()`, local time, interpolation | private; `get_state()` used by `arras`; tested by `_test/test_climate_parts.py` |

## Tests and validation

| Path | Purpose | Notes |
|---|---|---|
| `src/climate/_test/README.md` | how to run the tests, what each checks | |
| `src/climate/_test/conftest.py` | registry reset, `helpers` fixture | |
| `src/climate/_test/test_*.py` | tests | fast, no network |
| `src/climate/_test/climate_test_files.py` | writes the generated weather files (TMY2, year CSV, `timefmt` CSV) | not a test; shared with `make_reference.py` and the validation |
| `src/climate/_test/climate_test_solar.py` | handlers of the `solar` stand-in class | not a test |
| `src/climate/_test/data/README.md` | provenance of the autotests, weather files, and reference values | |
| `src/climate/_test/data/test_*.glm` | gridlabd autotests ported to `arras` | curated |
| `src/climate/_test/data/generators.glm` | GLM stand-in for the `generators` `solar` class | included by autotests |
| `src/climate/_test/data/residential.glm` | GLM stand-in for the `residential` `house` class | included by autotests |
| `src/climate/_test/data/tape.glm` | GLM stand-ins for the `tape` recorders | included by autotests |
| `src/climate/_test/data/WA-Yakima_Air_Terminal.tmy3` | Yakima TMY3 weather | curated; 1.7 MB; CRLF kept (`.gitattributes`); don't read, use `head`; copy in `arras` |
| `src/climate/_test/data/weather*.csv` | CSV weather of the autotests | curated |
| `src/climate/_test/data/reference/make_reference.py` | ran gridlabd to write the reference files | needs a gridlabd build; not run by the tests |
| `src/climate/_test/data/reference/*.csv` | values written by gridlabd recorders | gridlabd-written; `solar_{position,solpos,ideal}.csv` copied in `arras` |
| `src/climate/_test/data/reference/modhelp.*` | `gridlabd --modhelp climate` and `--modhelp=json climate` output | gridlabd-written |
| `src/climate/_test/data/reference/solar_angles.txt` | printed by `solar_angles_main.cpp` | gridlabd-written |
| `src/climate/_test/data/reference/solar_angles_main.cpp` | program that printed `solar_angles.txt` | source; compiled with gridlabd's `solar_angles.cpp` |
| `src/climate/_validate/README.md` | validation: inputs, procedure, results | |
| `src/climate/_validate/validate_reference.py` | error metrics against the gridlabd reference files | run by hand and by `_test/test_validate_reference.py` |

## Model editor (Arras Climate)

| Path | Purpose | Notes |
|---|---|---|
| `src/climate/editor/__init__.py` | package docs; `ClimateEditor`, `EDITOR`, the `arras.editors` entry point | imports no server (checked by `_test/test_editor_arras.py`) |
| `src/climate/editor/__main__.py` | `python -m climate.editor serve|check|new` | |
| `src/climate/editor/cli.py` | `main()`: serve, check, new | tested by `_test/test_editor_arras.py` |
| `src/climate/editor/model.py` | `ClimateModel`: objects, globals, checks, GLM text, save | tested by `_test/test_editor_model.py` |
| `src/climate/editor/server.py` | `create_app()`: Flask server and JSON API, `Editor` | tested by `_test/test_editor_server.py` |
| `src/climate/editor/runjob.py` | `RunJob`: runs in a separate process | tested by `_test/test_editor_run.py` |
| `src/climate/editor/claude.py` | Agent sessions (Anthropic Messages API) | tested by `_test/test_editor_claude.py` (fake client) |
| `src/climate/editor/_read.py`, `src/climate/editor/_rename.py`, `src/climate/editor/_run.py` | the separate processes that read, rename, and run a model | private; also tested in process by `_test/test_editor_run.py` |
| `src/climate/editor/_branding.py` | `APP_NAME = "Arras Climate"`, `APP_MARK` | private |
| `src/climate/editor/README.md` | what the page takes from Arras PyPower, and the licenses | |
| `src/climate/editor/LICENSE` | eudoxys/ppedit's MIT license (the page code adapted from Arras PyPower) | |
| `src/climate/editor/static/index.html`, `src/climate/editor/static/app.js`, `src/climate/editor/static/style.css` | the editor page | `app.js` 1400 lines; read by section |
| `src/climate/editor/static/vendor/plotly-basic.min.js`, `src/climate/editor/static/vendor/plotly-LICENSE.txt` | vendored Plotly (copied from Arras PyPower) | 1 MB minified; don't read |
| `src/climate/editor/_test/README.md` | how to run the editor tests, what each checks | |
| `src/climate/editor/_test/conftest.py` | `folder`, `yakima`, `dst`, `client`, `post` fixtures | copies of `src/climate/_test/data/` files |
| `src/climate/editor/_test/test_editor_*.py` | editor tests | fast, no network |

## Repository

| Path | Purpose | Notes |
|---|---|---|
| `README.md` | user overview, installation, examples | examples are doctests |
| `CLAUDE.md` | assistant guidance | |
| `DESIGN.md` | package design and decisions | |
| `MANIFEST.md` | this file | |
| `DATAMODEL.json` | data dictionary: globals, classes, published properties, `object` references | generated by `.github/datamodel.py`; use `jq` when large |
| `DATAMODEL.md` | Mermaid class diagrams of the data dictionary | generated by `.github/datamodel.py` |
| `CONTRIBUTING.md` | contributor guide | approved-issue rule |
| `TODO.md` | roadmap | |
| `pyproject.toml` | packaging, entry point, pytest and coverage settings | version here |
| `requirements.txt` | dependencies (`arras` from GitHub; Flask for the editor) | |
| `Makefile` | `make docs`, `make test`, `make manifest`, `make datamodel` | |
| `conftest.py` | turns `arras` module installs off in tests | |
| `LICENSE` | MIT | |
| `.gitignore` | | |
| `.gitattributes` | line endings; weather files kept byte for byte | |
| `.github/workflows/validate.yaml` | CI: manifest, data model, pylint, tests, coverage | also weekly; installs `arras-assert` for two autotests |
| `.github/workflows/deploy-pages.yml` | docs and coverage report to GitHub Pages | after Validation on `main` |
| `.github/workflows/approved-issue.yaml` | closes new contributors' PRs without an approved issue | `workflow_run` after the trigger below; runs from `main` |
| `.github/workflows/approved-issue-trigger.yaml` | starts the approved-issue check for each opened, reopened, or edited PR | `pull_request`, read-only, runs no PR code |
| `.github/workflows/assign-issues.yaml` | assigns unassigned issues | |
| `.github/check_manifest.py` | checks this file | |
| `.github/datamodel.py` | writes `DATAMODEL.json` and `DATAMODEL.md` from the registered classes; `--check` reports them out of date | run by hand and by CI (`--check`); only `REFERENCES` and `GROUPS` are module-specific |

## Don't read

`docs/` (generated), `htmlcov/`, `.venv/`, `*.egg-info/`, `src/climate/editor/static/vendor/`, `src/climate/_test/data/WA-Yakima_Air_Terminal.tmy3` in full, `src/climate/_test/data/reference/*.csv` in full.
