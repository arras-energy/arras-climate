# pylint: disable=line-too-long
"""The climate objects of a model, as the editor edits them

`ClimateModel` holds the objects of the `climate` module's classes
(`climate`, `weather`, `csv_reader`) and the module's globals
(`climate::message_flags`, `climate::library_path`) of one model, read from
a `.glm` or `.json` file with `arras.model.Model` in a separate process
(`climate.editor._read`). Values are kept as the model text gives them;
each edit is checked with `arras.model.Model` (types, units, keywords) and
saved with `arras.editor.save_model()`, which keeps the other objects of
the model (`arras` decision 16.13).

Given a model file, `ClimateModel` is expected to satisfy:

  1. **Round trip.** `ClimateModel.load(path).dumps()` read again gives the
     same objects, values, and globals.

  2. **Checked values.** `set_value()` refuses a value that
     `arras.model.Model` refuses for the property (a double with a unit it
     cannot convert, a keyword the property does not have, text too long),
     and stores the value as `arras.model.Model` writes it (units
     converted to the property's unit).

  3. **Names and references.** Object names are unique and contain no
     spaces. Renaming an object renames the references the module's
     objects make to it (`reader`, `parent`); deleting an object that
     others refer to is refused unless `cascade` is given, which clears the
     references.

  4. **Kept content.** Saving to the file the model was read from (or to
     another file, from it) keeps the clock, the objects of other modules,
     and their references to the module's objects by name.

Examples
--------

    >>> m = ClimateModel(name="site")
    >>> m.add_object("climate", {"tmyfile": "WA-Yakima_Air_Terminal.tmy3"})
    'climate_1'
    >>> m.set_value("climate_1", "wind_speed", "10 mph")
    False
    >>> m.get("climate_1")["props"]["wind_speed"]
    '4.4704 m/s'
    >>> m.dumps().splitlines()
    ['module climate;', 'object climate {', '\\tname climate_1;', '\\ttmyfile WA-Yakima_Air_Terminal.tmy3;', '\\twind_speed 4.4704 m/s;', '}']
"""

import os
import re
import sys
import json
import logging
import tempfile
import subprocess
from typing import Any

from climate.climate import Climate
from climate.weather import Weather
from climate.csv_reader import CsvReader
from climate._common import MESSAGE_FLAGS

_logger = logging.getLogger(__file__)

class ModelError(Exception):
    """An edit, file, or run the climate editor refuses (shown to the user)"""

CLASSES = ("climate", "weather", "csv_reader")
"""The classes of the module, in gridlabd's registration order (the editor's tabs)"""

CLASS_TITLES = {"climate": "Climate", "weather": "Weather", "csv_reader": "CSV readers"}
"""Tab title of each class"""

OWNS = tuple(f"climate.{x}" for x in CLASSES)
"""The classes whose objects the editor writes (`arras.editor.Editor.owns`)"""

FORMATS = {".glm": "glm", ".json": "json"}
"""File extensions the editor reads and writes"""

READ_TIMEOUT = 120
"""Seconds `ClimateModel.load()` may take to read a model"""

HEADER = [
    {"name": "name", "type": "string", "unit": None, "desc": "object name", "header": True},
    {"name": "parent", "type": "object", "unit": None, "desc": "parent object", "header": True},
    {"name": "latitude", "type": "double", "unit": "deg", "desc": "latitude (a TMY or CSV weather file sets it)", "header": True},
    {"name": "longitude", "type": "double", "unit": "deg", "desc": "longitude (a TMY or CSV weather file sets it)", "header": True},
    {"name": "flags", "type": "set", "unit": None, "desc": "object flags (QUIET, WARNING, DEBUG, VERBOSE control its messages)",
        "keywords": list(MESSAGE_FLAGS), "header": True},
    {"name": "in_svc", "type": "timestamp", "unit": None, "desc": "time the object goes in service", "header": True},
    {"name": "out_svc", "type": "timestamp", "unit": None, "desc": "time the object goes out of service", "header": True},
]
"""Object header properties the editor shows (`arras.model.HEADER`)"""

