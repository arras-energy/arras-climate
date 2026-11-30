"""Tests of `climate.editor.server` (Flask test client)"""

import time
import doctest

from climate.editor import server as srv
from climate.editor.model import ClimateModel
from climate.editor.server import create_app, list_folder, table_csv, import_csv, token_cookie

def test_doctest():
    """The module's examples"""
    assert doctest.testmod(srv).failed == 0

def test_page_and_meta(client):
    """The page carries the editor name; meta lists the classes and their properties"""
    page = client.get("/").get_data(as_text=True)
    assert "<title>Arras Climate</title>" in page and '<span class="mark">Arras</span> Climate' in page
    meta = client.get("/api/meta").get_json()
    assert meta["classes"] == ["climate", "weather", "csv_reader"]
    assert meta["app_name"] == "Arras Climate"
    names = [c["name"] for c in meta["columns"]["climate"]]
    assert names[:4] == ["name", "parent", "latitude", "longitude"] and "tmyfile" in names
    tmy = next(c for c in meta["columns"]["climate"] if c["name"] == "tmyfile")
    assert tmy["required"] and not tmy["run"]
    assert next(c for c in meta["columns"]["climate"] if c["name"] == "temperature")["run"]
    assert not next(c for c in meta["columns"]["climate"] if c["name"] == "interpolate")["run"]
    assert set(meta["durations"]) == {"clock", "day", "week", "month", "year"}
    assert client.get("/static/app.js").status_code == 200

def test_guards(yakima):
    """Token, loopback host, and POST header"""
    app = create_app(ClimateModel.load(yakima), yakima, token="abc")
    c = app.test_client()
    assert c.get("/api/state").status_code == 403
    assert c.get("/").status_code == 403
    res = c.get("/?token=abc")
    assert res.status_code == 303 and token_cookie("abc") in res.headers["Set-Cookie"]
    assert c.get("/api/state").status_code == 200 # the cookie
    assert c.post("/api/undo", json={}).status_code == 403 # no header
    assert c.get("/api/state", headers={"Host": "example.com"}).status_code == 403

def test_edit_undo_redo(client, post):
    """Edits are checked, undoable, and clear the run result"""
    st = post("/api/cell", {"object": "Yakima_WA", "column": "interpolate", "value": "LINEAR"}).get_json()
    assert st["model"]["tables"]["climate"][0]["props"]["interpolate"] == "LINEAR"
    assert st["dirty"] and st["can_undo"]
    res = post("/api/cell", {"object": "Yakima_WA", "column": "interpolate", "value": "CUBIC"})
    assert res.status_code == 400 and "keyword" in res.get_json()["error"]
    st = post("/api/undo").get_json()
    assert "interpolate" not in st["model"]["tables"]["climate"][0]["props"] and st["can_redo"]
    st = post("/api/redo").get_json()
    assert st["model"]["tables"]["climate"][0]["props"]["interpolate"] == "LINEAR"
    assert post("/api/redo").status_code == 400
    st = post("/api/global", {"key": "message_flags", "value": "WARNING"}).get_json()
    assert st["model"]["globals"]["message_flags"] == "WARNING"
    assert post("/api/cell", {"object": "nosuch", "column": "city", "value": "x"}).status_code == 400
    assert post("/api/cell", {"object": "Yakima_WA"}).get_json()["error"].startswith("missing field")

def test_objects(client, post):
    """Add, duplicate, delete (refused while referred to), import and export CSV"""
    st = post("/api/objects", {"table": "csv_reader", "values": {"filename": "w.csv"}}).get_json()
    assert st["object"] == "csv_reader_1"
    st = post("/api/objects", {"table": "climate", "values": {"tmyfile": "w.csv", "reader": "csv_reader_1"}, "name": "c2"}).get_json()
    st = post("/api/objects/duplicate", {"names": ["c2"]}).get_json()
    assert st["objects"] == ["climate_1"]
    res = post("/api/objects/delete", {"names": ["csv_reader_1"]})
    assert res.status_code == 400 and "cascade" in res.get_json()["error"]
    res = post("/api/objects/delete", {"names": ["Yakima_WA"]})
    assert res.status_code == 400 and "recorder" in res.get_json()["error"] # its children in the model
    st = post("/api/objects/delete", {"names": ["csv_reader_1"], "cascade": True}).get_json()
    assert st["removed"] == {"deleted": 1, "references": 2}
    text = client.get("/api/table/export?table=climate&names=c2,climate_1").get_data(as_text=True)
    assert text.splitlines()[0] == "name,tmyfile" and text.splitlines()[1] == "c2,w.csv"
    st = post("/api/table/import", {"table": "climate", "filename": "x.csv",
        "text": "name,tmyfile,interpolate\nc2,,LINEAR\nnew_one,a.tmy3,\n"}).get_json()
    assert st["imported"] == {"added": 1, "updated": 1}
    props = {x["name"]: x["props"] for x in st["model"]["tables"]["climate"]}
    assert props["c2"] == {"tmyfile": "w.csv", "interpolate": "LINEAR"} and props["new_one"] == {"tmyfile": "a.tmy3"}
    assert post("/api/table/import", {"table": "climate", "filename": "x.csv", "text": "a,b\n1,2\n"}).status_code == 400
    assert client.get("/api/table/export?table=house").status_code == 400

