// Arras Climate browser page (climate.editor): the page of Arras PyPower
// (pypower/editor/static/app.js in arras-energy/arras-pypower) with one tab per
// class of the climate module in place of its Network, Case and Multistep tabs.
// APP_NAME: the editor name (climate/editor/_branding.py; the server puts it in
// <meta name="app-name">).
const APP_NAME = document.querySelector('meta[name="app-name"]')?.content || "Arras Climate";
"use strict";

const S = {
  meta: null,          // columns, classes, titles, inputs, templates, durations
  state: null,         // editor state from the server
  view: "climate",     // a class name, or results, issues, agent, settings
  selected: {},        // class -> Set of object names (check boxes)
  pick: null,          // {table, name}: the object shown in the editor sidebar
  filter: "",
  tableSort: {},       // class -> {col, dir}
  resSort: {},         // Results table title -> {col, dir}
  claude: null,        // agent sessions from /api/claude
  plot: { object: null, props: null }, // Results plot: climate object and properties shown
  allColumns: (() => { try { return localStorage.getItem("arras-climate.all-columns") === "1"; } catch (_) { return false; } })(),
};

const $ = (sel, el = document) => el.querySelector(sel);
const $$ = (sel, el = document) => [...el.querySelectorAll(sel)];
const h = (tag, attrs = {}, ...kids) => {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (v === null || v === undefined || v === false) continue;
    if (k === "class") el.className = v;
    else if (k.startsWith("on")) el.addEventListener(k.slice(2), v);
    else el.setAttribute(k, v === true ? "" : v);
  }
  for (const kid of kids.flat()) if (kid !== null && kid !== undefined) el.append(kid);
  return el;
};
const fmt = (v, d = 3) => (v === null || v === undefined) ? "–" : (typeof v === "number" ? v.toFixed(d) : v);
const DOUBLE = new Set(["double", "float", "real"]);
const OBJECT_TITLES = { climate: "climate object", weather: "weather object", csv_reader: "CSV reader" };

// Display precision of property values by unit (Settings tab): decimal places
// per unit of the climate module's classes, null for full precision. Kept in
// the browser's localStorage (arras-climate.precision), not in the model.
const PRECISION_UNITS = [
  ["degF", "degF (temperature)"], ["%", "% (humidity)"], ["pu", "pu"], ["W/sf", "W/sf (solar flux)"],
  ["mbar", "mbar (pressure)"], ["m/s", "m/s (wind speed)"], ["mph", "mph (wind speed)"], ["deg", "deg (angles, latitude, longitude)"],
  ["rad", "rad (solar angles)"], ["in/h", "in/h (rainfall)"], ["in", "in (snow depth)"], ["other", "other units (properties a model adds)"], ["none", "no unit"],
];
const PRECISION_DEFAULTS = { degF: 2, "%": 1, pu: 3, "W/sf": 2, mbar: 2, "m/s": 2, mph: 2, deg: 4, rad: 4,
  "in/h": 3, in: 2, other: 3, none: 4 };
function loadPrecision() {
  try { return { ...PRECISION_DEFAULTS, ...JSON.parse(localStorage.getItem("arras-climate.precision") || "{}") }; }
  catch (_) { return { ...PRECISION_DEFAULTS }; }
}
S.precision = loadPrecision();

// Agent settings (Settings tab): the agent back end and where new sessions get
// their API key, as in Arras PyPower; kept in localStorage (arras-climate.agent).
const AGENT_DEFAULTS = { agent: "claude", keySource: "default", key: "", keyFile: "" };
const AGENT_NAMES = { claude: "Claude (Anthropic)" };
function loadAgent() {
  try { return { ...AGENT_DEFAULTS, ...JSON.parse(localStorage.getItem("arras-climate.agent") || "{}") }; }
  catch (_) { return { ...AGENT_DEFAULTS }; }
}
S.agent = loadAgent();
function agentOptions() {
  const a = S.agent, out = { agent: a.agent || "claude" };
  if (a.keySource === "text" && a.key.trim()) out.api_key = a.key.trim();
  else if (a.keySource === "file" && a.keyFile.trim()) out.api_key_file = a.keyFile.trim();
  return out;
}
function agentHasKey() { const o = agentOptions(); return !!(o.api_key || o.api_key_file); }

function precisionKey(spec) {
  if (!spec || !DOUBLE.has(spec.type)) return null;
  if (!spec.unit) return "none";
  return PRECISION_UNITS.some(([k]) => k === spec.unit) ? spec.unit : "other";
}
const NUMBER = /^\s*([+-]?(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?)\s*(\S+)?\s*$/;
// A value as the model holds it ("59.0123 degF", "-8") with the unit's decimal
// places; other text (e.g. "46N35:00", a keyword) shows unchanged.
function fmtValue(text, spec) {
  if (text === null || text === undefined) return "";
  const key = precisionKey(spec), p = key ? S.precision[key] : null, m = NUMBER.exec(String(text));
  if (!m || p === null || p === undefined) return String(text);
  const x = Number(m[1]);
  return (Math.abs(x) <= 1e-12 ? "0" : x.toFixed(p)) + (m[2] ? ` ${m[2]}` : "");
}
function fmtNum(x, spec) {
  if (x === null || x === undefined || !Number.isFinite(x)) return "–";
  const key = precisionKey(spec) || "none", p = S.precision[key];
  return p === null || p === undefined ? String(x) : (Math.abs(x) <= 1e-12 ? "0" : x.toFixed(p));
}
// the class's properties (header first), then those the open model adds to the class
function columns(table) { return S.meta.columns[table].concat((S.state && S.state.model.extra[table]) || []); }
function spec(table, name) { return columns(table).find(c => c.name === name); }

// ---------------------------------------------------------------- server

// Work-in-progress indicator (#busy, as in Arras PyPower): every api() request
// counts as pending work unless `background`; shown after BUSY_DELAY ms.
const BUSY_DELAY = 300, BUSY_ELAPSED = 2000;
const BUSY_LABELS = [
  ["/api/run", "Running"], ["/api/open", "Opening model"], ["/api/new", "Loading model"],
  ["/api/save", "Saving"], ["/api/table/import", "Importing objects"], ["/api/folders", "Listing folders"],
  ["/api/state", "Loading"], ["/api/meta", "Loading"],
];
const busy = { items: new Map([[0, { label: "Loading", t0: performance.now() }]]), next: 1, timer: null, tick: null,
  detail: "", stop: null };
function busyLabel(path) { return (BUSY_LABELS.find(([p]) => path.startsWith(p)) || [null, "Working"])[1]; }
function busyStart(path) {
  const id = busy.next++;
  busy.items.set(id, { label: busyLabel(path), t0: performance.now() });
  if (!busy.timer && $("#busy").hidden) busy.timer = setTimeout(busyShow, BUSY_DELAY);
  return id;
}
function busyEnd(id) { setTimeout(() => { busy.items.delete(id); busyRefresh(); }, 0); }
function busyShow() { busy.timer = null; busyRefresh(); }
function busyRefresh() {
  const el = $("#busy");
  if (!busy.items.size) {
    clearTimeout(busy.timer); clearInterval(busy.tick); busy.timer = busy.tick = null;
    el.hidden = true; document.body.classList.remove("busy");
    return;
  }
  if (busy.timer) return;
  const oldest = [...busy.items.values()].reduce((a, b) => (a.t0 <= b.t0 ? a : b));
  const ms = performance.now() - oldest.t0;
  const tabs = $("#tabs").getBoundingClientRect(), text = el.querySelector(".busy-text");
  if (tabs.height) {
    const last = [...$("#tabs").children].reduce((r, b) => Math.max(r, b.getBoundingClientRect().right), tabs.left);
    text.style.top = `${tabs.top + tabs.height / 2}px`;
    text.style.maxWidth = `${Math.max(140, tabs.right - last - 40)}px`;
  }
  const label = el.querySelector(".busy-label");
  label.textContent = oldest.label + "…" + (ms >= BUSY_ELAPSED ? ` ${Math.floor(ms / 1000)} s` : "")
    + (busy.detail ? ` · ${busy.detail}` : "");
  label.title = label.textContent;
  const stop = el.querySelector(".busy-stop");
  stop.hidden = !busy.stop;
  stop.onclick = busy.stop;
  el.hidden = false;
  document.body.classList.toggle("busy", [...busy.items.values()].some(x => !x.background));
  if (!busy.tick) busy.tick = setInterval(busyRefresh, 1000);
}

async function api(path, body, { background = false } = {}) {
  const opts = body === undefined ? {} : {
    method: "POST",
    headers: { "Content-Type": "application/json", "X-Arras-Editor": "1" },
    body: JSON.stringify(body),
  };
  const id = background ? null : busyStart(path);
  let res, data;
  try {
    try { res = await fetch(path, opts); }
    catch (_) {
      if (path !== "/api/exit") serverDown();
      const err = new Error(`The ${APP_NAME} server is not responding`);
      err.network = true;
      throw err;
    }
    data = await res.json().catch(() => ({ error: `HTTP ${res.status}` }));
  } finally { if (id !== null) busyEnd(id); }
  if (!res.ok || data.error) {
    const err = new Error(data.error || `HTTP ${res.status}`);
    err.confirm = !!data.confirm;
    err.retry = data.retry;
    throw err;
  }
  return data;
}

async function act(path, body, { quiet = false } = {}) {
  try {
    const data = await api(path, body ?? {});
    setState(data);
    return data;
  } catch (err) {
    if (!quiet) toast(err.message, true);
    throw err;
  }
}

let toastTimer = null;
function toast(msg, error = false) {
  const t = $("#toast");
  t.textContent = msg;
  t.className = "toast" + (error ? " error" : "");
  t.hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => (t.hidden = true), error ? 5000 : 2500);
}

