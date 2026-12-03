[![Validation](https://github.com/arras-energy/arras-climate/actions/workflows/validate.yaml/badge.svg)](https://github.com/arras-energy/arras-climate/actions/workflows/validate.yaml)
[![Coverage](https://img.shields.io/endpoint?url=https%3A%2F%2Farras-energy.github.io%2Farras-climate%2Fcoverage%2Fbadge.json)](https://arras-energy.github.io/arras-climate/coverage/)
[![Documentation](https://github.com/arras-energy/arras-climate/actions/workflows/deploy-pages.yml/badge.svg)](https://github.com/arras-energy/arras-climate/actions/workflows/deploy-pages.yml)

# arras-climate

The gridlabd `climate` module for [Arras Energy](https://www.arras.energy/), implemented in Python for the [`arras`](https://github.com/arras-energy/arras) engine. Its objects give the weather of a site at each time step of an `arras` simulation, read from a TMY2, TMY3, or CSV weather file or set by the model, with the solar position, the solar flux on surfaces facing nine directions, the heat index, and an optional fractal cloud model. The package provides the classes `climate`, `weather`, and `csv_reader`, the class functions of `climate` that solar panel models call, and the `climate::message_flags` and `climate::library_path` globals, as gridlabd's `module/climate` publishes them. Its values match gridlabd's within the 6 significant digits of gridlabd's recorders (see `src/climate/_validate/README.md`).

## Documentation

See https://arras-energy.github.io/arras-climate for the classes, their properties and behavior, and the differences from gridlabd.

See https://arras-energy.github.io/arras for the `arras` engine, and https://docs.gridlabd.us/ for HiPAS GridLAB-D.

## Installation

`arras` installs this package itself the first time a model loads the module (`module climate;`) and no installed package provides it: it finds this repository, `arras-energy/arras-climate`, and installs it with `pip` into the running Python (see `arras.model.install_module()`). To install it ahead of time, for example on a computer without network access at run time:

```bash
pip install "arras-climate @ git+https://github.com/arras-energy/arras-climate"
```

The package needs Python 3.12 and `arras`, which `pip` installs from `arras-energy/arras` when it is not installed already. An installed `arras` is kept.

## Example

A model loads the module as gridlabd does, with `module climate;`. With `tmyfile ""` the model sets the weather; a file name is searched as given, then in the folders of the `climate::library_path` global:

```python
>>> from arras import Model, Runner
>>> m = Model()
>>> m.read_glm("""
... clock { starttime "2020-07-01 12:00:00 UTC"; stoptime "2020-07-01 12:00:00 UTC"; }
... module climate;
... object climate { name "site"; tmyfile ""; temperature 90; humidity 0.5; }
... """)
>>> Runner(model=m).returncode
0
>>> m.get_property("site", "temperature")
'90'
```

The classes are registered in gridlabd's order, and the heat index (degF) is gridlabd's formula:

```python
>>> import climate
>>> [oclass.name for oclass in climate.classes()]
['climate', 'weather', 'csv_reader']
>>> round(climate.heat_index(90, 0.5), 1)
94.6
```

Other `arras` modules read climate objects: `generators` (`solar`, `windturb_dg`, `battery`), `residential` (`house`), `commercial` (`office`, `parking`), and `powerflow` (`pqload`, `building`).

## Model editor

`arras --edit site.glm` opens a model that uses the module in Arras Climate, the module's browser editor (also `python -m climate.editor serve site.glm`). It has one tab per class of the module, each a table of the model's objects; clicking an object opens a sidebar that edits its properties, with units converted and values checked as `arras` checks them. *Initialize* and *Run ▾* run the model and show the climate objects' weather on the Results tab; the Issues tab lists the model's problems and the run's errors; the Settings tab sets the `climate::` globals. Saving keeps the model's other objects. See https://arras-energy.github.io/arras-climate/climate/editor.html.

## Maintenance

```bash
python3.12 -m venv .venv && . .venv/bin/activate
pip install -e . pytest pytest-cov
pip install --no-deps "arras-assert @ git+https://github.com/arras-energy/arras-assert"
pytest --cov                                            # tests, with coverage
python3 src/climate/_validate/validate_reference.py    # values against gridlabd's
python3 .github/check_manifest.py                       # MANIFEST.md covers every file
python3 .github/datamodel.py                            # DATAMODEL.json and DATAMODEL.md from the classes
make docs                                               # documentation in docs/
```

Two ported gridlabd autotests load the `assert` module, so the tests need `arras-assert`; `--no-deps` keeps the installed `arras`. To test with an `arras` working copy rather than its `main`, install it first (`pip install -e ../arras`); `pip` keeps it. See `src/climate/_test/README.md` for what the tests check and `src/climate/_validate/README.md` for the validation. The coverage report for `main` is published at https://arras-energy.github.io/arras-climate/coverage/.

Contributors: see [CONTRIBUTING.md](CONTRIBUTING.md). The design and its decisions are in [DESIGN.md](DESIGN.md), a map of the files in [MANIFEST.md](MANIFEST.md), and the data dictionary of the classes in [DATAMODEL.json](DATAMODEL.json), with its Mermaid diagrams in [DATAMODEL.md](DATAMODEL.md).

## Source Code Repositories

See https://github.com/arras-energy for the project's repositories.