def _spec(name:str, ptype:str, options:dict) -> dict:
    base, _, unit = name.partition("[")
    flags = str(options.get("flags", "")).split("|")
    keywords = options.get("keywords")
    return {"name": base, "type": ptype, "unit": unit[:-1] if unit else None,
        "desc": options.get("description", ""), "default": options.get("default"),
        "keywords": list(keywords) if keywords else None, "output": "OUTPUT" in flags,
        "required": "REQUIRED" in flags, "reference": options.get("access") == "REFERENCE"}

PARAMETERS = {
    "climate": {"interpolate", "ground_reflectivity", "cloud_model", "cloud_opacity", "cloud_speed_factor",
        "cloud_alpha", "cloud_num_layers", "cloud_aerosol_transmissivity"},
}
"""Properties that gridlabd publishes as outputs but that models set as inputs"""

def _columns(cls) -> list[dict]:
    out = HEADER + [_spec(*x) for x in cls.PROPERTIES]
    for spec in out:
        if not spec.get("header"):
            # weather objects are samples the model sets; csv_reader's REFERENCE properties are set by the run
            spec["run"] = spec["reference"] if cls.NAME == "csv_reader" else \
                False if cls.NAME == "weather" else spec["output"] and spec["name"] not in PARAMETERS.get(cls.NAME, ())
    return out

COLUMNS = {cls.NAME: _columns(cls) for cls in (Climate, Weather, CsvReader)}
"""Properties of each class (header first), as the page shows them: `name`,
`type`, `unit`, `desc`, `default`, `keywords`, `output` (gridlabd's OUTPUT
flag), `required`, `reference` (read only in gridlabd), `header`, and `run`
(a value the module sets during a run, which a model may set as the
initial value)"""

INPUTS = {
    "climate": ["tmyfile", "reader", "interpolate", "city", "ground_reflectivity", "cloud_model"],
    "weather": ["temperature", "humidity", "solar_direct", "solar_diffuse", "wind_speed", "pressure"],
    "csv_reader": ["filename", "columns", "timefmt", "timezone", "timezone_offset"],
}
"""Properties each class's table shows besides `name` and those the objects set"""

TEMPLATES = {
    "tmy": "a climate object that reads a TMY3 weather file",
    "csv": "a csv_reader object and a climate object that reads a CSV weather file through it",
}
"""New models `ClimateModel.template()` makes"""

_NAME = re.compile(r"^[A-Za-z_][\w.:-]*$")
_BARE = re.compile(r"^[\w.:+\-/]+$")
_NUMBER = re.compile(r"^\s*([+-]?(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?)\s*(\S+)?\s*$")

_SANDBOX = None

def _sandbox():
    """An `arras.model.Model` with the module loaded and one object per class,
    used to check values (`set_value()`)"""
    global _SANDBOX # pylint: disable=global-statement
    if _SANDBOX is None:
        from arras.model import Model # pylint: disable=import-outside-toplevel
        model = Model()
        model.read_glm("module climate;\n")
        for cls in CLASSES:
            model.add_object(cls, f"check_{cls}")
        _SANDBOX = model
    return _SANDBOX

