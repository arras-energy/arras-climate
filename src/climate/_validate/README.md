Validation
----------

## Values against gridlabd

Does the package give the values that gridlabd gives for the same weather
files and models? The tests check that every value is within the 6
significant digits that gridlabd's recorders write (decision 9.8); this
measures how close the values are and records the figures. The class
definitions are checked against `gridlabd --modhelp climate` and
`--modhelp=json climate` by `../_test/test_climate_module.py`, and the
ported gridlabd autotests by `../_test/test_climate_autotest.py`.

Run it from the repository root, with the package installed:

	python3 src/climate/_validate/validate_reference.py [CASE ...]

It prints a markdown table of the metrics of each case and exits with the
number of cases that have values outside the tolerance.
`../_test/test_validate_reference.py` runs every case and checks that none
has, so a change that moves a value off gridlabd's shows up as a test
failure.

### Inputs

| Input | File | Basis |
| ----- | ---- | ----- |
| gridlabd values | `../_test/data/reference/yakima_*.csv`, `csv_*.csv`, `solar_*.csv` | written by gridlabd recorders, master 076e78a built with Python 3.12, by `../_test/data/reference/make_reference.py` (see `../_test/data/README.md`); timestamps in the model's local time with the zone abbreviation; 6 significant digits |
| Yakima TMY3 | `../_test/data/WA-Yakima_Air_Terminal.tmy3` | `arras-energy/gridlabd-weather`, `US/WA-Yakima_Air_Terminal.tmy3` |
| CSV autotest files | `../_test/data/weather.csv`, `weather_dst.csv` | gridlabd `module/climate/autotest/`; humidity column in fractions read as % (decision 9.9) |
| generated weather files | TMY2, year CSV, `timefmt` CSV | written by `../_test/climate_test_files.py`, the same files `make_reference.py` gave gridlabd |

### Procedure

1. Copy the weather files to a temporary folder and write the generated
   ones (`validate()`).
2. For each TMY case (`run_tmy()`): a model with one `climate` object
   reading the file with the case's interpolation, and a ticker object
   that asks for an event at the reference's interval; record the
   reference's columns at each committed time.
3. For each CSV case (`run_csv()`): the same with a `csv_reader`, in the
   case's time zone; the reference `humidity` and `wind_speed` are
   converted from % and mph to pu and m/s first (decision 9.9).
4. For the class functions (`run_solar()`): one model with three
   `solar` stand-in objects (`../_test/data/generators.glm`) whose
   `Insolation` comes from the class functions, every 15 minutes for two
   days.
5. Compare every value with the reference (`compare()`): absolute error,
   relative error (to the reference), their largest values and where they
   occur, the root mean square relative error, and the count of values
   with `|error| > atol + 1e-5*|reference|` (`atol` 1e-9, or 1e-6 W/sf for
   the class functions).

### Results

2026-11-28, `arras-climate` 0.0.0 (the code moved from `arras` b14ce00)
with `arras` at arras-energy/arras#93:

| Case | Values | Max abs error | at | Max rel error | at | RMS rel error | Outside 6 digits |
| ---- | -----: | ------------: | -- | ------------: | -- | ------------: | ---------------: |
| `yakima_none` | 9380 | 0.000456 | `extraterrestrial_direct_normal` | 4.51e-06 | `solar_zenith` | 8.54e-07 | 0 |
| `yakima_linear` | 5264 | 0.000385 | `extraterrestrial_direct_normal` | 4.36e-06 | `solar_azimuth` | 9.3e-07 | 0 |
| `yakima_quadratic` | 5488 | 0.0005 | `wind_dir` | 4.94e-06 | `solar_azimuth` | 8.74e-07 | 0 |
| `yakima_tmy2_none` | 1344 | 0.000382 | `extraterrestrial_direct_normal` | 4.4e-06 | `solar_north` | 8.55e-07 | 0 |
| `csv_weather` | 552 | 3.82e-06 | `solar_zenith` | 3.46e-06 | `solar_zenith` | 2.73e-07 | 0 |
| `csv_weather_dst` | 2392 | 4.91e-06 | `solar_zenith` | 3.14e-06 | `solar_zenith` | 2.77e-07 | 0 |
| `csv_year_wrap` | 2208 | 5e-05 | `solar_east` | 4.56e-06 | `solar_south` | 6.72e-07 | 0 |
| `csv_year_leap` | 2208 | 4.99e-05 | `solar_west` | 4.53e-06 | `solar_zenith` | 5.89e-07 | 0 |
| `csv_fmt` | 3864 | 4.99e-05 | `solar_northwest` | 4.63e-06 | `solar_south` | 6.94e-07 | 0 |
| `solar_position` | 192 | 4.99e-05 | `Insolation` | 4.55e-06 | `Insolation` | 7.89e-07 | 0 |
| `solar_solpos` | 192 | 4.97e-05 | `Insolation` | 2.81e-06 | `Insolation` | 6.79e-07 | 0 |
| `solar_ideal` | 192 | 4.96e-05 | `Insolation` | 2.57e-06 | `Insolation` | 7e-07 | 0 |

All 33,276 values are within the 6 significant digits of the reference.
The largest relative error, 4.94e-6, is below 5e-6, half a unit in the
sixth digit, so the differences are those of the reference's rounding.
There is no pass/fail threshold other than that tolerance.

### Known gaps

- The reference holds 6 significant digits, so differences smaller than
  that cannot be seen.
- The cloud model is not compared: its patterns come from a different
  random generator (decision 9.5); the tests check that the insolation
  stays between the cloudy and clear values.
- The cases cover one TMY3 site (Yakima), a TMY2 file made from it, and
  CSV files; other sites and the southern hemisphere are checked only by
  the unit tests of `climate.solar_angles` against gridlabd's
  `solar_angles.cpp` (`../_test/test_climate_parts.py`).
- The class functions are compared through a stand-in `solar` class; the
  `generators` package in `arras` compares its own `solar` class with the
  same reference files.

## References

1. gridlabd `module/climate/` at master 076e78a, [arras-energy/gridlabd](https://github.com/arras-energy/gridlabd).
2. `../_test/data/README.md` (provenance of the reference files and the
   ported autotests).
