# Arras Climate (`climate.editor`)

The model editor of the `climate` module (`DESIGN.md` decisions 1.9 to
1.12). Its page follows Arras PyPower, the editor of the `pypower` module
(`src/pypower/editor/` in
[arras-energy/arras-pypower](https://github.com/arras-energy/arras-pypower)),
which is [eudoxys/ppedit](https://github.com/eudoxys/ppedit) 0.5.1
imported and renamed.

## Taken from Arras PyPower

Adapted (rewritten for the climate module, not imported), from
`arras-energy/arras-pypower` `main` of 2026-11-30:

- `static/index.html`: the top bar (editor name and About dialog, model
  name, folder chooser, *New ▾*, *Open ▾*, *Save*, *Save as ▾*, undo,
  redo, *Exit*), with *Initialize* and *Run ▾* in place of *Run PF ▾* and
  *Run OPF ▾*; the *Results*, *Issues*, *Agent*, and *Settings* tabs; the
  busy indicator, toast, and dialogs.
- `static/style.css`: ppedit's style without the network, map, and
  series rules, with rules for the class tables and the editor sidebar.
- `static/app.js`: the busy indicator, `api()`, toasts, the Settings tab's
  display precision (with the units of the climate classes) and Agent
  settings, the editor sidebar (ppedit's inspector), the Results tables,
  the Issues tab, the Agent tab, background runs with *Stop* (ppedit's
  background solves), the folder chooser, the server watch and restart
  dialog, and the About dialog. The class tabs, the object tables, the
  module globals, and the weather plot are new.
- `server.py`: the loopback check, the session token and cookie, the
  request header (`X-Arras-Editor` in place of `X-PPEdit`), the undo
  history, background work whose result an edit discards, the folder
  chooser, URL downloads, and the Agent routes.
- `claude.py`: the Agent sessions (Messages API client, key sources,
  tool-use loop, web and local data tools), with tools for the climate
  objects.
- `cli.py`: the `serve` command and its options.
- `static/vendor/plotly-basic.min.js` and `plotly-LICENSE.txt`: copied
  unchanged (Plotly 4.3.0, MIT license).

## Licenses

The code adapted from ppedit is under ppedit's MIT license (`LICENSE` in
this folder, Copyright (c) 2026 David P. Chassin); the rest of
`arras-climate` is under the repository's MIT license. Plotly is under its
own MIT license (`static/vendor/plotly-LICENSE.txt`).