def test_new_open(client, post, dst):
    """New models, templates, and opening a file on the server"""
    st = post("/api/new", {"template": "csv"}).get_json()
    assert [x["name"] for x in st["model"]["tables"]["csv_reader"]] == ["reader"] and st["path"] is None
    st = post("/api/open", {"path": dst}).get_json()
    assert st["path"] == dst and st["source"]["size"]["csv_reader"] == 1
    assert post("/api/open", {"path": dst + ".missing"}).status_code == 400
    assert post("/api/open", {"url": "ftp://x/y.glm"}).get_json()["error"].startswith("only http")
    st = post("/api/new").get_json()
    assert not any(st["model"]["tables"].values())

def test_save(client, post, yakima, folder):
    """Saving a file with macros asks first; Save as writes another file"""
    post("/api/cell", {"object": "Yakima_WA", "column": "city", "value": "Yakima"})
    res = post("/api/save")
    assert res.status_code == 409 and res.get_json()["retry"] == {"force": True}
    out = str(folder / "copy.glm")
    st = post("/api/save", {"path": out, "force": True}).get_json()
    assert st["path"] == out and not st["dirty"] and st["messages"] == []
    assert ClimateModel.load(out).get("Yakima_WA")["props"]["city"] == "Yakima"
    st = post("/api/save").get_json() # the copy has no macros
    assert not st["dirty"]
    assert "object climate {" in client.get("/api/export?format=glm").get_data(as_text=True)

def test_folders(post, folder):
    """The folder chooser lists folders and model files, and moves the file path"""
    ls = list_folder(str(folder))
    assert "test_csvreader_dst.glm" in ls["files"] and "weather_dst.csv" not in ls["files"]
    (folder / "sub").mkdir()
    st = post("/api/folder", {"path": str(folder / "sub")}).get_json()
    assert st["path"] == str(folder / "sub" / "test_WA-Yakima-tmy3.glm") and st["dirty"]
    assert post("/api/folders", {"path": str(folder / "nosuch")}).status_code == 400

def test_run(client, post):
    """A background run keeps its result unless the model changes"""
    st = post("/api/run", {"kind": "run", "duration": "day"}).get_json()
    assert st["running"]
    for _ in range(200):
        p = client.get("/api/run/progress").get_json()
        if not p["running"]:
            break
        time.sleep(0.1)
    assert p["outcome"] == "result"
    r = client.get("/api/state").get_json()["result"]
    assert r["success"] and r["steps"] == 25 and r["kind"] == "run"
    assert float(r["objects"]["Yakima_WA"]["values"]["latitude"]) > 46
    assert len(r["series"]["Yakima_WA"]["times"]) == 25
    assert post("/api/run", {"kind": "run", "duration": "fortnight"}).status_code == 400
    # an edit while it runs discards the result
    post("/api/run", {"kind": "init"})
    post("/api/cell", {"object": "Yakima_WA", "column": "city", "value": "X"})
    for _ in range(200):
        p = client.get("/api/run/progress").get_json()
        if not p["running"]:
            break
        time.sleep(0.1)
    assert p["outcome"] == "discarded" and client.get("/api/state").get_json()["result"] is None
    assert post("/api/run/stop").get_json() == {"running": False, "stopping": False}

def test_csv_helpers():
    """`table_csv()` and `import_csv()`"""
    m = ClimateModel.template("csv")
    assert table_csv(m, "csv_reader") == "name,filename\nreader,weather.csv\n"
    assert import_csv(m, "csv_reader", "name,timefmt\nreader,%Y\n") == {"added": 0, "updated": 1}

def test_exit(client, post):
    """Exit calls the shutdown function"""
    called = []
    client.app.config["SHUTDOWN"] = lambda: called.append(1)
    assert post("/api/exit").get_json() == {"exit": True}
    time.sleep(0.5)
    assert called == [1]

def test_agent_routes(yakima):
    """The Agent tab's routes, with a fake Messages API client"""
    def fake(payload, key=None): # pylint: disable=unused-argument
        return {"content": [{"type": "text", "text": "hello"}], "stop_reason": "end_turn", "usage": {}}
    app = create_app(ClimateModel.load(yakima), yakima, claude_client=fake)
    c = app.test_client()
    post = lambda path, body=None: c.post(path, json=body or {}, headers={"X-Arras-Editor": "1"}) # pylint: disable=unnecessary-lambda-assignment
    st = post("/api/claude/new", {"title": "s1"}).get_json()
    sid = st["claude"]["sessions"][0]["id"]
    post("/api/claude/send", {"id": sid, "text": "hi"})
    app.config["CLAUDE"].get(sid).wait(10)
    sessions = c.get("/api/claude").get_json()["claude"]["sessions"]
    assert [t["kind"] for t in sessions[0]["transcript"]] == ["user", "assistant"]
    assert post("/api/claude/stop", {"id": sid}).status_code == 200
    assert post("/api/claude/delete", {"id": sid}).get_json()["claude"]["sessions"] == []
    assert post("/api/claude/send", {"id": sid, "text": "x"}).status_code == 400
