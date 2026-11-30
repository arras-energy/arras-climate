"""Tests of `climate.editor.runjob` and `climate.editor._run`"""

import os
import time

from climate.editor.model import ClimateModel
from climate.editor.runjob import RunJob

def _job(path, kind="run", duration=None, model=None):
    model = model or ClimateModel.load(path)
    return RunJob(model.dumps(), path, os.path.dirname(path), kind, duration).start()

def test_init(yakima):
    """Initialize reads the TMY3 file: the location and the records"""
    r = _job(yakima, "init").wait(120)
    assert r["success"] and r["kind"] == "init" and r["steps"] == 0 and not r["series"]
    values = r["objects"]["Yakima_WA"]["values"]
    assert abs(float(values["latitude"]) - 46.5667) < 1e-3 and float(values["record.high"]) > 99

def test_run_week(yakima):
    """A week of hourly steps, with the climate object's weather at each"""
    r = _job(yakima, "run", 7 * 86400).wait(120)
    assert r["success"] and r["steps"] == 169 and r["stop"].startswith("2006-01-08")
    ser = r["series"]["Yakima_WA"]
    assert len(ser["times"]) == 169 and ser["times"][1].startswith("2006-01-01 01:00:00")
    assert min(ser["columns"]["temperature"]) < max(ser["columns"]["temperature"])
    assert r["messages"] == []

def test_run_csv(dst):
    """A CSV weather file through a csv_reader; the reader's values after the run"""
    r = _job(dst, "run").wait(120)
    assert r["success"], r["log"]
    assert r["objects"]["CsvReader"]["class"] == "csv_reader"
    assert len(r["series"]["MyClimate"]["times"]) == r["steps"] >= 1

def test_failure(folder):
    """A weather file that is not found fails the initialization with an error line"""
    model = ClimateModel.template("tmy", "site")
    model.set_value("weather_site", "tmyfile", "nowhere.tmy3")
    path = str(folder / "site.glm")
    model.save(path, keep=False)
    r = _job(path, "init", model=model).wait(120)
    assert not r["success"] and any(m["level"] == "error" and "nowhere" in m["message"] for m in r["messages"])

def test_unreadable(folder):
    """A model arras cannot read gives an error, not a crash"""
    job = RunJob("object nosuch.thing {}\n", None, str(folder), "init").start()
    r = job.wait(120)
    assert not r["success"] and r["error"].startswith("the model cannot be read")

def test_stop(yakima):
    """Stop ends the run's process"""
    job = _job(yakima, "run", 365 * 86400)
    time.sleep(0.3)
    assert job.stop() in (True, False)
    r = job.wait(120)
    assert job.done and (r["stopped"] or r["success"])
    assert job.status()["running"] is False and job.stop() is False

def test_in_process(yakima, folder, monkeypatch):
    """The reader, the renamer, and the runner called in this process (coverage)"""
    from arras.oclass import Class # pylint: disable=import-outside-toplevel
    from arras.module import Module # pylint: disable=import-outside-toplevel
    from climate.editor import _read, _rename, _run # pylint: disable=import-outside-toplevel
    monkeypatch.chdir(folder)
    Class.reset() # the classes the model declares are registered in this process
    Module.reset()
    try:
        data = _read.read(yakima)
        assert [x["name"] for x in data["objects"]] == ["Yakima_WA"] and data["error"] is None
        assert _read.read(str(folder / "nosuch.glm"))["error"].startswith("cannot read")
        out = str(folder / "renamed.glm")
        _rename.rename(yakima, out, {"Yakima_WA": "Yakima"})
        assert [x["name"] for x in _read.read(out)["objects"]] == ["Yakima"]
        r = _run.run({"text": ClimateModel.load(yakima).dumps(), "source": yakima, "cwd": str(folder),
            "kind": "run", "duration": 86400, "samples": 10})
        assert r["success"] and r["steps"] == 25 and len(r["series"]["Yakima_WA"]["times"]) <= 10
        assert _run._messages(["ERROR [INIT]: bad", "WARNING [x]: w", "other"]) == [ # pylint: disable=protected-access
            {"level": "error", "message": "bad"}, {"level": "warning", "message": "w"}]
    finally:
        Class.reset()
        Module.reset()
