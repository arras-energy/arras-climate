# pylint: disable=line-too-long
# (the case tables and GLM text are kept one item per line)
"""Compare `climate` with the values that gridlabd wrote

Syntax
------

    python3 src/climate/_validate/validate_reference.py [CASE ...]

Description
-----------

Runs each reference case of `../_test/data/reference/` (written by
gridlabd master 076e78a with `make_reference.py`) with the installed
`climate` package and compares every recorded value. For each case it
prints the number of values compared, the largest absolute and relative
error and the property where it occurs, the root mean square relative
error, and the number of values outside the 6 significant digits that
gridlabd's recorders write (`|error| > 1e-9 + 1e-5*|reference|`, as
`../_test/conftest.py` `mismatches()` uses). The exit code is the number
of cases with values outside that tolerance.

With `CASE` names, only those cases run. The cases are those of
`../_test/test_climate_reference.py`; keep both lists the same.

Caveats
-------

- CSV `humidity` and `wind_speed` references are converted from % and
  mph to pu and m/s before the comparison, because the package converts
  them and gridlabd does not (decision 9.9).
- The `solar_*` cases compare the class functions through the `solar`
  stand-in class of `../_test/data/generators.glm`, with an absolute
  tolerance of 1e-6 W/sf, as the test does.
"""

import os
import sys
import csv
import math
import types
import shutil
import tempfile
import datetime
from typing import Any

from arras.model import Model
from arras.oclass import Class
from arras.module import Module
from arras.runner import Runner

HERE = os.path.dirname(os.path.abspath(__file__))
TEST = os.path.join(HERE, "..", "_test")
DATA = os.path.join(TEST, "data")
REFERENCE = os.path.join(DATA, "reference")

sys.path.insert(0, TEST)
import climate_test_files as files # pylint: disable=wrong-import-position,import-error

TMY = [
    # reference, file, interpolate, start, stop, interval
    ("yakima_none", "WA-Yakima_Air_Terminal.tmy3", "NONE", "2006-03-26 00:00:00", "2006-04-09 00:00:00", 3600),
    ("yakima_linear", "WA-Yakima_Air_Terminal.tmy3", "LINEAR", "2006-04-01 00:00:00", "2006-04-03 00:00:00", 900),
    ("yakima_quadratic", "WA-Yakima_Air_Terminal.tmy3", "QUADRATIC", "2006-10-28 00:00:00", "2006-10-30 00:00:00", 900),
    ("yakima_tmy2_none", "yakima.tmy2", "NONE", "2006-07-01 00:00:00", "2006-07-03 00:00:00", 3600),
]
"""TMY cases"""

CSV = [
    # reference, file, reader options, start, stop, interval, time zone
    ("csv_weather", "weather.csv", "", "2001-01-01 00:00:00", "2001-01-02 00:00:00", 3600, "America/Los_Angeles"),
    ("csv_weather_dst", "weather_dst.csv", "", "2001-06-30 20:00:00", "2001-07-03 00:00:00", 1800, "America/Los_Angeles"),
    ("csv_year_wrap", "year.csv", "", "2001-12-30 00:00:00", "2002-01-03 00:00:00", 3600, "America/Los_Angeles"),
    ("csv_year_leap", "year.csv", "", "2004-02-27 00:00:00", "2004-03-02 00:00:00", 3600, "America/New_York"),
    ("csv_fmt", "fmt.csv", 'timefmt "%hd/%hd-%hd"; columns "temperature,humidity,solar_direct";',
        "2004-02-26 00:00:00", "2004-03-04 00:00:00", 3600, "America/Los_Angeles"),
]
"""CSV cases"""

SOLAR = ["solar_position", "solar_solpos", "solar_ideal"]
"""Class function cases (one run for the three)"""

CSV_UNITS = {"humidity": ("%", "pu"), "wind_speed": ("mph", "m/s")}
"""CSV references converted to the `climate` units (decision 9.9)"""

ZONES = {"UTC": 0, "GMT": 0, "PST": -8, "PDT": -7, "EST": -5, "EDT": -4, "HST": -10}
"""Offsets of the time zone abbreviations in the reference files"""

