# pylint: disable=line-too-long
"""Editor web server

`create_app()` returns a Flask application that serves the browser page
(`climate/editor/static/`) and a JSON API over one in-memory
`climate.editor.model.ClimateModel`. It follows the server of Arras PyPower
(`pypower.editor.server` in `arras-energy/arras-pypower`): the same
loopback check, session token, and request header, the same undo history,
and the same background runs, Agent sessions, and folder chooser.

API
---

All `POST` requests must send JSON and the header `X-Arras-Editor: 1`;
browsers will not send that header cross-origin without a CORS preflight,
which the server does not grant, so other web pages cannot change the model
or write files. Requests whose `Host` is not a loopback name are refused
unless the app was created with `allow_remote=True`. When the app is
created with a `token`, every request must carry it: as the `token` query
parameter (`http://localhost:8050/?token=...`) or as the cookie the server
sets in exchange for it (`climate_<hash>`, `HttpOnly`, `SameSite=Strict`).
Requests without it get status 403.

Every successful call returns the editor state: `model` (see
`climate.editor.model.ClimateModel.to_dict`), `path`, `format`, `dirty`,
`issues`, `can_undo`, `can_redo`, `result` (the last run, or `null`),
`cascade` (whether the last edit changed other objects), `revision` (a
counter that changes whenever the model changes), and `source` (how the
open model was read, or `null`). Errors return `{"error": message}` with
status 400 (409 for a run asked for while one runs, or a save that needs
confirming, with `confirm` and `retry`).

  - `GET  /api/meta`: `columns`, `classes`, `titles`, `inputs`, `templates`,
    `durations`, `app_name`, `version`, `about`, `instance`, `token`
  - `GET  /api/state`, `GET /api/ping` (`{"instance", "revision"}`)
  - `POST /api/new`: `{}` or `{"template": NAME}`
  - `POST /api/open`: `{"filename", "text"}` (upload), `{"path"}`, or `{"url"}`
  - `POST /api/global`: `{"key", "value"}` (`name`, `message_flags`, `library_path`)
  - `POST /api/cell`: `{"object", "column", "value"}`
  - `POST /api/objects`: `{"table", "values"?, "name"?, "after"?}`; adds `object` to the state
  - `POST /api/objects/duplicate`: `{"names"}`; adds `objects`
  - `POST /api/objects/delete`: `{"names", "cascade"?}`; adds `removed`
  - `POST /api/table/import`: `{"table", "filename", "text"}` (CSV with a
    `name` column: rows naming an object set its values, others add objects);
    adds `imported`
  - `GET  /api/table/export?table=CLASS[&names=a,b]`: CSV of the objects
  - `POST /api/undo`, `POST /api/redo`
  - `POST /api/run`: `{"kind": "init"|"run", "duration": NAME}` starts a run
    in the background (`climate.editor.runjob`); `GET /api/run/progress`;
    `POST /api/run/stop`
  - `POST /api/save`: `{"path"?, "force"?, "keep"?}`
  - `POST /api/folders`: `{"path"?}` lists a folder; `POST /api/folder`:
    `{"path"}` moves the file path there without writing
  - `GET  /api/export?format=glm`: the GLM text of the module's objects
  - `GET  /api/claude`, `POST /api/claude/new|send|stop|delete`: Agent sessions
    (`climate.editor.claude`)
  - `POST /api/exit`: stop the server
"""

import os
import io
import re
import csv
import hmac
import signal
import secrets
import hashlib
import logging
import threading
import urllib.parse
import urllib.request
import urllib.error
from html import escape as html_escape

from flask import Flask, Response, jsonify, redirect, request, send_from_directory

from climate.editor import _branding as branding
from climate.editor.model import (ClimateModel, ModelError, CLASSES, COLUMNS, CLASS_TITLES, INPUTS, TEMPLATES,
    FORMATS, has_macros)
from climate.editor.runjob import RunJob, RunBusy, DURATIONS
from climate.editor.claude import Sessions

_logger = logging.getLogger(__file__)

STATIC = os.path.join(os.path.dirname(os.path.abspath(__file__)), "static")
"""Folder of the page"""

HISTORY = 200
"""Undo steps kept"""

DOWNLOAD_LIMIT = 50000000
"""Largest model `POST /api/open` downloads from a URL, in bytes"""

_LOOPBACK = {"localhost", "127.0.0.1", "::1", "[::1]"}

