# Tests of Arras Climate (`climate.editor`)

Run them from the repository root with the other tests (`pytest`), or alone:

    pytest src/climate/editor/_test

They take about ten seconds, use no network and no credentials, and start
subprocesses (the editor reads, saves, and runs models in separate
processes) and Flask test clients. Each test works on copies of files of
`src/climate/_test/data/` in a temporary folder (`conftest.py`), so no
test writes in the repository.

| File | Checks |
|---|---|
| `conftest.py` | `folder` (copies of the Yakima and DST autotests and their files), `yakima`, `dst`, `client` (Flask test client on the Yakima model), and `post` fixtures |
| `test_editor_model.py` | `ClimateModel`: reading (the properties a model adds to a class, the other objects, the clock, uploads), checked values with unit conversion, adding, renaming with references, duplicating and deleting objects, globals, the Issues tab checks, saving that keeps the other objects (renamed objects included), JSON and plain GLM, templates, undo snapshots, and the module docstring examples |
| `test_editor_server.py` | the page and `/api/meta`, the token, host, and header guards, edits with undo and redo, objects and CSV import and export, new and open, save (the confirmation for macros, Save as), the folder chooser, background runs (kept, or discarded after an edit), the Agent routes, exit, and the module docstring examples |
| `test_editor_run.py` | `RunJob`: initialization of the Yakima TMY3 model, a week of hourly steps, a CSV model, a weather file not found, a model that cannot be read, stop; and `_read`, `_rename`, `_run` called in the test process |
| `test_editor_claude.py` | Agent sessions with a fake Messages API client: reads, edits (one undoable edit per tool call, refused values), runs and results, key files and the server default key, the system text |
| `test_editor_arras.py` | the `arras.editors` entry point `climate` (`arras.editor.get_editor()`, `editors_for()`), its command, loading it without the server or Flask, new models, and the `check` and `new` commands |