// ---------------------------------------------------------------- state

function objects(table) { return S.state.model.tables[table] || []; }
function allNames() {
  const m = S.state.model;
  return S.meta.classes.flatMap(c => m.tables[c].map(o => o.name)).concat(m.others.map(o => o.name));
}
function findObject(name) {
  for (const t of S.meta.classes) {
    const i = objects(t).findIndex(o => o.name === name);
    if (i >= 0) return { table: t, index: i, obj: objects(t)[i] };
  }
  return null;
}

function setState(st) {
  S.state = st;
  for (const t of S.meta.classes) {
    const names = new Set(objects(t).map(o => o.name));
    S.selected[t] = new Set([...(S.selected[t] || [])].filter(n => names.has(n)));
  }
  if (S.pick && !findObject(S.pick.name)) S.pick = null;
  renderChrome();
  renderView();
}

function issuesFor(table) {
  const map = new Map();
  for (const is of S.state.issues) {
    if (is.table !== table || !is.object) continue;
    for (const key of [`${is.object}:${is.column ?? ""}`, `${is.object}:*`]) {
      const cur = map.get(key);
      if (!cur || (cur.level === "warning" && is.level === "error")) map.set(key, is);
    }
  }
  return map;
}

// ---------------------------------------------------------------- chrome

const RUNNING = "Running: the page stays usable meanwhile; the result shows when the run ends (an edit made meanwhile discards it)";

function renderChrome() {
  const st = S.state, m = st.model;
  const name = $("#model-name");
  if (document.activeElement !== name) name.value = m.name;
  $("#dirty").hidden = !st.dirty;
  $("#model-path > .path-text").textContent = "‎" + (st.path ? splitPath(st.path).dir : "not saved to a file") + "‎";
  $("#model-path").title = (st.path || "Not saved to a file") + "\nClick to choose the folder to save in";
  $("#save-btn").disabled = !st.path;
  $("#undo-btn").disabled = !st.can_undo;
  $("#redo-btn").disabled = !st.can_redo;
  const running = !!S.running, none = !S.meta.classes.some(t => objects(t).length);
  $("#init-btn").disabled = $("#run-btn").disabled = running || none;
  $("#init-wrap").title = running ? RUNNING : none ? "Add a climate object first" : "Load the weather files and initialize the objects";
  $("#run-wrap").title = running ? RUNNING : none ? "Add a climate object first" : "Run the model: choose how long";
  for (const t of S.meta.classes) { const c = $(`[data-count="${t}"]`); if (c) c.textContent = objects(t).length; }
  const msgs = runMessages();
  const all = [...st.issues, ...msgs];
  const errs = all.filter(i => i.level === "error").length, warns = all.length - errs;
  const ic = $("#issue-count");
  ic.textContent = all.length || "";
  ic.className = "count issues" + (errs ? " has-err" : warns ? " has-warn" : "");
  const idot = $("#issue-dot");
  idot.className = "status-dot" + (errs ? " fail" : warns ? " warn" : "");
  idot.title = ic.title = `${errs} error(s), ${warns} warning(s)` + (msgs.length ? ` (${msgs.length} from the last run)` : "");
  const dot = $("#result-dot");
  dot.className = "status-dot" + (st.result ? (st.result.success ? " ok" : " fail") : "");
  const working = claudeBusy();
  $("#agent-dot").className = "status-dot" + (working ? " ok" : "");
  $("#agent-dot").title = working ? "An agent session is working" : "";
  document.title = `${st.dirty ? "• " : ""}${m.name} — ${APP_NAME}`;
  $$("#tabs > button").forEach(b => b.classList.toggle("active", b.dataset.view === S.view));
}

function show(view) {
  if (view === "claude") view = "agent";
  S.view = view;
  renderChrome();
  renderView();
}

function renderView() {
  $$(".view").forEach(v => v.classList.remove("active"));
  if (S.meta.classes.includes(S.view)) { $("#view-table").classList.add("active"); renderTable(S.view); }
  else if (S.view === "results") { $("#view-results").classList.add("active"); renderResults(); }
  else if (S.view === "agent") { $("#view-agent").classList.add("active"); renderClaude(); }
  else if (S.view === "settings") { $("#view-settings").classList.add("active"); renderSettings(); }
  else { $("#view-issues").classList.add("active"); renderIssues(); }
}

// ---------------------------------------------------------------- settings

// Module globals (in place of Arras PyPower's case settings): climate::message_flags
// and climate::library_path, saved in the model (undoable edits).
function renderSettings() {
  const g = S.state.model.globals;
  const flags = new Set((g.message_flags || "").split("|").filter(Boolean));
  const setFlags = () => act("/api/global", { key: "message_flags",
    value: $$("#global-settings .flags input:checked").map(x => x.value).join("|") }).catch(() => renderSettings());
  const lib = h("input", { class: "text wide", value: g.library_path || "", spellcheck: "false",
    placeholder: "module default: weather/US in the arras data folder", "aria-label": "climate::library_path",
    onchange: e => act("/api/global", { key: "library_path", value: e.target.value }).catch(() => renderSettings()),
    onkeydown: e => { if (e.key === "Enter") e.target.blur(); } });
  $("#global-settings").replaceChildren(
    h("label", { title: "climate::message_flags: added to the flags of each climate object" },
      h("span", {}, "message_flags"),
      h("span", { class: "flags" }, ["QUIET", "WARNING", "DEBUG", "VERBOSE"].map(f =>
        h("label", {}, h("input", { type: "checkbox", value: f, checked: flags.has(f), onchange: setFlags }), h("span", {}, f))))),
    h("label", { title: "climate::library_path: folders searched for weather files, separated by : (or ;)" },
      h("span", {}, "library_path"), lib),
    h("div", { class: "hint" }, "message_flags: QUIET turns off the climate objects' error messages, WARNING their warnings, "
      + "and VERBOSE turns on their verbose messages (with the verbose global). library_path: the folders searched for "
      + "weather files after the name as given; blank uses the module default. Saved in the model (undo restores them)."));
  const save = () => { try { localStorage.setItem("arras-climate.precision", JSON.stringify(S.precision)); } catch (_) { /* storage unavailable */ } };
  const rows = PRECISION_UNITS.map(([key, label]) => h("label", {}, h("span", {}, label),
    h("input", { type: "number", min: 0, max: 15, step: 1, class: "num", placeholder: "full",
      value: S.precision[key] ?? "", "aria-label": `Decimal places for ${label}`,
      onchange: e => {
        const t = e.target.value.trim(), n = Math.round(Number(t));
        S.precision[key] = t === "" || !Number.isFinite(n) ? null : Math.min(15, Math.max(0, n));
        e.target.value = S.precision[key] ?? "";
        save();
      } })));
  $("#precision-settings").replaceChildren(...rows,
    h("div", { class: "hint" }, "Decimal places shown in the object tables, the editor sidebar and the Results tab, by the unit of the property; "
      + "blank shows full precision. A value of exactly 0 shows as 0. Editing a value shows its full value."),
    h("div", {}, h("button", { onclick: () => { S.precision = { ...PRECISION_DEFAULTS }; save(); renderSettings(); } }, "Reset to defaults")));
  renderAgentSettings();
}

function renderAgentSettings() {
  const a = S.agent;
  const save = () => { try { localStorage.setItem("arras-climate.agent", JSON.stringify(S.agent)); } catch (_) { /* storage unavailable */ } };
  const set = (key, value) => { a[key] = value; save(); renderAgentSettings(); };
  const agents = (S.claude && S.claude.agents) || Object.keys(AGENT_NAMES);
  const agent = h("select", { "aria-label": "Agent", onchange: e => set("agent", e.target.value) },
    ...agents.map(x => h("option", { value: x, selected: a.agent === x }, AGENT_NAMES[x] || x)));
  const source = h("select", { "aria-label": "API key source", onchange: e => set("keySource", e.target.value) },
    h("option", { value: "default", selected: a.keySource === "default" }, "Server default (ANTHROPIC_API_KEY or ~/.anthropic)"),
    h("option", { value: "text", selected: a.keySource === "text" }, "Key text"),
    h("option", { value: "file", selected: a.keySource === "file" }, "Key file on the server"));
  const rows = [h("label", {}, h("span", {}, "Agent"), agent), h("label", {}, h("span", {}, "API key"), source)];
  if (a.keySource === "text") {
    rows.push(h("label", {}, h("span", {}, "Key text"), h("input", { type: "password", class: "text wide", value: a.key,
      autocomplete: "off", spellcheck: "false", placeholder: "sk-ant-…", "aria-label": "API key text",
      onchange: e => { a.key = e.target.value.trim(); save(); } })));
  } else if (a.keySource === "file") {
    rows.push(h("label", {}, h("span", {}, "Key file"), h("input", { class: "text wide", value: a.keyFile,
      spellcheck: "false", placeholder: "e.g. ~/.anthropic-arras", "aria-label": "API key file on the server",
      onchange: e => { a.keyFile = e.target.value.trim(); save(); } })));
  }
  $("#agent-settings").replaceChildren(...rows,
    h("div", { class: "hint" }, "Used by new sessions in the Agent tab; running sessions keep the key they started with. "
      + "Key text is kept in this browser's storage in plain text; a key file keeps it on the server machine instead."),
    h("div", {}, h("button", { onclick: () => { S.agent = { ...AGENT_DEFAULTS }; save(); renderAgentSettings(); } }, "Reset to defaults")));
}

// ---------------------------------------------------------------- tables

