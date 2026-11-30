# pylint: disable=line-too-long
"""@private Read a model with `arras.model.Model` and print what the climate editor edits

Run as `python -m climate.editor._read FILE` by `climate.editor.model.ClimateModel.load()`,
in a separate process (as `arras.editor.save_model()` and the text editor's
check do, `arras` decision 16.10), so that the model's other modules, its
macros, and its classes stay out of the editor's process. Prints one JSON
object:

  - `objects`: the objects of the module's classes, in model order, as
    `{"name", "class", "props"}` (`props`: the values the model sets, text)
  - `extra`: the properties the model adds to the module's classes (GLM
    `class climate { double elevation[m]; }`), by class, as
    `{"name", "type", "unit", "desc"}`
  - `others`: the other objects, as `{"name", "class", "module", "parent"}`
  - `globals`: `climate::message_flags` and `climate::library_path`
  - `clock`: `starttime`, `stoptime`, and `timezone`
  - `modules`: the modules the model loads
  - `error`: text, when the model cannot be read
"""

import sys
import json

CLASSES = ("climate", "weather", "csv_reader")
"""@private The classes of the module, as `climate.editor.model.CLASSES`"""

def _defaults(model) -> dict:
    """@private The value each property of the module's classes has when not set
    (a JSON model lists every property; those equal to it are left out)"""
    out = {}
    for cls in CLASSES:
        name = f"_default_{cls}_"
        try:
            model.add_object(f"climate.{cls}", name)
        except Exception: # pylint: disable=broad-exception-caught
            continue
        obj = model.objects[name]
        out[cls] = {}
        for prop in obj.oclass.properties():
            value = model.get_property(name, prop.name)
            try: # as the model writes it (e.g. "75%" is written "0.75 pu")
                model.set_property(name, prop.name, value)
                value = model.get_property(name, prop.name)
            except Exception: # pylint: disable=broad-exception-caught
                pass
            out[cls][prop.name] = value
        model.delete_object(name)
    return out

def read(path:str) -> dict: # pylint: disable=too-many-locals
    """@private Read `path`"""
    # pylint: disable=import-outside-toplevel
    from arras.model import Model
    from arras.exceptions import ArrasException
    try:
        model = Model(path)
    except (ArrasException, OSError) as err:
        return {"error": f"cannot read '{path}': {err}"}
    from climate import CLASSES as BEHAVIOR # pylint: disable=import-outside-toplevel
    published = {cls.NAME: {name.split("[")[0] for name, _, _ in cls.PROPERTIES} for cls in BEHAVIOR}
    objects, others, extra = [], [], {}
    defaults = _defaults(model) if path.lower().endswith(".json") else {}
    for name, obj in model.objects.items():
        oclass = obj.oclass
        if oclass.module == "climate" and oclass.name in CLASSES:
            skip = defaults.get(oclass.name, {})
            objects.append({"name": name, "class": oclass.name,
                "props": {k: v for k, v in obj.items() if k not in ("id", "class") and v is not None
                    and skip.get(k) != v}})
        else:
            others.append({"name": name, "class": oclass.name, "module": oclass.module,
                "parent": obj.get("parent")})
    for oclass in model.classes.values():
        if oclass.module == "climate" and oclass.name in CLASSES:
            for prop in oclass.properties():
                if prop.name not in published[oclass.name]:
                    extra.setdefault(oclass.name, []).append({"name": prop.name, "type": prop.ptype,
                        "unit": prop.unit, "desc": prop.description or ""})
    def glob(name):
        return model.globals.get(name) if model.globals.isdefined(name) else None
    import os # pylint: disable=import-outside-toplevel
    datadir = glob("datadir")
    library = glob("climate::library_path") or ""
    if library == (os.path.join(datadir, "weather", "US") if datadir else os.path.join("weather", "US")):
        library = "" # the module default (climate.load())
    return {"objects": objects, "others": others, "extra": extra,
        "globals": {"message_flags": glob("climate::message_flags") or "",
            "library_path": library},
        "clock": {"starttime": glob("starttime"), "stoptime": glob("stoptime"), "timezone": glob("timezone_locale")},
        "modules": list(model.modules), "error": None}

if __name__ == "__main__":
    if len(sys.argv) != 2:
        print("Syntax: python -m climate.editor._read FILE", file=sys.stderr)
        sys.exit(2)
    print(json.dumps(read(sys.argv[1]), default=str))
