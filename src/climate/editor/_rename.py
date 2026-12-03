# pylint: disable=line-too-long
"""@private Rename objects of a model and write it

Run as `python -m climate.editor._rename` by `climate.editor.model.ClimateModel.save()`
before `arras.editor.save_model()`, which keeps references by name only:
the objects the editor renamed are renamed in a copy of the source model
with `arras.model.Model.rename()`, which renames the references other
objects make to them. Reads one JSON object on stdin: `source`, `path`
(file to write), and `renames` (`{old: new}`); exits with 1 and an error
line on stderr when the model cannot be read, renamed, or written.
"""

import sys
import json

def rename(source:str, path:str, renames:dict) -> None:
    """@private Write `source` to `path` with the objects `renames` renamed"""
    from arras.model import Model # pylint: disable=import-outside-toplevel
    model = Model(source)
    temporary = {old: f"_climate_rename_{n}_" for n, old in enumerate(renames)}
    for old, tmp in temporary.items(): # two steps, so that names can be swapped
        if old in model.objects:
            model.rename(old, tmp)
    for old, tmp in temporary.items():
        if tmp in model.objects:
            model.rename(tmp, renames[old])
    model.write(path)

if __name__ == "__main__":
    request = json.load(sys.stdin)
    try:
        rename(request["source"], request["path"], request["renames"])
    except Exception as err: # pylint: disable=broad-exception-caught
        print(f"{type(err).__name__}: {err}", file=sys.stderr)
        sys.exit(1)