def timestamp(text:str) -> int:
    """Time of a timestamp written by gridlabd's recorders"""
    date, time, zone = text.split()
    local = datetime.datetime.fromisoformat(f"{date} {time}").replace(tzinfo=datetime.timezone.utc)
    return int(local.timestamp()) - ZONES[zone]*3600

def reference(name:str) -> tuple[list[str],dict[int,list[float]]]:
    """Columns and rows (keyed on time) of a reference file"""
    with open(os.path.join(REFERENCE, f"{name}.csv"), encoding="utf-8") as fh:
        header = fh.readline().lstrip("# ").strip().split(",")
        rows = {timestamp(row[0]): [float(x) for x in row[1:]] for row in csv.reader(fh)}
    return header[1:], rows

def model(glm:str, start:str, stop:str, timezone:str="America/Los_Angeles") -> Model:
    """A model with a clock, the climate module, and GLM text"""
    m = Model()
    m.read_glm(f"""clock {{ timezone "{timezone}"; starttime "{start}"; stoptime "{stop}"; }}
module climate;
{glm}
""")
    return m

def add_ticker(m:Model, interval:int) -> None:
    """Add an object that asks for an event every `interval` seconds"""
    start = {}
    def tick(name, t): # pylint: disable=unused-argument
        start.setdefault("t", t)
        return t + interval - (t - start["t"]) % interval
    sys.modules["climate_validate_ticker"] = types.SimpleNamespace(tick=tick)
    m.read_glm('class climate_validate_ticker { double x; }\n'
        'object climate_validate_ticker { on_sync "python:climate_validate_ticker.tick"; }\n')

def sample(m:Model, names:list[str], props:list[str]) -> tuple[Runner,dict[int,list[float]]]:
    """Run a model and get the values of `props` of each object at each
    committed time"""
    rows = {}
    def progress(timestamp): # pylint: disable=redefined-outer-name
        if timestamp is not None:
            rows[timestamp] = [float(str(m.get_property(n, p)).split()[0]) for n in names for p in props]
    return Runner(model=m, progress=progress), rows

def compare(name:str, columns:list[str], expected:dict[int,list[float]], actual:dict[int,list[float]], # pylint: disable=too-many-arguments,too-many-positional-arguments,too-many-locals
        atol:float=1e-9, rtol:float=1e-5) -> dict[str,Any]:
    """Error metrics of one case"""
    count = outside = 0
    max_abs = max_rel = sum_sq = 0.0
    where_abs = where_rel = ""
    for key, values in expected.items():
        if key not in actual:
            raise RuntimeError(f"{name}: no value at {key}")
        for column, ref, got in zip(columns, values, actual[key]):
            err = abs(got - ref)
            rel = err/abs(ref) if ref != 0 else (0.0 if err == 0 else math.inf)
            count += 1
            sum_sq += 0.0 if math.isinf(rel) else rel*rel
            if err > max_abs:
                max_abs, where_abs = err, column
            if rel > max_rel:
                max_rel, where_rel = rel, column
            if err > atol + rtol*abs(ref):
                outside += 1
    return {"case": name, "values": count, "max_abs": max_abs, "max_abs_at": where_abs,
        "max_rel": max_rel, "max_rel_at": where_rel, "rms_rel": math.sqrt(sum_sq/count) if count else 0.0,
        "outside": outside}

def reset() -> None:
    """Empty the class and module registries"""
    Class.reset()
    Module.reset()

def run_tmy(case:tuple) -> dict[str,Any]:
    """Validate a TMY case"""
    name, file, mode, start, stop, interval = case
    columns, expected = reference(name)
    reset()
    m = model(f'object climate {{ name site; tmyfile "{file}"; interpolate {mode}; }}', start, stop)
    add_ticker(m, interval)
    runner, rows = sample(m, ["site"], columns)
    if runner.returncode != 0:
        raise RuntimeError(f"{name}: run failed: {runner.stderr}")
    return compare(name, columns, expected, rows)

