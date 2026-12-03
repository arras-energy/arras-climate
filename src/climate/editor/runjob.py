# pylint: disable=line-too-long
"""Runs of the model from the editor

A `RunJob` runs the model in a separate process (`python -m
climate.editor._run`) with `arras.runner.Runner`, reports its progress, and
can be stopped at any point (the process is ended; the model is not
changed). *Initialize* (`kind` `init`) loads the weather files and
initializes the objects (`Runner -I`); *Run* (`kind` `run`) also runs the
time series, from `starttime` to `stoptime` or for a chosen duration
(`DURATIONS`).

The result (`RunJob.result`) is a `dict`:

  - `kind`, `success`, `returncode` (`arras.exitcodes`), `error` (text when
    the model could not be read or run), `stopped`
  - `start`, `stop` (the clock of the run), `steps` (committed time steps),
    `elapsed` (seconds)
  - `objects`: the values of each climate, weather, and csv_reader object
    at the end, as `{name: {"class", "values"}}`
  - `series`: the values of the climate objects' weather properties at each
    step (`climate.editor._run.SERIES`), as `{name: {"times", "columns"}}`;
    a run longer than `SAMPLES` steps keeps every n-th step
  - `log`: the run's output, error, and warning lines
  - `messages`: its error and warning lines, as `{"level", "message"}`
"""

import os
import sys
import json
import time
import threading
import subprocess

DURATIONS = {"clock": None, "day": 86400, "week": 7*86400, "month": 31*86400, "year": 365*86400}
"""Run lengths offered by *Run ▾*, in seconds from `starttime` (`clock`: the model's `stoptime`)"""

SAMPLES = 5000
"""Most steps of the time series kept per object"""

class RunBusy(Exception):
    """A run was asked for while another runs"""

class RunJob: # pylint: disable=too-many-instance-attributes
    """One run of the model

    Arguments
    ---------
    - `text`: the editor's GLM (`ClimateModel.dumps()`)
    - `source`: model file whose other content is kept, or `None`
    - `cwd`: folder the run starts in
    - `kind`: `init` or `run`
    - `duration`: seconds from `starttime` (`None`: the model's `stoptime`)
    """

    def __init__(self, text:str, source:str|None, cwd:str, kind:str="run", duration:int|None=None):
        if kind not in ("init", "run"):
            raise ValueError(f"unknown run kind '{kind}'")
        self.kind = kind
        self.request = {"text": text, "source": source, "cwd": cwd, "kind": kind,
            "duration": duration, "samples": SAMPLES}
        self.progress: dict = {}
        """Last progress report: `percent`, `clock`, `steps`"""
        self.result: dict|None = None
        """The result, once the run ends"""
        self.done = False
        """Whether the run ended"""
        self.stopping = False
        """Whether `stop()` was called"""
        self.started = time.time()
        self._proc: subprocess.Popen|None = None
        self._thread = threading.Thread(target=self._run, name="climate-run", daemon=True)

    def start(self) -> "RunJob":
        """Start the run in the background"""
        self._thread.start()
        return self

    def wait(self, timeout:float|None=None) -> dict|None:
        """Wait for the run to end and return the result"""
        self._thread.join(timeout)
        return self.result

    def _run(self):
        from arras.model import Model # pylint: disable=import-outside-toplevel
        env = dict(os.environ)
        if Model.module_installer is None:
            env["ARRAS_MODULE_INSTALL"] = "0"
        result = None
        try:
            self._proc = subprocess.Popen([sys.executable, "-m", "climate.editor._run"], # pylint: disable=consider-using-with
                stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                cwd=self.request["cwd"], env=env)
            self._proc.stdin.write(json.dumps(self.request))
            self._proc.stdin.close()
            for line in self._proc.stdout:
                try:
                    item = json.loads(line)
                except ValueError:
                    continue
                if "progress" in item:
                    self.progress = item["progress"]
                elif "result" in item:
                    result = item["result"]
            err = self._proc.stderr.read()
            self._proc.wait()
            if result is None:
                lines = err.strip().splitlines()
                result = {"kind": self.kind, "success": False, "error": "the run stopped" if self.stopping
                    else f"the run failed: {lines[-1] if lines else self._proc.returncode}",
                    "stopped": self.stopping, "objects": {}, "series": {}, "log": err, "messages": [],
                    "steps": self.progress.get("steps", 0), "start": None, "stop": None,
                    "returncode": self._proc.returncode, "elapsed": round(time.time() - self.started, 3)}
        except OSError as err:
            result = {"kind": self.kind, "success": False, "error": f"the run cannot start: {err}",
                "stopped": False, "objects": {}, "series": {}, "log": "", "messages": [], "steps": 0,
                "start": None, "stop": None, "returncode": None, "elapsed": 0.0}
        self.result = result
        self.done = True

    def stop(self) -> bool:
        """End the run's process; returns whether it was running"""
        if self.done or self._proc is None:
            return False
        self.stopping = True
        self._proc.terminate()
        return True

    def status(self) -> dict:
        """`running`, `kind`, `stopping`, `percent`, `clock`, `steps`, `elapsed`, `text`"""
        pct = self.progress.get("percent")
        clock = self.progress.get("clock")
        text = ("stopping" if self.stopping else
            ", ".join(x for x in [f"{pct:.0f}%" if pct is not None else "",
                str(clock) if clock else "", f"{self.progress.get('steps', 0)} steps" if self.kind == "run" else ""] if x))
        return {"running": not self.done, "kind": self.kind, "stopping": self.stopping, "percent": pct,
            "clock": clock, "steps": self.progress.get("steps", 0),
            "elapsed": round(time.time() - self.started, 1), "text": text, "stoppable": True}
