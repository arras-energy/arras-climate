"""Tests of `climate.editor.model`"""

import os
import doctest

import pytest

from climate.editor import model as mod
from climate.editor.model import ClimateModel, ModelError, check_value, has_macros, quote, number

def test_doctest():
    """The module docstring examples"""
    assert doctest.testmod(mod).failed == 0

def test_load(yakima):
    """The climate objects, the properties the model adds, the others, the clock"""
    m = ClimateModel.load(yakima)
    assert m.name == "test_WA-Yakima-tmy3"
    assert [x["name"] for x in m.table("climate")] == ["Yakima_WA"]
    assert m.get("Yakima_WA")["props"] == {"tmyfile": "WA-Yakima_Air_Terminal.tmy3", "tzoffset": "-8", "elevation": "325"}
    assert [x["name"] for x in m.extra["climate"]] == ["elevation", "tzoffset"]
    assert m.extra["climate"][0]["unit"] == "m"
    assert len(m.others) == 12 and all(x["parent"] == "Yakima_WA" for x in m.others)
    assert m.clock["starttime"].startswith("2006-01-01")
    assert m.globals == {"message_flags": "", "library_path": ""}
    assert m.source["size"] == {"climate": 1, "weather": 0, "csv_reader": 0}
    assert any("macros" in x for x in m.source["notes"])

def test_load_errors(folder):
    """Formats other than GLM and JSON, and models arras cannot read"""
    with pytest.raises(ModelError, match="not a .glm or .json"):
        ClimateModel.load(str(folder / "weather_dst.csv"))
    with pytest.raises(ModelError, match="cannot read"):
        ClimateModel.load("bad.glm", "object nosuchmodule.thing { }\n")

def test_upload(folder):
    """A model given as text is read from a temporary copy"""
    with open(folder / "test_csvreader_dst.glm", encoding="utf-8") as fh:
        text = fh.read()
    os.chdir(folder) # the includes are found from the current folder
    m = ClimateModel.load("upload.glm", text)
    assert m.name == "upload" and m.source["file"] == "upload.glm"
    assert [x["name"] for x in m.objects] == ["CsvReader", "MyClimate"]

def test_check_value():
    """Values are checked and stored as arras.model stores them"""
    assert check_value("climate", "wind_speed", "10 mph") == "4.4704 m/s"
    assert check_value("climate", "humidity", "75%") == "0.75 pu"
    assert check_value("climate", "interpolate", "LINEAR") == "LINEAR"
    assert check_value("climate", "reader", "my_reader") == "my_reader"
    for key, value in [("interpolate", "CUBIC"), ("wind_speed", "fast"), ("temperature", "3 m/s"),
            ("reader", "a b"), ("city", "x" * 300)]:
        with pytest.raises(ModelError):
            check_value("climate", key, value)
    with pytest.raises(ModelError, match="no property"):
        check_value("climate", "nosuch", "1")

def test_helpers(yakima, folder):
    """`quote()`, `number()`, `has_macros()`"""
    assert quote("abc.tmy3") == "abc.tmy3"
    assert quote("59 degF") == "59 degF"
    assert quote('a "b"') == '"a \\"b\\""'
    assert number("59.5 degF") == 59.5 and number("LINEAR") is None and number(None) is None
    assert has_macros(yakima)
    assert not has_macros(str(folder / "weather_dst.csv"))

def test_edit_objects():
    """Add, rename (with references), duplicate, and delete objects"""
    m = ClimateModel("site")
    assert m.add_object("csv_reader", {"filename": "w.csv"}) == "csv_reader_1"
    assert m.add_object("climate", {"tmyfile": "w.csv", "reader": "csv_reader_1"}, "site") == "site"
    with pytest.raises(ModelError, match="already exists"):
        m.add_object("climate", None, "site")
    with pytest.raises(ModelError, match="not a valid object name"):
        m.add_object("climate", None, "1bad")
    with pytest.raises(ModelError, match="unknown class"):
        m.add_object("house")
    assert m.set_value("csv_reader_1", "name", "reader") is True
    assert m.get("site")["props"]["reader"] == "reader"
    assert m.set_value("site", "reader", "") is False
    assert "reader" not in m.get("site")["props"]
    m.set_value("site", "reader", "reader")
    with pytest.raises(ModelError, match="itself"):
        m.set_value("site", "parent", "site")
    assert m.duplicate(["site"]) == ["climate_1"]
    assert [x["name"] for x in m.objects] == ["reader", "site", "climate_1"]
    with pytest.raises(ModelError, match="cascade"):
        m.delete_objects(["reader"])
    assert m.delete_objects(["reader"], cascade=True) == {"deleted": 1, "references": 2}
    assert all("reader" not in x["props"] for x in m.objects)
    with pytest.raises(ModelError, match="not found"):
        m.get("reader")

