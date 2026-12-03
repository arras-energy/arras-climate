"""Tests of `climate.editor.claude` (a fake Messages API client)"""

import pytest

from climate.editor.claude import Sessions, result_tool, read_key_file, _system
from climate.editor.model import ModelError

def _tool(n, name, args):
    return {"type": "tool_use", "id": f"t{n}", "name": name, "input": args}

class FakeClient: # pylint: disable=too-few-public-methods
    """Answers each request with the next of `script` (a list of content lists)"""
    def __init__(self, script):
        self.script = list(script)
        self.payloads = []
    def __call__(self, payload, key=None): # pylint: disable=unused-argument
        self.payloads.append(payload)
        content = self.script.pop(0)
        stop = "tool_use" if any(b["type"] == "tool_use" for b in content) else "end_turn"
        return {"content": content, "stop_reason": stop, "usage": {"input_tokens": 10, "output_tokens": 5}}

def test_session_edits(client):
    """Tools read and change the model; each change is one undoable edit"""
    editor = client.app.config["EDITOR"]
    fake = FakeClient([
        [_tool(1, "get_model", {}), _tool(2, "get_objects", {"table": "climate"})],
        [_tool(3, "set_properties", {"edits": [{"object": "Yakima_WA", "property": "interpolate", "value": "LINEAR"}]}),
         _tool(4, "add_objects", {"table": "csv_reader", "objects": [{"name": "r", "values": {"filename": "w.csv"}}]}),
         _tool(5, "set_properties", {"edits": [{"object": "Yakima_WA", "property": "interpolate", "value": "CUBIC"}]})],
        [_tool(6, "validate", {}), _tool(7, "get_issues", {}), _tool(8, "set_global", {"key": "message_flags", "value": "WARNING"})],
        [_tool(9, "delete_objects", {"names": ["r"]}), _tool(10, "get_result", {}), _tool(11, "fetch_url", {"url": "http://x"})],
        [{"type": "text", "text": "Done."}],
    ])
    sessions = Sessions(editor, fake)
    s = sessions.create(title="t")
    s.send("make it linear")
    s.wait(30)
    tools = [t for t in s.transcript if t["kind"] == "tool"]
    assert [t["ok"] for t in tools] == [True] * 4 + [False] + [True] * 5 + [False]
    assert s.edits == 4
    assert editor.model.get("Yakima_WA")["props"]["interpolate"] == "LINEAR"
    assert editor.model.globals["message_flags"] == "WARNING"
    assert s.transcript[-1] == {**s.transcript[-1], "kind": "assistant", "text": "Done."}
    assert "Yakima_WA" in tools[1]["result"]
    assert sessions.to_dict()["sessions"][0]["usage"] == {"input_tokens": 50, "output_tokens": 25}
    assert "fetch_url" not in [t["name"] for t in fake.payloads[0]["tools"]]
    sessions.delete(s.id)
    with pytest.raises(ModelError):
        sessions.get(s.id)

def test_session_run(client):
    """The run tool runs the model and get_result reads it"""
    editor = client.app.config["EDITOR"]
    fake = FakeClient([[_tool(1, "run", {"kind": "init"})],
        [_tool(2, "get_result", {"object": "Yakima_WA"}), _tool(3, "get_result", {"object": "nosuch"})],
        [{"type": "text", "text": "ok"}]])
    s = Sessions(editor, fake).create()
    s.send("initialize")
    s.wait(120)
    tools = [t for t in s.transcript if t["kind"] == "tool"]
    assert tools[0]["ok"] and '"success": true' in tools[0]["result"]
    assert tools[1]["ok"] and "latitude" in tools[1]["result"] and not tools[2]["ok"]

def test_result_tool():
    """`result_tool()` answers"""
    assert result_tool(None, {}) == {"note": "no run since the last edit"}
    r = {"kind": "run", "success": True, "objects": {"a": {"class": "climate", "values": {"temperature": "50"}}},
        "series": {"a": {"times": ["t0", "t1"], "columns": {"temperature": [1.0, 2.0]}}}, "messages": []}
    assert result_tool(r, {})["recorded"] == {"a": 2}
    assert result_tool(r, {"object": "a"})["values"] == {"temperature": "50"}
    assert result_tool(r, {"object": "a", "property": "temperature", "start": 1})["steps"] == [["t1", 2.0]]
    with pytest.raises(ModelError):
        result_tool(r, {"object": "a", "property": "humidity"})

def test_keys(tmp_path, client, monkeypatch):
    """API key files and the server default"""
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.setenv("HOME", str(tmp_path))
    key = tmp_path / "key"
    key.write_text("sk-test\n")
    assert read_key_file(str(key)) == "sk-test"
    (tmp_path / "empty").write_text("")
    for bad in ["", str(tmp_path / "empty"), str(tmp_path / "nosuch")]:
        with pytest.raises(ModelError):
            read_key_file(bad)
    sessions = Sessions(client.app.config["EDITOR"])
    assert not sessions.available()
    with pytest.raises(ModelError, match="no Anthropic API key"):
        sessions.create()
    assert sessions.create(api_key_file=str(key)).summary()["status"] == "idle"
    with pytest.raises(ModelError, match="unknown agent"):
        sessions.create(agent="other", api_key="x")

def test_system():
    """The system text lists the classes and the data sources"""
    text = _system(True, True, "/data")
    assert "tmyfile" in text and "web_search" in text and "/data" in text
    assert "No outside data" in _system(False, False, None)
