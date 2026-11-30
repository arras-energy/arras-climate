# pylint: disable=line-too-long
"""Command line interface

See `climate.editor` for the command syntax.

Examples
--------

    python -m climate.editor serve site.glm
    python -m climate.editor check site.glm
    python -m climate.editor new site.glm --template tmy
    python -m climate.editor --version

`check` prints the problems the Issues tab lists (`site.glm: no issues
found` when there are none) and exits with 1 when there is an error;
`serve` prints the editor URL with its session token and opens it in a
browser.
"""

import os
import sys
import secrets
import argparse
import logging
import threading
import warnings
import webbrowser

_logger = logging.getLogger(__file__)

def _version() -> str:
    from climate.editor import __version__ # pylint: disable=import-outside-toplevel
    return __version__

def main(argv:list[str]|None=None) -> int: # pylint: disable=too-many-branches,too-many-statements,too-many-return-statements,too-many-locals
    """Command line entry point

    Arguments
    ---------
    - `argv`: command line arguments (default `sys.argv[1:]`)

    Returns
    -------
    - `int`: exit code (0 on success, 1 on an error or a model with errors)
    """
    from climate.editor.model import TEMPLATES # pylint: disable=import-outside-toplevel
    parser = argparse.ArgumentParser(prog="python -m climate.editor",
        description="Browser editor of the climate objects of Arras Energy models",
        epilog="See https://arras-energy.github.io/arras-climate/climate/editor.html for the documentation.")
    parser.add_argument("command", choices=["serve", "check", "new"])
    parser.add_argument("files", nargs="*", help="model file (.glm or .json)")
    parser.add_argument("-t", "--template", choices=list(TEMPLATES), help="template of a new model (new)")
    parser.add_argument("-p", "--port", type=int, default=8050, help="server port (default 8050)")
    parser.add_argument("--host", default="127.0.0.1", help="interface to listen on (default 127.0.0.1)")
    parser.add_argument("--no-browser", action="store_true", help="do not open a browser")
    parser.add_argument("--token", help="session token the editor URL must carry (default: a new random token)")
    parser.add_argument("-d", "--debug", action="store_true", help="enable debug logging and traceback on exceptions")
    parser.add_argument("-v", "--verbose", action="store_true", help="enable INFO messages (files and server requests)")
    parser.add_argument("-w", "--warning", action="store_true", help="enable warning messages from python")
    parser.add_argument("--version", action="version", version=f"Arras Climate {_version()}",
        help="show the Arras Climate version and exit")
    args = parser.parse_intermixed_args(argv)

    logging.basicConfig()
    logging.getLogger().setLevel(logging.DEBUG if args.debug else logging.INFO if args.verbose else logging.WARNING)
    logging.getLogger("werkzeug").setLevel(logging.INFO if args.verbose else logging.WARNING)
    if not args.warning:
        warnings.simplefilter("ignore")

    try:
        from climate.editor.model import ClimateModel # pylint: disable=import-outside-toplevel
        if args.command == "check":
            if len(args.files) != 1:
                raise ValueError("check needs one FILE")
            issues = ClimateModel.load(args.files[0]).validate(args.files[0])
            for issue in issues:
                where = (issue["object"] or "model") + (f".{issue['column']}" if issue["column"] else "")
                print(f"{issue['level'].upper()} [{where}]: {issue['message']}")
            if not issues:
                print(f"{args.files[0]}: no issues found")
            return 1 if any(x["level"] == "error" for x in issues) else 0
        if args.command == "new":
            if len(args.files) != 1:
                raise ValueError("new needs one FILE")
            name = os.path.splitext(os.path.basename(args.files[0]))[0]
            model = ClimateModel.template(args.template, name) if args.template else ClimateModel(name)
            model.save(args.files[0], keep=args.files[0].lower().endswith(".json"))
            return 0
        from climate.editor.server import create_app # pylint: disable=import-outside-toplevel
        from werkzeug.serving import make_server # pylint: disable=import-outside-toplevel
        if len(args.files) > 1:
            raise ValueError("serve takes at most one FILE")
        model, path = None, None
        if args.files:
            path = os.path.abspath(args.files[0])
            if os.path.exists(path):
                model = ClimateModel.load(path)
            else:
                model = ClimateModel(os.path.splitext(os.path.basename(path))[0])
        token = args.token if args.token is not None else secrets.token_urlsafe(16)
        if not token or not token.isascii() or not all(c.isalnum() or c in "-_." for c in token):
            raise ValueError("--token must be letters, digits, '-', '_' or '.'")
        server = None
        app = create_app(model, path, allow_remote=args.host not in ("127.0.0.1", "localhost", "::1"),
            shutdown=lambda: server.shutdown(), token=token)
        server = make_server(args.host, args.port, app, threaded=True)
        url = f"http://{'localhost' if args.host in ('127.0.0.1', '0.0.0.0') else args.host}:{args.port}/?token={token}"
        print("")
        print("Arras Climate: edit the climate objects of a model in your browser")
        print("")
        print(f"    File... {path or 'new model'}")
        print(f"    URL.... {url}")
        print("")
        print("    Ctrl-C to stop server", flush=True)
        if not args.no_browser:
            threading.Timer(1.0, lambda: webbrowser.open(url)).start()
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
        finally:
            server.server_close()
        return 0
    except Exception as err: # pylint: disable=broad-exception-caught
        if args.debug:
            raise
        print(f"ERROR [Arras Climate]: {err}", file=sys.stderr)
        return 1

if __name__ == "__main__":
    sys.exit(main())
