# pylint: disable=line-too-long
"""@private Run a model with `arras.runner.Runner` and print what the climate objects did

Run as `python -m climate.editor._run` by `climate.editor.runjob.RunJob`, in
a separate process, so that a run that takes long can be stopped (the
process is ended) and the model's modules stay out of the editor's
process. Reads one JSON object on stdin:

  - `text`: the editor's GLM (`ClimateModel.dumps()`)
  - `source`: the model file whose other content is kept, or `null`
  - `cwd`: folder the run starts in (relative file names are found from it)
  - `kind`: `init` (initialize only) or `run` (the time series)
  - `duration`: seconds from `starttime` to stop at, or `null` for the model's `stoptime`
  - `samples`: most samples kept per object (a longer run keeps every n-th step)

Prints JSON lines: `{"progress": {"percent", "clock", "steps"}}` while it
runs, then `{"result": {...}}` (see `climate.editor.runjob`).
"""

import os
import sys
import json
import time
import tempfile

CLASSES = ("climate", "weather", "csv_reader")

SERIES = {"climate": ["temperature", "humidity", "heat_index", "solar_direct", "solar_diffuse",
        "solar_global", "solar_horiz", "solar_north", "solar_east", "solar_south", "solar_west",
        "solar_elevation", "solar_azimuth", "solar_zenith", "wind_speed", "wind_dir", "wind_gust",
        "pressure", "rainfall", "snowdepth", "opq_sky_cov", "solar_cloud_global"],
    "weather": [], "csv_reader": []}
"""@private The properties recorded at each step, by class"""

def _emit(**item):
    print(json.dumps(item, default=str), flush=True)

def _number(text):
    try:
        return float(str(text).split()[0])
    except (ValueError, IndexError, TypeError):
        return None

def _messages(lines):
    out = []
    for line in lines:
        for level in ("ERROR", "WARNING"):
            if line.startswith(level):
                out.append({"level": level.lower(), "message": line.split("]: ", 1)[-1] if "]: " in line else line})
    return out

def run(request:dict) -> dict: # pylint: disable=too-many-locals,too-many-statements
    """@private Run the model of `request`; returns the result"""
    # pylint: disable=import-outside-toplevel
    from arras.model import Model
    from arras.runner import Runner
    from arras.exceptions import ArrasException
    from arras.editor import save_model, EditorError
    t0 = time.time()
    kind = request.get("kind", "run")
    result = {"kind": kind, "success": False, "returncode": None, "error": None, "steps": 0,
        "start": None, "stop": None, "elapsed": 0.0, "objects": {}, "series": {}, "log": "",
        "messages": [], "stopped": False}
    os.chdir(request.get("cwd") or os.getcwd())
    try:
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "model.glm")
            if request.get("source"):
                save_model(path, request["text"], [f"climate.{x}" for x in CLASSES], request["source"])
            else:
                with open(path, "w", encoding="utf-8") as fh:
                    fh.write(request["text"])
            model = Model(path)
    except (ArrasException, EditorError, OSError) as err:
        result["error"] = f"the model cannot be read: {err}"
        return result
    globs = model.globals
    start = int(globs.getvalue("starttime"))
    if request.get("duration"):
        globs.set("stoptime", start + int(request["duration"]))
    result["start"] = globs.get("starttime")
    result["stop"] = globs.get("stoptime")
    names = [n for n, o in model.objects.items() if o.oclass.module == "climate" and o.oclass.name in CLASSES]
    series = {n: {"times": [], "columns": {p: [] for p in SERIES[model.objects[n].oclass.name]}} for n in names}
    stop_ts = globs.getvalue("stoptime")
    stop_ts = int(stop_ts) if isinstance(stop_ts, (int, float)) and stop_ts > 0 else None
    limit = int(request.get("samples") or 5000)
    span = (stop_ts - start) if stop_ts and stop_ts > start else None
    state = {"last": 0.0, "stride": 1, "n": 0}
    def sample(timestamp):
        state["n"] += 1
        if (state["n"] - 1) % state["stride"]:
            return
        stamp = globs.timestamp_to_string(timestamp)
        for name in names:
            rec = series[name]
            rec["times"].append(stamp)
            for prop, values in rec["columns"].items():
                values.append(_number(model.get_property(name, prop)))
        if names and len(series[names[0]]["times"]) >= limit: # keep every other sample from now on
            for rec in series.values():
                rec["times"] = rec["times"][::2]
                rec["columns"] = {p: v[::2] for p, v in rec["columns"].items()}
            state["stride"] *= 2
    def progress(timestamp=None, percent=None, stage=None): # pylint: disable=unused-argument
        if timestamp is not None and stage not in ("init", "done") and kind == "run":
            sample(timestamp)
        now = time.time()
        if now - state["last"] > 0.5:
            state["last"] = now
            pct = percent
            if pct is None and span and timestamp is not None:
                pct = max(0.0, min(100.0, 100.0 * (timestamp - start) / span))
            _emit(progress={"percent": pct, "clock": globs.timestamp_to_string(timestamp) if timestamp else None,
                "steps": state["n"]})
        return True
    args = ["-I"] if kind == "init" else []
    try:
        runner = Runner(*args, model=model, progress=progress)
    except ArrasException as err:
        result["error"] = f"the run failed: {err}"
        return result
    result["returncode"] = runner.returncode
    result["success"] = runner.returncode == 0
    result["steps"] = runner.steps
    result["log"] = "\n".join(runner.stdout + runner.stderr)
    result["messages"] = _messages(runner.stderr)
    for name in names:
        obj = model.objects[name]
        values = {}
        for prop in obj.oclass.properties():
            try:
                value = model.get_property(name, prop.name)
            except ArrasException:
                continue
            if value is not None:
                values[prop.name] = str(value)
        for key in ("latitude", "longitude"):
            if obj.get(key) is not None:
                values[key] = str(obj.get(key))
        result["objects"][name] = {"class": obj.oclass.name, "values": values}
    result["series"] = {n: s for n, s in series.items() if s["times"] and any(s["columns"].values())}
    result["elapsed"] = round(time.time() - t0, 3)
    return result

if __name__ == "__main__":
    _emit(result=run(json.load(sys.stdin)))
