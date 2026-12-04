"""Tests of the `arras --edit` entry point (`climate.editor.EDITOR`) and the command line"""

import sys
import subprocess

from arras.editor import get_editor, editors_for, Editor

from climate.editor import EDITOR, ClimateEditor
from climate.editor.cli import main
from climate.editor.model import ClimateModel

def test_entry_point(dst):
    """The `arras.editors` entry point `climate` is the climate editor, and opens the module's models"""
    editor = get_editor("climate")
    assert isinstance(editor, ClimateEditor) and isinstance(editor, Editor)
    assert editor.to_dict() == {"module": "climate", "title": "Arras Climate", "formats": ["glm", "json"],
        "templates": ["tmy", "csv"], "embeds": False, "new_formats": ["glm", "json"]}
    assert any(isinstance(x, ClimateEditor) for x in editors_for(dst))

def test_command():
    """The command `arras --edit` runs"""
    assert EDITOR.command("/m/site.glm", "127.0.0.1", 8123, "tok") == [sys.executable, "-m", "climate.editor",
        "serve", "/m/site.glm", "--no-browser", "--host", "127.0.0.1", "-p", "8123", "--token=tok"]

def test_command_token_dash(tmp_path, capsys):
    """A token that starts with '-' is parsed as the token (secrets.token_urlsafe() makes one
    about once in 64); `check` in place of `serve` starts no server"""
    from climate.editor import cli # pylint: disable=import-outside-toplevel
    args = EDITOR.command(str(tmp_path / "none.glm"), "127.0.0.1", 8123, "-abc_DEF")[3:]
    assert args[0] == "serve" and args[-1] == "--token=-abc_DEF"
    cli.main(["check"] + args[1:]) # argparse exits (SystemExit 2) when it reads the token as an option
    assert "expected one argument" not in capsys.readouterr().err

def test_light_import():
    """Loading the entry point does not import the server (arras decision 16.6)"""
    code = "import sys, climate.editor; print('climate.editor.server' in sys.modules, 'flask' in sys.modules)"
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True).stdout.split()
    assert out == ["False", "False"]

def test_new_model(folder):
    """New models, empty or from a template, in GLM and JSON"""
    EDITOR.new_model(str(folder / "a.glm"))
    EDITOR.new_model(str(folder / "b.json"), "csv")
    assert ClimateModel.load(str(folder / "a.glm")).objects == []
    assert [x["name"] for x in ClimateModel.load(str(folder / "b.json")).objects] == ["reader", "weather_site"]

def test_cli(dst, folder, capsys):
    """`check` and `new`"""
    assert main(["check", dst]) == 0
    assert capsys.readouterr().out.strip().endswith("no issues found")
    bad = str(folder / "bad.glm")
    with open(bad, "w", encoding="utf-8") as fh:
        fh.write("module climate;\nobject climate { name c; tmyfile w.csv; }\n")
    assert main(["check", bad]) == 1
    assert "ERROR [c.reader]" in capsys.readouterr().out
    assert main(["new", str(folder / "n.glm"), "-t", "tmy"]) == 0
    assert main(["check"]) == 1 and "check needs one FILE" in capsys.readouterr().err