// One tab per class: the objects in rows; columns are the object name, the
// properties the class always shows (meta.inputs) and those any object sets
// (every property with "All properties"). Clicking a row opens the editor
// sidebar (#inspector) on that object; the check boxes select rows for
// Duplicate, Delete and Export.
function tableColumns(table) {
  const rows = objects(table), set = new Set(rows.flatMap(o => Object.keys(o.props)));
  const show = new Set(S.meta.inputs[table] || []);
  return columns(table).filter(c => c.name !== "name" && (S.allColumns || show.has(c.name) || set.has(c.name)));
}

function cellText(obj, c) {
  const v = obj.props[c.name];
  if (v !== undefined) return { text: fmtValue(v, c), full: v, set: true };
  const d = c.default ?? "";
  return { text: d === "" ? "" : fmtValue(d, c), full: d === "" ? "class default" : `class default ${d}`, set: false };
}

function renderTable(table) {
  const grid = $("#grid");
  const cols = tableColumns(table), rows = objects(table);
  const issues = issuesFor(table);
  const filt = S.filter.trim().toLowerCase();
  if (!S.selected[table]) S.selected[table] = new Set();
  const sel = S.selected[table];
  $("#add-btn").textContent = `+ Add ${OBJECT_TITLES[table]}`;
  $("#all-columns").checked = S.allColumns;
  const allCols = [{ name: "name", desc: "object name", type: "string" }, ...cols];
  const head = h("thead", {}, h("tr", {},
    h("th", { class: "rowhead" }, h("input", { type: "checkbox", title: "Select all",
      checked: rows.length > 0 && sel.size === rows.length,
      onchange: e => { S.selected[table] = new Set(e.target.checked ? rows.map(o => o.name) : []); renderTable(table); } })),
    allCols.map((c, k) => {
      const st = S.tableSort[table], on = !!st && st.col === k;
      return h("th", { class: "sortable" + (on ? (st.dir === 1 ? " asc" : " desc") : ""),
        "aria-sort": on ? (st.dir === 1 ? "ascending" : "descending") : "none",
        title: `${c.desc || ""}${c.run ? "\nSet by the module during a run (a model may set an initial value)" : ""}${c.extra ? "\nAdded to the class by the model" : ""}\nClick to sort (again to reverse, a third time to restore the model order)`,
        onclick: () => {
          const cur = S.tableSort[table];
          S.tableSort[table] = !cur || cur.col !== k ? { col: k, dir: 1 } : cur.dir === 1 ? { col: k, dir: -1 } : null;
          renderTable(table);
        } }, c.name, h("span", { class: "unit" }, c.unit || " "));
    })));
  const body = h("tbody");
  tableOrder(table, rows, allCols).forEach(i => {
    const o = rows[i];
    if (filt && !(o.name + " " + Object.values(o.props).join(" ")).toLowerCase().includes(filt)) return;
    const rowIssue = issues.get(`${o.name}:*`);
    const picked = S.pick && S.pick.name === o.name;
    const tr = h("tr", { class: [sel.has(o.name) ? "selected" : "", picked ? "picked" : ""].join(" ").trim() || null, "data-name": o.name,
        onclick: e => { if (!e.target.closest("td.rowhead")) pick(table, o.name); } },
      h("td", { class: "rowhead", title: rowIssue ? rowIssue.message : null },
        h("label", {}, `${i + 1}`, h("input", { type: "checkbox", checked: sel.has(o.name),
          onchange: e => { e.target.checked ? sel.add(o.name) : sel.delete(o.name); tr.classList.toggle("selected", e.target.checked); updateTableHint(); } }))));
    const nameIssue = issues.get(`${o.name}:`);
    tr.append(h("td", { class: "cell name" + (nameIssue ? (nameIssue.level === "error" ? " err" : " warn") : ""), title: nameIssue ? nameIssue.message : o.name }, o.name));
    cols.forEach(c => {
      const is = issues.get(`${o.name}:${c.name}`), v = cellText(o, c);
      const cls = ["cell", DOUBLE.has(c.type) ? "" : "text", v.set ? "" : "default", is ? (is.level === "error" ? "err" : "warn") : ""].filter(Boolean).join(" ");
      tr.append(h("td", { class: cls, title: is ? `${is.message}\n${v.full}` : v.full }, v.text));
    });
    body.append(tr);
  });
  grid.replaceChildren(head, body);
  if (!rows.length) {
    grid.append(h("tbody", {}, h("tr", {}, h("td", { colspan: allCols.length + 1, class: "empty" },
      h("div", { class: "big" }, `No ${OBJECT_TITLES[table]}s`),
      table === "climate" ? "Add a climate object, or start from a template in New." : `Use + Add ${OBJECT_TITLES[table]}.`))));
  }
  updateTableHint();
  renderInspector();
}

function tableKey(v) {
  const t = String(v ?? "").trim();
  if (t === "") return null;
  const m = NUMBER.exec(t);
  return m ? Number(m[1]) : t;
}
function compareKeys(a, b) {
  if (typeof a === "number" && typeof b === "number") return a - b;
  if (typeof a === "number") return -1;
  if (typeof b === "number") return 1;
  return String(a).localeCompare(String(b), undefined, { numeric: true });
}
function tableOrder(table, rows, cols) {
  const idx = rows.map((_, i) => i), st = S.tableSort[table];
  if (!st || st.col >= cols.length) return idx;
  const c = cols[st.col];
  const keys = rows.map(o => tableKey(c.name === "name" ? o.name : o.props[c.name] ?? c.default));
  return idx.sort((a, b) => {
    const p = keys[a], q = keys[b];
    if (p === null || q === null) return (p === null) - (q === null) || a - b;
    return st.dir * compareKeys(p, q) || a - b;
  });
}

function updateTableHint() {
  const t = S.view, n = S.selected[t]?.size || 0;
  $("#table-hint").textContent = n ? `${n} selected` : "Click an object to edit it · hover headers for descriptions";
  $("[data-action=del-rows]").disabled = !n;
  $("[data-action=dup-row]").disabled = !n;
  $("#export-btn").title = n ? `Download the ${n} selected object(s) as CSV` : "Download every object of this class as CSV";
  $("#export-btn").disabled = !objects(t).length;
}

// ---------------------------------------------------------------- editor sidebar

// The object picked in a class table, as clicking a bus does in Arras PyPower:
// every property in groups (header, inputs, values the module sets during a
// run), the class default as placeholder, links to the objects it refers to and
// that refer to it, and its values after the last run.
function pick(table, name) {
  S.pick = name ? { table, name } : null;
  $$("#grid tbody tr").forEach(tr => tr.classList.toggle("picked", !!S.pick && tr.dataset.name === S.pick.name));
  renderInspector();
}

function fieldEditor(table, obj, c) {
  const v = obj.props[c.name];
  const commit = async ed => {
    const value = ed.value;
    if ((v ?? "") === value && c.name !== "name") return;
    try {
      await act("/api/cell", { object: obj.name, column: c.name, value });
      if (c.name === "name") { S.pick = { table, name: value.trim() }; renderInspector(); }
      if (S.state.cascade) toast("References to the object renamed");
    } catch (_) { renderInspector(); }
  };
  let ed;
  if (c.keywords && c.type === "enumeration") {
    ed = h("select", {}, h("option", { value: "", selected: v === undefined }, c.default ? `(default ${c.default})` : "(default)"),
      c.keywords.map(k => h("option", { value: k, selected: v === k }, k)));
  } else if (c.type === "object") {
    const options = c.name === "reader" ? objects("csv_reader").map(o => o.name) : allNames().filter(n => n !== obj.name);
    if (v && !options.includes(v)) options.unshift(v);
    ed = h("select", {}, h("option", { value: "", selected: !v }, "(none)"), options.map(n => h("option", { value: n, selected: v === n }, n)));
  } else {
    const full = c.name === "name" ? obj.name : v ?? "", shown = c.name === "name" ? obj.name : fmtValue(v, c);
    ed = h("input", { value: shown, spellcheck: "false", class: DOUBLE.has(c.type) ? null : "text",
      placeholder: c.name === "name" ? "" : c.default ? `default ${c.default}` : "", title: full || null,
      onfocus: e => { e.target.value = full; }, onblur: e => { if (e.target.value === full) e.target.value = shown; } });
    ed.addEventListener("keydown", e => { if (e.key === "Enter") ed.blur(); else if (e.key === "Escape") { ed.value = full; ed.blur(); } });
  }
  ed.addEventListener("change", () => commit(ed));
  return [h("dt", { class: v !== undefined || c.name === "name" ? "set" : null,
    title: `${c.desc || ""}${c.unit ? ` [${c.unit}]` : ""}${c.run ? "\nSet by the module during a run" : ""}${v === undefined && c.default ? `\nNot set: the class default ${c.default} applies` : ""}` },
    c.name + (c.unit ? ` [${c.unit}]` : "")), h("dd", {}, ed)];
}