def check_value(cls:str, key:str, value:Any, spec:dict|None=None) -> str:
    """Check a property value as `arras.model.Model` does and return the text it stores

    Arguments
    ---------
    - `cls`: class name
    - `key`: property name
    - `value`: value (text or number)
    - `spec`: the property spec (default from `COLUMNS`; the extra
      properties of a model are given by the caller)

    Exceptions
    ----------
    - `ModelError`: the value is not valid for the property
    """
    text = str(value).strip()
    spec = spec or next((x for x in COLUMNS[cls] if x["name"] == key), None)
    if spec is None:
        raise ModelError(f"class '{cls}' has no property '{key}'")
    if spec["type"] == "object":
        if text and not _NAME.match(text):
            raise ModelError(f"{cls}.{key}: '{text}' is not a valid object name")
        return text
    if spec.get("extra"):
        if spec["type"] in ("double", "float", "real"):
            match = _NUMBER.match(text)
            if not match or (match.group(2) and match.group(2) != spec.get("unit")):
                raise ModelError(f"{cls}.{key}: '{text}' is not a number" +
                    (f" in {spec['unit']}" if spec.get("unit") else ""))
        return text
    from arras.exceptions import ArrasException # pylint: disable=import-outside-toplevel
    model = _sandbox()
    name = f"check_{cls}"
    try:
        model.set_property(name, key, text)
        out = model.get_property(name, key)
    except ArrasException as err:
        raise ModelError(str(err).replace(f"{name}.", f"{cls}.")) from err
    finally:
        try:
            model.set_property(name, key, None)
        except ArrasException:
            pass
    return "" if out is None else str(out)

def number(text:Any) -> float|None:
    """The number at the start of a property value (`'59 degF'` gives 59.0), or `None`"""
    match = _NUMBER.match(str(text)) if text is not None else None
    return float(match.group(1)) if match else None

def quote(value:str) -> str:
    """A GLM property value: as is when it has no spaces or special characters, else quoted"""
    text = str(value)
    if _BARE.match(text) or (_NUMBER.match(text) and '"' not in text and ";" not in text):
        return text
    return '"' + text.replace("\\", "\\\\").replace('"', '\\"') + '"'

def has_macros(path:str) -> bool:
    """Whether a GLM file has `#` directives, which saving with `arras.model` expands"""
    if not path or not path.lower().endswith(".glm"):
        return False
    try:
        with open(path, encoding="utf-8", errors="replace") as fh:
            text = re.sub(r"//[^\n]*", "", fh.read())
    except OSError:
        return False
    return any(line.lstrip().startswith("#") for line in text.splitlines())