def app_page(html:str) -> str:
    """Put the editor name (`climate.editor._branding`) into the page `html`"""
    name = branding.APP_NAME
    mark = branding.APP_MARK if branding.APP_MARK and name.startswith(branding.APP_MARK) else ""
    brand = (f'<span class="mark">{html_escape(mark)}</span>' if mark else "") + html_escape(name[len(mark):])
    return html.replace("{{APP_BRAND}}", brand).replace("{{APP_NAME}}", html_escape(name))

def about() -> dict:
    """Metadata shown by the About dialog: `name`, `version`, `summary`,
    `copyright`, `license`, `repository`, `documentation`, `issues`,
    `license_url`, `funding`"""
    from climate.editor import __version__ # pylint: disable=import-outside-toplevel
    repository = "https://github.com/arras-energy/arras-climate"
    return {"name": branding.APP_NAME, "version": __version__,
        "summary": "The model editor of the Arras Energy climate module. Its page follows Arras PyPower, "
            "the editor of the pypower module (https://github.com/arras-energy/arras-pypower).",
        "copyright": ["Copyright (c) 2026 Arras"], "license": "MIT License",
        "repository": repository,
        "documentation": "https://arras-energy.github.io/arras-climate/climate/editor.html",
        "issues": repository + "/issues", "license_url": repository + "/blob/main/LICENSE",
        "funding": None}

def _shutdown():
    if signal.getsignal(signal.SIGINT) in (signal.SIG_IGN, None):
        os._exit(0) # pylint: disable=protected-access
    signal.raise_signal(signal.SIGINT)

def github_raw_url(url:str) -> str:
    """Change a GitHub file page URL to the URL of the raw file

    >>> github_raw_url("https://github.com/o/r/blob/main/models/site.glm")
    'https://raw.githubusercontent.com/o/r/main/models/site.glm'
    """
    parts = urllib.parse.urlsplit(url)
    if parts.netloc.lower() in ("github.com", "www.github.com"):
        path = parts.path.split("/")
        if len(path) > 5 and path[3] in ("blob", "raw"):
            return "https://raw.githubusercontent.com/" + "/".join(path[1:3] + path[4:])
    return url

def download_model(url:str) -> ClimateModel:
    """Download a `.glm` or `.json` model from an `http(s)` URL and read it

    Exceptions
    ----------
    - `ModelError`: other scheme or extension, a network error, a web page,
      a file larger than `DOWNLOAD_LIMIT`, or a model that cannot be read
    """
    url = github_raw_url(url.strip())
    parts = urllib.parse.urlsplit(url)
    if parts.scheme.lower() not in ("http", "https") or not parts.netloc:
        raise ModelError("only http and https URLs can be opened")
    name = os.path.basename(urllib.parse.unquote(parts.path))
    if os.path.splitext(name)[1].lower() not in FORMATS:
        raise ModelError(f"'{url}' does not name a .glm or .json model")
    req = urllib.request.Request(url, headers={"User-Agent": branding.APP_NAME})
    try:
        with urllib.request.urlopen(req, timeout=60) as res:
            data = res.read(DOWNLOAD_LIMIT + 1)
            ctype = res.headers.get("Content-Type", "")
    except urllib.error.HTTPError as err:
        raise ModelError(f"HTTP {err.code} from {url}") from err
    except (urllib.error.URLError, OSError) as err:
        raise ModelError(f"cannot download {url}: {getattr(err, 'reason', err)}") from err
    if ctype.split(";")[0].strip().lower() in ("text/html", "application/xhtml+xml"):
        raise ModelError(f"'{url}' is a web page, not a model (use the link to the raw file)")
    if len(data) > DOWNLOAD_LIMIT:
        raise ModelError(f"'{url}' is larger than {DOWNLOAD_LIMIT} bytes")
    model = ClimateModel.load(name, data.decode("utf-8", errors="replace"))
    model.source["file"] = url
    return model