function renderInspector() {
  const box = $("#inspector");
  const found = S.pick && findObject(S.pick.name);
  if (!found || found.table !== S.view) { box.hidden = true; return; }
  box.hidden = false;
  const { table, index, obj } = found, cols = columns(table);
  const issues = S.state.issues.filter(i => i.object === obj.name);
  const kids = [h("button", { class: "close", title: "Close", onclick: () => pick(null) }, "×"),
    h("h3", {}, obj.name), h("div", { class: "sub" }, `${OBJECT_TITLES[table]} · object ${index + 1} of ${objects(table).length}`)];
  for (const is of issues) kids.push(h("div", { class: "sub", style: `color:var(--${is.level === "error" ? "err" : "warn"})` }, `${is.level}: ${is.column ? is.column + ": " : ""}${is.message}`));
  const header = cols.filter(c => c.header), inputs = cols.filter(c => !c.header && !c.run), outputs = cols.filter(c => !c.header && c.run);
  kids.push(h("h4", {}, "Header"), h("dl", {}, header.flatMap(c => fieldEditor(table, obj, c))));
  kids.push(h("h4", {}, "Properties"), h("dl", {}, inputs.flatMap(c => fieldEditor(table, obj, c))));
  if (outputs.length) {
    const anySet = outputs.some(c => obj.props[c.name] !== undefined);
    kids.push(h("details", { open: anySet }, h("summary", {}, `Set during a run (${outputs.filter(c => obj.props[c.name] !== undefined).length} set)`),
      h("div", { class: "sub" }, "The module sets these at each step of a run; a value set here is the value before the first step."),
      h("dl", {}, outputs.flatMap(c => fieldEditor(table, obj, c)))));
  }
  // references both ways
  const refs = S.meta.classes.flatMap(t => objects(t).flatMap(o => Object.entries(o.props)
    .filter(([k, v]) => v === obj.name && (spec(t, k) || {}).type === "object").map(([k]) => [t, o.name, k])));
  const others = S.state.model.others.filter(o => o.parent === obj.name);
  if (refs.length || others.length) {
    kids.push(h("h4", {}, `Referred to by (${refs.length + others.length})`), h("ul", {},
      refs.map(([t, n, k]) => h("li", {}, h("a", { onclick: () => { show(t); pick(t, n); } }, n), k)),
      others.map(o => h("li", {}, h("span", {}, o.name), `${o.module ? o.module + "." : ""}${o.class} child`))));
  }
  const out = Object.entries(obj.props).filter(([k, v]) => (spec(table, k) || {}).type === "object" && v && findObject(v));
  if (out.length) kids.push(h("h4", {}, "Refers to"), h("ul", {}, out.map(([k, v]) => {
    const f = findObject(v);
    return h("li", {}, h("a", { onclick: () => { show(f.table); pick(f.table, v); } }, v), k);
  })));
  const r = S.state.result, rv = r && r.objects && r.objects[obj.name];
  if (rv) {
    const keys = table === "climate" ? ["latitude", "longitude", "temperature", "humidity", "solar_global", "solar_direct", "solar_diffuse",
      "wind_speed", "pressure", "heat_index", "record.low", "record.high", "record.solar"]
      : Object.keys(rv.values).filter(k => (spec(table, k) || {}).name);
    kids.push(h("h4", {}, `After the last ${r.kind === "init" ? "initialization" : "run"}`), h("dl", { class: "run-values" },
      keys.filter(k => rv.values[k] !== undefined).flatMap(k => [h("dt", {}, k + ((spec(table, k) || {}).unit ? ` [${spec(table, k).unit}]` : "")),
        h("dd", { title: rv.values[k] }, fmtValue(rv.values[k], spec(table, k)))])));
  }
  kids.push(h("div", { class: "btns" },
    table === "csv_reader" ? h("button", { onclick: () => addClimateFor(obj.name) }, "+ Climate object using it") : null,
    h("button", { onclick: () => act("/api/objects/duplicate", { names: [obj.name] }).then(st => { pick(table, st.objects[0]); toast(`Duplicated as ${st.objects[0]}`); }).catch(() => {}) }, "Duplicate"),
    h("button", { class: "danger", onclick: () => deleteObjects([obj.name]) }, "Delete"),
    S.state.result && S.state.result.series && S.state.result.series[obj.name]
      ? h("button", { onclick: () => { S.plot.object = obj.name; show("results"); } }, "Plot last run") : null));
  box.replaceChildren(...kids);
}

async function addClimateFor(reader) {
  const r = objects("csv_reader").find(o => o.name === reader);
  const st = await act("/api/objects", { table: "climate", values: { reader, tmyfile: r && r.props.filename ? r.props.filename : "" } });
  show("climate");
  pick("climate", st.object);
  toast(`Climate object ${st.object} added, reading through ${reader}`);
}

function gotoObject(name, column) {
  const f = findObject(name);
  if (!f) return;
  S.filter = ""; $("#filter").value = "";
  show(f.table);
  pick(f.table, name);
  requestAnimationFrame(() => {
    const tr = $(`#grid tr[data-name="${CSS.escape(name)}"]`);
    if (tr) { tr.scrollIntoView({ block: "center" }); $$("td", tr).forEach(td => td.classList.add("flash")); }
    if (column) {
      const dt = $$("#inspector dt").find(d => d.textContent.split(" [")[0] === column);
      if (dt) {
        const det = dt.closest("details"); if (det) det.open = true;
        const ed = dt.nextElementSibling.firstChild; ed.focus();
      }
    }
  });
}

// ---------------------------------------------------------------- objects

async function addObject() {
  const table = S.view;
  const st = await act("/api/objects", { table });
  pick(table, st.object);
  requestAnimationFrame(() => {
    const tr = $(`#grid tr[data-name="${CSS.escape(st.object)}"]`);
    if (tr) { tr.scrollIntoView({ block: "center" }); $$("td", tr).forEach(td => td.classList.add("flash")); }
  });
}

async function duplicateObjects() {
  const table = S.view, names = objects(table).map(o => o.name).filter(n => S.selected[table].has(n));
  const st = await act("/api/objects/duplicate", { names });
  toast(`Duplicated ${names.length} object(s): ${st.objects.join(", ")} (Ctrl+Z to undo)`);
}

async function deleteObjects(names) {
  if (!names.length) return;
  let st;
  try { st = await api("/api/objects/delete", { names }); }
  catch (err) {
    if (!/cascade/.test(err.message)) return toast(err.message, true);
    if (!confirm(`${err.message.replace(/: delete with cascade.*/, "")}.\n\nDelete anyway and clear those references?`)) return;
    try { st = await api("/api/objects/delete", { names, cascade: true }); } catch (again) { return toast(again.message, true); }
  }
  for (const t of S.meta.classes) names.forEach(n => S.selected[t] && S.selected[t].delete(n));
  setState(st);
  toast(`${st.removed.deleted} object(s) deleted` + (st.removed.references ? `, ${st.removed.references} reference(s) cleared` : "") + " (Ctrl+Z to undo)");
}

async function importObjects(file) {
  const table = S.view, text = await file.text();
  const st = await act("/api/table/import", { table, filename: file.name, text });
  const r = st.imported;
  toast(`From ${file.name}: ${r.added} object(s) added, ${r.updated} updated (Ctrl+Z to undo)`);
}

async function exportObjects() {
  const table = S.view, names = objects(table).map(o => o.name).filter(n => S.selected[table].has(n));
  const q = new URLSearchParams({ table });
  if (names.length) q.set("names", names.join(","));
  downloadUrl("/api/table/export?" + q);
}

// ---------------------------------------------------------------- results

const FORMAT_NAMES = { glm: "GridLAB-D model (.glm)", json: "GridLAB-D JSON model (.json)" };

function sourceReport() {
  const src = S.state.source;
  if (!src) return null;
  const counts = S.meta.classes.filter(t => src.size[t]).map(t => `${src.size[t]} ${OBJECT_TITLES[t]}(s)`).join(", ") || "no climate objects";
  return h("div", { class: "res-block source-report" },
    h("h3", {}, `Opened ${src.file}`),
    h("div", { class: "hint" }, `${FORMAT_NAMES[src.format] || src.format}: ${counts}`),
    src.notes.length ? h("ul", { class: "source-notes" }, src.notes.map(n => h("li", {}, n)))
      : h("div", { class: "hint" }, "The model has no other content."));
}

// Plotly is vendored (static/vendor, as in Arras PyPower) and loaded on first use
let plotlyLoad = null;
function loadPlotly() {
  if (window.Plotly) return Promise.resolve(window.Plotly);
  plotlyLoad = plotlyLoad || new Promise((ok, fail) => {
    const s = document.createElement("script");
    s.src = "/static/vendor/plotly-basic.min.js";
    s.onload = () => ok(window.Plotly);
    s.onerror = () => { plotlyLoad = null; fail(new Error("could not load the plotting library")); };
    document.head.append(s);
  });
  return plotlyLoad;
}

