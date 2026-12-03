# pylint: disable=line-too-long
"""Agent sessions (the Agent tab)

A `Sessions` object holds any number of conversations with Claude (the
Anthropic Messages API) that read and edit the model open in the editor. It
follows the Agent sessions of Arras PyPower (`pypower.editor.claude` in
`arras-energy/arras-pypower`), with tools for the climate objects: each
session runs its own tool-use loop in a background thread, and every change
goes through `climate.editor.model.ClimateModel` and
`climate.editor.server.Editor.edit`, as the page's edits do, so it is
checked and can be undone like any other edit.

Configuration
-------------

  - Agent: `AGENTS` lists the agent back ends (chosen in the Settings tab);
    only `claude` exists.

  - API key: given per session as `api_key` (the key text) or
    `api_key_file` (a file on the server machine whose first line is the
    key), or else the server default: the `ANTHROPIC_API_KEY` environment
    variable, or the first line of `~/.anthropic`. A key is kept in server
    memory with its session and never returned in the session state.

  - Model: chosen per session from `MODELS`; the default is
    `ARRAS_CLIMATE_CLAUDE_MODEL` from the environment or the first of `MODELS`.

Tools
-----

Every session can read the model (`get_model`, `get_objects`), change
objects and globals (`set_properties`, `add_objects`, `delete_objects`,
`set_global`), check it (`validate`, `get_issues`), run it (`run`, which
refuses while a run started from the page is running), and read the last
run (`get_result`). Two optional data sources are chosen when a session is
created: `web` (Anthropic's web search tool and `fetch_url`) and `local`
(`list_files` and `read_file` under one folder of the server machine,
default the model file's folder).

Caveats
-------

  - Sessions live in server memory and are lost when the server stops.
  - Concurrent sessions interleave their edits; each tool call is one undoable edit.
  - Tool results sent to Claude are cut to `RESULT_LIMIT` characters.
"""

import os
import json
import time
import itertools
import threading
import urllib.error
import urllib.request

from climate.editor.model import COLUMNS, CLASSES, ModelError
from climate.editor.runjob import DURATIONS

API_URL = "https://api.anthropic.com/v1/messages"
"""Anthropic Messages API endpoint"""

API_VERSION = "2023-06-01"
"""Value of the `anthropic-version` header"""

AGENTS = ["claude"]
"""Agent back ends sessions can use"""

MODELS = ["claude-sonnet-5-5", "claude-opus-5-5", "claude-haiku-5-5"]
"""Models offered (first is the default)"""

DEFAULT_MODEL = os.environ.get("ARRAS_CLIMATE_CLAUDE_MODEL", MODELS[0])
"""Model used when a session does not choose one"""

MAX_TOKENS = 8192
"""Maximum tokens per response"""

MAX_STEPS = 40
"""Maximum API calls in one turn"""

RESULT_LIMIT = 30000
"""Maximum characters of one tool result"""

FETCH_LIMIT = 2000000
"""Maximum bytes read by `fetch_url`"""

READ_LIMIT = 2000000
"""Maximum bytes read by `read_file`"""

RUN_TIMEOUT = 600
"""Seconds the `run` tool waits for a run"""

def api_key() -> str|None:
    """The Anthropic API key from the environment or `~/.anthropic`"""
    key = os.environ.get("ANTHROPIC_API_KEY")
    if key:
        return key.strip()
    try:
        with open(os.path.expanduser("~/.anthropic"), encoding="utf-8") as fh:
            return fh.readline().strip() or None
    except OSError:
        return None

def read_key_file(path:str) -> str:
    """The API key in the first line of a file on the server machine

    Exceptions
    ----------
    - `ModelError`: the file cannot be read or its first line is empty (the
      message names the file, never its contents)
    """
    name = os.path.expanduser(str(path or "").strip())
    if not name:
        raise ModelError("no API key file given")
    try:
        with open(name, encoding="utf-8") as fh:
            key = fh.readline().strip()
    except OSError as err:
        raise ModelError(f"cannot read API key file '{path}': {err.strerror}") from err
    if not key:
        raise ModelError(f"API key file '{path}' is empty")
    return key

