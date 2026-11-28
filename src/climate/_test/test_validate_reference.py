"""The validation script `../_validate/validate_reference.py`"""

import os
import importlib.util

import pytest

PATH = os.path.join(os.path.dirname(__file__), "..", "_validate", "validate_reference.py")

def script():
    """The validation script as a module"""
    spec = importlib.util.spec_from_file_location("validate_reference", PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module

def test_cases_match_reference_test():
    """The script's cases are the reference test's cases"""
    import test_climate_reference as reference # pylint: disable=import-outside-toplevel
    validate = script()
    assert validate.TMY == reference.TMY
    assert validate.CSV == reference.CSV
    assert validate.SOLAR == list(reference.SOLAR)

def test_every_case_within_six_digits(tmp_path):
    """Every case runs and every value is within gridlabd's 6 digits"""
    validate = script()
    result = validate.validate(folder=str(tmp_path))
    assert [x["case"] for x in result] == [x[0] for x in validate.TMY] + [x[0] for x in validate.CSV] + validate.SOLAR
    for x in result:
        assert x["values"] > 100, x
        assert x["outside"] == 0, x
        assert x["max_rel"] < 5e-6, x

def test_metrics():
    """Errors are measured and counted outside the tolerance"""
    validate = script()
    x = validate.compare("case", ["a", "b"], {0: [1.0, 0.0], 1: [2.0, 100.0]}, {0: [1.0, 0.0], 1: [2.1, 100.0]})
    assert (x["values"], x["outside"], x["max_abs_at"], x["max_rel_at"]) == (4, 1, "a", "a")
    assert x["max_abs"] == pytest.approx(0.1)
    assert x["max_rel"] == pytest.approx(0.05)
    with pytest.raises(RuntimeError, match="no value at 1"):
        validate.compare("case", ["a"], {1: [1.0]}, {})

def test_main_and_errors(capsys, monkeypatch, tmp_path):
    """`main()` prints the table and returns the number of failed cases;
    unknown cases are refused"""
    validate = script()
    monkeypatch.chdir(tmp_path)
    assert validate.main(["csv_weather"]) == 0
    out = capsys.readouterr().out.splitlines()
    assert out[0].startswith("| Case | Values |")
    assert out[2].startswith("| `csv_weather` | 552 |")
    with pytest.raises(ValueError, match="unknown case"):
        validate.validate(["nothing"])
    assert os.getcwd() == str(tmp_path)