const PLOT_DEFAULT = ["temperature", "heat_index"];
const plotEl = h("div", { id: "weather-plot", class: "steps-plot" });
function weatherPlot(r) {
  const names = Object.keys(r.series || {});
  if (!names.length) return null;
  if (!names.includes(S.plot.object)) S.plot.object = names[0];
  const ser = r.series[S.plot.object], props = Object.keys(ser.columns);
  if (!S.plot.props || !S.plot.props.some(p => props.includes(p))) S.plot.props = PLOT_DEFAULT.filter(p => props.includes(p));
  const shown = S.plot.props.filter(p => props.includes(p));
  const units = [...new Set(shown.map(p => (spec("climate", p) || {}).unit || ""))];
  const traces = shown.map(p => {
    const u = (spec("climate", p) || {}).unit || "";
    return { type: "scatter", mode: "lines", name: `${p}${u ? ` [${u}]` : ""}`, x: ser.times.map(t => t.replace(/ [A-Z]{2,5}$/, "")),
      y: ser.columns[p], yaxis: units.indexOf(u) === 1 ? "y2" : "y" };
  });
  const layout = { uirevision: S.plot.object, height: 380, margin: { l: 60, r: 60, t: 10, b: 50 }, hovermode: "x unified",
    legend: { orientation: "h", y: -0.2 }, xaxis: { type: "date", title: { text: "time" } },
    yaxis: { title: { text: units[0] || "" } },
    ...(units.length > 1 ? { yaxis2: { title: { text: units[1] }, overlaying: "y", side: "right", showgrid: false } } : {}) };
  const config = { responsive: true, displaylogo: false, scrollZoom: true, showSendToCloud: false,
    modeBarButtonsToRemove: ["sendDataToCloud", "select2d", "lasso2d"],
    toImageButtonOptions: { format: "png", filename: `${S.plot.object}_weather`, scale: 2 } };
  loadPlotly().then(P => P.react(plotEl, traces, layout, config))
    .catch(err => plotEl.replaceChildren(h("div", { class: "empty" }, `No plot: ${err.message}`)));
  const objSel = h("select", { "aria-label": "Climate object plotted", onchange: e => { S.plot.object = e.target.value; renderResults(); } },
    names.map(n => h("option", { value: n, selected: n === S.plot.object }, n)));
  const chooser = h("span", { class: "flags" }, props.map(p => h("label", { title: (spec("climate", p) || {}).desc || "" },
    h("input", { type: "checkbox", checked: shown.includes(p), onchange: e => {
      const set = new Set(S.plot.props);
      e.target.checked ? set.add(p) : set.delete(p);
      S.plot.props = props.filter(x => set.has(x));
      renderResults();
    } }), p)));
  return h("div", { class: "res-block wide" }, h("h3", {}, "Weather at each step"),
    h("div", { class: "plot-tools" }, h("span", {}, "Object"), objSel),
    h("details", { class: "plot-tools" }, h("summary", {}, `Properties (${shown.length} of ${props.length})`), chooser),
    h("div", { class: "steps-plot-wrap" }, plotEl,
      h("div", { class: "hint" }, `${ser.times.length} recorded step(s)` + (r.steps > ser.times.length ? ` of ${r.steps} (every n-th step is kept)` : "")
        + ". Drag to zoom, double-click to reset; values of a second unit use the right axis.")));
}

function seriesSummary(r) {
  const rows = [];
  for (const [name, ser] of Object.entries(r.series || {})) {
    for (const [p, vals] of Object.entries(ser.columns)) {
      const xs = vals.filter(x => x !== null && Number.isFinite(x));
      if (!xs.length) continue;
      const sp = spec("climate", p) || {};
      const mean = xs.reduce((a, b) => a + b, 0) / xs.length;
      rows.push([name, p, sp.unit || "", fmtNum(Math.min(...xs), sp), fmtNum(mean, sp), fmtNum(Math.max(...xs), sp)]);
    }
  }
  return rows.length ? block("Weather summary", ["object", "property", "unit", "min", "mean", "max"], rows) : null;
}

const RESULT_COLUMNS = {
  climate: ["latitude", "longitude", "temperature", "humidity", "solar_global", "wind_speed", "pressure", "heat_index", "record.low", "record.high"],
  csv_reader: ["city_name", "state_name", "lat_deg", "long_deg", "timezone", "timezone_offset", "status", "low_temp", "high_temp"],
  weather: ["temperature", "humidity", "solar_direct", "solar_diffuse", "wind_speed", "pressure"],
};

function renderResults() {
  const box = $("#view-results");
  const r = S.state.result, report = sourceReport();
  if (!r) {
    box.replaceChildren(...[h("div", { class: "empty" }, h("div", { class: "big" }, "No run yet"),
      "Initialize loads the weather files; Run ▾ runs the model for its clock or a chosen time. Any edit clears the result."), report].filter(Boolean));
    return;
  }
  const kind = r.kind === "init" ? "Initialization" : "Run";
  const cards = h("div", { class: "cards" },
    card(kind, r.stopped ? "Stopped" : r.success ? "Done" : "Failed", r.success ? "ok" : "fail"),
    r.start ? card("Clock", `${r.start} → ${r.kind === "init" ? "(initialized only)" : r.stop}`) : null,
    r.kind === "run" ? card("Steps", String(r.steps ?? 0)) : null,
    card("Objects", String(Object.keys(r.objects || {}).length)),
    card("Elapsed", `${fmt(r.elapsed, 1)} s`));
  const kids = [cards];
  if (r.error) kids.push(h("div", { class: "notes" }, h("div", {}, r.error)));
  const grid = [];
  for (const t of S.meta.classes) {
    const objs = Object.entries(r.objects || {}).filter(([, o]) => o.class === t);
    if (!objs.length) continue;
    const keys = RESULT_COLUMNS[t];
    grid.push(block(`${S.meta.titles[t]} after the ${r.kind === "init" ? "initialization" : "run"}`,
      ["object", ...keys.map(k => { const sp = spec(t, k) || {}; return sp.unit ? `${k} ${sp.unit}` : k; })],
      objs.map(([n, o]) => [h("a", { href: "#", onclick: e => { e.preventDefault(); gotoObject(n); } }, n),
        ...keys.map(k => o.values[k] === undefined ? "–" : fmtValue(o.values[k], spec(t, k)))]), [], "wide"));
  }
  const plot = weatherPlot(r);
  if (plot) grid.push(plot);
  const summary = seriesSummary(r);
  if (summary) grid.push(summary);
  kids.push(h("div", { class: "res-grid" }, grid));
  kids.push(h("details", { open: !r.success }, h("summary", {}, "Run report"),
    h("pre", { class: "log" }, r.log || "(no output)")));
  if (report) kids.push(report);
  box.replaceChildren(...kids);
}
function card(k, v, cls) { return h("div", { class: "card" }, h("div", { class: "k" }, k), h("div", { class: "v " + (cls || "") }, v)); }
function cellKey(v) {
  if (typeof v === "number") return v;
  const t = (v instanceof Node ? v.textContent : String(v ?? "")).trim();
  const x = parseFloat(t);
  return Number.isFinite(x) ? x : (t === "" || t === "–" ? null : t);
}
function block(title, head, rows, cls = [], extra = "") {
  const trs = rows.map((r, i) => ({ i, keys: r.map(cellKey),
    el: h("tr", {}, r.map((v, j) => h("td", { class: (cls[i] || [])[j] || null }, v))) }));
  const tbody = h("tbody", {});
  const ths = head.map((x, j) => h("th", { class: "sortable", title: "Sort by this column (click again to reverse, a third time to restore)",
    onclick: () => {
      const cur = S.resSort[title];
      S.resSort[title] = !cur || cur.col !== j ? { col: j, dir: 1 } : cur.dir === 1 ? { col: j, dir: -1 } : null;
      apply();
    } }, x));
  function apply() {
    const st = S.resSort[title];
    const order = st && st.col < head.length ? [...trs].sort((a, b) => {
      const p = a.keys[st.col], q = b.keys[st.col];
      if (p === null || q === null) return (p === null) - (q === null) || a.i - b.i;
      return st.dir * compareKeys(p, q) || a.i - b.i;
    }) : trs;
    tbody.replaceChildren(...order.map(t => t.el));
    ths.forEach((th, j) => {
      th.classList.toggle("asc", !!st && st.col === j && st.dir === 1);
      th.classList.toggle("desc", !!st && st.col === j && st.dir === -1);
    });
  }
  apply();
  return h("div", { class: "res-block" + (extra ? ` ${extra}` : "") }, h("h3", {}, title), h("div", { class: "scroll" },
    h("table", {}, h("thead", {}, h("tr", {}, ths)), tbody)));
}

// ---------------------------------------------------------------- issues

// Error and warning lines of the last run, errors first; cleared with the result by any edit
function runMessages() {
  const r = S.state && S.state.result;
  return r && r.messages ? [...r.messages].sort((a, b) => (a.level === b.level ? 0 : a.level === "error" ? -1 : 1)) : [];
}

function renderIssues() {
  const box = $("#view-issues"), st = S.state, kids = [];
  const msgs = runMessages();
  if (msgs.length || (st.result && st.result.error)) {
    kids.push(h("h3", { class: "issue-group" }, `Last ${st.result.kind === "init" ? "initialization" : "run"}`));
    if (st.result.error) kids.push(h("div", { class: "issue", onclick: () => show("results") },
      h("span", { class: "lvl error" }, "error"), h("span", { class: "where" }, "run"), h("span", {}, st.result.error)));
    for (const m of msgs) {
      kids.push(h("div", { class: "issue", title: "Show the run report on the Results tab", onclick: () => show("results") },
        h("span", { class: `lvl ${m.level}` }, m.level), h("span", { class: "where" }, "run"), h("span", {}, m.message)));
    }
    kids.push(h("h3", { class: "issue-group" }, "Model"));
  }
  if (!st.issues.length) kids.push(h("div", { class: "empty" }, h("div", { class: "big" }, "No issues found"), "The model passes all checks."));
  const sorted = [...st.issues].sort((a, b) => (a.level === b.level ? 0 : a.level === "error" ? -1 : 1));
  for (const is of sorted) {
    const where = (is.object ? `${is.table} ${is.object}` : "model") + (is.column ? ` · ${is.column}` : "");
    kids.push(h("div", { class: "issue", onclick: () => is.object ? gotoObject(is.object, is.column) : show("settings") },
      h("span", { class: `lvl ${is.level}` }, is.level), h("span", { class: "where" }, where), h("span", {}, is.message)));
  }
  box.replaceChildren(...kids);
}

// ---------------------------------------------------------------- agent
// Agent sessions run on the server (climate/editor/claude.py), as in Arras
// PyPower; the page polls /api/claude while the tab is open or a session works.

const claudePanels = new Map();
let claudeTab = null;
let claudeSeen = 0;

function claudeBusy() { return !!(S.claude && S.claude.sessions.some(s => s.status !== "idle")); }

