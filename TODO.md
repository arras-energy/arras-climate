# Package

- [x] Move the `climate` package from `arras` to its own distribution (see `DESIGN.md` group 1, arras-energy/arras#93)
- [x] Validation of the values against gridlabd's reference files (see `src/climate/_validate/`)
- [x] Create the `approved` and `priority: *` labels; GitHub Pages is enabled (source: GitHub Actions)
- [x] Data dictionary `DATAMODEL.json` and its Mermaid diagrams `DATAMODEL.md`, maintained by `.github/datamodel.py` (decision 1.8, #2)
- [ ] First release (`YEAR.MONTH.0`), after arras-energy/arras#93 is on `arras` `main`

# Module

- [x] Classes `climate`, `weather`, `csv_reader`, the class functions, and the `climate::` globals (decision 9.1)
- [x] Every gridlabd climate autotest ported (decision 9.8)
- [ ] Regenerate gridlabd's climate documentation from the code, and fix the undefined behaviors in gridlabd (`DESIGN.md` open question 1)
- [ ] Call `Runner.setexitcode()` after error messages, if `arras` open question 10 decides so
- [x] Model editor, Arras Climate, for `arras --edit` (see `DESIGN.md` 1.9 to 1.12, `src/climate/editor/`)
- [ ] Run the autotests unchanged, if `arras` reads clock `timestamp` and object names with spaces (`arras` open question 8)