def list_folder(path:str) -> dict:
    """List a folder on the server machine for the folder chooser: `path`,
    `parent`, `folders`, and `files` (the `.glm` and `.json` files)

    Exceptions
    ----------
    - `ModelError`: not a folder, or it cannot be read
    """
    path = os.path.abspath(os.path.expanduser(path))
    if not os.path.isdir(path):
        raise ModelError(f"'{path}' is not a folder")
    try:
        entries = list(os.scandir(path))
    except OSError as err:
        raise ModelError(f"cannot read '{path}': {err.strerror or err}") from err
    def is_dir(entry):
        try:
            return entry.is_dir()
        except OSError:
            return False
    folders = sorted((e.name for e in entries if is_dir(e) and not e.name.startswith(".")), key=str.lower)
    files = sorted((e.name for e in entries if not is_dir(e) and os.path.splitext(e.name)[1].lower() in FORMATS),
        key=str.lower)
    parent = os.path.dirname(path)
    return {"path": path, "parent": parent if parent != path else None, "folders": folders, "files": files}

def table_csv(model:ClimateModel, cls:str, names:list[str]|None=None) -> str:
    """CSV of the objects of class `cls` (or of `names`): `name` and the properties any of them sets"""
    objs = [x for x in model.table(cls) if names is None or x["name"] in names]
    keys = list(dict.fromkeys(k for x in objs for k in x["props"]))
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\n")
    writer.writerow(["name"] + keys)
    for obj in objs:
        writer.writerow([obj["name"]] + [obj["props"].get(k, "") for k in keys])
    return out.getvalue()

def import_csv(model:ClimateModel, cls:str, text:str) -> dict:
    """Read CSV rows into the objects of class `cls`: a row whose `name` is an
    object of the class sets its values (blank cells are left unchanged),
    others add objects; returns `added` and `updated`

    Exceptions
    ----------
    - `ModelError`: no `name` column, an unknown property, a value not valid,
      or a name used by an object of another class
    """
    rows = list(csv.DictReader(io.StringIO(text)))
    if not rows or "name" not in rows[0]:
        raise ModelError("the CSV file needs a header row with a name column")
    added = updated = 0
    for row in rows:
        name = (row.pop("name") or "").strip()
        values = {k.strip(): v for k, v in row.items() if k and v not in (None, "")}
        mine = {x["name"] for x in model.table(cls)}
        if name and name in mine:
            for key, value in values.items():
                model.set_value(name, key, value)
            updated += 1
        else:
            model.add_object(cls, values, name or None)
            added += 1
    return {"added": added, "updated": updated}

class Editor: # pylint: disable=too-many-instance-attributes
    """In-memory editing session: the model, its file, the undo history, and the last run

    Arguments
    ---------
    - `model`: initial model (default: empty)
    - `path`: file the model was read from
    """

    def __init__(self, model:ClimateModel|None=None, path:str|None=None):
        self.model = model or ClimateModel()
        self.path = path
        self.dirty = False
        self.result = None
        """Last run result (cleared by any edit)"""
        self.undo_stack: list[str] = []
        self.redo_stack: list[str] = []
        self.revision = 0
        """Counter incremented whenever the model changes"""
        self.lock = threading.RLock()
        self.job: RunJob|None = None
        """The running or last run"""

    def edit(self, func):
        """Run `func()` as one undoable edit; roll back if it raises"""
        snap = self.model.snapshot()
        try:
            out = func()
        except Exception:
            self.model.restore(snap)
            raise
        if self.model.snapshot() != snap:
            self.undo_stack.append(snap)
            del self.undo_stack[:-HISTORY]
            self.redo_stack.clear()
            self.dirty, self.result = True, None
            self.revision += 1
        return out

    def replace(self, model:ClimateModel, path:str|None):
        """Open a different model (clears the history and the result)"""
        self.model, self.path = model, path
        self.dirty, self.result = False, None
        self.undo_stack.clear()
        self.redo_stack.clear()
        self.revision += 1

    def undo(self):
        """Undo the last edit"""
        if not self.undo_stack:
            raise ModelError("nothing to undo")
        self.redo_stack.append(self.model.snapshot())
        self.model.restore(self.undo_stack.pop())
        self.dirty, self.result = True, None
        self.revision += 1

    def redo(self):
        """Redo the last undone edit"""
        if not self.redo_stack:
            raise ModelError("nothing to redo")
        self.undo_stack.append(self.model.snapshot())
        self.model.restore(self.redo_stack.pop())
        self.dirty, self.result = True, None
        self.revision += 1

    def source_file(self) -> str|None:
        """The model file whose other content saves and runs keep (the open file, if it exists)"""
        return self.path if self.path and os.path.isfile(self.path) \
            and os.path.splitext(self.path)[1].lower() in FORMATS else None

    def start_run(self, kind:str, duration:str|None) -> RunJob:
        """Start a run of the model as it is now (the lock held)

        Exceptions
        ----------
        - `RunBusy`: a run is running
        - `ModelError`: unknown duration
        """
        if self.job is not None and not self.job.done:
            raise RunBusy("a run is already running: wait for it or stop it")
        if duration not in (None, "") and duration not in DURATIONS:
            raise ModelError(f"unknown run length '{duration}' (choose from {', '.join(DURATIONS)})")
        job = RunJob(self.model.dumps(), self.source_file(), self.model.folder(self.path), kind,
            DURATIONS.get(duration) if duration else None)
        job.revision = self.revision
        self.job = job.start()
        def keep():
            job.wait()
            with self.lock:
                if self.revision == job.revision:
                    self.result = job.result
                    job.outcome = "result"
                else:
                    job.outcome = "discarded"
        threading.Thread(target=keep, name="climate-run-result", daemon=True).start()
        return job

    def state(self, cascade:bool=False) -> dict:
        """The editor state sent to the page"""
        fmt = FORMATS.get(os.path.splitext(self.path)[1].lower()) if self.path else None
        return {"model": self.model.to_dict(), "path": self.path, "format": fmt, "dirty": self.dirty,
            "issues": self.model.validate(self.path), "can_undo": bool(self.undo_stack),
            "can_redo": bool(self.redo_stack), "result": self.result, "cascade": cascade,
            "revision": self.revision, "source": self.model.source}