async function claudeAct(path, body) {
  try {
    const data = await api(path, body);
    S.claude = data.claude;
    setState(data);
    return data;
  } catch (err) { toast(err.message, true); throw err; }
}

async function pollClaude() {
  if (S.exited || conn.down || !S.state || (S.view !== "agent" && !claudeBusy())) return;
  let data;
  try { data = await api("/api/claude", undefined, { background: true }); } catch (_) { return; }
  const was = claudeBusy();
  S.claude = data.claude;
  const items = S.claude.sessions.flatMap(s => s.transcript);
  const ran = items.slice(claudeSeen).some(t => t.kind === "tool" && t.name === "run");
  claudeSeen = items.length;
  if (S.claude.revision !== S.state.revision || ran) setState(await api("/api/state", undefined, { background: true }));
  else { if (was !== claudeBusy()) renderChrome(); if (S.view === "agent") renderClaude(); }
}

function claudeToolText(t) {
  const args = t.input && Object.keys(t.input).length ? JSON.stringify(t.input) : "";
  return `${t.name}(${args.length > 120 ? args.slice(0, 117) + "…" : args})`;
}

function claudeLogItems(s) {
  const kids = s.transcript.map(t => {
    if (t.kind === "tool") {
      return h("details", { class: "tool" + (t.changed ? " changed" : "") + (t.ok === false ? " failed" : "") },
        h("summary", {}, (t.changed ? "✎ " : "· ") + claudeToolText(t)),
        h("pre", {}, JSON.stringify(t.input, null, 1)), h("pre", {}, t.result || ""));
    }
    return h("div", { class: "msg " + t.kind }, t.text);
  });
  if (!kids.length) kids.push(h("div", { class: "empty" }, "Ask Claude to change the model, e.g. ",
    h("i", {}, "\"read the weather from a TMY3 file for Seattle\""), " or ", h("i", {}, "\"interpolate the weather linearly\"")));
  if (s.status !== "idle") kids.push(h("div", { class: "working" }, s.status === "stopping" ? "Stopping…" : "Working…"));
  return kids;
}

function claudePanel(s) {
  const input = h("textarea", { placeholder: "Message Claude (Ctrl+Enter to send)", rows: 2 });
  const send = async () => {
    const text = input.value.trim();
    if (!text) return;
    try { await claudeAct("/api/claude/send", { id: s.id, text }); input.value = ""; } catch (_) { /* toast shown */ }
  };
  input.addEventListener("keydown", e => { if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) { e.preventDefault(); send(); } });
  const p = { input, n: -1, status: null };
  p.title = h("span", { class: "title" });
  p.meta = h("span", { class: "meta" });
  p.stop = h("button", { title: "Stop after the current step", onclick: () => claudeAct("/api/claude/stop", { id: s.id }).catch(() => {}) }, "Stop");
  p.send = h("button", { class: "primary", onclick: send }, "Send");
  p.sources = h("div", { class: "claude-sources" });
  p.log = h("div", { class: "claude-log" });
  p.el = h("div", { class: "claude-session" },
    h("div", { class: "claude-head" }, p.title, p.meta, p.stop),
    p.sources, p.log, h("div", { class: "claude-input" }, input, p.send));
  return p;
}

function renderClaude() {
  const c = S.claude;
  if (!c) { api("/api/claude").then(d => { S.claude = d.claude; renderClaude(); }).catch(err => toast(err.message, true)); return; }
  const model = $("#claude-model");
  if (!model.options.length) model.replaceChildren(...c.models.map(m => h("option", { value: m, selected: m === c.default_model }, m)));
  const root = $("#claude-root");
  if (!root.value && document.activeElement !== root) root.placeholder = c.default_root;
  root.disabled = !$("#claude-local").checked;
  const ready = c.available || agentHasKey();
  $("[data-action=claude-new]").disabled = !ready;
  $("#claude-hint").textContent = ready ? "Each change Claude makes is one undoable edit."
    : `No Anthropic API key: give one in Settings ▸ Agents, or set ANTHROPIC_API_KEY or put the key in ~/.anthropic and restart the ${APP_NAME} server.`;
  const box = $("#claude-sessions");
  const ids = new Set(c.sessions.map(s => s.id));
  if (!ids.has(claudeTab)) claudeTab = c.sessions.length ? c.sessions[c.sessions.length - 1].id : null;
  $("#claude-tabs").replaceChildren(...c.sessions.map(s => h("button", {
    class: s.id === claudeTab ? "active" : "", title: `${s.title} (${s.model})`,
    onclick: e => { if (!e.target.closest(".x")) { claudeTab = s.id; renderClaude(); claudePanels.get(s.id)?.input.focus(); } },
  }, h("span", { class: "status-dot" + (s.status !== "idle" ? " ok" : "") }), h("span", { class: "t" }, s.title),
    h("span", { class: "x", title: "Close this session", onclick: () => {
      if (confirm(`Close "${s.title}"? Its conversation is discarded; its edits stay.`)) claudeAct("/api/claude/delete", { id: s.id }).catch(() => {});
    } }, "×"))));
  for (const [id, p] of claudePanels) if (!ids.has(id)) { p.el.remove(); claudePanels.delete(id); }
  for (const s of c.sessions) {
    let p = claudePanels.get(s.id);
    if (!p) { p = claudePanel(s); claudePanels.set(s.id, p); }
    if (p.el.parentNode !== box) box.append(p.el);
    p.title.textContent = s.title; p.title.title = s.title;
    p.meta.textContent = `${s.model.replace(/^claude-/, "")} · ${s.edits} edit${s.edits === 1 ? "" : "s"}`;
    p.meta.title = `${s.usage.input_tokens} input / ${s.usage.output_tokens} output tokens`;
    p.sources.textContent = "Data: model" + (s.web ? " · web" : "") + (s.local ? ` · files in ${s.root}` : "");
    const working = s.status !== "idle";
    p.el.classList.toggle("running", working);
    const shown = s.id === claudeTab, wasShown = p.el.classList.contains("active");
    p.el.classList.toggle("active", shown);
    if (shown && !wasShown) p.n = -1;
    p.stop.disabled = s.status !== "running";
    p.send.disabled = working;
    if (p.n !== s.transcript.length || p.status !== s.status) {
      const atEnd = p.log.scrollHeight - p.log.scrollTop - p.log.clientHeight < 40;
      p.log.replaceChildren(...claudeLogItems(s));
      if (atEnd || p.n < 0) p.log.scrollTop = p.log.scrollHeight;
      p.n = s.transcript.length; p.status = s.status;
    }
  }
  if (!c.sessions.length) {
    if (!$(".empty", box)) box.replaceChildren(h("div", { class: "empty" }, h("div", { class: "big" }, "No agent sessions"),
      "Start one or more sessions above; each opens in its own tab and can read and edit this model, optionally using web or local data."));
  } else $$(":scope > .empty", box).forEach(e => e.remove());
}

async function newClaudeSession() {
  const local = $("#claude-local").checked, title = $("#claude-title").value;
  await claudeAct("/api/claude/new", { title: title.trim(), model: $("#claude-model").value,
    web: $("#claude-web").checked, local, root: local ? $("#claude-root").value.trim() : null, ...agentOptions() });
  if ($("#claude-title").value === title) $("#claude-title").value = "";
  const last = S.claude.sessions[S.claude.sessions.length - 1];
  if (last) { claudeTab = last.id; renderClaude(); claudePanels.get(last.id)?.input.focus(); }
}

// ---------------------------------------------------------------- actions

async function openFile(file) {
  const text = await file.text();
  await act("/api/open", { filename: file.name, text });
  afterOpen();
  toast(`Opened ${file.name} — use Save as to keep changes`);
}

async function openUrl(url) {
  await act("/api/open", { url });
  afterOpen();
  $("#open-url").value = "";
  toast(`Opened ${url.split("/").pop()} — use Save as to keep changes`);
}

function afterOpen() {
  S.pick = null;
  for (const t of S.meta.classes) S.selected[t] = new Set();
  S.view = S.meta.classes.find(t => objects(t).length) || "climate";
  renderChrome();
  renderView();
}

function confirmDiscard() { return !S.state.dirty || confirm("Discard unsaved changes?"); }

// Run progress while a run works in the background (GET /api/run/progress):
// its text and a Stop button in the busy indicator, as Arras PyPower follows a solve.
const RUN_POLL = 1000;
function followRun() {
  const stop = async () => {
    const b = $("#busy .busy-stop");
    b.disabled = true;
    try { await api("/api/run/stop", {}, { background: true }); busy.detail = "stopping"; busyRefresh(); }
    catch (e) { toast(e.message, true); b.disabled = false; }
  };
  return new Promise(resolve => {
    let fails = 0;
    const poll = async () => {
      let p = null;
      try { p = await api("/api/run/progress", undefined, { background: true }); fails = 0; }
      catch (err) { if (err.network || ++fails > 30) return resolve({ running: false, outcome: "error", error: err.message }); }
      if (p && !p.running) return resolve(p);
      if (p) { busy.detail = p.text || ""; busy.stop = p.stoppable && !p.stopping ? stop : null; busyRefresh(); }
      setTimeout(poll, RUN_POLL);
    };
    setTimeout(poll, 150);
  }).finally(() => {
    busy.detail = ""; busy.stop = null;
    const b = $("#busy .busy-stop"); b.disabled = false; b.hidden = true;
  });
}