def http_client(payload:dict, key:str|None=None) -> dict:
    """Send one Messages API request and return the response

    Exceptions
    ----------
    - `RuntimeError`: no key, or the API's error message
    """
    key = key or api_key()
    if not key:
        raise RuntimeError("no Anthropic API key (set ANTHROPIC_API_KEY or create ~/.anthropic)")
    req = urllib.request.Request(API_URL, data=json.dumps(payload).encode(), method="POST",
        headers={"x-api-key": key, "anthropic-version": API_VERSION, "content-type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=600) as res:
            return json.loads(res.read())
    except urllib.error.HTTPError as err:
        try:
            msg = json.loads(err.read())["error"]["message"]
        except Exception: # pylint: disable=broad-exception-caught
            msg = str(err)
        raise RuntimeError(f"Claude API error {err.code}: {msg}") from err
    except urllib.error.URLError as err:
        raise RuntimeError(f"cannot reach the Claude API: {err.reason}") from err

_TABLE = {"type": "string", "enum": list(CLASSES)}

MODEL_TOOLS = [
    {"name": "get_model", "description": "Summary of the model: name, module globals, number of objects "
        "of each class, the clock, the other objects kept on save, the file, issues, and the last run.",
        "input_schema": {"type": "object", "properties": {}}},
    {"name": "get_objects", "description": "Objects of one class with the property values they set "
        "(properties not listed have their class default).",
        "input_schema": {"type": "object", "properties": {"table": _TABLE,
            "start": {"type": "integer", "minimum": 0}, "count": {"type": "integer", "minimum": 1}},
            "required": ["table"]}},
    {"name": "set_properties", "description": "Set property values of objects (one undoable edit). "
        "A value of \"\" removes the value so the class default applies; property name renames the object "
        "and the references to it. Values may carry a unit, which is converted (e.g. \"15 degC\").",
        "input_schema": {"type": "object", "properties": {"edits": {"type": "array", "items": {
            "type": "object", "properties": {"object": {"type": "string"}, "property": {"type": "string"},
                "value": {"type": "string"}}, "required": ["object", "property", "value"]}}},
            "required": ["edits"]}},
    {"name": "add_objects", "description": "Add objects of one class (one undoable edit); each item has "
        "an optional name and the property values to set.",
        "input_schema": {"type": "object", "properties": {"table": _TABLE, "objects": {"type": "array",
            "items": {"type": "object", "properties": {"name": {"type": "string"},
                "values": {"type": "object", "additionalProperties": {"type": "string"}}}}}},
            "required": ["table", "objects"]}},
    {"name": "delete_objects", "description": "Delete objects by name; cascade clears the references "
        "other objects make to them (else it is refused when there are any).",
        "input_schema": {"type": "object", "properties": {"names": {"type": "array", "items": {"type": "string"}},
            "cascade": {"type": "boolean"}}, "required": ["names"]}},
    {"name": "set_global", "description": "Set the model name (key name) or a module global: message_flags "
        "(QUIET, WARNING, DEBUG, VERBOSE joined with |) or library_path (folders searched for weather files, "
        "separated by :). \"\" restores the module default.",
        "input_schema": {"type": "object", "properties": {"key": {"type": "string",
            "enum": ["name", "message_flags", "library_path"]}, "value": {"type": "string"}},
            "required": ["key", "value"]}},
    {"name": "validate", "description": "Check the model: the problems the Issues tab lists.",
        "input_schema": {"type": "object", "properties": {}}},
    {"name": "run", "description": "Run the model with arras: kind init loads the weather files and "
        "initializes the objects; kind run also runs the time series, for the model's clock (duration "
        "clock) or from starttime for a day, week, month, or year. Returns a summary; read details with "
        "get_result.",
        "input_schema": {"type": "object", "properties": {"kind": {"type": "string", "enum": ["init", "run"]},
            "duration": {"type": "string", "enum": list(DURATIONS)}}}},
    {"name": "get_result", "description": "The last run (the page's or a session's): without object, a "
        "summary; with object, its values at the end of the run; with object and property, the values of "
        "that property at each recorded step (start and count select steps).",
        "input_schema": {"type": "object", "properties": {"object": {"type": "string"},
            "property": {"type": "string"}, "start": {"type": "integer", "minimum": 0},
            "count": {"type": "integer", "minimum": 1}}}},
    {"name": "get_issues", "description": "What the Issues tab lists: the model's problems and the error "
        "and warning lines of the last run.",
        "input_schema": {"type": "object", "properties": {}}},
]

WEB_TOOLS = [
    {"type": "web_search_20250305", "name": "web_search", "max_uses": 10},
    {"name": "fetch_url", "description": "Download a public http(s) page or data file and return its text.",
        "input_schema": {"type": "object", "properties": {"url": {"type": "string"}}, "required": ["url"]}},
]

LOCAL_TOOLS = [
    {"name": "list_files", "description": "List files and folders in a folder under the local data folder "
        "(path relative to it; default: the folder itself).",
        "input_schema": {"type": "object", "properties": {"path": {"type": "string"}}}},
    {"name": "read_file", "description": "Read a text file under the local data folder (path relative to "
        "it). Use offset/limit (characters) for large files.",
        "input_schema": {"type": "object", "properties": {"path": {"type": "string"},
            "offset": {"type": "integer", "minimum": 0}, "limit": {"type": "integer", "minimum": 1}},
            "required": ["path"]}},
]

def _columns_text():
    lines = []
    for cls, cols in COLUMNS.items():
        lines.append(f"- {cls}: " + ", ".join(c["name"] + (f" [{c['unit']}]" if c.get("unit") else "")
            + (f" {{{'|'.join(c['keywords'])}}}" if c.get("keywords") else "") + (" (run)" if c.get("run") else "")
            for c in cols))
    return "\n".join(lines)

SYSTEM = """You are working inside Arras Climate, the browser editor of the climate module of \
Arras Energy GridLAB-D models. You read and change the model open in the editor only through the \
tools provided; the user sees every change in the editor and can undo each tool call.

Classes and properties (header properties first; (run) marks values the module sets during a run, \
which a model may set as initial values):
{columns}

Conventions:
- A climate object reads the weather file named by tmyfile: a TMY2 or TMY3 file (.tmy2, .tmy3), or a \
CSV file through a csv_reader object named by reader. Without tmyfile it keeps the values the model sets.
- Weather files are found as named (from the model's folder), then in the folders of the module global \
library_path, then in the arras folders.
- Objects are named; references (reader, parent) name other objects.
- Values may carry units, converted to the property's unit.

Work carefully: read the objects you need before editing, prefer one set_properties or add_objects call \
for related changes, validate after editing, and tell the user briefly what you changed and why. When \
you use outside data, say where it came from.{sources}"""

def _system(web, local, root):
    sources = []
    if web:
        sources.append("You may search the web and fetch public data with web_search and fetch_url.")
    if local:
        sources.append(f"You may read local files under the data folder {root} with list_files and read_file.")
    if not sources:
        sources.append("No outside data sources are enabled in this session; use only the model and what the user tells you.")
    return SYSTEM.format(columns=_columns_text(), sources="\n\n" + " ".join(sources))

def _clip(text):
    if len(text) <= RESULT_LIMIT:
        return text
    return text[:RESULT_LIMIT] + f"\n... [cut: {len(text) - RESULT_LIMIT} more characters]"

def run_summary(result:dict|None) -> dict|None:
    """The summary of a run result the tools return"""
    if not result:
        return None
    return {k: result.get(k) for k in ("kind", "success", "error", "stopped", "start", "stop", "steps", "elapsed")} \
        | {"objects": list(result.get("objects") or {}), "recorded": {n: len(s["times"])
            for n, s in (result.get("series") or {}).items()}, "messages": (result.get("messages") or [])[:50]}

def result_tool(result:dict|None, args:dict) -> dict:
    """The answer of the `get_result` tool"""
    if not result:
        return {"note": "no run since the last edit"}
    name = args.get("object")
    if not name:
        return run_summary(result)
    objs = result.get("objects") or {}
    if name not in objs:
        raise ModelError(f"the run has no object '{name}' (objects: {', '.join(objs)})")
    prop = args.get("property")
    if not prop:
        return {"object": name, **objs[name]}
    series = (result.get("series") or {}).get(name)
    if not series or prop not in series["columns"]:
        raise ModelError(f"the run did not record {name}.{prop} at each step"
            + (f" (recorded: {', '.join(series['columns'])})" if series else ""))
    start = int(args.get("start") or 0)
    count = int(args.get("count") or 200)
    return {"object": name, "property": prop, "total": len(series["times"]), "start": start,
        "steps": [[t, v] for t, v in zip(series["times"][start:start + count], series["columns"][prop][start:start + count])]}

class Session: # pylint: disable=too-many-instance-attributes
    """One conversation with Claude about the open model

    Arguments
    ---------
    - `sid`: session id
    - `editor`: the `climate.editor.server.Editor`
    - `client`: function sending one API request (see `http_client`)
    - `title`, `model`: display title and Claude model
    - `web`, `local`, `root`: data sources (see the module docs)
    - `key`: API key for this session (default: the client's own)
    """

    def __init__(self, sid, editor, client, title="", model=None, web=False, local=False, root=None, key=None): # pylint: disable=too-many-arguments,too-many-positional-arguments
        self.id = sid
        self.editor = editor
        self.client = client
        self.title = title or f"Session {sid}"
        self.model = model or DEFAULT_MODEL
        self.web = bool(web)
        self.local = bool(local)
        self.root = os.path.realpath(os.path.expanduser(root)) if root else None
        if self.local and (not self.root or not os.path.isdir(self.root)):
            raise ModelError(f"local data folder '{root}' not found")
        self.messages = []
        self.transcript = []
        """Items shown on the page: `{"kind": "user"|"assistant"|"tool"|"error", ...}`"""
        self.status = "idle"
        """`idle`, `running`, or `stopping`"""
        self.edits = 0
        self.usage = {"input_tokens": 0, "output_tokens": 0}
        self.created = time.time()
        self.agent = "claude"
        self._key = key or None
        self._stop = False
        self._thread = None
        self._lock = threading.Lock()

    def summary(self) -> dict:
        """The session for the page"""
        with self._lock:
            return {"id": self.id, "title": self.title, "agent": self.agent, "model": self.model,
                "web": self.web, "local": self.local, "root": self.root, "status": self.status,
                "edits": self.edits, "usage": dict(self.usage), "transcript": list(self.transcript)}

    def _add(self, **item):
        with self._lock:
            item["time"] = time.time()
            self.transcript.append(item)

    def send(self, text:str):
        """Add a user message and start working on it in the background"""
        text = (text or "").strip()
        if not text:
            raise ModelError("empty message")
        with self._lock:
            if self.status != "idle":
                raise ModelError("this session is still working")
            self.status = "running"
            self._stop = False
        self.messages.append({"role": "user", "content": [{"type": "text", "text": text}]})
        self._add(kind="user", text=text)
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def stop(self):
        """Stop after the current step"""
        with self._lock:
            if self.status == "running":
                self.status = "stopping"
                self._stop = True

    def wait(self, timeout:float|None=None):
        """Wait for the background work to finish (for tests)"""
        if self._thread:
            self._thread.join(timeout)

    def _tools(self):
        return MODEL_TOOLS + (WEB_TOOLS if self.web else []) + (LOCAL_TOOLS if self.local else [])

    def _run(self): # pylint: disable=too-many-branches
        try:
            for _ in range(MAX_STEPS):
                if self._stop:
                    self._add(kind="error", text="stopped")
                    break
                payload = {"model": self.model, "max_tokens": MAX_TOKENS,
                    "system": [{"type": "text", "text": _system(self.web, self.local, self.root),
                        "cache_control": {"type": "ephemeral"}}],
                    "tools": self._tools(), "messages": self.messages}
                res = self.client(payload, key=self._key) if self._key else self.client(payload)
                usage = res.get("usage") or {}
                with self._lock:
                    for k in self.usage:
                        self.usage[k] += int(usage.get(k) or 0)
                content = res.get("content") or []
                self.messages.append({"role": "assistant", "content": content})
                results = []
                for block in content:
                    kind = block.get("type")
                    if kind == "text" and block.get("text", "").strip():
                        self._add(kind="assistant", text=block["text"])
                    elif kind == "server_tool_use":
                        self._add(kind="tool", name=block.get("name"), input=block.get("input"),
                            result="(searched by Claude)", ok=True)
                    elif kind == "tool_use":
                        results.append(self._call(block))
                stop = res.get("stop_reason")
                if results:
                    self.messages.append({"role": "user", "content": results})
                    continue
                if stop == "pause_turn":
                    continue
                if stop == "max_tokens":
                    self._add(kind="error", text="response cut off (max_tokens)")
                break
            else:
                self._add(kind="error", text=f"stopped after {MAX_STEPS} steps")
        except Exception as err: # pylint: disable=broad-exception-caught
            self._add(kind="error", text=str(err))
            if self.messages and self.messages[-1]["role"] == "user" \
                    and any(b.get("type") == "tool_result" for b in self.messages[-1]["content"]):
                self.messages.append({"role": "assistant", "content": [{"type": "text", "text": "(interrupted)"}]})
        finally:
            if self.messages and self.messages[-1]["role"] == "assistant" \
                    and any(b.get("type") == "tool_use" for b in self.messages[-1]["content"]):
                self.messages.append({"role": "user", "content": [{"type": "tool_result",
                    "tool_use_id": b["id"], "content": "not run (stopped)", "is_error": True}
                    for b in self.messages[-1]["content"] if b.get("type") == "tool_use"]})
                self.messages.append({"role": "assistant", "content": [{"type": "text", "text": "(stopped)"}]})
            with self._lock:
                self.status = "idle"

    def _call(self, block):
        name, args = block.get("name"), block.get("input") or {}
        try:
            out, changed = self.run_tool(name, args)
            ok = True
        except Exception as err: # pylint: disable=broad-exception-caught
            out, changed, ok = f"error: {err}", False, False
        text = out if isinstance(out, str) else json.dumps(out, default=str)
        if changed:
            with self._lock:
                self.edits += 1
        self._add(kind="tool", name=name, input=args, result=_clip(text)[:2000], ok=ok, changed=changed)
        return {"type": "tool_result", "tool_use_id": block["id"], "content": _clip(text), **({} if ok else {"is_error": True})}

    def _edit(self, func):
        editor = self.editor
        with editor.lock:
            before = editor.revision
            out = editor.edit(func)
            return out, editor.revision != before

    def run_tool(self, name:str, args:dict): # pylint: disable=too-many-return-statements,too-many-branches,too-many-locals
        """Run one tool call; returns `(result, changed)`"""
        editor = self.editor
        model = editor.model
        if name == "get_model":
            with editor.lock:
                model = editor.model
                return {"name": model.name, "globals": model.globals,
                    "objects": {c: len(model.table(c)) for c in CLASSES}, "clock": model.clock,
                    "other_objects": len(model.others), "modules": model.modules,
                    "extra_properties": {c: [x["name"] for x in v] for c, v in model.extra.items()},
                    "file": editor.path, "unsaved_changes": editor.dirty,
                    "issues": len(model.validate(editor.path)), "last_run": run_summary(editor.result)}, False
        if name == "get_objects":
            start, count = int(args.get("start") or 0), int(args.get("count") or 200)
            with editor.lock:
                rows = editor.model.table(args["table"])
                return {"table": args["table"], "total": len(rows), "start": start,
                    "objects": [{"name": x["name"], **x["props"]} for x in rows[start:start + count]]}, False
        if name == "set_properties":
            def apply():
                for e in args["edits"]:
                    editor.model.set_value(e["object"], e["property"], e["value"])
                return len(args["edits"])
            n, changed = self._edit(apply)
            return {"ok": True, "values": n}, changed
        if name == "add_objects":
            def add():
                return [editor.model.add_object(args["table"], item.get("values"), item.get("name"))
                    for item in args["objects"]]
            names, changed = self._edit(add)
            return {"ok": True, "objects": names}, changed
        if name == "delete_objects":
            removed, changed = self._edit(lambda: editor.model.delete_objects([str(x) for x in args["names"]],
                bool(args.get("cascade"))))
            return {"ok": True, **removed}, changed
        if name == "set_global":
            _, changed = self._edit(lambda: editor.model.set_global(args["key"], args["value"]))
            return {"ok": True}, changed
        if name == "validate":
            with editor.lock:
                issues = editor.model.validate(editor.path)
            return {"issues": issues} if issues else "no issues found", False
        if name == "run":
            with editor.lock:
                job = editor.start_run(args.get("kind", "run"), args.get("duration"))
            job.wait(RUN_TIMEOUT)
            if not job.done:
                job.stop()
                raise ModelError(f"the run did not end in {RUN_TIMEOUT} s and was stopped")
            for _ in range(50): # the result is kept by the editor's thread
                if getattr(job, "outcome", None):
                    break
                time.sleep(0.05)
            return run_summary(job.result) | {"log": (job.result.get("log") or "")[-6000:]}, False
        if name == "get_result":
            with editor.lock:
                return result_tool(editor.result, args), False
        if name == "get_issues":
            with editor.lock:
                issues = model.validate(editor.path)
                result = editor.result
            return {"model": issues, "last_run": (result.get("messages") or []) if result else None}, False
        if name == "fetch_url" and self.web:
            return _fetch(args["url"]), False
        if name == "list_files" and self.local:
            path = self._local(args.get("path") or ".")
            return [e.name + ("/" if e.is_dir() else "") for e in sorted(os.scandir(path), key=lambda e: e.name)
                if not e.name.startswith(".")][:1000], False
        if name == "read_file" and self.local:
            path = self._local(args["path"])
            with open(path, encoding="utf-8", errors="replace") as fh:
                text = fh.read(READ_LIMIT)
            offset, limit = int(args.get("offset") or 0), int(args.get("limit") or RESULT_LIMIT)
            return {"path": args["path"], "size": len(text), "offset": offset, "text": text[offset:offset + limit]}, False
        raise ModelError(f"tool '{name}' is not available in this session")

    def _local(self, path):
        if not self.local:
            raise ModelError("local files are not enabled in this session")
        full = os.path.realpath(os.path.join(self.root, os.path.expanduser(path)))
        if os.path.commonpath([full, self.root]) != self.root:
            raise ModelError(f"'{path}' is outside the local data folder")
        if not os.path.exists(full):
            raise ModelError(f"'{path}' not found")
        return full

def _fetch(url):
    if not url.lower().startswith(("http://", "https://")):
        raise ModelError("only http and https URLs can be fetched")
    req = urllib.request.Request(url, headers={"User-Agent": "Arras Climate"})
    try:
        with urllib.request.urlopen(req, timeout=60) as res:
            data = res.read(FETCH_LIMIT + 1)
            ctype = res.headers.get("Content-Type", "")
    except urllib.error.HTTPError as err:
        raise ModelError(f"HTTP {err.code} from {url}") from err
    except urllib.error.URLError as err:
        raise ModelError(f"cannot fetch {url}: {err.reason}") from err
    return {"url": url, "content_type": ctype, "truncated": len(data) > FETCH_LIMIT,
        "text": data[:FETCH_LIMIT].decode("utf-8", errors="replace")}

class Sessions:
    """All Agent sessions of one editor

    Arguments
    ---------
    - `editor`: the `climate.editor.server.Editor`
    - `client`: function sending one API request (default `http_client`; tests pass a fake)
    """

    def __init__(self, editor, client=None):
        self.editor = editor
        self.client = client or http_client
        self.items = {}
        self._ids = itertools.count(1)
        self.lock = threading.Lock()

    def available(self) -> bool:
        """Whether sessions can start without a key from the Settings tab"""
        return self.client is not http_client or bool(api_key())

    def default_root(self) -> str:
        """Default local data folder: the model file's folder, else the current folder"""
        return os.path.dirname(self.editor.path) if self.editor.path else os.getcwd()

    def create(self, **options) -> Session:
        """Start a session (`agent`, `api_key`, `api_key_file`, `title`, `model`, `web`, `local`, `root`)

        Exceptions
        ----------
        - `ModelError`: unknown agent, unreadable key file, or no key at all
        """
        agent = options.get("agent") or "claude"
        if agent not in AGENTS:
            raise ModelError(f"unknown agent '{agent}' (available: {', '.join(AGENTS)})")
        key = str(options.get("api_key") or "").strip() or None
        if not key and options.get("api_key_file"):
            key = read_key_file(options["api_key_file"])
        if not key and not self.available():
            raise ModelError("no Anthropic API key (set ANTHROPIC_API_KEY, create ~/.anthropic, "
                "or give a key in the Settings tab)")
        if options.get("local") and not options.get("root"):
            options["root"] = self.default_root()
        with self.lock:
            sid = next(self._ids)
            session = Session(sid, self.editor, self.client, options.get("title", ""),
                options.get("model") or DEFAULT_MODEL, options.get("web"), options.get("local"),
                options.get("root"), key)
            self.items[sid] = session
        return session

    def get(self, sid) -> Session:
        """A session by id"""
        try:
            return self.items[int(sid)]
        except (KeyError, TypeError, ValueError) as err:
            raise ModelError(f"no agent session {sid}") from err

    def delete(self, sid):
        """Stop and forget a session"""
        session = self.get(sid)
        session.stop()
        with self.lock:
            del self.items[session.id]

    def to_dict(self) -> dict:
        """All sessions for the page"""
        with self.lock:
            items = list(self.items.values())
        return {"available": self.available(), "agents": AGENTS, "models": MODELS, "default_model": DEFAULT_MODEL,
            "default_root": self.default_root(), "revision": self.editor.revision,
            "sessions": [s.summary() for s in items]}