def token_cookie(token:str) -> str:
    """Name of the session cookie for `token`: `climate_` and 12 hex digits of its SHA-256"""
    return "climate_" + hashlib.sha256(token.encode()).hexdigest()[:12]

def create_app(model:ClimateModel|None=None, path:str|None=None, allow_remote:bool=False, # pylint: disable=too-many-arguments,too-many-positional-arguments
        shutdown=None, claude_client=None, token:str|None=None) -> Flask:
    """Create the editor application

    Arguments
    ---------
    - `model`: model to edit (default: empty)
    - `path`: file `model` was read from; *Save* writes back to it
    - `allow_remote`: accept requests whose `Host` is not a loopback name
    - `shutdown`: function `POST /api/exit` calls to stop the server
    - `claude_client`: Messages API client for the Agent sessions (tests pass a fake)
    - `token`: session token every request must carry (`None` accepts requests without one)

    Returns
    -------
    - `Flask`: the application; `app.config["EDITOR"]` is the `Editor`
    """
    # pylint: disable=too-many-locals,too-many-statements
    app = Flask(__name__, static_folder=None)
    editor = Editor(model, path)
    app.config["EDITOR"] = editor
    claude = Sessions(editor, claude_client)
    app.config["CLAUDE"] = claude
    app.config["SHUTDOWN"] = shutdown or _shutdown
    instance = secrets.token_hex(8)
    cookie = token_cookie(token) if token is not None else None

    def _set_token(res):
        res.set_cookie(cookie, token, httponly=True, samesite="Strict", path="/")
        return res

    @app.before_request
    def _guard():
        hostport = request.host or ""
        host = hostport.split("]")[0] + "]" if hostport.startswith("[") else hostport.rsplit(":", 1)[0]
        if not allow_remote and host not in _LOOPBACK:
            return jsonify(error="remote access is disabled"), 403
        if token is not None:
            given = request.args.get("token")
            if given is not None and hmac.compare_digest(given.encode(), token.encode()):
                if request.method == "GET" and not request.path.startswith("/api/"):
                    query = urllib.parse.urlencode([(k, v) for k, v in request.args.items(multi=True) if k != "token"])
                    return _set_token(redirect(request.path + ("?" + query if query else ""), code=303))
            elif not hmac.compare_digest(request.cookies.get(cookie, "").encode(), token.encode()):
                message = "missing or invalid session token: open the URL that the editor printed"
                if request.path.startswith("/api/"):
                    return jsonify(error=message), 403
                return Response(message + "\n", status=403, mimetype="text/plain")
        if request.method == "POST":
            if request.headers.get("X-Arras-Editor") != "1" or not request.is_json:
                return jsonify(error="missing X-Arras-Editor header or JSON body"), 403
        return None

    @app.after_request
    def _remember_token(res):
        if token is not None and not any(c.startswith(cookie + "=") for c in res.headers.getlist("Set-Cookie")) \
                and hmac.compare_digest(request.args.get("token", "").encode(), token.encode()):
            _set_token(res)
        return res

    @app.errorhandler(ModelError)
    def _model_error(err):
        return jsonify(error=str(err)), 400

    @app.errorhandler(RunBusy)
    def _run_busy(err):
        return jsonify(error=str(err)), 409

    @app.errorhandler(KeyError)
    def _key_error(err):
        return jsonify(error=f"missing field {err}"), 400

    def body():
        return request.get_json(silent=True) or {}

    def no_cache(res):
        res.headers["Cache-Control"] = "no-cache"
        return res

    @app.get("/")
    def index():
        res = no_cache(send_from_directory(STATIC, "index.html"))
        res.direct_passthrough = False
        res.set_data(app_page(res.get_data(as_text=True)))
        return res

    @app.get("/static/<path:name>")
    def static_file(name):
        return no_cache(send_from_directory(STATIC, name))

    @app.get("/api/meta")
    def meta():
        from climate.editor import __version__ # pylint: disable=import-outside-toplevel
        return jsonify(columns=COLUMNS, classes=list(CLASSES), titles=CLASS_TITLES, inputs=INPUTS,
            templates=TEMPLATES, durations=list(DURATIONS), app_name=branding.APP_NAME, version=__version__,
            about=about(), instance=instance, token=token)

    @app.get("/api/ping")
    def ping():
        return jsonify(instance=instance, revision=editor.revision)

    @app.get("/api/state")
    def state():
        with editor.lock:
            return jsonify(editor.state())

    @app.post("/api/new")
    def new():
        data = body()
        with editor.lock:
            name = data.get("template")
            editor.replace(ClimateModel.template(name) if name else ClimateModel(), None)
            return jsonify(editor.state())

    @app.post("/api/open")
    def open_model():
        data = body()
        if "url" in data and "text" not in data:
            model = download_model(data["url"])
            with editor.lock:
                editor.replace(model, None)
                return jsonify(editor.state())
        if "text" in data:
            model = ClimateModel.load(str(data["filename"]), data["text"])
            with editor.lock:
                editor.replace(model, None)
                return jsonify(editor.state())
        path = os.path.abspath(os.path.expanduser(data["path"]))
        if not os.path.isfile(path):
            raise ModelError(f"'{path}' not found")
        model = ClimateModel.load(path)
        with editor.lock:
            editor.replace(model, path)
            return jsonify(editor.state())

    @app.post("/api/global")
    def set_global():
        data = body()
        with editor.lock:
            editor.edit(lambda: editor.model.set_global(data["key"], data["value"]))
            return jsonify(editor.state())

    @app.post("/api/cell")
    def set_cell():
        data = body()
        with editor.lock:
            cascade = editor.edit(lambda: editor.model.set_value(data["object"], data["column"], data["value"]))
            return jsonify(editor.state(cascade))

    @app.post("/api/objects")
    def add_object():
        data = body()
        with editor.lock:
            name = editor.edit(lambda: editor.model.add_object(data["table"], data.get("values"),
                data.get("name"), data.get("after")))
            return jsonify(editor.state(True) | {"object": name})

    @app.post("/api/objects/duplicate")
    def duplicate():
        data = body()
        with editor.lock:
            names = editor.edit(lambda: editor.model.duplicate([str(x) for x in data["names"]]))
            return jsonify(editor.state(True) | {"objects": names})

    @app.post("/api/objects/delete")
    def delete_objects():
        data = body()
        with editor.lock:
            removed = editor.edit(lambda: editor.model.delete_objects([str(x) for x in data["names"]],
                bool(data.get("cascade"))))
            return jsonify(editor.state(True) | {"removed": removed})

    @app.post("/api/table/import")
    def import_table():
        data = body()
        with editor.lock:
            report = editor.edit(lambda: import_csv(editor.model, data["table"], str(data["text"])))
            return jsonify(editor.state(True) | {"imported": report})

    @app.get("/api/table/export")
    def export_table():
        cls = request.args.get("table", "")
        names = [x for x in request.args.get("names", "").split(",") if x] or None
        with editor.lock:
            if cls not in CLASSES:
                raise ModelError(f"unknown class '{cls}'")
            text = table_csv(editor.model, cls, names)
            name = f"{editor.model.name or 'untitled'}_{cls}.csv"
        return Response(text, mimetype="text/csv", headers={"Content-Disposition": f'attachment; filename="{name}"'})

    @app.post("/api/undo")
    def undo():
        with editor.lock:
            editor.undo()
            return jsonify(editor.state(True))

    @app.post("/api/redo")
    def redo():
        with editor.lock:
            editor.redo()
            return jsonify(editor.state(True))

    @app.post("/api/run")
    def run():
        data = body()
        with editor.lock:
            job = editor.start_run(data.get("kind", "run"), data.get("duration"))
            return jsonify(editor.state() | {"running": True, "run_revision": job.revision})

    @app.get("/api/run/progress")
    def run_progress():
        job = editor.job
        if job is None:
            return jsonify(running=False)
        status = job.status()
        status["outcome"] = getattr(job, "outcome", None)
        if job.done and status["outcome"] is None: # the result is being kept
            status["running"] = True
        if job.result and job.result.get("error") and not job.result.get("stopped"):
            status["error"] = job.result["error"]
        return jsonify(status)

    @app.post("/api/run/stop")
    def run_stop():
        job = editor.job
        if job is None or job.done:
            return jsonify(running=False, stopping=False)
        return jsonify(running=True, stopping=job.stop())

    @app.post("/api/save")
    def save():
        data = body()
        with editor.lock:
            path = data.get("path") or editor.path
            if not path:
                raise ModelError("no file name: use Save as or Download")
            path = os.path.abspath(os.path.expanduser(path))
            source = editor.source_file()
            keep = data.get("keep", True)
            if keep and source and has_macros(source) and not data.get("force"):
                return jsonify(error="saving keeps the content this editor does not edit, but rewrites the file "
                    "with arras.model, which expands its macros (#include, #define, ...) and drops its comments",
                    confirm=True, retry={"force": True}), 409
            try:
                notes = editor.model.save(path, source, keep)
            except ModelError as err:
                if not keep or not source:
                    raise
                return jsonify(error=f"the content this editor does not edit cannot be kept ({err}); "
                    "saving drops it", confirm=True, retry={"keep": False, "force": True}), 409
            editor.path, editor.dirty = path, False
            if not keep:
                editor.model.others = []
            return jsonify(editor.state() | {"messages": notes})

    @app.post("/api/folders")
    def folders():
        data = body()
        with editor.lock:
            default = os.path.dirname(editor.path) if editor.path else os.getcwd()
        return jsonify(list_folder(data.get("path") or default))

    @app.post("/api/folder")
    def folder():
        data = body()
        path = os.path.abspath(os.path.expanduser(data["path"]))
        if not os.path.isdir(path):
            raise ModelError(f"'{path}' is not a folder")
        with editor.lock:
            name = os.path.basename(editor.path) if editor.path else f"{editor.model.name or 'untitled'}.glm"
            new = os.path.join(path, name)
            if new != editor.path:
                editor.path, editor.dirty = new, True
            return jsonify(editor.state())

    @app.get("/api/export")
    def export():
        with editor.lock:
            text = editor.model.dumps(request.args.get("format", "glm"))
            name = re.sub(r"[^\w.-]+", "_", editor.model.name or "untitled")
        return Response(text, mimetype="text/plain", headers={"Content-Disposition": f'attachment; filename="{name}.glm"'})

    def claude_state():
        with editor.lock:
            out = editor.state()
        out["claude"] = claude.to_dict()
        return jsonify(out)

    @app.get("/api/claude")
    def claude_list():
        return jsonify(claude=claude.to_dict())

    @app.post("/api/claude/new")
    def claude_new():
        data = body()
        claude.create(title=str(data.get("title") or ""), model=data.get("model"),
            web=bool(data.get("web")), local=bool(data.get("local")), root=data.get("root") or None,
            agent=data.get("agent") or None, api_key=data.get("api_key") or None,
            api_key_file=data.get("api_key_file") or None)
        return claude_state()

    @app.post("/api/claude/send")
    def claude_send():
        data = body()
        claude.get(data["id"]).send(str(data.get("text", "")))
        return claude_state()

    @app.post("/api/claude/stop")
    def claude_stop():
        claude.get(body()["id"]).stop()
        return claude_state()

    @app.post("/api/claude/delete")
    def claude_delete():
        claude.delete(body()["id"])
        return claude_state()

    @app.post("/api/exit")
    def exit_server():
        _logger.info("exit requested by the editor")
        threading.Timer(0.2, app.config["SHUTDOWN"]).start()
        return jsonify(exit=True)

    return app
