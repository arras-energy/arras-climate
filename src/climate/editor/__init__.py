# pylint: disable=line-too-long
"""Arras Climate: the model editor of the `climate` module

Arras Climate is the browser editor that `arras --edit` opens for models
that use `module climate;`. It edits the module's objects (`climate`,
`weather`, `csv_reader`) and globals (`climate::message_flags`,
`climate::library_path`), checks them, and runs the model with
`arras.runner.Runner` to show what the climate objects give. Its page
follows Arras PyPower, the editor of the `pypower` module
(`pypower.editor` in `arras-energy/arras-pypower`): the same top bar, the
same Results, Issues, Agent, and Settings tabs, and the same server
protocol (session token, undo history, background runs, folder chooser).

`climate.editor.EDITOR` is the `arras.editors` entry point `climate`
(`arras.editor.Editor`, `arras` decision 16.6), so the Arras Energy page
starts it with `python -m climate.editor serve FILE --no-browser --host HOST
-p PORT --token TOKEN`. It also runs on its own:

    arras --edit site.glm
    python -m climate.editor serve site.glm

Syntax
------

    python -m climate.editor serve [FILE] [-p PORT] [--host HOST] [--no-browser] [--token TOKEN] [-d] [-v] [-w]
    python -m climate.editor check FILE [-d] [-v] [-w]
    python -m climate.editor new FILE [-t tmy|csv]
    python -m climate.editor --version

Positional arguments
--------------------

  - `serve`: start the editor web server and open it in a browser
  - `check`: print the problems the Issues tab lists; exit code 1 if there are errors
  - `new`: write a new model, empty or from a template
  - `FILE`: model file (`.glm` or `.json`); a missing file is created on save

Optional arguments
------------------

  - `-d|--debug`: enable debug logging and traceback on exceptions
  - `-p|--port PORT`: server port (default 8050)
  - `--host HOST`: interface to listen on (default `127.0.0.1`)
  - `--no-browser`: do not open a browser window
  - `-t|--template NAME`: template of a new model (`tmy` or `csv`, see
    `climate.editor.model.TEMPLATES`)
  - `--token TOKEN`: session token the editor URL must carry (letters,
    digits, `-`, `_`, `.`; default a new random token each start); the
    page keeps it in a cookie and requests without it are refused
  - `-v|--verbose`: enable `INFO:` messages (files read and saved, requests)
  - `--version`: print `Arras Climate` and the installed version
  - `-w|--warning`: enable warning messages from python

Description
-----------

The page has the top bar of Arras PyPower: the editor name (click for the
About dialog), the model name, the folder of the file (click to choose
another folder to save in), *New ▾* (an empty model or a template), *Open
▾* (a file on the browser's computer or a URL), *Save*, *Save as ▾*
(download the GLM of the module's objects, or save to a path on the server
machine), undo and redo, *Initialize* and *Run ▾* (in place of *Run PF*
and *Run OPF*), and *Exit*. Below it are one tab per class of the module
(*Climate*, *Weather*, *CSV readers*), then *Results*, *Issues*, *Agent*,
and *Settings*.

A class tab lists the class's objects in a table: the object name, the
properties the table always shows for the class
(`climate.editor.model.INPUTS`), and those any object sets (*All
properties* shows every property). Clicking an object opens the editor
sidebar, as clicking a bus does in Arras PyPower: every property of the
object, grouped as header, inputs, and the values the module sets during a
run (which a model may set as initial values), with the class default
shown for those not set, the objects that refer to it, and the values of
the last run. *+ Add object*, *Duplicate*, *Delete selected*, *Import…*
and *Export* (CSV) work on the class's objects.

Given a model, the editor is expected to satisfy:

  1. **Checked edits.** Every value is checked as `arras.model.Model`
     checks it (types, units, keywords) and stored as it stores it (units
     converted); each edit can be undone (`climate.editor.model`).

  2. **Kept content.** Saving keeps the clock, the objects of other
     modules, and their references to the climate objects by name
     (`arras.editor.save_model()`, `arras` decision 16.13).

  3. **Runs.** *Initialize* loads the weather files and initializes the
     objects; *Run ▾* runs the model from `starttime` to its `stoptime`
     or for a day, week, month, or year
     (`climate.editor.runjob.DURATIONS`), in a separate process that
     *Stop* ends. The Results tab shows the objects' values at the end
     and plots the climate objects' weather at each step; the Issues tab
     lists the run's errors and warnings with the model's problems
     (`climate.editor.model.ClimateModel.validate`).

  4. **Settings.** The Settings tab sets the module globals in place of
     Arras PyPower's case settings, the display precision of each unit the
     module's classes use, and the Agent settings.

What is not promised
--------------------

  - One model per server, held in memory, for one user on the local
    machine. Requests must carry the session token, but traffic is plain
    HTTP: do not expose the server on a shared network.

  - Saving rewrites the file with `arras.model`: comments are dropped and
    macros (`#include`, `#define`, ...) are expanded (the editor asks
    first). A model uploaded from the browser or a URL is read on its own,
    so the files it includes must be found from the server's folder.

  - Runs use the whole model (other modules included), as `arras` runs it:
    they write the files the model's recorders write, in the model's
    folder, and need the modules the model loads. A run longer than
    `climate.editor.runjob.SAMPLES` steps keeps every n-th step of the
    plotted time series.

  - The values of the `weather` and `csv_reader` objects after a run are
    shown but not plotted (only the climate objects' weather is recorded
    at each step).

  - Agent sessions send the model data they read, and the files and web
    pages they use, to the Anthropic API; changes they make are checked
    like any other edit but not reviewed: look at them (and undo them)
    before saving.

Data
----

```mermaid
flowchart LR
    file[(.glm / .json)] -->|climate.editor._read| model[ClimateModel]
    model -->|arras.editor.save_model| file
    model <-->|JSON API| server[Flask server]
    server <--> browser[Browser page]
    server -->|climate.editor._run| runner[arras Runner]
    server <-->|tools| claude[Agent sessions]
    claude <--> api[Anthropic API]
```
"""