class ClimateModel: # pylint: disable=too-many-instance-attributes,too-many-public-methods
    """The climate objects and globals of one model

    Arguments
    ---------
    - `name`: model name (shown in the top bar; default the file name)
    """

    def __init__(self, name:str="untitled"):
        self.name = name
        """Model name"""
        self.objects: list[dict] = []
        """Objects of the module's classes in model order: `{"name", "class", "props"}`"""
        self.globals = {"message_flags": "", "library_path": ""}
        """Module globals (without the `climate::` prefix); `""` is the module default"""
        self.extra: dict[str, list[dict]] = {}
        """Properties the model adds to the module's classes, by class (specs as `COLUMNS`)"""
        self.others: list[dict] = []
        """Other objects of the model the file was read from: `{"name", "class", "module", "parent"}`"""
        self.clock: dict[str, str|None] = {"starttime": None, "stoptime": None, "timezone": None}
        """Clock of the model the file was read from"""
        self.modules: list[str] = ["climate"]
        """Modules of the model the file was read from"""
        self.source: dict|None = None
        """How the model was read: `file`, `format`, `size` (objects by class), `notes`"""

    #
    # Files
    #
    @classmethod
    def load(cls, path:str, text:str|None=None) -> "ClimateModel":
        """Read the module's objects of a model file

        Arguments
        ---------
        - `path`: `.glm` or `.json` model file (with `text`, only its name is used)
        - `text`: file contents (an upload); read from a temporary copy

        Exceptions
        ----------
        - `ModelError`: the format is not supported or `arras.model` cannot read the model
        """
        ext = os.path.splitext(path)[1].lower()
        if ext not in FORMATS:
            raise ModelError(f"'{os.path.basename(path)}' is not a .glm or .json model")
        if text is not None:
            with tempfile.TemporaryDirectory() as tmp:
                name = os.path.join(tmp, os.path.basename(path))
                with open(name, "w", encoding="utf-8") as fh:
                    fh.write(text)
                return cls._read(name, os.path.basename(path), os.getcwd())
        return cls._read(os.path.abspath(path), path)

    @classmethod
    def _read(cls, path:str, shown:str, cwd:str|None=None) -> "ClimateModel":
        from arras.model import Model # pylint: disable=import-outside-toplevel
        env = dict(os.environ)
        if Model.module_installer is None: # installs turned off here: also in the reader
            env["ARRAS_MODULE_INSTALL"] = "0"
        try:
            res = subprocess.run([sys.executable, "-m", "climate.editor._read", path],
                cwd=cwd or os.path.dirname(path), env=env, capture_output=True, text=True,
                timeout=READ_TIMEOUT, check=False)
        except subprocess.TimeoutExpired as err:
            raise ModelError(f"reading '{shown}' did not finish in {READ_TIMEOUT} s") from err
        try:
            data = json.loads(res.stdout.strip().splitlines()[-1])
        except (ValueError, IndexError) as err:
            lines = res.stderr.strip().splitlines()
            raise ModelError(f"reading '{shown}' failed: {lines[-1] if lines else res.returncode}") from err
        if data.get("error"):
            raise ModelError(data["error"])
        model = cls(os.path.splitext(os.path.basename(shown))[0])
        model.objects = [{"name": x["name"], "class": x["class"], "props": dict(x["props"]), "source_name": x["name"]}
            for x in data["objects"]]
        model.globals = {k: str(data["globals"].get(k) or "") for k in model.globals}
        model.extra = {k: [{**x, "keywords": None, "output": False, "required": False,
            "reference": False, "default": None, "extra": True, "run": False} for x in v] for k, v in data["extra"].items()}
        model.others = data["others"]
        model.clock = data["clock"]
        model.modules = data["modules"]
        notes = []
        if model.others:
            notes.append(f"{len(model.others)} object(s) of other classes or modules "
                f"({', '.join(sorted({x['class'] for x in model.others}))}) are kept when the model is saved")
        for cls_name, props in model.extra.items():
            notes.append(f"the model adds properties to class {cls_name}: " + ", ".join(x["name"] for x in props))
        if has_macros(path):
            notes.append("the file has macros (#include, #define, ...): saving rewrites it with "
                "arras.model, which expands them and drops comments")
        model.source = {"file": shown, "format": FORMATS[os.path.splitext(path)[1].lower()],
            "size": {c: sum(1 for x in model.objects if x["class"] == c) for c in CLASSES},
            "notes": notes}
        _logger.info("read %s: %d climate object(s), %d other(s)", shown, len(model.objects), len(model.others))
        return model

    @classmethod
    def template(cls, name:str, model_name:str|None=None) -> "ClimateModel":
        """A new model from template `name` (see `TEMPLATES`)

        Exceptions
        ----------
        - `ModelError`: the template is not known
        """
        model = cls(model_name or name)
        if name == "tmy":
            model.add_object("climate", {"tmyfile": "WA-Yakima_Air_Terminal.tmy3", "interpolate": "LINEAR"}, "weather_site")
        elif name == "csv":
            model.add_object("csv_reader", {"filename": "weather.csv"}, "reader")
            model.add_object("climate", {"tmyfile": "weather.csv", "reader": "reader"}, "weather_site")
        else:
            raise ModelError(f"unknown template '{name}' (choose from {', '.join(TEMPLATES)})")
        return model

    def dumps(self, fmt:str="glm") -> str:
        """The GLM text of the module's globals and objects (the text `save()` merges)

        Exceptions
        ----------
        - `ModelError`: `fmt` is not `glm`
        """
        if fmt != "glm":
            raise ModelError(f"cannot write format '{fmt}' as text (save to a .json path instead)")
        globs = {k: v for k, v in self.globals.items() if v}
        lines = ["module climate {"] + [f"\t{k} {quote(v)};" for k, v in globs.items()] + ["}"] \
            if globs else ["module climate;"]
        if not self.source: # a new model: declare the properties it adds to the classes
            for cls, props in self.extra.items():
                lines += [f"class {cls} {{"] + [f"\t{x['type']} {x['name']}" + (f"[{x['unit']}]" if x.get("unit") else "") + ";"
                    for x in props] + ["}"]
        for obj in self.objects:
            lines.append(f"object {obj['class']} {{")
            lines.append(f"\tname {obj['name']};")
            lines += [f"\t{k} {quote(v)};" for k, v in obj["props"].items() if k != "name"]
            lines.append("}")
        return "\n".join(lines) + "\n"

    def save(self, path:str, source:str|None=None, keep:bool=True) -> list[str]:
        """Write the model to `path` (`.glm` or `.json`)

        Arguments
        ---------
        - `path`: file to write
        - `source`: model whose other content is kept (`arras.editor.save_model()`);
          default `path` when it exists
        - `keep`: `False` writes only the module's objects (`.glm` only)

        Returns
        -------
        - `list[str]`: notes on what could not be kept

        Exceptions
        ----------
        - `ModelError`: the format is not supported, the source cannot be
          read, or the file cannot be written
        """
        from arras.editor import save_model, EditorError # pylint: disable=import-outside-toplevel
        ext = os.path.splitext(path)[1].lower()
        if ext not in FORMATS:
            raise ModelError(f"cannot save '{os.path.basename(path)}': use a .glm or .json file name")
        if not keep:
            if ext != ".glm":
                raise ModelError("only a .glm file can be written without the model's other content")
            try:
                with open(path, "w", encoding="utf-8") as fh:
                    fh.write(self.dumps())
            except OSError as err:
                raise ModelError(f"cannot write '{path}': {err}") from err
            return []
        if source is None and ext == ".json" and not os.path.exists(path):
            # save_model writes the text as it is without a source: make one
            with tempfile.TemporaryDirectory() as tmp:
                glm = os.path.join(tmp, "model.glm")
                with open(glm, "w", encoding="utf-8") as fh:
                    fh.write("module climate;\n")
                return self._save(save_model, EditorError, path, glm)
        return self._save(save_model, EditorError, path, source)

    def renames(self) -> dict[str, str]:
        """The objects of the source model renamed since it was read, as `{old: new}`"""
        return {x["source_name"]: x["name"] for x in self.objects
            if x.get("source_name") and x["source_name"] != x["name"]}

    def _save(self, save_model, error, path, source):
        renames = self.renames() if source else {}
        try:
            if renames: # the other objects' references follow the renamed objects
                with tempfile.TemporaryDirectory() as tmp:
                    renamed = os.path.join(tmp, "renamed" + os.path.splitext(source)[1])
                    _rename(source, renamed, renames)
                    notes = save_model(path, self.dumps(), OWNS, renamed)
            else:
                notes = save_model(path, self.dumps(), OWNS, source)
        except error as err:
            raise ModelError(str(err)) from err
        for obj in self.objects: # the file written is now the source model
            obj["source_name"] = obj["name"]
        _logger.info("saved %s", path)
        return notes

    #
    # Objects
    #
    def table(self, cls:str) -> list[dict]:
        """The objects of class `cls`, in model order"""
        if cls not in CLASSES:
            raise ModelError(f"unknown class '{cls}'")
        return [x for x in self.objects if x["class"] == cls]

    def get(self, name:str) -> dict:
        """The object named `name`

        Exceptions
        ----------
        - `ModelError`: no such object
        """
        for obj in self.objects:
            if obj["name"] == name:
                return obj
        raise ModelError(f"object '{name}' not found")

    def names(self) -> set[str]:
        """The names of every object of the model (the module's and the others)"""
        return {x["name"] for x in self.objects} | {x["name"] for x in self.others}

    def spec(self, cls:str, key:str) -> dict:
        """The spec of property `key` of class `cls` (`COLUMNS` or the model's extra properties)"""
        for spec in COLUMNS[cls] + self.extra.get(cls, []):
            if spec["name"] == key:
                return spec
        raise ModelError(f"class '{cls}' has no property '{key}'")

    def columns(self) -> dict[str, list[dict]]:
        """The properties of each class, extra properties last"""
        return {c: COLUMNS[c] + self.extra.get(c, []) for c in CLASSES}

    def new_name(self, cls:str) -> str:
        """A name no object has: `CLASS_N`"""
        used, n = self.names(), 1
        while f"{cls}_{n}" in used:
            n += 1
        return f"{cls}_{n}"

    def add_object(self, cls:str, props:dict|None=None, name:str|None=None, after:str|None=None) -> str:
        """Add an object and return its name

        Arguments
        ---------
        - `cls`: class name
        - `props`: property values (checked as `set_value()` does)
        - `name`: object name (default `new_name()`)
        - `after`: name of the object it follows in the model (default: last)

        Exceptions
        ----------
        - `ModelError`: unknown class, name in use or not valid, or a value not valid
        """
        if cls not in CLASSES:
            raise ModelError(f"unknown class '{cls}'")
        name = str(name).strip() if name else self.new_name(cls)
        self._check_name(name)
        obj = {"name": name, "class": cls, "props": {}}
        for key, value in (props or {}).items():
            if key in ("name", "class", "id"):
                continue
            if value is None or str(value).strip() == "":
                continue
            obj["props"][key] = check_value(cls, key, value, self.spec(cls, key))
        at = len(self.objects) if after is None else self.objects.index(self.get(after)) + 1
        self.objects.insert(at, obj)
        return name

    def duplicate(self, names:list[str]) -> list[str]:
        """Copy objects (with new names) after the last of them; returns the new names"""
        out = []
        last = None
        for name in names:
            obj = self.get(name)
            last = self.add_object(obj["class"], dict(obj["props"]), None, last or names[-1])
            out.append(last)
        return out

    def _check_name(self, name:str) -> None:
        if not _NAME.match(name):
            raise ModelError(f"'{name}' is not a valid object name (letters, digits, _ . : -, not starting with a digit)")
        if name in self.names():
            raise ModelError(f"an object named '{name}' already exists")

    def references(self, name:str) -> list[tuple[str, str]]:
        """The `(object, property)` pairs of the module's objects that refer to `name`"""
        out = []
        for obj in self.objects:
            for key, value in obj["props"].items():
                if value == name and self.spec(obj["class"], key)["type"] == "object":
                    out.append((obj["name"], key))
        return out

    def set_value(self, name:str, key:str, value:Any) -> bool:
        """Set a property of an object (`""` or `None` removes it, so the class default applies)

        Arguments
        ---------
        - `name`: object name
        - `key`: property name; `name` renames the object (and the references to it)
        - `value`: value

        Returns
        -------
        - `bool`: whether other objects changed (references renamed)

        Exceptions
        ----------
        - `ModelError`: no such object or property, or a value not valid
        """
        obj = self.get(name)
        if key == "name":
            new = str(value).strip()
            if new == name:
                return False
            self._check_name(new)
            refs = self.references(name)
            for other, prop in refs:
                self.get(other)["props"][prop] = new
            obj["name"] = new
            return bool(refs)
        spec = self.spec(obj["class"], key)
        if value is None or str(value).strip() == "":
            obj["props"].pop(key, None)
            return False
        text = check_value(obj["class"], key, value, spec)
        if spec["type"] == "object" and text == name:
            raise ModelError(f"{name}.{key} cannot refer to the object itself")
        obj["props"][key] = text
        return False

    def delete_objects(self, names:list[str], cascade:bool=False) -> dict:
        """Delete objects

        Arguments
        ---------
        - `names`: object names
        - `cascade`: clear the references other objects make to them (else refuse)

        Returns
        -------
        - `dict`: `deleted` (count) and `references` (cleared)

        Exceptions
        ----------
        - `ModelError`: no such object, or references remain and `cascade` is false
        """
        doomed = {self.get(x)["name"] for x in names}
        refs = [(o, p, n) for n in doomed for o, p in self.references(n) if o not in doomed]
        kept = [x for x in self.others if x.get("parent") in doomed]
        if (refs or kept) and not cascade:
            what = [f"{o}.{p}" for o, p, _ in refs] + [f"{x['name']}.parent" for x in kept]
            raise ModelError(f"other objects refer to the objects deleted ({', '.join(what[:6])}"
                + (", ..." if len(what) > 6 else "") + "): delete with cascade to clear the references")
        for other, prop, _ in refs:
            self.get(other)["props"].pop(prop, None)
        self.objects = [x for x in self.objects if x["name"] not in doomed]
        return {"deleted": len(doomed), "references": len(refs) + len(kept)}

    def set_global(self, key:str, value:Any) -> None:
        """Set a model setting: `name` (the model name), or a module global
        (`message_flags`, `library_path`; `""` restores the module default)

        Exceptions
        ----------
        - `ModelError`: unknown key, or flags that are not `MESSAGE_FLAGS` keywords
        """
        text = str(value if value is not None else "").strip()
        if key == "name":
            if not text:
                raise ModelError("the model name cannot be empty")
            self.name = text
        elif key == "message_flags":
            parts = [x for x in re.split(r"[|,\s]+", text) if x]
            bad = [x for x in parts if x not in MESSAGE_FLAGS]
            if bad:
                raise ModelError(f"message_flags: {', '.join(bad)} not one of {', '.join(MESSAGE_FLAGS)}")
            self.globals["message_flags"] = "|".join(dict.fromkeys(parts))
        elif key == "library_path":
            if len(text) >= 1024:
                raise ModelError("library_path is longer than 1023 characters")
            self.globals["library_path"] = text
        else:
            raise ModelError(f"unknown setting '{key}'")

    #
    # Checks
    #
    def folder(self, path:str|None) -> str:
        """The folder relative file names are found from (the model file's, else the current one)"""
        return os.path.dirname(os.path.abspath(path)) if path else os.getcwd()

    def find_file(self, name:str, path:str|None) -> str|None:
        """Where a run finds weather file `name`: as given (from the model's folder), then in
        each folder of `climate::library_path`, then with `arras.folders.findfile()`"""
        base = self.folder(path)
        full = os.path.join(base, os.path.expanduser(name))
        if os.path.isfile(full):
            return full
        library = self.globals["library_path"] or os.path.join(_datadir(), "weather", "US")
        for folder in re.split(r"[:;]", library):
            if folder and os.path.isfile(os.path.join(base, os.path.expanduser(folder), name)):
                return os.path.join(base, os.path.expanduser(folder), name)
        try:
            from arras.folders import findfile # pylint: disable=import-outside-toplevel
            return findfile(name)
        except Exception: # pylint: disable=broad-exception-caught
            return None

    def validate(self, path:str|None=None) -> list[dict]: # pylint: disable=too-many-branches
        """Problems a run would meet, as the Issues tab lists them

        Arguments
        ---------
        - `path`: the model file (weather files are found from its folder)

        Returns
        -------
        - `list[dict]`: `level` (`error` or `warning`), `table` (class),
          `object` (name or `None`), `column` (property or `None`), `message`
        """
        issues = []
        def add(level, obj, column, message):
            issues.append({"level": level, "table": obj["class"] if obj else None,
                "object": obj["name"] if obj else None, "column": column, "message": message})
        names = self.names()
        readers = {x["name"] for x in self.objects if x["class"] == "csv_reader"}
        used = set()
        for obj in self.objects:
            props = obj["props"]
            parent = props.get("parent")
            if parent and parent not in names:
                add("error", obj, "parent", f"parent '{parent}' is not an object of the model")
            if obj["class"] == "climate":
                tmy = props.get("tmyfile", "")
                reader = props.get("reader", "")
                if reader:
                    used.add(reader)
                if not tmy:
                    add("warning", obj, "tmyfile", "no weather file: the object keeps the values the model sets "
                        "(tmyfile is a required property in gridlabd)")
                    continue
                lower = tmy.lower()
                if ".csv" in lower:
                    if not reader:
                        add("error", obj, "reader", "a CSV weather file needs a reader (a csv_reader object)")
                    elif reader not in readers:
                        add("error", obj, "reader", f"reader '{reader}' is not a csv_reader object of the model")
                elif ".tmy" not in lower:
                    add("warning", obj, "tmyfile", "the file name has no .tmy2, .tmy3, or .csv extension: "
                        "it is read as a TMY file")
                if ".csv" not in lower and reader and reader not in readers:
                    add("error", obj, "reader", f"reader '{reader}' is not a csv_reader object of the model")
                if self.find_file(tmy, path) is None:
                    add("warning", obj, "tmyfile", f"weather file '{tmy}' not found from the model's folder, "
                        "climate::library_path, or the arras folders")
                if props.get("cloud_model") == "CUMULUS":
                    add("warning", obj, "cloud_model", "the cumulus cloud model is a large computational burden")
            elif obj["class"] == "csv_reader":
                name = props.get("filename", "")
                if not name:
                    add("warning", obj, "filename", "no file name: the climate object that uses this reader "
                        "opens its own tmyfile")
        for obj in self.objects:
            if obj["class"] == "csv_reader" and obj["name"] not in used:
                add("warning", obj, None, "no climate object uses this reader")
        return issues

    #
    # State
    #
    def to_dict(self) -> dict:
        """The model for the page: `name`, `globals`, `tables` (objects by class),
        `extra`, `others`, `clock`, `modules`"""
        return {"name": self.name, "globals": dict(self.globals),
            "tables": {c: [{"name": x["name"], "props": dict(x["props"])} for x in self.table(c)] for c in CLASSES},
            "extra": self.extra, "others": self.others, "clock": self.clock, "modules": self.modules}

    def snapshot(self) -> str:
        """The editable state as text (the undo history keeps these)"""
        return json.dumps([self.name, self.globals, self.objects])

    def restore(self, snap:str) -> None:
        """Go back to a `snapshot()`"""
        self.name, self.globals, self.objects = json.loads(snap)

def _rename(source:str, path:str, renames:dict[str, str]) -> None:
    """Write `source` to `path` with objects renamed (`arras.model.Model.rename()`,
    which renames the references to them), in a separate process as `ClimateModel.load()` reads"""
    from arras.model import Model # pylint: disable=import-outside-toplevel
    env = dict(os.environ)
    if Model.module_installer is None:
        env["ARRAS_MODULE_INSTALL"] = "0"
    request = json.dumps({"source": os.path.abspath(source), "path": path, "renames": renames})
    res = subprocess.run([sys.executable, "-m", "climate.editor._rename"], input=request,
        cwd=os.path.dirname(os.path.abspath(source)), env=env, capture_output=True, text=True,
        timeout=READ_TIMEOUT, check=False)
    if res.returncode:
        lines = res.stderr.strip().splitlines()
        raise ModelError(f"cannot rename objects in '{source}': {lines[-1] if lines else res.returncode}")

def _datadir() -> str:
    try:
        from arras.globals import Globals # pylint: disable=import-outside-toplevel
        return str(Globals().get("datadir") or "")
    except Exception: # pylint: disable=broad-exception-caught
        return ""