async function runModel(kind, duration, { resume = false } = {}) {
  const trigger = kind === "init" ? $("#init-btn") : $("#run-btn");
  const caret = trigger.querySelector(".caret"), was = caret.textContent;
  S.running = true;
  trigger.classList.add("solving");
  caret.textContent = "●";
  renderChrome();
  const id = busyStart("/api/run");
  busy.items.get(id).background = true;
  const view0 = S.view;
  try {
    if (!resume) await act("/api/run", { kind, duration });
    const p = await followRun();
    setState(await api("/api/state", undefined, { background: true }));
    if (p.outcome === "discarded") return toast("The run finished, but the model changed while it ran, so its result was discarded: run it again", true);
    const r = S.state.result;
    if (!r) return toast(p.error || "the run failed", true);
    const what = r.kind === "init" ? "Initialization" : `Run (${r.steps} steps)`;
    const nwarn = (r.messages || []).filter(m => m.level === "warning").length, nerr = (r.messages || []).filter(m => m.level === "error").length;
    toast(r.stopped ? `${what} stopped — the model is unchanged`
      : r.success ? `${what} done` + (nwarn ? ` with ${nwarn} warning(s) — see Issues` : "")
      : `${what} failed${nerr ? ` with ${nerr} error(s)` : ""} — see Issues and Results`, !r.success);
    if (S.view === view0 && !S.meta.classes.includes(S.view)) show("results");
    else if (S.view === view0) renderInspector();
  } catch (_) { /* toast shown */ }
  finally {
    busyEnd(id);
    S.running = false;
    trigger.classList.remove("solving");
    caret.textContent = was;
    renderChrome();
  }
}

const DURATION_NAMES = { clock: "Model clock (starttime to stoptime)", day: "One day from starttime", week: "One week from starttime",
  month: "One month from starttime", year: "One year from starttime" };
function buildRunMenu() {
  const clock = S.state && S.state.model.clock;
  $("#run-menu").replaceChildren(h("div", { class: "sep" }, "Run for"),
    ...S.meta.durations.map(d => h("button", { "data-action": "run", "data-kind": "run", "data-duration": d, role: "menuitem",
      title: d === "clock" && clock && clock.starttime ? `${clock.starttime} to ${clock.stoptime}` : null }, DURATION_NAMES[d] || d)));
}

async function onAction(btn) {
  const a = btn.dataset.action;
  closeMenus();
  try {
    if (a === "new-empty") { if (confirmDiscard()) { await act("/api/new", {}); afterOpen(); } }
    else if (a === "template") { if (confirmDiscard()) { await act("/api/new", { template: btn.dataset.name }); afterOpen(); } }
    else if (a === "open") { if (confirmDiscard()) $("#file-input").click(); }
    else if (a === "save") await saveTo(null);
    else if (a === "save-as") {
      const path = prompt("Save to this path on the server machine (.glm or .json):", S.state.path || `${S.state.model.name}.glm`);
      if (path) await saveTo(path);
    }
    else if (a === "download") downloadUrl(`/api/export?format=${btn.dataset.format}`);
    else if (a === "undo") await act("/api/undo");
    else if (a === "redo") await act("/api/redo");
    else if (a === "run") await runModel(btn.dataset.kind, btn.dataset.duration || null);
    else if (a === "add-row") await addObject();
    else if (a === "dup-row") await duplicateObjects();
    else if (a === "del-rows") await deleteObjects(objects(S.view).map(o => o.name).filter(n => S.selected[S.view].has(n)));
    else if (a === "import-rows") $("#table-input").click();
    else if (a === "export-rows") await exportObjects();
    else if (a === "claude-new") await newClaudeSession();
    else if (a === "exit") await exitServer();
  } catch (_) { /* toast already shown */ }
}

function downloadUrl(url) {
  const a = h("a", { href: url, download: "" });
  document.body.appendChild(a);
  a.click();
  a.remove();
}

async function saveTo(path) {
  const body = path ? { path } : {};
  let messages = [];
  try {
    const state = await api("/api/save", body);
    messages = state.messages || [];
    setState(state);
  } catch (err) {
    if (!err.confirm) return toast(err.message, true);
    if (!confirm(`${err.message}.\n\nSave anyway? Use Save as to keep the original.`)) return;
    let state = null;
    try { state = await api("/api/save", { ...body, ...(err.retry || { force: true }) }); }
    catch (again) { return toast(again.message, true); }
    messages = state.messages || [];
    setState(state);
  }
  toast(messages.length ? `Saved ${S.state.path}: ${messages.join("; ")}` : `Saved ${S.state.path}`, messages.length > 0);
}

// Folder chooser (#folder-menu), as in Arras PyPower
function splitPath(path) {
  const i = Math.max(path.lastIndexOf("/"), path.lastIndexOf("\\"));
  return { dir: path.slice(0, i + 1), base: path.slice(i + 1) };
}
async function toggleFolderMenu() {
  const menu = $("#folder-menu"), open = menu.classList.contains("open");
  closeMenus();
  if (open) return;
  menu.replaceChildren(h("div", { class: "note" }, "Reading folder…"));
  menu.classList.add("open");
  await showFolder(null);
}
async function showFolder(path) {
  const menu = $("#folder-menu");
  let ls;
  try { ls = await api("/api/folders", path ? { path } : {}); }
  catch (err) { closeMenus(); return toast(err.message, true); }
  const sep = ls.path.includes("\\") && !ls.path.includes("/") ? "\\" : "/";
  const join = (dir, n) => dir.endsWith(sep) ? dir + n : dir + sep + n;
  const go = p => e => { e.stopPropagation(); showFolder(p); };
  const choose = async e => { e.stopPropagation(); closeMenus(); await act("/api/folder", { path: ls.path }).catch(() => {}); };
  menu.replaceChildren(
    h("div", { class: "sep" }, "Folder"),
    h("div", { class: "cwd", title: ls.path }, ls.path),
    h("div", { class: "list" },
      ls.parent ? h("button", { onclick: go(ls.parent), title: ls.parent }, "↑ ..") : null,
      ls.folders.map(f => h("button", { onclick: go(join(ls.path, f)) }, f + sep)),
      ls.files.map(f => h("div", { class: "file" }, f)),
      ls.folders.length || ls.files.length ? null : h("div", { class: "note" }, "No folders or model files")),
    h("div", { class: "foot" }, h("span", { class: "note" }, "Save and Save as write here"),
      h("button", { onclick: choose, title: ls.path }, "Use this folder")));
}

async function exitServer() {
  if (conn.down) return closeWindow(`${APP_NAME} server stopped`);
  const msg = S.state.dirty ? `The model has unsaved changes that will be lost.\n\nStop the ${APP_NAME} server anyway?`
    : `Stop the ${APP_NAME} server? The editor will stop working until you run arras --edit again.`;
  if (!confirm(msg)) return;
  try { await api("/api/exit", {}); }
  catch (err) { if (!err.network) return toast(err.message, true); }
  closeWindow(`${APP_NAME} server stopped`);
}

function closeWindow(title) {
  S.exited = true;
  conn.down = false;
  clearInterval(conn.timer);
  clearInterval(conn.poll);
  const d = $("#server-down");
  if (d && d.open) d.close();
  document.body.replaceChildren(h("div", { class: "stopped" }, h("h1", {}, title),
    h("p", {}, "You can close this tab. Run arras --edit to start the editor again.")));
  document.title = `${APP_NAME} (stopped)`;
  window.close();
}

// Server watch (as in Arras PyPower): GET /api/ping every PING_INTERVAL ms; a
// server that does not answer opens #server-down; one with another instance
// was restarted, and the page reloads from it.
const PING_INTERVAL = 5000, PING_TIMEOUT = 10000, DOWN_POLL = 2000;
const conn = { down: false, timer: null, checking: false, poll: null, since: 0, forbidden: false };

async function ping() {
  const ctl = new AbortController();
  const t = setTimeout(() => ctl.abort(), PING_TIMEOUT);
  try {
    const res = await fetch("/api/ping", { signal: ctl.signal, cache: "no-store" });
    if (res.status === 403) return { forbidden: true };
    return res.ok ? await res.json() : null;
  } catch (_) { return null; }
  finally { clearTimeout(t); }
}
async function watchServer() {
  if (S.exited || conn.down || conn.checking || !S.meta) return;
  conn.checking = true;
  let p;
  try { p = await ping(); } finally { conn.checking = false; }
  if (S.exited || conn.down) return;
  if (!p || p.forbidden) serverDown();
  else if (p.instance !== S.meta.instance) serverBack(p);
}
function serverDown() {
  if (conn.down || S.exited || !S.meta) return;
  conn.down = true;
  conn.since = Date.now();
  document.title = `${APP_NAME} (not responding)`;
  showServerDialog();
  let waiting = false;
  conn.poll = setInterval(async () => {
    const status = () => { const el = $("#server-down .status"); if (el) el.textContent = waitingText(); };
    status();
    if (waiting || S.exited) return;
    waiting = true;
    const p = await ping();
    waiting = false;
    conn.forbidden = !!(p && p.forbidden);
    status();
    if (p && !p.forbidden && conn.down && !S.exited) serverBack(p);
  }, DOWN_POLL);
}
function serverBack(p) {
  clearInterval(conn.poll); conn.poll = null;
  const d = $("#server-down");
  if (d.open) d.close();
  if (p.instance !== S.meta.instance) {
    try { if (S.state && S.state.dirty) sessionStorage.setItem("arras-climate.restarted", "1"); } catch (_) { /* no storage */ }
    S.exited = true;
    location.reload();
    return;
  }
  conn.down = false;
  api("/api/state", undefined, { background: true }).then(setState).catch(() => {});
  toast(`Connected to the ${APP_NAME} server again`);
}
function serverCommand() {
  const q = a => /^[\w@%+=:,./\\-]+$/.test(a) ? a : `"${a.replace(/"/g, '\\"')}"`;
  const args = ["python", "-m", "climate.editor", "serve"];
  if (S.state && S.state.path) args.push(q(S.state.path));
  if (location.port && location.port !== "8050") args.push("--port", location.port);
  if (!["localhost", "127.0.0.1", "[::1]"].includes(location.hostname)) args.push("--host", location.hostname);
  if (S.meta && S.meta.token) args.push("--token", S.meta.token);
  args.push("--no-browser");
  return args.join(" ");
}
const waitingText = () => conn.forbidden
  ? `A ${APP_NAME} server answers at ${location.host} but refuses this page's session token: it was started with another token. Open the URL it printed, or stop it and run the restart command.`
  : `Waiting for the server to answer… (${Math.round((Date.now() - conn.since) / 1000)} s)`;