def test_globals():
    """Model name and module globals"""
    m = ClimateModel()
    m.set_global("name", "x")
    m.set_global("message_flags", "WARNING, VERBOSE")
    m.set_global("library_path", "/data/weather")
    assert m.name == "x" and m.globals == {"message_flags": "WARNING|VERBOSE", "library_path": "/data/weather"}
    assert m.dumps().startswith('module climate {\n\tmessage_flags "WARNING|VERBOSE";\n\tlibrary_path /data/weather;\n}\n')
    for key, value in [("name", ""), ("message_flags", "LOUD"), ("library_path", "x" * 1024), ("clock", "1")]:
        with pytest.raises(ModelError):
            m.set_global(key, value)

def test_validate(dst, yakima):
    """The problems the Issues tab lists"""
    assert not ClimateModel.load(yakima).validate(yakima)
    m = ClimateModel.load(dst)
    assert not m.validate(dst)
    m.set_value("MyClimate", "reader", "")
    m.add_object("climate", {"tmyfile": "nowhere.tmy3", "cloud_model": "CUMULUS", "parent": "ghost"}, "c2")
    m.add_object("climate", {"tmyfile": "file.dat"}, "c3")
    m.add_object("climate", {}, "c4")
    found = {(x["object"], x["column"], x["level"]) for x in m.validate(dst)}
    assert ("MyClimate", "reader", "error") in found
    assert ("CsvReader", None, "warning") in found
    assert ("c2", "tmyfile", "warning") in found and ("c2", "cloud_model", "warning") in found
    assert ("c2", "parent", "error") in found
    assert ("c3", "tmyfile", "warning") in found
    assert ("c4", "tmyfile", "warning") in found

def test_save_keeps_others(yakima, folder):
    """Saving keeps the clock and the other objects; reading again gives the same objects"""
    m = ClimateModel.load(yakima)
    m.set_value("Yakima_WA", "interpolate", "LINEAR")
    m.set_value("Yakima_WA", "name", "Yakima")
    out = str(folder / "saved.glm")
    notes = m.save(out, yakima)
    assert not notes
    again = ClimateModel.load(out)
    assert [(x["name"], x["props"]) for x in again.objects] == [(x["name"], x["props"]) for x in m.objects]
    assert len(again.others) == 12 and all(x["parent"] == "Yakima" for x in again.others)
    assert again.clock["starttime"] == m.clock["starttime"]

def test_save_json_and_plain(folder):
    """A new model saved as JSON (with a module statement) and as plain GLM"""
    m = ClimateModel.template("csv", "site")
    path = str(folder / "site.json")
    m.save(path)
    assert [(x["name"], x["props"]) for x in ClimateModel.load(path).objects] == [(x["name"], x["props"]) for x in m.objects]
    glm = str(folder / "site.glm")
    m.save(glm, keep=False)
    assert [(x["name"], x["props"]) for x in ClimateModel.load(glm).objects] == [(x["name"], x["props"]) for x in m.objects]
    with pytest.raises(ModelError, match="only a .glm"):
        m.save(path, keep=False)
    with pytest.raises(ModelError, match=".glm or .json"):
        m.save(str(folder / "site.txt"))

def test_templates():
    """The new model templates"""
    assert [x["class"] for x in ClimateModel.template("tmy").objects] == ["climate"]
    assert [x["class"] for x in ClimateModel.template("csv").objects] == ["csv_reader", "climate"]
    with pytest.raises(ModelError, match="unknown template"):
        ClimateModel.template("nosuch")

def test_snapshot():
    """The undo history's snapshots"""
    m = ClimateModel.template("tmy")
    snap = m.snapshot()
    m.set_value("weather_site", "tmyfile", "other.tmy3")
    m.restore(snap)
    assert m.get("weather_site")["props"]["tmyfile"] == "WA-Yakima_Air_Terminal.tmy3"