def run_csv(case:tuple) -> dict[str,Any]: # pylint: disable=too-many-locals
    """Validate a CSV case"""
    name, file, options, start, stop, interval, zone = case
    columns, expected = reference(name)
    reset()
    units = Class.get_units()
    for column, (source, target) in CSV_UNITS.items():
        index = columns.index(column)
        for values in expected.values():
            values[index] = units.convert(values[index], source, target)
    m = model(f"""object csv_reader {{ name reader; filename "{file}"; {options} }}
object climate {{ name site; tmyfile "{file}"; reader reader; }}""", start, stop, zone)
    add_ticker(m, interval)
    runner, rows = sample(m, ["site"], columns)
    if runner.returncode != 0:
        raise RuntimeError(f"{name}: run failed: {runner.stderr}")
    return compare(name, columns, expected, rows)

def run_solar(names:list[str]) -> list[dict[str,Any]]:
    """Validate the class function cases"""
    reset()
    m = model('object climate { name Yakima; tmyfile "WA-Yakima_Air_Terminal.tmy3"; }\n#include "generators.glm"',
        "2006-05-01 00:00:00", "2006-05-03 00:00:00")
    m.read_glm("""
object solar { name solar_position; tilt_angle 30; orientation_azimuth 200; orientation FIXED_AXIS; latitude 46.6; longitude -120.5; }
object solar { name solar_solpos; tilt_angle 30; orientation_azimuth 200; orientation FIXED_AXIS; SOLAR_TILT_MODEL SOLPOS; latitude 46.6; longitude -120.5; }
object solar { name solar_ideal; tilt_angle 30; orientation DEFAULT; latitude 46.6; longitude -120.5; }
""")
    add_ticker(m, 900)
    runner, rows = sample(m, SOLAR, ["Insolation"])
    if runner.returncode != 0:
        raise RuntimeError(f"solar: run failed: {runner.stderr}")
    result = []
    for index, name in enumerate(SOLAR):
        if name in names:
            columns, expected = reference(name)
            actual = {key: [values[index]] for key, values in rows.items()}
            result.append(compare(name, columns, expected, actual, atol=1e-6))
    return result

def validate(names:list[str]|None=None, folder:str|None=None) -> list[dict[str,Any]]:
    """Run the cases named (all by default) in `folder` (a new temporary
    folder by default); returns the metrics of each case"""
    known = [x[0] for x in TMY] + [x[0] for x in CSV] + SOLAR
    names = names or known
    unknown = [x for x in names if x not in known]
    if unknown:
        raise ValueError(f"unknown case(s): {', '.join(unknown)}")
    cwd = os.getcwd()
    with tempfile.TemporaryDirectory() as tmp:
        work = folder or tmp
        for name in ("WA-Yakima_Air_Terminal.tmy3", "weather.csv", "weather_dst.csv", "generators.glm"):
            shutil.copy(os.path.join(DATA, name), work)
        files.make_tmy2(os.path.join(work, "yakima.tmy2"))
        files.make_year_csv(os.path.join(work, "year.csv"))
        files.make_fmt_csv(os.path.join(work, "fmt.csv"))
        os.chdir(work)
        try:
            result = [run_tmy(x) for x in TMY if x[0] in names]
            result += [run_csv(x) for x in CSV if x[0] in names]
            if any(x in names for x in SOLAR):
                result += run_solar(names)
        finally:
            os.chdir(cwd)
            reset()
    return result

def table(result:list[dict[str,Any]]) -> str:
    """Markdown table of the metrics"""
    lines = ["| Case | Values | Max abs error | at | Max rel error | at | RMS rel error | Outside 6 digits |",
        "| ---- | -----: | ------------: | -- | ------------: | -- | ------------: | ---------------: |"]
    for x in result:
        lines.append(f"| `{x['case']}` | {x['values']} | {x['max_abs']:.3g} | `{x['max_abs_at'] or '-'}` "
            f"| {x['max_rel']:.3g} | `{x['max_rel_at'] or '-'}` | {x['rms_rel']:.3g} | {x['outside']} |")
    return "\n".join(lines)

def main(argv:list[str]) -> int:
    """Print the metrics; returns the number of cases with values outside
    the tolerance"""
    result = validate(argv or None)
    print(table(result))
    return sum(1 for x in result if x["outside"])

if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