import os
import sys

from arras.editor import Editor, EditorError

try:
    import importlib.metadata
    __version__ = importlib.metadata.version("arras-climate")
except Exception: # pylint: disable=broad-exception-caught
    __version__ = "dev"

class ClimateEditor(Editor):
    """The `climate` module's editor for `arras --edit` (`arras.editor.Editor`)

    Opens `.glm` and `.json` models that use `module climate;`. New models
    are `.glm` or `.json`, empty or from a template
    (`climate.editor.model.TEMPLATES`). Saving keeps the objects of other
    modules (`owns`, `arras.editor.save_model()`).
    """

    module = "climate"
    title = "Arras Climate"
    formats = ("glm", "json")
    new_formats = ("glm", "json")
    owns = ("climate.climate", "climate.weather", "climate.csv_reader")
    """The classes the editor writes (`climate.editor.model.OWNS`)"""

    def command(self, path:str, host:str, port:int, token:str) -> list[str]:
        """`python -m climate.editor serve PATH --no-browser --host HOST -p PORT --token=TOKEN`

        The token is passed as one `--token=TOKEN` argument, because a token
        that starts with `-` (`secrets.token_urlsafe()` makes one about once
        in 64) would be read by argparse as another option"""
        return [sys.executable, "-m", "climate.editor", "serve", path, "--no-browser",
            "--host", host, "-p", str(port), f"--token={token}"]

    def templates(self) -> list[str]:
        """The templates of new models (`climate.editor.model.TEMPLATES`)"""
        return ["tmy", "csv"]

    def new_model(self, path:str, template:str|None=None) -> None:
        """Write an empty model named for the file, or template `template`, to `path`"""
        from climate.editor.model import ClimateModel, ModelError # pylint: disable=import-outside-toplevel
        name = os.path.splitext(os.path.basename(path))[0]
        try:
            model = ClimateModel.template(template, name) if template else ClimateModel(name)
            model.save(path, keep=path.lower().endswith(".json"))
        except (ModelError, OSError) as err:
            raise EditorError(str(err)) from err

EDITOR = ClimateEditor()
"""The `arras.editors` entry point `climate`"""

_LAZY = {"ClimateModel": "climate.editor.model", "ModelError": "climate.editor.model",
    "create_app": "climate.editor.server", "main": "climate.editor.cli"}

def __getattr__(name):
    # imported when first used, so that loading the entry point (EDITOR) does
    # not import the server (arras decision 16.6)
    if name in _LAZY:
        from importlib import import_module # pylint: disable=import-outside-toplevel
        return getattr(import_module(_LAZY[name]), name)
    raise AttributeError(f"module 'climate.editor' has no attribute '{name}'")

__all__ = ["EDITOR", "ClimateEditor", "model", "server", "runjob", "claude", "cli"]