const exitButton = () => h("button", { onclick: () => closeWindow(`${APP_NAME} server not responding`) }, "Exit browser window");
function showServerDialog() {
  const d = $("#server-down"), dirty = S.state && S.state.dirty;
  d.replaceChildren(...[
    h("h2", { id: "server-down-title" }, `${APP_NAME} server not responding`),
    h("p", {}, `This page cannot reach the ${APP_NAME} server at ${location.host}. The server may have stopped, or it may be too busy to answer. The editor continues when it answers again.`),
    dirty ? h("p", { class: "warn" }, "The model has unsaved changes. The server holds them: if it stopped, they are lost.") : null,
    h("p", { class: "status" }, waitingText()),
    h("div", { class: "actions" }, h("button", { onclick: showRestart, title: "Show how to start the server again" }, "Restart server"), exitButton())].filter(Boolean));
  if (!d.open) d.showModal();
  d.querySelector("button").focus();
}
function showRestart() {
  const d = $("#server-down"), cmd = serverCommand();
  const copy = h("button", { onclick: () => { navigator.clipboard.writeText(cmd).then(() => { copy.textContent = "Copied"; }, () => toast("Copy the command by hand", true)); } }, "Copy");
  d.replaceChildren(
    h("h2", { id: "server-down-title" }, `Restart the ${APP_NAME} server`),
    h("p", {}, "A web page cannot start programs on your computer, so run this command in a terminal on the server machine:"),
    h("div", { class: "command" }, h("code", {}, cmd), navigator.clipboard ? copy : null),
    h("p", {}, "This page reconnects as soon as the server answers, and reloads the model the new server opens."),
    h("p", { class: "status" }, waitingText()),
    h("div", { class: "actions" }, h("button", { onclick: showServerDialog }, "Back"), exitButton()));
  if (!d.open) d.showModal();
}

// About dialog (click the editor name in the top bar)
function linkify(text) {
  const out = [], re = /\[([^\]]+)\]\((https?:\/\/[^\s)]+)\)|(https?:\/\/[^\s)<>]+)/g;
  let at = 0, m;
  while ((m = re.exec(text))) {
    out.push(text.slice(at, m.index));
    const url = m[2] || m[3];
    out.push(h("a", { href: url, target: "_blank", rel: "noopener" }, m[1] || url));
    at = re.lastIndex;
  }
  out.push(text.slice(at));
  return out;
}
function showAbout() {
  const a = S.meta.about || {}, d = $("#about");
  const link = url => url ? h("a", { href: url, target: "_blank", rel: "noopener" }, url) : "—";
  const row = (label, value) => [h("dt", {}, label), h("dd", {}, value)];
  const paras = (a.funding || "").split(/\n\s*\n/).map(p => p.trim()).filter(Boolean);
  const close = h("button", { onclick: () => d.close() }, "Close");
  d.replaceChildren(
    h("h2", { id: "about-title" }, APP_NAME, h("span", { class: "ver" }, a.version || S.meta.version || "")),
    a.summary ? h("p", { class: "summary" }, linkify(a.summary)) : null,
    h("dl", {},
      row("Copyright", (a.copyright && a.copyright.length) ? a.copyright.join("\n") : "—"),
      row("License", a.license_url ? h("a", { href: a.license_url, target: "_blank", rel: "noopener" }, a.license || a.license_url) : (a.license || "—")),
      row("Source code", link(a.repository)), row("Documentation", link(a.documentation)), row("Issues", link(a.issues))),
    h("div", { class: "funding" }, h("h3", {}, "Funding acknowledgment"),
      paras.length ? paras.map(p => h("p", {}, linkify(p.replace(/\s*\n\s*/g, " ")))) : h("p", { class: "none" }, "None given.")),
    h("div", { class: "close-row" }, close));
  d.showModal();
  close.focus();
}

function closeMenus() { $$(".dropdown.open").forEach(d => d.classList.remove("open")); }

async function init() {
  S.meta = await api("/api/meta");
  for (const t of S.meta.classes) S.selected[t] = new Set();
  // one tab per class, before Results (in place of Arras PyPower's Network, Case and Multistep tabs)
  const first = $("#tabs").firstElementChild;
  for (const t of S.meta.classes) {
    first.before(h("button", { "data-view": t, title: `${S.meta.titles[t]}: the ${t} objects of the model` },
      S.meta.titles[t], " ", h("span", { class: "count", "data-count": t })));
  }
  $("#template-list").replaceChildren(...Object.entries(S.meta.templates).map(([n, desc]) =>
    h("button", { "data-action": "template", "data-name": n, title: desc }, desc.charAt(0).toUpperCase() + desc.slice(1))));
  $("#about").addEventListener("click", e => {
    const r = e.currentTarget.getBoundingClientRect();
    if (e.target === e.currentTarget && (e.clientX < r.left || e.clientX > r.right || e.clientY < r.top || e.clientY > r.bottom)) e.currentTarget.close();
  });
  document.addEventListener("click", e => {
    if (e.target.closest("#model-path")) return toggleFolderMenu();
    if (e.target.closest("#brand")) { closeMenus(); return showAbout(); }
    const m = e.target.closest("[data-menu]");
    if (m) {
      const d = $("#" + m.dataset.menu), open = d.classList.contains("open");
      closeMenus();
      if (!open) { if (m.dataset.menu === "run-menu") buildRunMenu(); d.classList.add("open"); d.querySelector("input[type=url]")?.focus(); }
      return;
    }
    const b = e.target.closest("[data-action]");
    if (b) return onAction(b);
    const tab = e.target.closest("[data-view]");
    if (tab) return show(tab.dataset.view);
    if (!e.target.closest(".dropdown")) closeMenus();
  });
  $("#table-input").addEventListener("change", e => {
    const f = e.target.files[0]; e.target.value = "";
    if (f) importObjects(f).catch(() => { /* toast shown */ });
  });
  $("#open-url-form").addEventListener("submit", e => {
    e.preventDefault();
    const url = $("#open-url").value.trim();
    if (!url || !confirmDiscard()) return;
    closeMenus();
    openUrl(url).catch(() => { /* toast shown */ });
  });
  $("#file-input").addEventListener("change", e => { const f = e.target.files[0]; e.target.value = ""; if (f) openFile(f).catch(() => {}); });
  $("#filter").addEventListener("input", e => { S.filter = e.target.value; renderTable(S.view); });
  $("#all-columns").addEventListener("change", e => {
    S.allColumns = e.target.checked;
    try { localStorage.setItem("arras-climate.all-columns", S.allColumns ? "1" : "0"); } catch (_) { /* storage unavailable */ }
    renderTable(S.view);
  });
  const name = $("#model-name");
  name.addEventListener("change", () => act("/api/global", { key: "name", value: name.value }).catch(() => renderChrome()));
  name.addEventListener("keydown", e => { if (e.key === "Enter") name.blur(); });
  document.addEventListener("keydown", e => {
    const mod = e.ctrlKey || e.metaKey;
    if (mod && e.key.toLowerCase() === "s") { e.preventDefault(); onAction(S.state.path ? $("[data-action=save]") : $("[data-action=save-as]")); }
    const inField = ["INPUT", "SELECT", "TEXTAREA"].includes(document.activeElement.tagName);
    if (mod && e.key.toLowerCase() === "z" && !inField) { e.preventDefault(); act(e.shiftKey ? "/api/redo" : "/api/undo").catch(() => {}); }
    if (e.key === "Escape" && !inField && S.pick) pick(null);
  });
  window.addEventListener("beforeunload", e => { if (S.state && S.state.dirty && !S.exited) { e.preventDefault(); e.returnValue = ""; } });
  $("#claude-local").addEventListener("change", e => { $("#claude-root").disabled = !e.target.checked; });
  setInterval(pollClaude, 1000);
  $("#server-down").addEventListener("cancel", e => e.preventDefault());
  conn.timer = setInterval(watchServer, PING_INTERVAL);
  try {
    if (sessionStorage.getItem("arras-climate.restarted")) {
      sessionStorage.removeItem("arras-climate.restarted");
      setTimeout(() => toast(`The ${APP_NAME} server was restarted: unsaved changes made before it stopped were lost`, true), 500);
    }
  } catch (_) { /* no storage */ }
  S.state = await api("/api/state");
  S.view = S.meta.classes.find(t => objects(t).length) || "climate";
  setState(S.state);
  // ?view=NAME opens that tab (a class name, results, issues, agent, settings)
  const qs = new URLSearchParams(location.search), view = qs.get("view");
  if (view && $(`#tabs [data-view="${CSS.escape(view)}"]`)) show(view);
  // a run still running (page reloaded meanwhile): follow it
  api("/api/run/progress", undefined, { background: true }).then(p => {
    if (p.running) runModel(p.kind, null, { resume: true }).catch(() => {});
  }).catch(() => {});
}

busyRefresh();
init().catch(err => toast(err.message, true)).finally(() => busyEnd(0));
