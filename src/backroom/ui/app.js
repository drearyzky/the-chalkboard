"use strict";
// Talks to Python only through window.pywebview.api (BackroomApi). No network, no remote assets.

let api = null;
const $ = (sel) => document.querySelector(sel);
const DEFAULT_COLOURS = { primary: "#14202B", secondary: "#FF6B1A" };
const state = { view: "squad", team: 0, squad: [], xi: [], staffRows: [], sort: { squad: [], staff: [] }, prefs: null, save: null, panel: null };

/* ---------- small helpers ---------- */
function esc(v) {
  return String(v).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
}
function fmt(v) { return v === null || v === undefined || v === "" ? "—" : v; }
function cell(v) { return v === null || v === undefined ? '<span class="dash">—</span>' : esc(v); }
// Attribute colours: red is poor, green is good, everything between stays neutral.
function bandClass(v) { return v <= 9 ? "v-bad" : v <= 14 ? "v-mid" : "v-good"; }
function band(v) {
  if (v === null || v === undefined) return '<span class="dash">—</span>';
  return `<span class="${bandClass(v)}">${esc(v)}</span>`;
}
// Injury proneness: lower is better, so the colours run the other way.
function injuryBand(v) {
  if (v === null || v === undefined) return '<span class="dash">—</span>';
  return `<span class="${bandClass(21 - v)}">${esc(v)}</span>`;
}
function words(id) { return id ? id.replace(/_/g, " ").replace(/^\w/, (c) => c.toUpperCase()) : "—"; }
function area(a) {
  if (!a) return "—";
  if (a === "Set_Pieces") return "Set pieces";
  const [main, sub] = a.split("_");
  return sub ? `${main} (${sub.toLowerCase()})` : main;
}
function stars(n) {
  if (n === null || n === undefined) return '<span class="dash">—</span>';
  const full = Math.floor(n), half = n - full >= 0.5;
  return `<span class="stars" title="${n} stars (estimate)">${"★".repeat(full)}${half ? "½" : ""}</span>`;
}
function ago(ts) {
  const d = new Date(ts * 1000);
  return d.toLocaleDateString(undefined, { day: "numeric", month: "short" }) + " " + d.toLocaleTimeString(undefined, { hour: "2-digit", minute: "2-digit" });
}

/* ---------- club colour theme ---------- */
function rgb(hex) { const n = parseInt(hex.slice(1), 16); return [(n >> 16) & 255, (n >> 8) & 255, n & 255]; }
function hex(c) { return "#" + c.map((x) => Math.round(Math.max(0, Math.min(255, x))).toString(16).padStart(2, "0")).join(""); }
function mix(a, b, t) { const x = rgb(a), y = rgb(b); return hex(x.map((v, i) => v + (y[i] - v) * t)); }
function luminance(h) {
  return rgb(h).map((v) => { v /= 255; return v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4; })
    .reduce((s, v, i) => s + v * [0.2126, 0.7152, 0.0722][i], 0);
}
function contrast(a, b) { const [x, y] = [luminance(a), luminance(b)].sort((m, n) => n - m); return (x + 0.05) / (y + 0.05); }
function readableOn(bg) { return contrast(bg, "#FFFFFF") >= contrast(bg, "#000000") ? "#FFFFFF" : "#000000"; }  // pure ends: never below 4.58:1

// Player magnets: fill = club's first colour, ring = second. The ring must stand out from the fill and from the
// slate board; when it would not (same or near colours, or a ring as dark as the board), it is drawn in chalk white.
// Judged by colour difference, not brightness: Northbridge's red and blue are equally dark yet clearly different.
const BOARD = "#1A2420", CHALK = "#ECEBE4";
function colourGap(a, b) {
  const n = (h) => [1, 3, 5].map((i) => parseInt(h.slice(i, i + 2), 16));
  const [x, y] = [n(a), n(b)];
  return Math.hypot(x[0] - y[0], x[1] - y[1], x[2] - y[2]);
}
function magnetColours(c) {
  const ringOk = colourGap(c.primary, c.secondary) >= 90 && colourGap(c.secondary, BOARD) >= 70;
  return { fill: c.primary, ring: ringOk ? c.secondary : CHALK, text: readableOn(c.primary),
           note: ringOk ? "" : "These colours are too close to each other or to the board, so the magnets get a chalk-white ring." };
}

// The board stays slate whatever the club; the club's own colours go on the player magnets and the crest.
function applyTheme(colours) {
  const ok = (v) => typeof v === "string" && /^#[0-9A-Fa-f]{6}$/.test(v);
  const c = colours && ok(colours.primary) && ok(colours.secondary) ? colours : DEFAULT_COLOURS;
  const root = document.documentElement.style;
  root.setProperty("--club", c.primary);
  root.setProperty("--club-2", c.secondary);
  root.setProperty("--on-club", readableOn(c.primary));
  root.setProperty("--club-ring", magnetColours(c).ring);
}

/* ---------- state, header, navigation ---------- */
async function refreshState() {
  const st = await api.get_state();
  if (!st.ok) return st;
  state.prefs = st.prefs;
  state.save = st.save;
  applyTheme(st.prefs && st.prefs.colours);
  if (st.save) {
    $("#club-name").textContent = st.save.club_name;
    const file = st.save.path.split(/[\\/]/).pop();
    $("#save-meta").textContent = `${st.save.game_date} in game, from ${file}`;
    api.get_office().then((o) => setOfficeBadge(o.ok ? o.due : 0)).catch(() => {});   // badge: promises due soon
  }
  return st;
}

function show(view) {
  state.view = view;
  document.querySelectorAll(".view").forEach((v) => (v.hidden = v.id !== `view-${view}`));
  document.querySelectorAll(".rail-item").forEach((b) => b.classList.toggle("is-on", b.dataset.view === view));
  closePanel();
  endTour(false);
  const loads = { squad: loadSquad, staff: loadStaff, backroom: loadBackroom, scouting: loadScouting, matches: loadMatches, nextmatch: loadNextMatch, office: loadOffice };
  if (view === "staff" && !$("#coach-grid").hidden) loadCoachGrid();
  Promise.resolve(loads[view] && loads[view]()).catch(() => {}).then(() => {
    if (state.view === view && shouldTour(view, (state.prefs && state.prefs.tours_seen) || [], !!state.save, tourBusy())) startTour(view);
  });
}

/* ---------- loading a save ---------- */
function paintLoading(s) {
  $("#loading-pct").textContent = $("#loading-fill").style.width = `${s.percent}%`;
  $("#loading-bar").setAttribute("aria-valuenow", s.percent);
  const caption = `${s.message}…`;
  if ($("#loading-cap").textContent !== caption) $("#loading-cap").textContent = caption;   // screen readers read each one once
}
let focusBeforeLoad = null;
function showLoading(on) {   // while it shows, nothing behind it can be clicked or reached with the keyboard
  if (on) focusBeforeLoad = document.activeElement;
  for (const el of document.body.children) if (el !== $("#loading")) el.inert = on;
  $("#loading").hidden = !on;
  if (on) $("#loading").focus(); else if (focusBeforeLoad) focusBeforeLoad.focus();
}

async function startLoad(path, statusEl) {
  statusEl.textContent = "";
  statusEl.classList.remove("ok", "bad");
  paintLoading({ percent: 0, message: "Opening your save" });
  showLoading(true);
  try {
    const res = await api.start_load(path);
    let s = res;
    while (res.ok) {
      try { s = await api.load_status(res.job_id); } catch (e) { s = { state: "error", message: "Lost contact with the loader. Try again." }; }
      if (s.state !== "running") break;
      paintLoading(s);
      await new Promise((r) => setTimeout(r, 300));
    }
    if (s.state !== "done") {
      statusEl.textContent = s.message || s.error || "Could not load this save."; statusEl.classList.add("bad");
      return false;
    }
    paintLoading({ percent: 100, message: "Setting up the board" });
    statusEl.textContent = `Loaded ${s.club_name}.`; statusEl.classList.add("ok");
    state.poolRows = null; $("#pool-table").innerHTML = ""; $("#pool-count").textContent = "";   // results belonged to the previous save
    state.coaches = null; $("#coach-table").innerHTML = ""; $("#coach-count").textContent = "";
    if (!$("#coach-grid").hidden) loadCoachGrid();   // the grid on screen belonged to the previous save
    await refreshState();
    autoReadPool();   // not awaited: the squad shows straight away
    return true;
  } finally {
    showLoading(false);
  }
}

// A save whose players haven't been read for its game date gets them read in the background after loading.
function shouldAutoRead(p) { return !!(p && p.ok && !p.busy && (!p.count || (p.missing || []).length)); }
// What Scouting adds under the player count: a read in progress, or the parts of the last read that failed.
function poolNote(p) {
  if (p.busy) return "All players are being read…";
  const miss = p.missing || [];
  if (!miss.length) return "";
  const what = miss.map((k) => (k === "league" ? "League stats (ranks, top-5 comparison)" : "every club's staff (coach search)"));
  return `${what.join(" and ")} could not be read. Press Read again.`;
}
async function autoReadPool() {
  let p = await api.get_pool();
  while (p && p.ok && p.busy) {   // a read for another save or date is still running: wait, then check again
    await new Promise((r) => setTimeout(r, 2000));
    p = await api.get_pool();
  }
  if (!shouldAutoRead(p)) return;
  $("#load-status").textContent = "You can use the app now. All players are still being read for Scouting, the top-5 comparison and coach search…";
  await readPool();
  $("#load-status").textContent = "";
}

async function loadFromTopbar() {
  const pick = await api.pick_save_file();
  if (!pick.ok || !pick.path) return;
  if (await startLoad(pick.path, $("#load-status"))) {
    setTimeout(() => { if ($("#load-status").textContent.startsWith("Loaded")) $("#load-status").textContent = ""; }, 4000);
    show(["squad", "staff"].includes(state.view) ? state.view : "squad");
  }
}

/* ---------- pitches ---------- */
// Rows top to bottom: ST, AM, M, DM/WB, D, GK. Lanes left to right: L, LC, C, RC, R.
const ROW = { ST: 1, AM: 2, M: 3, DM: 4, WB: 4, D: 5, GK: 6 };
function splitPos(code) {
  if (!code) return null;
  if (code === "GK" || code === "DM" || code === "ST") return { line: code, side: "C" };
  const m = code.match(/^(WB|AM|D|M)([RLC])$/);
  return m ? { line: m[1], side: m[2] } : null;
}
function centreLanes(n) { return n === 1 ? [3] : n === 2 ? [2, 4] : n === 3 ? [2, 3, 4] : [1, 2, 4, 5]; }

// Where each man goes: { man, row, lane }. Centre spots use the side the save records (R/L);
// without it, FM's slot order runs right to left, so the first man in a group takes the rightmost lane.
const SIDE_RANK = { L: 0, R: 2 };
function placeMen(men, key) {
  const groups = {};
  men.forEach((m) => {
    const p = splitPos(m[key]);
    if (!p) return;
    const g = `${p.line}|${p.side}`;
    (groups[g] = groups[g] || []).push(m);
  });
  const out = [];
  Object.entries(groups).forEach(([g, list]) => {
    const [line, side] = g.split("|");
    if (side !== "C") { list.forEach((m) => out.push({ man: m, row: ROW[line], lane: side === "L" ? 1 : 5 })); return; }
    const hasSides = list.some((m) => m[`${key}_side`]);
    const ordered = hasSides
      ? [...list].sort((x, y) => (SIDE_RANK[x[`${key}_side`]] ?? 1) - (SIDE_RANK[y[`${key}_side`]] ?? 1))
      : [...list].reverse();
    const lanes = centreLanes(ordered.length);
    ordered.forEach((m, i) => out.push({ man: m, row: ROW[line], lane: lanes[i] || 3 }));
  });
  return out.sort((x, y) => men.indexOf(x.man) - men.indexOf(y.man));
}

// XI strength: the average of the players' best estimated role stars at their positions (not FM's own rating).
function xiRating(s, ph) {
  if (!s || s[ph] === null || s[ph] === undefined) return "";
  const missing = s.slots - s[`${ph}_known`];
  const note = missing ? `, ${missing} without an estimate (out of position or unknown)` : "";
  return `<span class="xi-rating" title="Average estimated role stars of the XI${esc(note)}">${stars(Math.round(s[ph] * 2) / 2)} ${s[ph].toFixed(1)}</span>`;
}

// A suggested board's empty slot (nobody in that squad can play there) vs an unknown player in the real XI.
function chipName(man) { return man.name || (man.player_id ? "?" : "No fit"); }
function drawPitch(el, men, key) {
  const chips = placeMen(men, key).map(({ man, row, lane }) => {
    const st = man[`${key}_stars`], role = man[`${key}_role`];
    const src = man[`${key}_role_source`] === "tactic" ? "your tactic's role" : "the app's best guess at a role";
    const tip = `${chipName(man)}: ${role ? `${role} (${src}), ${st} stars (estimate)` : "no estimate at this position"}`;
    return `<button class="chip" data-player="${man.player_id}" style="grid-row:${row};grid-column:${lane}" title="${esc(tip)}">
       <span class="chip-pos">${esc(man[key])}</span><span class="chip-name">${esc(chipName(man))}</span>` +
      `<span class="chip-stars">${st === null || st === undefined ? "?" : `${st}★`}</span></button>`;
  });
  el.innerHTML = `<span class="box top"></span><span class="box bottom"></span>${chips.join("")}`;
  el.querySelectorAll(".chip").forEach((b) => b.addEventListener("click", () => {
    if (+b.dataset.player) openPlayer(+b.dataset.player);   // an empty "No fit" spot has no player
  }));
}

/* ---------- sorting ---------- */
// FM's order: back to front, right to left within a line.
const POS_ORDER = ["GK", "DR", "DC", "DL", "WBR", "DM", "WBL", "MR", "MC", "ML", "AMR", "AMC", "AML", "ST"];
function posRank(code) { const i = POS_ORDER.indexOf(code); return i < 0 ? 99 : i; }
function bestPosRank(list) { return Math.min(99, ...(list || []).map(posRank)); }
// Squad: 0 first team, 1 B team, 2 youth, 3 other, worked out from the team's name when the save loads
// (FM renumbers its teams between saves). Older databases without it fall back to the 2026 numbering.
function teamRank(r) {
  if (r.squad !== null && r.squad !== undefined) return r.squad;
  const slot = r.team_slot;
  return slot === null || slot === undefined || slot === 0 ? 0 : slot === 2 ? 1 : slot === 1 ? 2 : 3;
}
function tabOf(r) { return Math.min(teamRank(r), 2); }
const TEAM_TAG = ["", "B team", "U19", "Other"];
const JOB_ORDER = ["president", "chairman", "director", "director_of_football", "technical_director", "head_of_youth_development", "loan_manager",
  "manager", "assistant_manager", "coach", "fitness_coach", "goalkeeping_coach", "set_piece_coach",
  "physio", "doctor", "sports_scientist", "head_performance_analyst", "performance_analyst", "chief_data_analyst",
  "recruitment_analyst", "chief_scout", "scout"];
function jobRank(job) { const i = JOB_ORDER.indexOf(job); return i < 0 ? 98 : i; }
const DEFAULT_SORT = { squad: [{ key: "pkd_ip", dir: "asc" }], staff: [{ key: "job", dir: "asc" }], pool: [], loans: [{ key: "name", dir: "asc" }], coaches: [] };

// A column: key, label, render(row), and optional align, title, sortVal(row), first ("asc" or "desc", default "desc").
function col(key, label, render, opts) { return { key, label, render, ...(opts || {}) }; }

// Plain click: first direction, then the other, then back to the default order.
// Shift+click: adds the column as a further sort (or cycles it if it is already in the list).
function nextSort(list, key, shift, cols) {
  const c = cols.find((x) => x.key === key) || {};
  const first = c.first || "desc";
  const cycle = (s) => (s.dir === first ? { key, dir: first === "asc" ? "desc" : "asc" } : null);
  if (shift) {
    const i = list.findIndex((s) => s.key === key);
    if (i < 0) return [...list, { key, dir: first }];
    const out = [...list], n = cycle(list[i]);
    if (n) out[i] = n; else out.splice(i, 1);
    return out;
  }
  if (list.length === 1 && list[0].key === key) { const n = cycle(list[0]); return n ? [n] : []; }
  return [{ key, dir: first }];
}
function sortRows(rows, list, cols) {
  const keys = (list || []).map((s) => {
    const c = cols.find((x) => x.key === s.key) || {};
    return { get: c.sortVal || ((r) => r[s.key]), sign: s.dir === "asc" ? 1 : -1 };
  });
  const blank = (v) => v === null || v === undefined || v === "";
  return [...rows].sort((a, b) => {
    for (const k of keys) {
      const x = k.get(a), y = k.get(b);
      if (blank(x) && blank(y)) continue;
      if (blank(x)) return 1;                      // blanks always last
      if (blank(y)) return -1;
      const d = typeof x === "string" ? x.localeCompare(y) : x < y ? -1 : x > y ? 1 : 0;
      if (d) return d * k.sign;
    }
    return 0;
  });
}
// server: when given, rows arrive already sorted (across every match) and a heading click asks the server again.
function renderTable(tableEl, cols, rows, name, onRow, server) {
  const list = state.sort[name] || [];
  const sorted = server ? rows : sortRows(rows, list.length ? list : DEFAULT_SORT[name], cols);
  const head = cols.map((c) => {
    const i = list.findIndex((s) => s.key === c.key), s = list[i];
    return `<th class="${c.align || ""}" data-key="${c.key}"${c.title ? ` title="${esc(c.title)}"` : ""}` +
      `${s ? ` aria-sort="${s.dir === "asc" ? "ascending" : "descending"}"` : ""}${s && list.length > 1 ? ` data-order="${i + 1}"` : ""}>${esc(c.label)}</th>`;
  }).join("");
  const body = sorted.map((r, i) => `<tr data-i="${i}" tabindex="0">${cols.map((c) => `<td class="${c.align || ""}">${c.render(r)}</td>`).join("")}</tr>`).join("");
  tableEl.innerHTML = `<caption class="sort-hint">Click a heading to sort. Shift+click another heading to sort within it.</caption><thead><tr>${head}</tr></thead><tbody>${body}</tbody>`;
  tableEl.querySelectorAll("th").forEach((th) => th.addEventListener("click", (e) => {
    state.sort[name] = nextSort(list, th.dataset.key, e.shiftKey, cols);
    if (server) server(); else renderTable(tableEl, cols, rows, name, onRow);
  }));
  tableEl.querySelectorAll("tbody tr").forEach((tr) => {
    const open = () => onRow(sorted[+tr.dataset.i]);
    tr.addEventListener("click", open);
    tr.addEventListener("keydown", (e) => { if (e.key === "Enter") open(); });
  });
}

/* ---------- squad ---------- */
const pkdVal = (key) => (r) => (r[key] ? posRank(r[key]) : 100 + bestPosRank(r.positions));  // unpicked: after the XI, by position
const pct = (v) => (v === null || v === undefined ? '<span class="dash">—</span>' : `${esc(v)}%`);
function caChangeHtml(c) {
  // Like the attribute pane: a small coloured superscript after the value; nothing when unchanged or unknown.
  if (!c || !c.season) return "";
  const v = c.season;
  const rate = c.rate === null || c.rate === undefined ? "" : ` ${c.rate >= 0 ? "+" : "−"}${Math.abs(c.rate)} a year across your saves.`;
  return `<sup class="${v > 0 ? "g-up" : "g-down"}" title="${esc(`CA change since ${c.since}.${rate}`)}">${v > 0 ? "+" : "−"}${Math.abs(v)}</sup>`;
}
const SQUAD_COLS = [
  col("pkd_ip", "Pkd IP", (r) => (r.pkd_ip ? `<span class="pkd">${esc(r.pkd_ip)}</span>` : ""), { title: "Picked position in possession", sortVal: pkdVal("pkd_ip"), first: "asc" }),
  col("pkd_oop", "Pkd OOP", (r) => (r.pkd_oop ? `<span class="pkd">${esc(r.pkd_oop)}</span>` : ""), { title: "Picked position out of possession", sortVal: pkdVal("pkd_oop"), first: "asc" }),
  col("name", "Name", (r) => esc(r.name) + (r.loan_from
    ? ` <span class="loan-tag" title="On loan from ${esc(r.loan_from)}${r.loan_end ? ` until ${esc(r.loan_end)}` : ""}">Loan</span>` : ""),
    { align: "l", first: "asc" }),
  col("age", "Age", (r) => cell(r.age), { first: "asc" }),
  col("positions", "Positions", (r) => esc(r.positions.join(", ") || "—"), { align: "l", sortVal: (r) => bestPosRank(r.positions), first: "asc" }),
  col("best_role", "Best role", (r) => (r.best_role ? esc(r.best_role.role) : '<span class="dash">—</span>'), { align: "l", title: "Estimated best in-possession role at a natural position", sortVal: (r) => (r.best_role ? r.best_role.role : null), first: "asc" }),
  col("best_pos", "Pos", (r) => (r.best_role ? esc(POS_LABEL[r.best_role.position] || r.best_role.position) : '<span class="dash">—</span>'), { align: "l", title: "Position of the best role", sortVal: (r) => (r.best_role ? posRank(r.best_role.position) : null), first: "asc" }),
  col("best_stars", "Stars", (r) => stars(r.best_role ? r.best_role.stars : null), { align: "l", title: "Estimated stars in the best role", sortVal: (r) => (r.best_role ? r.best_role.stars : null) }),
  col("ca", "CA", (r) => `<span class="num-big">${cell(r.ca)}</span>${caChangeHtml(r.ca_change)}`, { title: "Current ability; the small number is the change since his first load this season (hover it for his yearly growth)" }),
  col("pa", "PA", (r) => cell(r.pa)),
  col("season_rating", "Rating", (r) => ratingCell(r.season_rating), { title: "Average match rating this season, all teams (minutes-weighted)" }),
  col("season_minutes", "Mins", (r) => cell(r.season_minutes === null || r.season_minutes === undefined ? null : r.season_minutes.toLocaleString("en-US")), { title: "Minutes played this season, all teams", sortVal: (r) => r.season_minutes }),
  col("growth", "Room", (r) => (r.growth === null ? '<span class="dash">—</span>' : `<span class="${r.young ? "young" : ""}">${esc(r.growth)}</span>`), { title: "Room to grow: PA minus CA; highlighted for younger players (set the age in Settings)" }),
  col("condition", "Cond", (r) => pct(r.condition), { title: "Condition" }),
  col("sharpness", "Sharp", (r) => pct(r.sharpness), { title: "Match sharpness" }),
  col("morale", "Morale", (r) => cell(r.morale), { title: "Morale, as FM shows it", sortVal: (r) => r.morale_raw }),
  col("consistency", "Cons", (r) => band(r.consistency), { title: "Consistency (hidden)" }),
  col("important_matches", "Big", (r) => band(r.important_matches), { title: "Important matches (hidden)" }),
  col("injury_proneness", "Inj", (r) => injuryBand(r.injury_proneness), { title: "Injury proneness (hidden, lower is better)", first: "asc" }),
  col("professionalism", "Prof", (r) => band(r.professionalism), { title: "Professionalism (hidden)" }),
  col("pressure", "Pres", (r) => band(r.pressure), { title: "Pressure (hidden)" }),
  col("floors", "Floors", (r) => r.floors === true ? '<span class="tag tag-good">Meets</span>' : r.floors === false ? '<span class="tag tag-bad">Below</span>' : '<span class="tag tag-unknown">Unknown</span>', { title: "Meets all five floors set in Settings" }),
  col("contract_end", "Contract", (r) => cell(r.contract_end), { title: "Contract end date", first: "asc" }),
  col("apps", "Apps", (r) => cell(r.apps), { title: "Competitive appearances" }),
  col("minutes", "Min", (r) => cell(r.minutes), { title: "Competitive minutes" }),
];

/* Our players out on loan elsewhere (known after "Read all players"). */
const LOAN_COLS = [
  col("name", "Name", (r) => esc(r.name), { align: "l", first: "asc" }),
  col("club_name", "Loan club", (r) => cell(r.club_name), { align: "l" }),
  col("loan_end", "Until", (r) => cell(r.loan_end)),
  col("age", "Age", (r) => cell(r.age)),
  col("positions", "Positions", (r) => esc((r.positions || []).join(", ")), { align: "l" }),
  col("ca", "CA", (r) => cell(r.ca)),
  col("pa", "PA", (r) => cell(r.pa)),
  col("starts", "Apps", (r) => (r.starts === null || r.starts === undefined ? '<span class="dash">—</span>' : `${r.starts}${r.sub_apps ? ` (${r.sub_apps})` : ""}`), { title: "League starts (sub appearances)" }),
  col("league_minutes", "Lg mins", (r) => (r.league_minutes ? r.league_minutes.toLocaleString("en-US") : '<span class="dash">—</span>')),
  col("average_rating", "Rating", (r) => ratingCell(r.average_rating), { title: "League average rating" }),
  col("league_goals", "Goals", (r) => cell(r.league_goals)),
];

async function loadSquad() {
  const out = await api.get_squad();
  const empty = $("#squad-empty");
  if (!out.ok) {
    $("#squad-table").innerHTML = ""; $("#pitches").hidden = true;
    empty.hidden = false; empty.textContent = out.error === "Load a save first" ? "Load a save to see your squad." : out.error;
    return;
  }
  empty.hidden = true;
  state.squad = out.rows;
  state.xi = out.xi || [];
  state.xiStrength = out.xi_strength || null;
  state.boards = out.boards || {};
  state.boardStrength = out.board_strength || {};
  state.loanedOut = out.loaned_out || [];
  drawSquad();
}
/* The first team shows its real line-up; the B team and U19 a suggested one (first-team shape, best fits). */
function boardFor(st, team) {
  if (team === 0) return st.xi.length ? { men: st.xi, strength: st.xiStrength, suggested: false } : null;
  const men = (st.boards || {})[String(team)] || [];
  return men.some((m) => m.name) ? { men, strength: (st.boardStrength || {})[String(team)] || null, suggested: true } : null;
}
function drawSquad() {
  const planning = state.team === 4;
  $("#planning").hidden = !planning; $("#squad-scroll").hidden = planning;
  if (planning) {
    $("#pitches").hidden = true; $("#board-note").hidden = true; $("#squad-empty").hidden = true;
    loadPlanning();
    return;
  }
  if (state.team === 3) {   // out on loan
    $("#pitches").hidden = true; $("#board-note").hidden = true;
    const none = !state.loanedOut.length;
    $("#squad-empty").hidden = !none;
    if (none) $("#squad-empty").textContent = "No players out on loan found. Press Read again in Scouting: loaned-out players come with the all-players read.";
    renderTable($("#squad-table"), LOAN_COLS, state.loanedOut, "loans", (r) => openPlayer(r.id, true));
    return;
  }
  $("#squad-empty").hidden = true;
  const board = boardFor(state, state.team);
  $("#pitches").hidden = !board;
  $("#board-note").hidden = !(board && board.suggested);
  if (board) {
    drawPitch($("#pitch-ip"), board.men, "ip");
    drawPitch($("#pitch-oop"), board.men, "oop");
    $("#xi-rating-ip").innerHTML = xiRating(board.strength, "ip");
    $("#xi-rating-oop").innerHTML = xiRating(board.strength, "oop");
  }
  const rows = state.squad.filter((r) => tabOf(r) === state.team || (state.team === 0 && (r.pkd_ip || r.pkd_oop)));
  renderTable($("#squad-table"), SQUAD_COLS, rows, "squad", (r) => openPlayer(r.id));
}

/* ---------- Squad → Planning: depth chart for this season and the next two ---------- */
const PLAN_SQUAD = { 0: "First team", 1: "B", 2: "U19", 3: "U19", loan: "On loan" };
const WARN_TAGS = ["contract ends", "loan ends", "declining", "weak starter", "stalled"];
function planStars(p) {
  if (p.stars === null || p.stars === undefined)
    return `<span class="dash" title="${p.ca === null || p.ca === undefined ? "Ability unknown in this save" : "Out of position: no estimate"}">—</span>`;
  const tip = p.projected ? `Estimate for that season (${p.basis}), CA ${p.ca ?? "?"}` : `${p.stars} stars (estimate)`;
  return `<span class="plan-st${p.projected ? " plan-proj" : ""}" title="${esc(tip)}">${p.projected ? "~" : ""}${p.stars}★</span>`;
}
function planTags(p) {
  return (p.tags || []).map((t) => `<span class="tag ${WARN_TAGS.some((w) => t.startsWith(w)) ? "tag-bad" : "tag-unknown"}">${esc(t)}</span>`).join(" ");
}
function planStats(st) {
  if (!st || !st.best || !st.best.length) return "";
  return `<div class="plan-stats muted small">${st.best.map((b) => `${esc(b.label)} ${ordinal(b.rank)} of ${b.n}`).join(", ")} · ${Number(st.minutes).toLocaleString("en-US")} mins${st.league_name ? ` in ${esc(st.league_name)}` : ""}</div>`;
}
function planMan(p, label, extra = "") {
  const sq = label && p.squad !== 0 ? ` <span class="mini-chip">${esc(PLAN_SQUAD[p.squad] || "?")}</span>` : "";
  return `<div class="plan-man">${label ? `<span class="plan-k">${label}</span> ` : ""}<a href="#" data-plan-player="${p.player_id}" data-away="${p.squad === "loan" ? 1 : 0}">${esc(p.name)}</a>${sq} ${planStars(p)}${extra}
    ${p.tags && p.tags.length ? `<div class="plan-tags">${planTags(p)}</div>` : ""}${planStats(p.stats)}</div>`;
}
function planCellHtml(c) {
  const st = c.starters.length ? c.starters.map((p) => planMan(p, "")).join("") : '<div class="muted small">No starter left here</div>';
  const left = c.left.length ? `<div class="muted small">Left: ${c.left.map(esc).join(", ")}</div>` : "";
  const gapNote = c.backup_gap !== null && c.backup_gap !== undefined && c.backup_gap > 0 ? ` <span class="muted small">${c.backup_gap.toFixed(1)}★ below</span>` : "";
  const backup = c.backup ? planMan(c.backup, "Backup", gapNote) : '<div class="plan-man"><span class="plan-k">Backup</span> <span class="muted">nobody</span></div>';
  const next = c.next ? planMan(c.next, "Next in line") : "";
  const flags = [c.gap ? '<span class="tag tag-bad" title="No backup, or the backup is a star or more below the starter">gap</span>' : "",
    c.ready ? `<span class="tag tag-good" title="Within half a star of the starter">ready: ${esc([c.backup, c.next].find((p) => p && p.player_id === c.ready).name)}</span>` : ""].join(" ").trim();
  return `<div class="plan-cell">${st}${left}${backup}${next}${flags ? `<div class="plan-flags">${flags}</div>` : ""}</div>`;
}
function planningHtml(plan) {
  if (!plan.ok) return `<p class="empty">${plan.error === "Load a save first" ? "Load a save to see your squad plan." : esc(plan.error)}</p>`;
  if (plan.state === "no_xi") return '<p class="empty">No first-team XI in this save: set a line-up in FM and save.</p>';
  const head = `<div class="plan-head"><p class="muted">Each position in your XI, this season and the next two. Later seasons are estimates
      (~): ability is projected from his own growth across your saves, or a typical FM age curve, capped at his PA. Players leave a season when their contract ends; no new signings are assumed.</p>
    <button id="ask-plan" class="btn">Ask the Bootroom for a plan</button></div>` +
    (plan.pool_read === false ? '<p class="advice">Players you have out on loan and B-team league stats are missing: press Read all players in Scouting for this save.</p>' : "");
  const cols = `<div class="plan-corner"></div>${plan.seasons.map((s, i) => `<div class="plan-season">${esc(s)}${i ? ' <span class="muted small">estimate</span>' : ""}</div>`).join("")}`;
  const rows = plan.rows.map((r) => `<div class="plan-pos"><b>${esc(POS_LABEL[r.position] || r.position)}</b><span class="muted small">${esc(r.role || "Out of position")}</span></div>${r.cells.map(planCellHtml).join("")}`).join("");
  return head + `<div class="plan-grid">${cols}${rows}</div>`;
}
async function loadPlanning() {
  $("#planning").innerHTML = '<p class="muted">Working out your squad plan…</p>';
  $("#planning").innerHTML = planningHtml(await api.get_plan());
}
async function askBootroomPlan() { return askBootroomChip("squad_plan"); }
async function askBootroomChip(id) {
  show("backroom");                       // show() loads the Bootroom; wait for its chips only if they aren't in yet
  if (!br.chips.length) await loadBackroom();
  if (br.busy) { showAiError("Your staff are still answering the last question. Ask again when they're done."); return; }
  const c = br.chips.find((x) => x.id === id);
  if (!c) return;
  document.querySelectorAll(".br-side input[type=checkbox]").forEach((i) => (i.checked = c.slices.includes(i.value)));
  sendChat(c.question);
}

/* ---------- Office: promises, board requests, bids (bids are discussed in the Bootroom) ---------- */
function officeHtml(o) {
  if (!o.ok) return `<p class="empty">${o.error === "Load a save first" ? "Load a save to see your office." : esc(o.error)}</p>`;
  const notRead = (what) => `<p class="muted">Your ${what} can't be read from this save. Install the latest version of the app and load the save again.</p>`;
  const when = (p) => p.days_left === null || p.days_left === undefined ? "no deadline in the save"
    : p.days_left < 0 ? `${-p.days_left} days overdue` : `${p.days_left} days left`;
  const detail = (p) => p.kind === "playing_time" && p.minutes_share !== null && p.minutes_share !== undefined ? `${p.minutes_share}% of first-team minutes so far`
    : p.kind === "preferred_position_and_role" ? (p.in_xi ? "in your XI" : "not in your XI")
    : p.apps_share !== null && p.apps_share !== undefined
      ? `played ${p.apps} of ${p.games} matches since ${p.since} (${p.apps_share}%; limit ${p.rest_limit}%)`
    : p.games === 0 ? `no matches since ${p.since} yet (too early to judge)` : "";
  const promises = o.promises === null ? notRead("promises") : !o.promises.length ? '<p class="muted">No promises to players.</p>'
    : `<table class="grid office-table"><thead><tr><th class="l">Player</th><th class="l">Promise</th><th class="l">Deadline</th><th class="l">How it stands</th></tr></thead><tbody>${o.promises.map((p) =>
      `<tr><td class="l">${Number.isInteger(p.player_id) && p.name !== "?" ? `<a href="#" data-office-player="${Number(p.player_id)}">${esc(p.name)}</a>` : esc(p.name)}</td><td class="l">${esc(p.kind_label)}</td>
       <td class="l">${esc(p.deadline || "—")} <span class="tag ${p.urgency === "ok" ? "tag-unknown" : "tag-bad"}">${esc(when(p))}</span></td><td class="l">${esc(detail(p))}</td></tr>`).join("")}</tbody></table>`;
  const dates = (b) => [b.requested_on && `asked ${b.requested_on}`, b.started_on && `started ${b.started_on}`, b.expected_completion_on && `expected ${b.expected_completion_on}`].filter(Boolean).join(", ");
  const board = o.board === null ? notRead("board requests") : !o.board.length ? '<p class="muted">No requests with the board.</p>'
    : `<ul class="office-list">${o.board.map((b) => `<li><b>${esc(b.kind_label)}</b> <span class="muted">${esc(b.status_label)}${dates(b) ? `: ${esc(dates(b))}` : ""}</span></li>`).join("")}</ul>`;
  const bids = o.bids_for_us === null || o.bids_for_us === undefined ? notRead("bids") : o.bids_for_us ? `<div class="advice"><p>${o.bids_for_us} bid${o.bids_for_us > 1 ? "s" : ""} for your players in your last save${o.our_bids ? `, and ${o.our_bids} of your own` : ""}.
      <button class="btn" id="ask-offers">Ask the Bootroom about offers</button></p><p class="muted small">For a live negotiation, attach a screenshot of FM's offer screen in the Bootroom.</p></div>` : "";
  const goals = `<h2>Board objectives</h2>${o.objectives === null || o.objectives === undefined ? notRead("objectives")
    : !o.objectives.length ? '<p class="muted">No objectives from the board.</p>'
    : `<ul class="office-goals">${o.objectives.map((g) => `<li>${esc(g.label)}</li>`).join("")}</ul>`}`;
  return `${bids}${goals}<h2>Promises</h2>${promises}<h2>Board requests</h2>${board}`;
}
async function loadOffice() {
  $("#office").innerHTML = '<p class="muted">Reading your office…</p>';
  const o = await api.get_office();
  $("#office").innerHTML = officeHtml(o);
  setOfficeBadge(o.ok ? o.due : 0);
}
function setOfficeBadge(n) {
  const b = $("#office-badge");
  if (!b) return;
  b.textContent = n ? String(n) : ""; b.hidden = !n;
  b.title = n ? `${n} promise${n > 1 ? "s" : ""} due within 30 days or overdue` : "";
}

/* ---------- Next match: the opponent and our XI for the next two first-team matches ---------- */
const STYLE_NAMES = { possession_percent: "Possession %", crosses_attempted: "Crosses", shots_outside_box: "Shots from outside the box",
  progressive_passes: "Progressive passes", final_third_passes: "Passes into the final third", offsides: "Offsides" };
const SIDE_NAMES = { L: "left", R: "right", C: "centre" };
function nextMatchHtml(v) {
  if (!v || v.ok === false) return `<p class="muted">${esc((v && v.error) || "Load a save first.")}</p>`;
  if (!v.read_at) return '<p class="empty">Press <b>Read next matches</b> to read your next two opponents from your save. It takes a minute or two.</p>';
  if (!v.matches.length) return '<p class="empty">No first-team match found in your save after today.</p>';
  const notRead = '<p class="muted">This part couldn\'t be read from your save.</p>';
  const xiHtml = (t) => !t ? notRead : `<p class="muted small">${t.guess_from_ability ? "Guess from ability only (no league matches yet)"
      : `Based on ${t.based_on} league matches`} · shape (a guess): ${esc(t.shape)}</p>
    <ul class="next-list">${t.xi.map((x) => `<li><span class="mini-chip">${esc(POS_LABEL[x.position] || x.position || "?")}</span> ${esc(x.name)}</li>`).join("")}</ul>`;
  const styleHtml = (st) => !st ? notRead : !st.length ? '<p class="muted">No league matches yet to compare.</p>'
    : `<table class="grid next-style"><tr><th>Per match</th><th>Them</th><th>Their league</th><th></th></tr>${st.map((r) =>
      `<tr><td>${esc(STYLE_NAMES[r.stat] || r.stat)}</td><td>${r.theirs}</td><td>${r.league}</td><td>${r.word ? `<span class="tag tag-accent">${esc(r.word)}</span>` : ""}</td></tr>`).join("")}</table>`;
  const dangerHtml = (d) => !d ? notRead : !d.length ? '<p class="muted">No clear danger player.</p>'
    : `<ul class="next-list">${d.map((x) => `<li><b>${esc(x.name)}</b> · ${esc(POS_LABEL[x.position] || x.position || "?")}, plays on the ${SIDE_NAMES[x.side] || "centre"}${x.from_attributes ? ' <span class="muted small">(from attributes: few league minutes)</span>' : ""}</li>`).join("")}</ul>`;
  const status = (p) => p.status === "out" ? "out (injured or suspended)"
    : p.status === "rest" ? (p.minutes === 0 ? "rest him: keep him fresh for the bigger match" : "needs rest")
    : p.status === "bench_late" ? "needs rest · on the bench, use for the last 20–30 minutes only"
    : p.minutes ? `starts · take off around minute ${p.minutes}` : "starts";
  const oursHtml = (o) => `<table class="grid next-ours"><tr><th>Player</th><th>Advice</th><th>Instead</th><th>Condition</th><th>Sharpness</th><th>Fatigue</th><th>Minutes, last 14 days</th></tr>${o.players.map((p) =>
    `<tr><td>${esc(p.name)}</td><td>${esc(status(p))}</td><td>${p.replacement ? esc(p.replacement.name) : ""}</td><td>${p.condition ?? "?"}%</td><td>${p.sharpness ?? "?"}%</td><td>${p.fatigue ?? "?"}</td><td>${p.load}</td></tr>`).join("")}</table>`;
  const one = (m) => {
    const head = `<h2>${esc(m.opponent)} ${m.home ? "(home)" : "(away)"} · ${esc(m.date)}${m.competition ? ` · ${esc(m.competition)}` : ""}</h2>`;
    const missing = m.missing && m.missing.length ? `<p class="muted small">Some parts couldn't be read: ${m.missing.map(esc).join(", ")}.</p>` : "";
    const out = m.out && m.out.length ? `<p class="small">Out: ${m.out.map((o) => esc(o.name)).join(", ")}</p>` : "";
    let body = `<h3>Their likely XI</h3>${xiHtml(m.their_xi)}${out}<h3>Where they attack</h3>${styleHtml(m.style)}<h4>Danger players</h4>${dangerHtml(m.danger)}`;
    if (m.full) {
      const gaps = !m.gaps ? notRead : !m.gaps.length ? '<p class="muted">No clear physical edge for your attackers.</p>'
        : `<ul class="next-list">${m.gaps.map((g) => `<li>${esc(g.our)} beats ${esc(g.their)} on ${esc(words(g.attr))} by ${g.gap}</li>`).join("")}</ul>`;
      const d = m.defending;
      const def = !d ? notRead : `<p class="small">Mistakes leading to a goal: ${d.mistakes}${d.pressures_per_90 !== null ? ` · pressures per 90: ${d.pressures_per_90}` : ""}</p>${d.players.filter((p) => p.yellow_cards).length
        ? `<p class="small">Yellow cards: ${d.players.filter((p) => p.yellow_cards).map((p) => `${esc(p.name)} ${p.yellow_cards}`).join(", ")}</p>` : ""}`;
      body += `<h3>Where to hurt them</h3>${gaps}${def}`;
    }
    const ideas = !m.full ? "" : `<h3>How to counter them</h3>${v.ideas ? `<div class="advice"><p class="muted small">Ideas — check them against what you see in FM.</p>${renderMessage(v.ideas.text)}</div>` : ""}
      <p><button class="btn" id="next-ideas">${v.ideas ? "Ask again" : "Ask the assistant manager"}</button> <span id="next-ideas-status" class="muted small" role="status"></span></p>`;
    return `<section class="next-match">${head}${missing}${body}${ideas}<h3>Our XI</h3>${oursHtml(m.ours)}</section>`;
  };
  return `<p class="muted small">Read ${esc(v.read_at)}. Guesses from your save, not FM's own scouting.</p>${v.matches.map(one).join("")}`;
}
async function loadNextMatch() {
  const v = await api.get_next_match();
  $("#next-match").innerHTML = nextMatchHtml(v);
  $("#next-read").textContent = v && v.read_at ? "Read again" : "Read next matches";
  const b = $("#next-ideas");
  if (b) b.addEventListener("click", askCounterIdeas);
}
async function askCounterIdeas() {
  const status = $("#next-ideas-status");
  const res = await api.start_counter_ideas();
  if (!res.ok) { status.textContent = res.error; return; }
  $("#next-ideas").disabled = true;
  status.textContent = "The assistant manager is writing…";
  for (;;) {
    await new Promise((r) => setTimeout(r, 1000));
    let st;
    try { st = await api.ai_status(res.job_id); } catch (e) { st = { state: "error", error: "Lost contact with the app. Try again." }; }
    if (st.state === "running") { if (st.progress && st.progress.startsWith("Waiting")) status.textContent = `${st.progress}…`; continue; }
    if (st.state === "error") { $("#next-ideas").disabled = false; status.textContent = st.error || "The AI didn't answer. Try again."; return; }
    return loadNextMatch();
  }
}
async function readNextMatches() {
  const res = await api.start_next_match_read();
  const status = $("#next-status");
  if (!res.ok) { status.textContent = res.error; return; }
  $("#next-read").disabled = true;
  status.textContent = "Reading your next two opponents…";
  for (;;) {
    await new Promise((r) => setTimeout(r, 700));
    let st;
    try { st = await api.next_match_status(res.job_id); } catch (e) { st = { state: "error", error: "Lost contact with the app. Try again." }; }
    if (st.state === "running") { if (st.progress) status.textContent = st.progress; continue; }
    $("#next-read").disabled = false;
    if (st.ok === false || st.state === "error") { status.textContent = st.error || "Reading the next matches failed. Try again."; return; }
    status.textContent = "";
    return loadNextMatch();
  }
}

/* ---------- info panel ---------- */
function openPanel(title, sub, html) {
  endTour(false);
  $("#panel-title").innerHTML = `${esc(title)}<div class="panel-sub">${esc(sub)}</div>`;
  $("#panel-body").innerHTML = html;
  $("#panel-body").scrollTop = 0;
  $("#panel-backdrop").hidden = false;
  $("#info-panel").hidden = false;
  $("#panel-close").focus();
}
function closePanel() { $("#info-panel").hidden = true; $("#panel-backdrop").hidden = true; state.panel = null; }

const POS_GRID = { ST: [1, 3], AML: [2, 1], AMC: [2, 3], AMR: [2, 5], ML: [3, 1], MC: [3, 3], MR: [3, 5], WBL: [4, 1], DM: [4, 3], WBR: [4, 5], DL: [5, 1], DC: [5, 3], DR: [5, 5], GK: [6, 3] };
function posColour(v) {
  if (!v) return "rgba(255,255,255,.12)";
  if (v >= 18) return "#8FD4A7"; if (v >= 15) return "#C9E3B0"; if (v >= 10) return "#E9D48A"; if (v >= 5) return "#E9A65A"; return "rgba(255,255,255,.2)";
}

const POS_NAME = { GK: "Goalkeeper", DR: "Defender (Right)", DC: "Defender (Centre)", DL: "Defender (Left)", WBR: "Wing-Back (Right)",
  WBL: "Wing-Back (Left)", DM: "Defensive Midfielder", MR: "Midfielder (Right)", MC: "Midfielder (Centre)", ML: "Midfielder (Left)",
  AMR: "Attacking Midfielder (Right)", AMC: "Attacking Midfielder (Centre)", AML: "Attacking Midfielder (Left)", ST: "Striker (Centre)" };
const POS_LABEL = { GK: "GK", DR: "D (R)", DC: "D (C)", DL: "D (L)", WBR: "WB (R)", WBL: "WB (L)", DM: "DM", MR: "M (R)", MC: "M (C)",
  ML: "M (L)", AMR: "AM (R)", AMC: "AM (C)", AML: "AM (L)", ST: "ST (C)" };
function familiarity(v) { return !v ? "Ineffectual" : v >= 18 ? "Natural" : v >= 15 ? "Accomplished" : v >= 10 ? "Competent" : v >= 5 ? "Unconvincing" : "Awkward"; }
const byStars = (x, y) => (y.stars ?? -1) - (x.stars ?? -1) || x.role.localeCompare(y.role);
// Roles of one position and phase, best first (roles without stars last).
function rolesAt(roles, pos, phase) { return roles.filter((r) => r.position === pos && r.phase === phase).sort(byStars); }
// Positions ordered by their best in-possession role.
function positionsByStars(roles) {
  const best = {};
  roles.filter((r) => r.phase === "in_possession" && r.stars !== null).forEach((r) => (best[r.position] = Math.max(best[r.position] ?? 0, r.stars)));
  return Object.keys(best).sort((a, b) => best[b] - best[a] || POS_ORDER_UI.indexOf(a) - POS_ORDER_UI.indexOf(b));
}
const POS_ORDER_UI = ["GK", "DR", "DC", "DL", "WBR", "DM", "WBL", "MR", "MC", "ML", "AMR", "AMC", "AML", "ST"];
function bestPosition(roles) { return positionsByStars(roles)[0] ?? null; }
function attrMarks(role) {
  const m = {};
  (role ? role.preferable : []).forEach((k) => (m[k] = "pref"));
  (role ? role.key : []).forEach((k) => (m[k] = "key"));
  return m;
}

function importNamesText(r) {
  if (!r.ok) return r.error;
  const said = `Named ${r.named} player${r.named === 1 ? "" : "s"}.`;
  return r.missing.length ? `${said} Not found in this save: ${r.missing.join(", ")}.` : said;
}
// Plain text, no links: the webview must never navigate away, and the app has no way to open the system browser.
function aboutHtml(a) {
  // target=_blank: pywebview opens these in the user's browser instead of replacing the app's page
  const links = (l) => l.map((x) => `<a href="${esc(x.url)}" target="_blank" rel="noopener">${esc(x.name)}</a>`).join(" · ");
  return `<p><strong>The Chalkboard: FM Companion</strong> — version ${esc(a.version)}</p>
    <p>Reads your Football Manager 27 save to show your squad, scouting, office and match data. It only reads saves: it
    never changes or uploads them.</p>
    <p>Save reading by fmsave (by Randal, MIT licence), version ${esc(a.fmsave || "unknown")}.</p>
    <p>The Bootroom AI uses your own key from your AI provider (Groq has a free tier). Your key stays in Windows
    Credential Manager.</p>
    <p>Not affiliated with or endorsed by Sports Interactive or SEGA. Football Manager is a trademark of Sports
    Interactive.</p>
    <p>Free software under the GNU AGPL-3.0-or-later. Source: <span class="selectable">${esc(a.source)}</span></p>
    ${a.community ? `<p>Questions, ideas or feedback: ${links(a.community)}</p>` : ""}
    ${a.donate ? `<p>The app is free. If it helps your save, you can support it: ${links(a.donate)}</p>` : ""}`;
}
function competitionNamesText(r) {
  if (!r.ok) return r.error;
  const said = `Read ${r.named} competition name${r.named === 1 ? "" : "s"}.`;
  return r.skipped ? `${said} Skipped ${r.skipped} line${r.skipped === 1 ? "" : "s"}.` : said;
}
// Players FM made during the save come out of fmsave nameless; the user can name them (kept for this career).
const UNNAMED = "Unnamed player (";
function nameFormHtml(d) {
  if (!d.named_by_you && !(d.name || "").startsWith(UNNAMED)) return "";
  const current = d.named_by_you ? d.name : "";
  const note = d.named_by_you ? "You named him; the save itself has no name for him." :
    `The save has no name for this player (FM made him during your career). ${(d.name || "").includes("FM ID") ?
      "Search FM for the FM ID above" : "Find him in FM by club and position"} and type his name here.`;
  return `<form class="name-form" id="name-player" data-player="${d.id}"><p class="muted small">${esc(note)}</p>
    <input type="text" maxlength="60" value="${esc(current)}" placeholder="His name in FM" aria-label="Player name">
    <button class="btn" type="submit">Save name</button></form>`;
}
async function openPlayer(id, fromPool) {
  const d = fromPool ? await api.get_pool_player(id) : await api.get_player(id);
  if (!d.ok) { $("#load-status").textContent = d.error; return; }
  state.panel = { kind: "player", id }; state.panelFromPool = !!fromPool;
  const roles = d.roles || [];
  const view = { pos: bestPosition(roles) || (d.positions || [])[0] || null, phase: "in_possession", role: 0 };
  const facts = (fromPool
    ? [["CA", d.ca], ["PA", d.pa], ["Room to grow", d.growth], ["Value", money(d.transfer_value)], ["Release clause", money(d.release_clause)]]
    : [["CA", d.ca], ["PA", d.pa], ["Room to grow", d.growth], ["Condition", d.condition === null ? null : `${d.condition}%`], ["Sharpness", d.sharpness === null ? null : `${d.sharpness}%`]])
    .map(([k, v]) => `<div class="fact"><b>${cell(v)}</b><span>${k}</span></div>`).join("");
  const isGK = (d.positions || []).includes("GK");
  const groups = isGK ? ["Goalkeeping", "Mental", "Physical"] : ["Technical", "Mental", "Physical"];
  const cols = groups.map((g) => `<div class="attr-col"><h3>${g}</h3>${Object.entries(d.groups[g]).map(([k, v]) =>
    `<div class="attr" data-attr="${esc(k)}"><span>${esc(words(k))}</span><b>${band(v)}${deltaMark(d.season_growth, k)}</b></div>`).join("")}</div>`).join("");
  const hidden = `<div class="attr-cols">${Object.entries(d.hidden || {}).map(([k, v]) => `<div class="attr"><span>${esc(words(k))}</span><b>${k === "injury_proneness" ? injuryBand(v) : band(v)}${deltaMark(d.season_growth, k)}</b></div>`).join("")}</div>`;
  const ranked = positionsByStars(roles);
  const bestLine = ranked.length
    ? ranked.slice(0, 3).map((p) => `<button class="mini-chip pick-pos" data-pos="${p}">${esc(POS_LABEL[p])} ${stars(rolesAt(roles, p, "in_possession")[0].stars)}</button>`).join(" ")
    : '<span class="muted">No position rated competent or better.</span>';
  const pkd = d.pkd_ip ? `<p class="note">Picked as <b>${esc(d.pkd_ip)}</b> in possession${d.pkd_oop ? `, <b>${esc(d.pkd_oop)}</b> out of possession` : ""}.</p>` : "";
  openPanel(d.name, `${fromPool ? `${d.club_name || "Free agent"}, ` : ""}${fmt(d.age)} years old, ${(d.positions || []).join(" ") || "no natural position"}, contract to ${fmt(d.contract_end)}`,
    `${nameFormHtml({ ...d, id })}<div class="facts">${facts}</div>${pkd}
     <div class="segmented ptabs" id="p-tabs" role="tablist">
       <button class="seg is-on" data-tab="attr" role="tab">Attributes</button><button class="seg" data-tab="pos" role="tab">Positions &amp; roles</button>
       <button class="seg" data-tab="cond" role="tab">Condition</button><button class="seg" data-tab="dev" role="tab">Development</button><button class="seg" data-tab="stats" role="tab">Stats</button></div>
     <section class="ptab" data-pane="attr">
       <p class="muted small" id="attr-hint"></p>
       <div class="attr-cols attr-main" id="attr-main">${cols}</div>
       <h3>Hidden</h3>${hidden}
     </section>
     <section class="ptab" data-pane="pos" hidden>
       <div class="profile">
         <aside class="pos-side">
           <div class="best-line"><span class="muted">Best positions</span> ${bestLine}</div>
           <div class="posgrid" id="pos-map"></div>
         </aside>
         <div>
           <div class="pos-title" id="pos-title"></div>
           <div class="segmented" id="roles-phase" role="group" aria-label="Phase"><button class="seg is-on" data-phase="in_possession">In possession</button><button class="seg" data-phase="out_of_possession">Out of possession</button></div>
           <div class="role-list" id="role-list" role="radiogroup" aria-label="Role"></div>
           <p class="muted small">Stars are estimates from CA, attributes and position familiarity; FM's own can differ by half a star. The chosen role is highlighted on the Attributes tab.</p>
         </div>
       </div>
     </section>
     <section class="ptab" data-pane="cond" hidden>${fromPool ? '<p class="muted">Condition, sharpness and injuries are only known for your own players.</p>' : conditionHtml(d)}</section>
     <section class="ptab" data-pane="dev" hidden>${developmentHtml(d)}</section>
     <section class="ptab" data-pane="stats" hidden>${fromPool ? poolStatsPane(d) : statsHtml(d)}</section>`);
  document.querySelectorAll("#p-tabs .seg").forEach((b) => b.addEventListener("click", () => {
    document.querySelectorAll("#p-tabs .seg").forEach((x) => x.classList.toggle("is-on", x === b));
    document.querySelectorAll(".ptab").forEach((p) => { p.hidden = p.dataset.pane !== b.dataset.tab; });
  }));
  const draw = () => {
    $("#pos-map").innerHTML = Object.entries(POS_GRID).map(([p, [r, c]]) => {
      const v = d.position_ratings[p];
      const can = (v || 0) >= 10;
      return `<button class="pos${p === view.pos ? " is-on" : ""}" ${can ? "" : "disabled"} data-pos="${p}" style="grid-row:${r};grid-column:${c};background:${posColour(v)}" title="${esc(POS_NAME[p])}: ${familiarity(v)}">${p}</button>`;
    }).join("");
    const list = view.pos ? rolesAt(roles, view.pos, view.phase) : [];
    $("#pos-title").innerHTML = view.pos ? `<b>${esc(POS_NAME[view.pos])}</b> <span class="muted">${familiarity(d.position_ratings[view.pos])}</span>` : "";
    $("#role-list").innerHTML = list.map((r, i) => `<button class="role-pick${i === view.role ? " is-on" : ""}" role="radio" aria-checked="${i === view.role}" data-i="${i}">
        <span class="role-stars">${r.stars === null ? '<span class="dash">—</span>' : stars(r.stars)}</span><span>${esc(r.role)}</span></button>`).join("") || '<p class="muted">No roles here.</p>';
    const marks = attrMarks(list[view.role]);
    const chosen = list[view.role];
    $("#attr-hint").innerHTML = chosen ? `Highlighting key and preferable attributes for <b>${esc(chosen.role)}</b> at ${esc(POS_NAME[view.pos])} (${view.phase === "in_possession" ? "in" : "out of"} possession). Change it on Positions &amp; roles.` : "";
    const main = $("#attr-main");
    main.classList.toggle("oop", view.phase === "out_of_possession");
    main.querySelectorAll(".attr").forEach((el) => { el.classList.toggle("mark-key", marks[el.dataset.attr] === "key"); el.classList.toggle("mark-pref", marks[el.dataset.attr] === "pref"); });
    $("#pos-map").querySelectorAll("button:not([disabled])").forEach((b) => b.addEventListener("click", () => { view.pos = b.dataset.pos; view.role = 0; draw(); }));
    $("#role-list").querySelectorAll(".role-pick").forEach((b) => b.addEventListener("click", () => { view.role = +b.dataset.i; draw(); }));
  };
  document.querySelectorAll("#roles-phase .seg").forEach((b) => b.addEventListener("click", () => {
    document.querySelectorAll("#roles-phase .seg").forEach((x) => x.classList.toggle("is-on", x === b));
    view.phase = b.dataset.phase; view.role = 0; draw();
  }));
  document.querySelectorAll(".pick-pos").forEach((b) => b.addEventListener("click", () => { view.pos = b.dataset.pos; view.role = 0; draw(); }));
  draw();
}

/* ---------- player popup tabs: Condition and Development ---------- */
const INJURY_PRONE = 14;   // same line as the app's development advice (hidden 1-20, higher is worse)

function pctBar(label, v, low) {
  if (v === null || v === undefined) return `<div class="meter"><span>${label}</span><b class="dash">?</b></div>`;
  const cls = v < low ? "bad" : v < 90 ? "mid" : "good";
  return `<div class="meter"><span>${label}</span><div class="bar"><i class="${cls}" style="width:${Math.max(0, Math.min(100, v))}%"></i></div><b>${v}%</b></div>`;
}

function conditionHtml(d) {
  const inj = d.injuries || { current: [], history: [] };
  const prone = (d.hidden || {}).injury_proneness;
  const advice = [];
  if (prone !== null && prone !== undefined && prone >= INJURY_PRONE)
    advice.push(`<b>Injury prone</b> (hidden ${prone}/20). Keep his training intensity lower in congested weeks, protect his rest days, watch his load and rotate him rather than playing every match.`);
  if (d.sharpness !== null && d.sharpness !== undefined && d.sharpness < 80)
    advice.push("Short of match sharpness: it comes from playing, so give him minutes before relying on him.");
  if (d.condition !== null && d.condition !== undefined && d.condition < 85)
    advice.push("Tired: rest him or keep his next session light.");
  const sev = {};
  inj.history.forEach((h) => { sev[h.severity || "unknown"] = (sev[h.severity || "unknown"] || 0) + 1; });
  const sevText = ["major", "moderate", "minor", "slight", "unknown"].filter((k) => sev[k]).map((k) => `${sev[k]} ${k}`).join(", ");
  const current = inj.current.length
    ? inj.current.map((c) => `<p class="injury-now"><b>Injured:</b> ${esc(c.type || "type unknown")}, since ${esc(c.date || "?")}</p>`).join("")
    : '<p class="muted">Not injured.</p>';
  const history = inj.history.length
    ? `<p>${inj.history.length} past injur${inj.history.length === 1 ? "y" : "ies"}: ${esc(sevText)}.</p><ul class="injury-list">${inj.history.slice(0, 5).map((h) =>
        `<li><span>${esc(h.date || "?")}</span> ${esc(h.severity || "?")}${h.cause ? `, ${esc(h.cause.replace(/_/g, " "))}` : ""}</li>`).join("")}</ul>`
    : '<p class="muted">No injuries on record.</p>';
  return `<div class="cond-grid"><div>${pctBar("Condition", d.condition, 85)}${pctBar("Match sharpness", d.sharpness, 80)}
      <div class="meter"><span>Injury proneness</span><b>${injuryBand(prone)}</b></div></div>
      <div>${current}${history}</div></div>
    ${advice.length ? `<div class="advice">${advice.map((a) => `<p>${a}</p>`).join("")}</div>` : ""}`;
}

function deltaMark(sg, key) {
  const v = sg && sg.attrs ? sg.attrs[key] : undefined;
  if (!v) return "";
  return ` <sup class="${v > 0 ? "g-up" : "g-down"}" title="Change since ${esc(sg.since)}">${v > 0 ? "+" : "−"}${Math.abs(v)}</sup>`;
}
function growthHtml(d) {
  const sg = d.season_growth;
  if (!sg) return "";
  if (!sg.since) return `<h3>This season</h3><p class="muted small">${esc(sg.note || "")}</p>`;
  const entries = Object.entries(sg.attrs || {});
  const up = entries.filter(([, v]) => v > 0).sort((a, b) => b[1] - a[1]);
  const down = entries.filter(([, v]) => v < 0).sort((a, b) => a[1] - b[1]);
  const li = ([k, v]) => `<li><span>${esc(words(k))}</span><b class="${v > 0 ? "g-up" : "g-down"}">${v > 0 ? "+" : "−"}${Math.abs(v)}</b></li>`;
  const ca = sg.ca === null || sg.ca === undefined ? "" : ` CA ${sg.ca > 0 ? "+" : sg.ca < 0 ? "−" : "±"}${Math.abs(sg.ca)}.`;
  return `<h3>This season <span class="muted small">(since ${esc(sg.since)})</span></h3><p class="small">${ca || ""}${entries.length ? "" : " No attribute has changed yet."}</p>
    ${entries.length ? `<div class="dev-cols"><div><h3>Rising</h3><ul class="dev-list">${up.map(li).join("") || '<li class="muted">None</li>'}</ul></div>
    <div><h3>Falling</h3><ul class="dev-list">${down.map(li).join("") || '<li class="muted">None</li>'}</ul></div></div>` : ""}`;
}
function ageingHtml(a) {
  if (!a) return "";
  const declining = a.stage === "declining";
  const lines = [];
  if (a.falling_key.length) lines.push(`His role's key attributes are already dropping: ${a.falling_key.map((f) => `<b>${esc(words(f.attr))}</b> (−${Math.abs(f.change)})`).join(", ")}.`);
  if (a.focus) lines.push(`Set his <b>Individual Training Focus</b> on ${esc(words(a.focus))}. Focused training is the best way to hold an attribute up as he ages.`);
  if (a.physical_age) lines.push("Pace, acceleration and stamina usually fall first from about 29. Keep his training intensity at normal or lower, give him rest after matches, and rotate him in congested weeks so he keeps match fitness without overloading.");
  lines.push("Mental attributes (decisions, positioning, composure, anticipation) can still rise into his 30s, so lean his game on them.");
  if (a.role_switch) lines.push(`Consider moving him to <b>${esc(a.role_switch.role)}</b> ${stars(a.role_switch.stars)}: almost as good for him, and it relies less on his physical attributes.`);
  if (a.mentor) lines.push("Put him in a mentoring group with young players: his experience and professionalism can rub off on them.");
  if (a.injury_prone) lines.push("He is injury prone: check his Condition tab before every intensity change.");
  return `<h3>${declining ? "Declining" : "Peaked"}: slowing the decline</h3>
    <div class="advice">${lines.map((l) => `<p>${l}</p>`).join("")}</div>`;
}
function stallHtml(st) {
  if (!st) return "";
  const rate = st.rate === null || st.rate === undefined ? "" : `${st.rate >= 0 ? "+" : "−"}${Math.abs(st.rate)} a year`;
  const head = st.unknown_career ? '<h3>Development pace</h3><p class="muted small">This load doesn\'t say whose career it is, so his earlier saves can\'t be compared.</p>'
    : st.stalled === true ? `<h3 class="g-down">Stalled: ability ${rate} across your saves${st.needed ? ` <span class="muted small">(needs +${st.needed} a year at his age)</span>` : ""}</h3>`
    : st.near_ceiling ? `<h3>Near his ceiling${rate ? ` <span class="muted small">(ability ${rate} across your saves)</span>` : ""}</h3>`
    : st.stalled === false ? `<h3>Still developing <span class="muted small">(ability ${rate} across your saves)</span></h3>`
    : '<h3>Development pace</h3><p class="muted small">Needs two saves at least 6 months apart to tell whether he is still improving.</p>';
  const lines = [];
  if (st.near_ceiling) lines.push("His potential ability is within 5 of where he is now, and potential is fixed once the save starts, so there is little room left.");
  if (st.falling.length) lines.push(`Key attributes for his role have dropped: ${st.falling.map((f) => `<b>${esc(words(f.attr))}</b> (−${Math.abs(f.change)})`).join(", ")}.`);
  st.causes.forEach((c) => lines.push(
    c.attr === "minutes" || c.attr === "first_team_u18" ? `<b>${c.value}% of first-team minutes</b> this season. ${esc(c.fix)}`
    : c.attr === "league" ? `<b>His league's regulars average ${c.value} CA</b>, well below him. ${esc(c.fix)}`
    : `<b>${esc(words(c.attr))} ${c.value}</b> (low). ${esc(c.fix)}`));
  const mentorable = st.causes.some((c) => ["professionalism", "ambition", "determination", "pressure"].includes(c.attr));
  if (st.mentoring) lines.push(`In mentoring group ${esc(st.mentoring.label)} with ${st.mentoring.with.map(esc).join(", ") || "nobody else"}.`);
  else if (mentorable && st.mentoring_known) lines.push("Not in a mentoring group: put him in one with senior players who are strong where he is weak.");
  return head + (lines.length ? `<div class="advice">${lines.map((l) => `<p>${l}</p>`).join("")}</div>` : "");
}
function developmentHtml(d) {
  const extra = stallHtml(d.stall) + ageingHtml(d.ageing) + growthHtml(d);
  const dev = d.development;
  if (!dev) return '<p class="muted">No role estimate for this player, so there is no training advice.</p>' + extra;
  const t = dev.target;
  const where = t.source === "xi" ? `plays at ${esc(POS_NAME[t.position] || t.position)} in your XI` : `best role, at ${esc(POS_NAME[t.position] || t.position)}`;
  const list = (xs) => xs.map((a) => `<li><span>${esc(words(a.attr))}</span><b>${band(a.value)}</b></li>`).join("");
  const lines = [];
  if (dev.train.length) lines.push(`In FM27 set his <b>Individual Training Focus</b> on ${esc(words(dev.train[0].attr))} and his IP role training to <b>${esc(t.role)}</b>.`);
  if (dev.near_ceiling) lines.push(`He is ${dev.headroom} below his potential ability, so there is little room left to improve.`);
  else if (dev.headroom !== null && dev.headroom !== undefined) lines.push(`Room to grow: ${dev.headroom} between current and potential ability.`);
  if (dev.injury_prone) lines.push("Injury prone: check his Condition tab before raising his training intensity.");
  return `<p class="dev-target"><b>${esc(t.role)}</b> ${stars(t.stars)} <span class="muted">(${where})</span></p>
    <div class="dev-cols"><div><h3>Train first</h3><ul class="dev-list">${list(dev.train)}</ul></div>
    <div><h3>Also useful</h3><ul class="dev-list">${list(dev.also) || '<li class="muted">Nothing below his key attributes.</li>'}</ul></div></div>
    <div class="advice">${lines.map((l) => `<p>${l}</p>`).join("")}</div>${extra}`;
}

// Settings: a live magnet so the user sees the colours as they will look on the board.
function drawMagnetPreview() {
  const m = magnetColours({ primary: $("#colour-primary").value, secondary: $("#colour-secondary").value });
  const el = $("#magnet-preview");
  if (!el) return;
  el.innerHTML = `<span class="chip-pos" style="background:radial-gradient(circle at 34% 28%, rgba(255,255,255,.35), transparent 42%), ${m.fill};box-shadow:0 0 0 3px ${m.ring}, 0 3px 7px rgba(0,0,0,.55);color:${m.text}">MC</span>`;
  $("#magnet-note").textContent = m.note;
}

/* ---------- ratings and stats ---------- */
function ratingCell(v) {
  if (v === null || v === undefined) return '<span class="dash">—</span>';
  const cls = v >= 7.2 ? "v-good" : v < 6.6 ? "v-bad" : "";
  return `<span class="${cls}">${Number(v).toFixed(2)}</span>`;
}

const share = (a, b) => (a === null || a === undefined || !b ? null : Math.round((100 * a) / b));
function pctCell(v) { return v === null ? '<span class="dash">—</span>' : `${v}%`; }

function matchRowsHtml(ms) {
  const res = (m) => (m.goals_for > m.goals_against ? "w" : m.goals_for < m.goals_against ? "l" : "d");
  const num = (v, f) => (v === null || v === undefined ? '<span class="dash">—</span>' : f(v));
  return `<thead><tr><th class="l">Date</th><th class="l">Competition</th><th class="l"></th><th class="l">Opponent</th><th>Score</th>
      <th title="Average of your players' ratings in this match">Team rating</th><th>xG</th><th title="Opponent's expected goals">Opp. xG</th><th title="Shots (on target)">Shots</th>
      <th title="Goals per shot">Conv</th><th title="Clear-cut chances">CCC</th><th>Possession</th><th title="Pass completion">Pass</th></tr></thead><tbody>` +
    ms.map((m, i) => `<tr class="clickable" data-match="${i}" title="Open the match"><td class="l">${esc(m.date)}</td><td class="l">${m.competition ? esc(m.competition) : '<span class="dash">—</span>'}</td>
      <td class="l muted">${m.home ? "Home" : "Away"}</td><td class="l">${esc(m.opponent)}</td>
      <td><span class="res res-${res(m)}">${m.goals_for}–${m.goals_against}</span></td><td>${ratingCell(m.team_rating)}</td>
      <td>${num(m.xg_for, (v) => v.toFixed(2))}</td><td>${num(m.xg_against, (v) => v.toFixed(2))}</td><td>${num(m.shots, (v) => `${v} (${m.shots_on_target ?? "?"})`)}</td>
      <td>${pctCell(share(m.goals_for, m.shots))}</td><td>${num(m.clear_cut_chances, (v) => v)}</td>
      <td>${num(m.possession, (v) => `${v}%`)}</td><td>${pctCell(share(m.passes_completed, m.passes_attempted))}</td></tr>`).join("") + "</tbody>";
}

const CMP_PANELS = [
  ["Attack", [["xG", "xg", 2], ["Shots", "shots"], ["On target", "shots_on_target"], ["Clear-cut chances", "clear_cut_chances"],
    ["Shots from outside the box", "shots_outside_box"], ["Woodwork", "woodwork"]]],
  ["Passing", [["Possession", "possession", 0, "%"], ["Passes completed", "passes_completed"], ["Pass completion", "pass_pct", 0, "%"],
    ["Progressive passes", "progressive_passes"], ["Final-third passes", "final_third_passes"], ["Crosses completed", "crosses_completed"]]],
  ["Defending", [["Tackles won", "tackles_completed"], ["Headers won", "headers_won"], ["Fouls", "fouls"], ["Yellow cards", "yellow_cards"],
    ["Corners", "corners"], ["Distance (km)", "distance_km", 1]]],
];
function withPassPct(s) {
  return s && { ...s, pass_pct: s.passes_attempted ? Math.round((100 * s.passes_completed) / s.passes_attempted) : null };
}
function comparePanelsHtml(m) {
  const us = withPassPct(m.us), them = withPassPct(m.them);
  if (!us) return "";
  const fmt = (v, dp, unit) => (v === null || v === undefined ? "—" : Number(v).toFixed(dp || 0) + (unit || ""));
  const row = ([label, key, dp, unit]) => {
    const a = us[key], b = them ? them[key] : null;
    if (!them) return `<div class="cmp-row"><span class="cmp-label">${esc(label)}</span><b>${fmt(a, dp, unit)}</b></div>`;
    const total = (a || 0) + (b || 0);
    const share = total > 0 ? Math.round((100 * (a || 0)) / total) : 50;
    return `<div class="cmp-row"><div class="cmp-head"><b>${fmt(a, dp, unit)}</b><span class="cmp-label">${esc(label)}</span><b>${fmt(b, dp, unit)}</b></div>
      <div class="cmp-bar"><i class="cmp-us" style="width:${share}%"></i><i class="cmp-them" style="width:${100 - share}%"></i></div></div>`;
  };
  const key = them ? `<p class="cmp-key"><span class="cmp-dot cmp-us"></span>Us <span class="cmp-dot cmp-them"></span>${esc(m.opponent)}</p>`
    : '<p class="muted small">No opponent stats for this match, so only your side is shown.</p>';
  return `${key}<div class="cmp-panels">${CMP_PANELS.map(([title, rows]) =>
    `<div class="cmp-panel"><h3>${title}</h3>${rows.map(row).join("")}</div>`).join("")}</div>`;
}
// FM keeps per-player details (minutes, rating) only for each player's most recent matches.
function matchNote(m) {
  if (m.details === "partial") return `Only ${m.players.length} of the players who played are listed: FM keeps match details only for each player's most recent matches, so there is no team rating either.`;
  if (m.details === "none") return "FM keeps match details only for each player's most recent matches, so this match has no player list or team rating.";
  return "";
}
function matchDetailHtml(m) {
  const v = (x, f = (y) => y) => (x === null || x === undefined ? "—" : f(x));
  const stats = [["xG", v(m.xg_for, (x) => x.toFixed(2))], ["Non-penalty xG", v(m.npxg_for, (x) => x.toFixed(2))],
    ["Shots (on target)", m.shots === null || m.shots === undefined ? "—" : `${m.shots} (${m.shots_on_target ?? "?"})`],
    ["Conversion", v(share(m.goals_for, m.shots), (x) => `${x}%`)], ["Clear-cut chances", v(m.clear_cut_chances)],
    ["Possession", v(m.possession, (x) => `${x}%`)], ["Passes", m.passes_attempted ? `${m.passes_completed} of ${m.passes_attempted} (${share(m.passes_completed, m.passes_attempted)}%)` : "—"],
    ["Progressive passes", v(m.progressive_passes)], ["Corners", v(m.corners)], ["Fouls", v(m.fouls)],
    ["Cards", `${m.yellow_cards ?? 0} yellow, ${m.red_cards ?? 0} red`], ["Distance", v(m.distance_km, (x) => `${x.toFixed(1)} km`)]];
  const hasOpp = m.xg_against !== null && m.xg_against !== undefined;
  if (hasOpp) stats.splice(2, 0, ["Opponent xG", m.xg_against.toFixed(2)],
    ["Opponent shots (on target)", m.shots_against === null || m.shots_against === undefined ? "—" : `${m.shots_against} (${m.shots_on_target_against ?? "?"})`]);
  const mins = (p) => (p.came_on ? `on ${p.came_on}'` : p.went_off ? `off ${p.went_off}'` : "");
  const players = (m.players || []).map((p) => `<tr class="clickable" data-player="${p.player_id}"><td class="l">${esc(p.name || "?")}</td>
      <td class="l muted">${esc(p.position || "")}</td><td>${v(p.minutes)} <span class="muted small">${mins(p)}</span></td><td>${ratingCell(p.rating)}</td>
      <td>${v(p.goals)}</td><td>${v(p.assists)}</td><td>${pctCell(share(p.passes_completed, p.passes_attempted))}</td></tr>`).join("");
  const team = m.us ? comparePanelsHtml(m)
    : `<div class="stat-grid">${stats.map(([k, x]) => `<div><span>${k}</span><b>${esc(String(x))}</b></div>`).join("")}</div>`;
  return `${team}
    <h3>Players</h3>${matchNote(m) ? `<p class="muted small">${matchNote(m)}</p>` : ""}<table class="grid"><thead><tr><th class="l">Name</th><th class="l">Pos</th><th>Mins</th><th>Rating</th><th>Goals</th><th>Assists</th><th>Pass</th></tr></thead>
    <tbody>${players || '<tr><td class="l muted" colspan="7">No player lines for this match.</td></tr>'}</tbody></table>
    ${hasOpp || m.us ? "" : '<p class="muted small">No opponent stats for this match, so only your side is shown.</p>'}`;
}

function openMatch(m) {
  openPanel(`${m.home ? "" : "@ "}${m.opponent}  ${m.goals_for}–${m.goals_against}`,
    `${m.date}${m.competition ? `, ${m.competition}` : ""}, ${m.home ? "home" : "away"}. Team rating ${m.team_rating === null || m.team_rating === undefined ? "—" : m.team_rating.toFixed(2)}.`,
    matchDetailHtml(m));
  document.querySelectorAll("#panel-body tr[data-player]").forEach((tr) => tr.addEventListener("click", () => openPlayer(Number(tr.dataset.player))));
}

async function loadMatches() {
  const out = await api.get_matches();
  const empty = $("#match-empty");
  if (!out.ok || !out.matches.length) {
    $("#match-summary").innerHTML = ""; $("#match-table").innerHTML = "";
    empty.hidden = false;
    empty.textContent = !out.ok ? (out.error === "Load a save first" ? "Load a save to see your matches." : out.error)
      : "No first-team matches played yet this season.";
    return;
  }
  empty.hidden = true;
  const s = out.summary;
  $("#match-summary").innerHTML = [["Played", s.played], ["Won", s.won], ["Drawn", s.drawn], ["Lost", s.lost],
    ["Goals", `${s.goals_for}–${s.goals_against}`], ["Team rating", s.team_rating === null ? "—" : s.team_rating.toFixed(2)],
    ["xG", s.xg === undefined ? "—" : s.xg.toFixed(1)], ["Opp. xG", s.xga === null || s.xga === undefined ? "—" : s.xga.toFixed(1)], ["Conversion", s.shots ? `${share(s.goals_for, s.shots)}%` : "—"],
    ["xA (season)", s.xa === undefined ? "—" : s.xa.toFixed(1)], ["Mistakes → goal", s.mlg === undefined ? "—" : s.mlg]]
    .map(([k, v]) => `<div class="fact"><b>${esc(v)}</b><span>${k}</span></div>`).join("");
  $("#match-table").innerHTML = matchRowsHtml(out.matches);
  $("#match-table").querySelectorAll("tr[data-match]").forEach((tr) => tr.addEventListener("click", () => openMatch(out.matches[Number(tr.dataset.match)])));
}

// Per-90 figures shown per position group (the most telling ones first).
function poolStatsPane(d) {
  return (d.season || []).length ? statsHtml(d)
    : '<p class="muted">No league stats for him yet. Press Read again in Scouting to read every player\'s season.</p>';
}
function statsHtml(d) {
  const rows = d.season || [];
  if (!rows.length) return '<p class="muted">No matches this season yet.</p>';
  const kind = { league: "League", cup: "Cup", continental: "Continental", overall: "All competitions" };
  // FM's team numbers can't be trusted (a B team's rows may say 0), so name the team on every row whenever the
  // player has rows for more than one team; a youth squad has no name of its own
  const several = new Set(rows.map((r) => r.team_name || "")).size > 1;
  const team = (r) => (several || r.team_slot ? ` <span class="muted">(${esc(r.team_name || "youth team")})</span>` : "");
  const table = `<table class="grid"><thead><tr><th class="l">Competition</th><th>Apps</th><th>Mins</th><th>Rating</th><th>Goals</th><th>Assists</th><th title="Player of the match">PoM</th></tr></thead><tbody>${
    rows.map((r) => `<tr><td class="l">${kind[r.kind] || esc(r.kind)}${team(r)}</td><td>${r.starts === null || r.starts === undefined ? '<span class="dash">—</span>' : r.starts}${r.sub_apps ? ` (${r.sub_apps})` : ""}</td>
      <td>${(r.minutes || 0).toLocaleString("en-US")}</td><td>${ratingCell(r.average_rating)}</td><td>${cell(r.goals)}</td><td>${cell(r.assists)}</td><td>${cell(r.pom)}</td></tr>`).join("")}</tbody></table>`;
  return table + statLinesHtml(d.stats);
}
function ordinal(n) {
  const t = n % 100, u = n % 10;
  return `${n}${t >= 11 && t <= 13 ? "th" : u === 1 ? "st" : u === 2 ? "nd" : u === 3 ? "rd" : "th"}`;
}
function rankText(rank, n, tie) {
  return rank ? `${tie ? "=" : ""}${ordinal(rank)} <span class="muted small">of ${n.toLocaleString("en-US")}</span>` : '<span class="dash">—</span>';
}
function statValue(r) {
  if (r.per90 === null || r.per90 === undefined) return '<span class="dash">—</span>';
  return r.is_rate ? `${Math.round(r.per90)}%` : Number(r.per90).toFixed(2);
}
function statLinesHtml(st) {
  if (!st) return "";
  if (!st.rows.length) return st.note ? `<p class="muted small">${esc(st.note)}</p>` : "";
  const where = st.league_name ? `In ${esc(st.league_name)}` : "In his league";
  const lines = st.rows.map((r) => `<tr><td class="l">${esc(r.label)}${r.lower_better ? ' <span class="muted small">(fewer is better)</span>' : ""}</td>
      <td>${r.total === null || r.total === undefined ? '<span class="dash">—</span>' : Number(r.total).toLocaleString("en-US", { maximumFractionDigits: 1 })}</td>
      <td>${statValue(r)}</td><td>${rankText(r.league_rank, r.league_n, r.league_tie)}</td><td>${rankText(r.top5_rank, r.top5_n, r.top5_tie)}</td></tr>`).join("");
  const table = `<table class="grid stat-lines"><thead><tr><th class="l">Stat</th><th>Season</th><th title="Per 90 minutes, or a percentage">Per 90</th>
      <th>${where}</th><th${st.in_top5 === false ? ' title="Where he would slot in among top-5-league players at his position"' : ""}>${st.in_top5 === false ? "If he played in the top 5" : "In the top 5"}</th></tr></thead><tbody>${lines}</tbody></table>`;
  const basis = st.pizza === "top5" ? "the top-5 leagues" : `${st.league_name || "his league"}`;
  const pizza = st.pizza ? `<figure class="pizza">${pizzaSvg(st.rows)}<figcaption class="muted small">Longer slice = higher rank among ${basis}
      (same position, 900+ league minutes).</figcaption></figure>` : "";
  const mins = st.minutes ? ` <span class="muted small">(league, ${st.minutes.toLocaleString("en-US")} mins)</span>` : "";
  return `<h3>Season stats${mins}</h3><div class="stat-wrap">${pizza}${table}</div>${st.note ? `<p class="muted small">${esc(st.note)}</p>` : ""}`;
}
function pizzaSvg(rows) {
  const ranked = rows.filter((r) => r.pct !== null && r.pct !== undefined);
  const n = ranked.length, R = 112, r0 = 22, step = (2 * Math.PI) / Math.max(n, 1);
  const pt = (rad, a) => `${(rad * Math.cos(a)).toFixed(1)},${(rad * Math.sin(a)).toFixed(1)}`;
  const wedge = (rad, a0, a1, cls) => `<path class="${cls}" d="M${pt(r0, a0)} L${pt(rad, a0)} A${rad},${rad} 0 0 1 ${pt(rad, a1)} L${pt(r0, a1)} A${r0},${r0} 0 0 0 ${pt(r0, a0)} Z"/>`;
  const parts = ranked.map((r, i) => {
    const a0 = -Math.PI / 2 + i * step + 0.02, a1 = a0 + step - 0.04, mid = (a0 + a1) / 2;
    const rad = r0 + ((R - r0) * r.pct) / 100;
    const [lx, ly] = [(R + 14) * Math.cos(mid), (R + 14) * Math.sin(mid)];
    const anchor = Math.abs(Math.cos(mid)) < 0.2 ? "middle" : Math.cos(mid) > 0 ? "start" : "end";
    const rank = r.top5_rank ? `${r.top5_tie ? "=" : ""}${ordinal(r.top5_rank)}` : r.league_rank ? `${r.league_tie ? "=" : ""}${ordinal(r.league_rank)}` : "";
    return `${wedge(R, a0, a1, "pz-bg")}${wedge(rad, a0, a1, `pz-slice ${r.pct >= 70 ? "pz-high" : r.pct < 30 ? "pz-low" : ""}`)}
      <text class="pz-label" x="${lx.toFixed(1)}" y="${ly.toFixed(1)}" text-anchor="${anchor}">${esc(r.label)}<tspan x="${lx.toFixed(1)}" dy="12" class="pz-rank">${rank}</tspan></text>`;
  }).join("");
  return `<svg class="pizza-svg" viewBox="-230 -150 460 300" role="img" aria-label="Season stats ranks">${parts}</svg>`;
}

/* ---------- scouting ---------- */
/* ---------- Scouting → Targets: weak starters and who would replace them ---------- */
const VERDICT_CLASS = { "Clear upgrade": "clear", "Upgrade": "up", "Bargain": "bargain", "Gamble": "gamble" };
function targetHtml(c) {
  const r = c.report;
  return `<li class="target"><div class="target-head"><a href="#" data-pool="${c.player_id}">${esc(c.name)}</a>
      <span class="muted small">${esc(c.club_name || "Free agent")}${c.age ? `, ${c.age}` : ""}</span>
      <span class="verdict verdict-${VERDICT_CLASS[r.verdict] || "up"}">${esc(r.verdict)}</span></div>
    <p>${esc(r.fit)}</p>${r.better.length ? `<p>Better: ${r.better.map(esc).join("; ")}</p>` : ""}
    <p class="muted">${esc(r.trust)}</p><p class="deal">${esc(r.deal)}</p>${r.risks.length ? `<p class="risks">${r.risks.map(esc).join("; ")}</p>` : ""}</li>`;
}
function targetsHtml(t) {
  if (t.state === "no_pool") return '<p class="empty">Read all players first: targets come from every player in the save.</p>';
  if (t.state === "no_xi") return '<p class="empty">No first-team line-up in this save, so there are no starters to compare.</p>';
  const b = t.budget;
  const head = b ? `<p class="muted">${money(b.transfer_budget)} transfer budget, ${money(b.wage_room)}/week wage room (FM finances, ${esc(b.month)}). Values stand in for asking prices.</p>`
    : '<p class="muted">Budget not found in this save, so only ideal targets are shown.</p>';
  const lead = t.any_weak ? "" : '<p class="advice">No starter is clearly weak. These two are the closest to an upgrade:</p>';
  const list = (rows, empty) => rows && rows.length ? `<ol class="targets">${rows.map(targetHtml).join("")}</ol>` : `<p class="muted small">${empty}</p>`;
  const cards = t.spots.map((s) => `<article class="target-card"><h3>${esc(s.name)} <span class="muted small">${esc(s.position)}${s.role ? `, ${esc(s.role)}` : ""}${s.stars !== null && s.stars !== undefined ? ` ${stars(s.stars)}` : ""}</span></h3>
      <p class="why">${s.reasons.map(esc).join("; ")}</p>
      <div class="target-cols"><section><h4>Ideal</h4>${list(s.ideal, "Nobody clearly better in this role.")}</section>
      ${s.realistic === null ? "" : `<section><h4>Realistic</h4>${list(s.realistic, "Nobody better within your budget.")}</section>`}</div></article>`).join("");
  const also = (t.also_low || []).length ? `<p class="muted also-low">Low in some stats, but nobody clearly better to sign: ${t.also_low.map((s) => `<b>${esc(s.name)}</b> (${s.reasons.map(esc).join("; ")})`).join(", ")}.</p>` : "";
  return head + lead + cards + also;
}
async function loadTargets() {
  $("#targets").innerHTML = '<p class="muted">Looking for weak starters…</p>';
  const t = await api.get_targets();
  $("#targets").innerHTML = t.ok ? targetsHtml(t) : `<p class="empty">${esc(t.error)}</p>`;
}

// In the Settings currency (game amount = save amount × rate); mirrors backroom/money.py.
function currency() { return (state.prefs && state.prefs.currency) || { symbol: "£", rate: 1 }; }
// An amount typed in the game's currency -> the save's amount, which is what the filters compare with.
function toSaveAmount(n) { return Math.round(n / currency().rate); }
function money(v) {
  if (typeof v !== "number" || !Number.isFinite(v)) return "—";
  const c = currency();
  v = Math.round(v * c.rate);
  if (Math.round(v / 1e3) >= 1000) return `${c.symbol}${(v / 1e6).toFixed(1).replace(/\.0$/, "")}M`;   // 999,500 is "1M", not "1000K"
  if (Math.round(v) >= 1e3) return `${c.symbol}${Math.round(v / 1e3)}K`;
  return `${c.symbol}${v}`;
}
// A floor typed in Settings: a whole number, or nothing (so "1e1" or "12.5" are refused, not read as 1 or 12).
function floorValue(s) { return /^\s*\d+\s*$/.test(String(s ?? "")) ? Number(s) : null; }
// Form values (strings) -> the filters search_pool takes; empty or unreadable numbers are left out.
function poolFilters(v) {
  const out = {};
  for (const k of ["position", "role", "contract_before"]) if (v[k]) out[k] = v[k];
  for (const k of ["min_stars", "age_min", "age_max", "min_pa", "max_value"]) {
    const n = Number(v[k]);
    if (v[k] !== "" && v[k] !== undefined && v[k] !== null && Number.isFinite(n)) out[k] = n;
  }
  if (out.max_value !== undefined) out.max_value = toSaveAmount(out.max_value);
  if (v.hide_loans) out.hide_loans = true;
  if (v.apply_floors) out.apply_floors = true;
  return out;
}
function poolCountText(total) {
  if (!total) return "No players match. Loosen the filters.";
  return `${total.toLocaleString("en-US")} player${total === 1 ? "" : "s"} found.`;
}
function pageText(page, total) {
  const from = page * 200 + 1, to = Math.min(total, (page + 1) * 200);
  return total ? `${from.toLocaleString("en-US")}–${to.toLocaleString("en-US")} of ${total.toLocaleString("en-US")}` : "";
}
const POOL_COLS = [
  col("name", "Name", (r) => esc(r.name), { align: "l", first: "asc" }),
  col("club_name", "Club", (r) => (r.club_name ? esc(r.club_name) : '<span class="tag tag-accent">Free agent</span>') + (r.on_loan ? ' <span class="mini-chip">Loan</span>' : ""), { align: "l", first: "asc" }),
  col("age", "Age", (r) => cell(r.age), { first: "asc" }),
  col("positions", "Positions", (r) => esc(r.positions.join(", ") || "—"), { align: "l", sortVal: (r) => bestPosRank(r.positions), first: "asc" }),
  col("role", "Role", (r) => (r.role ? esc(r.role) : '<span class="dash">—</span>'), { align: "l", title: "The chosen role, or the best role at a natural position", first: "asc" }),
  col("position", "Pos", (r) => esc(POS_LABEL[r.position] || r.position || "—"), { align: "l", title: "Position the stars are for", first: "asc" }),
  col("stars", "Stars", (r) => stars(r.stars), { align: "l", title: "Estimated stars in that role" }),
  col("ca", "CA", (r) => `<span class="num-big">${cell(r.ca)}</span>`),
  col("pa", "PA", (r) => cell(r.pa)),
  col("league_minutes", "Lg mins", (r) => (r.league_minutes ? r.league_minutes.toLocaleString("en-US") : '<span class="dash">—</span>'), { title: "League minutes this season" }),
  col("league_goals", "Goals", (r) => cell(r.league_goals), { title: "League goals this season" }),
  col("league_xg", "xG", (r) => (r.league_xg === null || r.league_xg === undefined ? '<span class="dash">—</span>' : r.league_xg.toFixed(1)), { title: "League expected goals this season" }),
  col("conversion", "Conv", (r) => pctCell(r.conversion ?? null), { title: "League goals per shot" }),
  col("consistency", "Cons", (r) => band(r.consistency), { title: "Consistency (hidden)" }),
  col("important_matches", "Big", (r) => band(r.important_matches), { title: "Important matches (hidden)" }),
  col("injury_proneness", "Inj", (r) => injuryBand(r.injury_proneness), { title: "Injury proneness (hidden, lower is better)", first: "asc" }),
  col("professionalism", "Prof", (r) => band(r.professionalism), { title: "Professionalism (hidden)" }),
  col("pressure", "Pres", (r) => band(r.pressure), { title: "Pressure (hidden)" }),
  col("transfer_value", "Value", (r) => esc(money(r.transfer_value))),
  col("release_clause", "Release", (r) => esc(money(r.release_clause)), { title: "Release clause (minimum fee)" }),
  col("contract_end", "Contract", (r) => cell(r.contract_end), { title: "Contract end date", first: "asc" }),
];

function readPoolForm() {
  const val = (id) => $(id).value.trim();
  return poolFilters({ position: val("#f-position"), role: val("#f-role"), min_stars: val("#f-stars"), age_min: val("#f-age-min"),
    age_max: val("#f-age-max"), min_pa: val("#f-min-pa"), max_value: val("#f-max-value"), contract_before: val("#f-contract"),
    hide_loans: $("#f-loans").checked, apply_floors: $("#f-floors").checked });
}

async function loadScouting() {
  if (!$("#targets").hidden) loadTargets();   // after a player read or a new save, the old targets no longer apply
  const p = await api.get_pool();
  const empty = $("#pool-empty");
  if (!p.ok) {
    $("#pool-status").textContent = ""; $("#pool-read").hidden = true; $("#pool-filters").hidden = true;
    $("#pool-table").innerHTML = ""; $("#pool-count").textContent = "";
    empty.hidden = false; empty.textContent = p.error === "Load a save first" ? "Load a save to scout players." : p.error;
    return;
  }
  state.poolRoles = p.roles || {};
  const posSel = $("#f-position");
  if (posSel.options.length === 1) {
    posSel.insertAdjacentHTML("beforeend", Object.keys(state.poolRoles).map((k) => `<option value="${esc(k)}">${esc(POS_LABEL[k] || k)}</option>`).join(""));
    $("#f-stars").insertAdjacentHTML("beforeend", [1, 1.5, 2, 2.5, 3, 3.5, 4, 4.5, 5].map((n) => `<option value="${n}">${n}</option>`).join(""));
  }
  $("#pool-read").hidden = false;
  if (!p.count) {
    $("#pool-status").textContent = "";
    $("#pool-filters").hidden = true; $("#pool-table").innerHTML = ""; $("#pool-count").textContent = "";
    empty.hidden = false;
    empty.textContent = p.last_read
      ? `Players were last read on game date ${p.last_read}, and your save has moved on since. Read all players again to scout the current database.`
      : "Read every player in your save once to start scouting. It takes about half a minute; big databases take longer.";
    $("#pool-read").textContent = p.last_read ? "Read again" : "Read all players";
    return;
  }
  empty.hidden = true;
  $("#pool-filters").hidden = false;
  $("#pool-status").textContent = `${p.count.toLocaleString("en-US")} players, read on game date ${p.built_for}. ${poolNote(p)}`.trim();
  $("#pool-read").textContent = "Read again";
  if (!state.poolRows) searchPool(false);   // a first look; does not replace the AI's shortlist
}

function fillRoles() {
  const roles = state.poolRoles[$("#f-position").value] || [];
  const sel = $("#f-role");
  sel.innerHTML = '<option value="">Best role</option>' + roles.map((r) => `<option value="${esc(r)}">${esc(r)}</option>`).join("");
  sel.disabled = !roles.length;
}

// Sorting and pages are done by the app across every match; the first page of a search the user ran
// (or re-sorted) becomes the AI's shortlist.
async function searchPool(remember = true, page = 0) {
  const res = await api.search_pool(readPoolForm(), remember, state.sort.pool || [], page);
  if (!res.ok) { $("#pool-count").textContent = res.error; return; }
  state.poolRows = res.rows;
  state.poolPage = res.page;
  $("#pool-count").textContent = poolCountText(res.total);
  $("#pool-page").textContent = res.pages > 1 ? pageText(res.page, res.total) : "";
  $("#pool-prev").disabled = res.page <= 0;
  $("#pool-next").disabled = res.page >= res.pages - 1;
  renderTable($("#pool-table"), POOL_COLS, res.rows, "pool", (r) => openPlayer(r.id, true), () => searchPool(true, 0));
  $("#pool-scroll").scrollTop = 0;
}

async function readPool() {
  const res = await api.start_pool();
  const status = $("#pool-status");
  if (!res.ok) { status.textContent = res.error; return; }
  $("#pool-read").disabled = true;
  status.textContent = "Reading all players…";
  for (;;) {
    await new Promise((r) => setTimeout(r, 700));
    let st;
    try { st = await api.pool_status(res.job_id); } catch (e) { st = { state: "error", error: "Lost contact with the app. Try again." }; }
    if (st.state === "running") { if (st.progress) status.textContent = st.progress; continue; }
    $("#pool-read").disabled = false;
    if (st.ok === false || st.state === "error") { status.textContent = st.error || "Reading all players failed. Try again."; return; }
    state.poolRows = null; state.coaches = null;
    return loadScouting();
  }
}

/* ---------- staff ---------- */
const jobCell = (r) => esc(words(r.job)) + (teamRank(r) ? ` <span class="mini-chip">${TEAM_TAG[teamRank(r)]}</span>` : "");
const STAFF_COLS = [
  col("name", "Name", (r) => esc(r.name), { align: "l", first: "asc" }),
  col("job", "Job", jobCell, { align: "l", title: "Sorted like FM: directors, manager, assistant, coaches, medical, analysts, scouts; first team, then B team, then U19", sortVal: (r) => teamRank(r) * 100 + jobRank(r.job), first: "asc" }),
  col("potential_job", "Potential job", (r) => (r.advice && r.advice.needs_new_contract ? `<span class="tag tag-accent">${esc(words(r.potential_job))}</span>` : esc(words(r.potential_job))), { align: "l", title: "The job that uses this person's best training area", sortVal: (r) => jobRank(r.potential_job), first: "asc" }),
  col("best_area", "Best area", (r) => esc(area(r.best_area)), { align: "l", first: "asc" }),
  col("best_stars", "Stars", (r) => stars(r.best_stars), { align: "l", title: "Estimated stars in the best area" }),
  col("current_area", "Area in current job", (r) => esc(area(r.current_area)), { align: "l", first: "asc" }),
  col("current_stars", "Stars ", (r) => stars(r.current_stars), { align: "l", title: "Estimated stars in the best area the current job allows" }),
  col("willing", "Would accept", (r) => (!r.advice || !r.advice.needs_new_contract ? '<span class="dash">—</span>' : r.willing === true ? '<span class="tag tag-good">Yes</span>' : r.willing === false ? '<span class="tag tag-bad">No</span>' : '<span class="tag tag-unknown">Set jobs</span>'), { align: "l", title: "Based on the preferred jobs you set in their panel" }),
  col("preferred_jobs", "Preferred jobs", (r) => jobChips(r.preferred_jobs), { align: "l", sortVal: (r) => r.preferred_jobs.length || null }),
];

// At most two tags, then "+N" with the whole list on hover, so a long list never makes the row tall.
function jobChips(jobs) {
  if (!jobs || !jobs.length) return '<span class="dash">—</span>';
  const shown = jobs.slice(0, 2).map((j) => `<span class="mini-chip">${esc(words(j))}</span>`).join("");
  const more = jobs.length > 2 ? `<span class="more">+${jobs.length - 2}</span>` : "";
  return `<span class="chips nowrap" title="${esc(jobs.map(words).join(", "))}">${shown}${more}</span>`;
}

async function loadStaff() {
  const out = await api.get_staff();
  const empty = $("#staff-empty");
  if (!out.ok) {
    $("#staff-table").innerHTML = "";
    empty.hidden = false; empty.textContent = out.error === "Load a save first" ? "Load a save to see your staff." : out.error;
    return;
  }
  empty.hidden = true;
  // flatten advice so the columns sort
  state.staffRows = out.rows.map((r) => ({ ...r, best_area: r.advice && r.advice.best_area, best_stars: r.advice && r.advice.best_stars,
    current_area: r.advice && r.advice.current_area, current_stars: r.advice && r.advice.current_stars,
    willing: r.advice && r.advice.needs_new_contract ? r.advice.willing : null }));
  renderTable($("#staff-table"), STAFF_COLS, state.staffRows, "staff", (r) => openStaff(r.id));
}

async function openStaff(id) {
  const d = await api.get_staff_member(id);
  if (!d.ok) { $("#load-status").textContent = d.error; return; }
  state.panel = { kind: "staff", id };
  const adv = d.advice;
  const verdict = !adv ? "" : adv.needs_new_contract
    ? `<p class="note">Best area is <b>${esc(area(adv.best_area))}</b>, which needs a <b>${esc(words(adv.required_job))}</b> contract. ${adv.willing === true ? "Their preferred jobs include it." : adv.willing === false ? "It isn't one of their preferred jobs, so they'd likely refuse." : "Set their preferred jobs below to see if they'd accept."}</p>`
    : `<p class="note">Their current job already allows their best area, <b>${esc(area(adv.best_area))}</b>.</p>`;
  const areas = d.areas.map((a, i) => `<div class="area${i === 0 ? " best" : ""}"><span>${esc(area(a.area))}</span>${stars(a.stars)}</div>`).join("");
  const groups = Object.entries(d.groups).map(([g, attrs]) => `<div class="attr-col"><h3>${g}</h3>${Object.entries(attrs).map(([k, v]) => `<div class="attr"><span>${esc(words(k))}</span><b>${band(v)}</b></div>`).join("")}</div>`).join("");
  const jobs = d.jobs.map((j) => `<label><input type="checkbox" value="${esc(j)}" ${d.preferred_jobs.includes(j) ? "checked" : ""}> ${esc(words(j))}</label>`).join("");
  openPanel(d.name, words(d.job),
    `${verdict}
     <h3>Training areas (estimated)</h3><div class="areas">${areas}</div>
     <div class="attr-cols">${groups}</div>
     <h3>Preferred jobs</h3>
     <p class="muted">Copy the green pies from their Preferred Jobs list in FM.</p>
     <div class="job-list" id="panel-jobs">${jobs}</div>
     <div class="step-actions"><button id="jobs-save" class="btn btn-primary">Save preferred jobs</button></div>`);
  $("#jobs-save").addEventListener("click", async () => {
    const ticked = [...document.querySelectorAll("#panel-jobs input:checked")].map((i) => i.value);
    const res = await api.set_preferred_jobs(id, ticked);
    if (!res.ok) { $("#load-status").textContent = res.error; return; }
    await loadStaff(); openStaff(id);
  });
}

/* ---------- coach search (every club's staff, read with "Read all players") ---------- */
function staffSearchCols(areaKey) {
  const score = (r) => (areaKey ? (r.stars || {})[areaKey] : r.best_stars);
  return [
    col("name", "Name", (r) => esc(r.name), { align: "l", first: "asc" }),
    col("club_name", "Club", (r) => (r.free ? '<span class="v-good">Free agent</span>' : cell(r.club_name)), { align: "l" }),
    col("job", "Job", (r) => esc(words(r.job || "")), { align: "l" }),
    col("age", "Age", (r) => cell(r.age)),
    col("wage", "Wage", (r) => (r.wage ? esc(money(r.wage)) : '<span class="dash">—</span>'), { title: "Weekly wage" }),
    col("contract_end", "Contract", (r) => cell(r.contract_end)),
    col("score", areaKey ? area(areaKey) : "Stars", (r) => stars(score(r)), { sortVal: score }),
    ...(areaKey ? [] : [col("best_area", "Best area", (r) => esc(area(r.best_area)), { align: "l" })]),
  ];
}
function coachFilters() {
  const v = (id) => $(id).value.trim();
  return { job: v("#c-job") || null, area: v("#c-area") || null, min_stars: v("#c-stars") || null,
           age_max: v("#c-age") || null, wage_max: Number.isFinite(Number(v("#c-wage"))) && v("#c-wage") ? toSaveAmount(Number(v("#c-wage"))) : null,
           free_only: $("#c-free").checked,
           exclude_own: $("#c-own").checked };
}
async function searchCoaches() {
  const f = coachFilters();
  const res = await api.search_staff(f);
  if (!res.ok) { $("#coach-count").textContent = res.error; return; }
  state.coaches = res.rows;
  $("#coach-count").textContent = res.note || (res.total > res.rows.length
    ? `${res.total.toLocaleString("en-US")} found, showing the best ${res.rows.length}.` : `${res.total.toLocaleString("en-US")} found.`);
  renderTable($("#coach-table"), staffSearchCols(f.area), state.coaches, "coaches", (r) => openPoolStaff(r.id));
}
async function openPoolStaff(id) {
  const d = await api.get_pool_staff(id);
  if (!d.ok) { $("#load-status").textContent = d.error; return; }
  state.panel = { kind: "pool-staff", id };
  const areas = d.areas.map((a, i) => `<div class="area${i === 0 ? " best" : ""}"><span>${esc(area(a.area))}</span>${stars(a.stars)}</div>`).join("");
  const groups = Object.entries(d.groups).map(([g, attrs]) => `<div class="attr-col"><h3>${g}</h3>${Object.entries(attrs).map(([k, v]) => `<div class="attr"><span>${esc(words(k))}</span><b>${band(v)}</b></div>`).join("")}</div>`).join("");
  const where = d.free ? "Free agent" : `${d.club_name || "?"}${d.contract_end ? `, contract to ${d.contract_end}` : ""}`;
  openPanel(d.name, `${words(d.job || "")}, ${d.age ?? "?"} years old. ${where}`,
    `<h3>Training areas (estimated)</h3><div class="areas">${areas}</div><div class="attr-cols">${groups}</div>`);
}

/* ---------- coach assignments (ticked here: fmsave can't read FM's own yet) ---------- */
const GRID_AREAS = ["Attacking_Tactical", "Attacking_Technical", "Defending_Tactical", "Defending_Technical",
  "Possession_Tactical", "Possession_Technical", "Goalkeeping", "Fitness", "Set_Pieces"];   // FM's column order
function coachGridHtml(g) {
  const fromSave = g.source === "save";   // FM's own Coach Assignments: change them in FM, not here
  const head = GRID_AREAS.map((a) => { const [m, s] = a.split("_"); return `<th>${a === "Set_Pieces" ? "Set<br>pieces" : s ? `${m}<br><span class="muted">${s.toLowerCase()}</span>` : m}</th>`; }).join("");
  const cell = (c, a) => {
    const x = c.areas[a];
    const box = `<input type="checkbox" data-coach="${c.id}" data-area="${a}" aria-label="${esc(c.name)}: ${esc(area(a))}"${x.assigned ? " checked" : ""}${x.allowed && g.career_known && !fromSave ? "" : " disabled"}>`;
    const st = x.assigned ? stars(x.stars) : x.allowed ? `<span class="alone">${stars(x.alone)}</span>` : "";
    return `<td class="grid-cell${x.assigned ? " is-on" : ""}">${box} ${st}</td>`;
  };
  const rows = g.coaches.map((c) => `<tr><td class="l"><b>${esc(c.name)}</b><br><span class="muted small">${esc(words(c.job || ""))}${c.count > 1 ? `, ${c.count} categories` : ""}</span></td>${GRID_AREAS.map((a) => cell(c, a)).join("")}</tr>`).join("");
  const byArea = Object.fromEntries(g.areas.map((a) => [a.area, a]));
  const foot = `<tr><td class="l">Coach workload</td>${GRID_AREAS.map((a) => `<td><span class="wl wl-${byArea[a].workload.toLowerCase()}">${byArea[a].workload}</span></td>`).join("")}</tr>
    <tr><td class="l">Lead coach</td>${GRID_AREAS.map((a) => `<td title="${esc(byArea[a].lead_coach || (byArea[a].manager ? "you" : "nobody"))}">${byArea[a].lead ? stars(byArea[a].lead) : byArea[a].manager ? '<span class="muted">You</span>' : '<span class="muted">0★</span>'}</td>`).join("")}</tr>`;
  const you = (g.manager_areas || []).length
    ? `<p class="muted small">You train ${g.manager_areas.map((a) => esc(area(a))).join(" and ")} yourself. The app can't rate you as a coach, so those categories count no coach's stars here.</p>` : "";
  const tips = g.tips.length ? `<div class="advice">${g.tips.map((t) => `<p>${esc(t)}</p>`).join("")}</div>` : "";
  const best = !g.career_known ? "" : g.best.changes.length
    ? `<div class="advice"><h4>Best setup for your coaches (about +${g.best.gain}★ overall, estimate)</h4><ul>${g.best.changes.map((c) =>
        `<li>${c.on ? "Tick" : "Untick"} ${esc(c.name)} in ${esc(area(c.area))}</li>`).join("")}</ul>
        ${fromSave ? '<span class="muted small">Make these changes in FM\'s Coach Assignments screen, save, and load the save again.</span>'
          : '<button class="btn" id="apply-best">Use this setup</button> <span class="muted small">Then set the same in FM too: the app can\'t change your game.</span>'}</div>`
    : `<div class="advice"><p>${fromSave ? "Your setup in FM" : "Your ticks"} are already the best setup the app can find for these coaches.</p></div>`;
  const hires = !g.pool_read ? '<p class="muted small">Press Read all players (Scouting) to see coaches at other clubs who would lift your weakest categories.</p>'
    : g.hires.length ? `<div class="advice"><h4>Coaches who would lift your weakest categories</h4>${g.hires.map((h) =>
        `<p><b>${esc(area(h.area))}</b> <span class="muted">(now ${h.lead ? stars(h.lead) : "0★"})</span>: ${h.candidates.map((c) =>
          `<a href="#" data-poolstaff="${c.id}">${esc(c.name)}</a> ${stars(c.stars)} <span class="muted">${c.free ? "out of work" : esc(c.club_name || "")}${c.age ? `, ${c.age}` : ""}</span>`).join("; ")}</p>`).join("")}</div>`
    : '<p class="muted small">No coach at another club would clearly beat your weakest categories.</p>';
  const career = g.career_known ? "" : '<p class="empty">This save doesn\'t say whose career it is, so ticks can\'t be kept. Load a newer save of your career to use the grid.</p>';
  const intro = fromSave ? "Read from your save: these are the ticks on FM's Coach Assignments screen. Change them in FM and load the save again."
    : "This save's assignments can't be read, so tick what you set in FM's Coach Assignments screen. If you train a category yourself in FM, the app can't count you here.";
  return `<p class="muted small">${intro}
    Faded stars are what a coach would give alone; a ticked coach covering several categories loses about 1★ in each
    (an estimate from in-game tests).</p>${you}${career}${tips}
    <div class="table-wrap"><table class="grid coach-grid"><thead><tr><th class="l">Coach</th>${head}</tr></thead><tbody>${rows}</tbody><tfoot>${foot}</tfoot></table></div>${best}${hires}`;
}
let gridSeq = 0;
async function loadCoachGrid() {
  const seq = ++gridSeq;                     // rapid ticks: only the newest answer is drawn
  const g = await api.get_coach_grid();
  if (seq !== gridSeq) return;
  state.grid = g.ok ? g : null;
  $("#coach-grid").innerHTML = g.ok ? coachGridHtml(g) : `<p class="empty">${esc(g.error)}</p>`;
}

/* ---------- AI Backroom ---------- */
// Safe, small formatting for AI answers: escape first, then **bold**, "- " lists, "#" headings, paragraphs.
function renderMessage(text) {
  const inline = (t) => esc(t).replace(/\*\*(.+?)\*\*/g, "<strong>$1</strong>");
  const LIST = /^\s*([-*•]|\d+\.)\s+/;
  const out = []; let para = []; let list = []; let table = [];
  const cells = (l) => l.trim().replace(/^\|/, "").replace(/\|$/, "").split("|").map((c) => c.trim());
  const flushTable = () => {
    if (!table.length) return;
    const rows = table.filter((l) => !/^\s*\|?[\s:|-]+\|?\s*$/.test(l)).map(cells);   // drop the |---| line
    const [head, ...body] = rows;
    out.push(`<div class="msg-table"><table><thead><tr>${head.map((c) => `<th>${inline(c)}</th>`).join("")}</tr></thead>` +
      `<tbody>${body.map((r) => `<tr>${r.map((c) => `<td>${inline(c)}</td>`).join("")}</tr>`).join("")}</tbody></table></div>`);
    table = [];
  };
  const flushPara = () => { if (para.length) out.push(`<p>${para.map(inline).join("<br>")}</p>`); para = []; };
  const flushList = () => { if (list.length) out.push(`<ul>${list.map((l) => `<li>${inline(l)}</li>`).join("")}</ul>`); list = []; };
  for (const line of String(text || "").split("\n")) {
    if (/^\s*\|.*\|\s*$/.test(line)) { flushPara(); flushList(); table.push(line); continue; }
    flushTable();
    if (!line.trim()) { flushPara(); flushList(); continue; }
    if (LIST.test(line)) { flushPara(); list.push(line.replace(LIST, "")); continue; }
    flushList();
    if (/^#{1,4}\s+/.test(line)) { flushPara(); out.push(`<p><strong>${inline(line.replace(/^#{1,4}\s+/, ""))}</strong></p>`); continue; }
    para.push(line);
  }
  flushPara(); flushList(); flushTable();
  return out.join("");
}

const br = { busy: false, chips: [] };
function chosenSlices() { return [...document.querySelectorAll(".br-side input[type=checkbox]:checked")].map((i) => i.value); }
function bubble(role, html, extra = "") { return `<div class="msg msg-${role} ${extra}"><div class="msg-who">${role === "user" ? "You" : "Staff"}</div><div class="msg-body">${html}</div></div>`; }

async function loadBackroom() {
  const b = await api.get_backroom();
  if (!b.ok) return;
  br.chips = b.chips;
  $("#chip-list").innerHTML = b.chips.map((c, i) => `<button class="chip-q" data-i="${i}" title="${esc(c.question)}">${esc(c.label)}</button>`).join("");
  $("#chip-list").querySelectorAll(".chip-q").forEach((el) => el.addEventListener("click", () => {
    const c = br.chips[+el.dataset.i];
    document.querySelectorAll(".br-side input[type=checkbox]").forEach((i) => (i.checked = c.slices.includes(i.value)));
    sendChat(c.question);
  }));
  $("#report-list").innerHTML = b.reports.length
    ? b.reports.map((r) => `<button class="report-item" data-id="${r.id}"><b>${r.mode === "full" ? "Full" : "Compact"}</b> <span class="muted">${esc(r.game_date || "")}</span></button>`).join("")
    : '<p class="muted">None yet. A briefing is saved here and reopens without using your AI allowance.</p>';
  $("#report-list").querySelectorAll(".report-item").forEach((el) => el.addEventListener("click", () => openReport(+el.dataset.id)));
  const feed = $("#chat-feed");
  feed.innerHTML = !b.loaded
    ? '<p class="muted">Load a save to talk to your staff.</p>'
    : b.messages.length ? b.messages.map((m) => bubble(m.role, m.role === "user" ? `<p>${esc(m.content)}</p>` : renderMessage(m.content))).join("")
    : '<p class="muted">Ask a question or pick a quick question on the left. Each message uses one request from your AI allowance.</p>';
  if (br.job) {   // a request is still running (the user left the tab and came back)
    if (feed.querySelector("p.muted")) feed.innerHTML = "";
    feed.insertAdjacentHTML("beforeend", bubble("assistant", `<p class="muted">${esc(br.job.text)}</p>`, "msg-pending"));
  }
  feed.scrollTop = feed.scrollHeight;
  setBusy(b.busy || !!br.job);
}

function setBusy(on) {
  br.busy = on;
  ["#chat-send", "#run-compact", "#run-full", "#chat-clear"].forEach((id) => ($(id).disabled = on));
  document.querySelectorAll(".chip-q").forEach((b) => (b.disabled = on));
}

async function waitAi(jobId, onProgress) {
  for (;;) {
    const st = await api.ai_status(jobId);
    if (!st.ok) return { state: "error", error: st.error };
    if (st.state !== "running") return st;
    if (onProgress) onProgress(st.progress);
    await new Promise((r) => setTimeout(r, 800));
  }
}

function pendingBody() { return $("#chat-feed").querySelector(".msg-pending .msg-body"); }   // looked up fresh: the feed may have been rebuilt

function setPending(text) {
  if (br.job) br.job.text = text;
  const el = pendingBody();
  if (el) el.innerHTML = `<p class="muted">${esc(text)}</p>`;
}

function showAiError(error, partial) {
  const feed = $("#chat-feed");
  const old = feed.querySelector(".msg-pending");
  if (old) old.remove();
  const kept = (partial || []).length
    ? `<p>These parts finished before the error (not saved):</p>` + partial.map((s) => `<h3>${esc(s.title)}</h3>${renderMessage(s.text)}`).join("")
    : "";
  feed.insertAdjacentHTML("beforeend", bubble("assistant", `<p>${esc(error)}</p>${kept}`, "msg-error"));
  feed.scrollTop = feed.scrollHeight;
}

/* Screenshots: scaled down in the page (long edge 1568 px, JPEG) so they stay small for the AI. */
const SHOT_EDGE = 1568;
function fitSize(w, h, max = SHOT_EDGE) {
  const k = Math.min(1, max / Math.max(w, h));
  return [Math.round(w * k), Math.round(h * k)];
}
function attachShot(file) {
  if (!file || !/^image\/(png|jpeg|webp)$/.test(file.type)) return;
  const img = new Image();
  img.onerror = () => { URL.revokeObjectURL(img.src); showAiError("That picture couldn't be read. Try a PNG or JPEG screenshot."); };
  img.onload = () => {
    const [w, h] = fitSize(img.naturalWidth, img.naturalHeight);
    const c = document.createElement("canvas"); c.width = w; c.height = h;
    const g = c.getContext("2d");
    g.fillStyle = "#fff"; g.fillRect(0, 0, w, h);        // transparent parts would turn black as JPEG
    g.drawImage(img, 0, 0, w, h);
    br.shot = c.toDataURL("image/jpeg", 0.85);
    $("#chat-shot-img").src = br.shot; $("#chat-shot").hidden = false;
    URL.revokeObjectURL(img.src);
  };
  img.src = URL.createObjectURL(file);
}
function clearShot() { br.shot = null; $("#chat-shot").hidden = true; $("#chat-shot-img").removeAttribute("src"); $("#chat-file").value = ""; }
async function sendChat(text) {
  const q = (text ?? $("#chat-input").value).trim();
  if (!q || br.busy) return;
  const shot = br.shot || null;
  const res = await api.send_chat(q, chosenSlices(), br.pinned ?? null, shot);
  const feed = $("#chat-feed");
  if (!res.ok) return showAiError(res.error);
  if (feed.querySelector("p.muted")) feed.innerHTML = "";
  br.job = { text: "Thinking…" };
  if (shot) clearShot();
  feed.insertAdjacentHTML("beforeend", bubble("user", `<p>${esc(q)}${shot ? ' <span class="muted small">[screenshot]</span>' : ""}</p>`) + bubble("assistant", '<p class="muted">Thinking…</p>', "msg-pending"));
  feed.scrollTop = feed.scrollHeight;
  $("#chat-input").value = "";
  setBusy(true);
  const st = await waitAi(res.job_id);
  br.job = null;
  setBusy(false);
  if (st.state === "error") return showAiError(st.error);
  loadBackroom();
}

async function runBriefing(mode) {
  if (br.busy) return;
  const res = await api.start_briefing(mode);
  if (!res.ok) return showAiError(res.error);
  const feed = $("#chat-feed");
  br.job = { text: "Starting the briefing…" };
  feed.insertAdjacentHTML("beforeend", bubble("assistant", '<p class="muted">Starting the briefing…</p>', "msg-pending"));
  feed.scrollTop = feed.scrollHeight;
  setBusy(true);
  const st = await waitAi(res.job_id, (p) => { if (p) setPending(p.startsWith("Waiting") ? `${p}…` : `${p} is writing…`); });
  br.job = null;
  setBusy(false);
  if (st.state === "error") return showAiError(st.error, st.partial);
  await loadBackroom();
  openReport(st.result);
}

async function openReport(id) {
  const r = await api.get_report(id);
  if (!r.ok) return;
  const rep = r.report;
  openPanel(rep.mode === "full" ? "Full briefing" : "Compact briefing", `Game date ${rep.game_date || "?"}, saved ${rep.created_at.slice(0, 10)}`,
    rep.sections.map((s) => `<section class="brief-sec"><h3>${esc(s.title)}</h3>${renderMessage(s.text)}</section>`).join("") +
    '<div class="brief-ask"><button class="btn btn-primary" id="ask-report">Ask about this briefing</button></div>');
  $("#ask-report").addEventListener("click", () => {
    pinBriefing(rep.id, `Asking about the ${rep.mode === "full" ? "Full" : "Compact"} briefing of ${rep.game_date || "?"}`);
    closePanel();
    $("#chat-input").focus();
  });
}

// While pinned, every chat message carries that briefing (in full, within the size limit) instead of only the latest one.
function pinBriefing(id, label) {
  br.pinned = id;
  $("#chat-pin-label").textContent = label || "";
  $("#chat-pin").hidden = id == null;
}

async function copyPrompt() {
  const res = await api.copy_prompt($("#chat-input").value || "Give me a short briefing on my squad.", chosenSlices());
  if (!res.ok) { $("#chat-feed").insertAdjacentHTML("beforeend", bubble("assistant", `<p>${esc(res.error)}</p>`, "msg-error")); return; }
  try { await navigator.clipboard.writeText(res.text); $("#copy-prompt").textContent = "Copied"; setTimeout(() => ($("#copy-prompt").textContent = "Copy prompt"), 2000); }
  catch (e) { openPanel("Copy prompt", "Select all and copy, then paste into any AI chat", `<textarea class="prompt-box" readonly>${esc(res.text)}</textarea>`); }
}

/* ---------- settings ---------- */
const FLOOR_IDS = { consistency: "#floor-consistency", important_matches: "#floor-important-matches", professionalism: "#floor-professionalism", pressure: "#floor-pressure", injury_proneness_max: "#floor-injury-proneness" };

async function openSettings() {
  const st = await refreshState();
  const p = state.prefs || {};
  Object.entries(FLOOR_IDS).forEach(([k, id]) => ($(id).value = (p.floors || {})[k] ?? ""));
  $("#growth-age").value = p.growth_age ?? 24;
  const cur = p.currency || { symbol: "£", rate: 1 };
  $("#currency-symbol").value = cur.symbol; $("#currency-rate").value = cur.rate;
  const c = p.colours || DEFAULT_COLOURS;
  $("#colour-primary").value = c.primary; $("#colour-secondary").value = c.secondary;
  $("#colours-note").textContent = st && st.save ? `Colours for ${st.save.club_name}, saved for this club only. They colour your player magnets and the crest.` : "Load a save to set your club's colours. Until then the default colours are used.";
  drawMagnetPreview();
  $("#prefs-result").textContent = "";
  endTour(false);   // after the awaits: a tab load may have started one meanwhile
  $("#settings").hidden = false;
}

async function saveSettings() {
  const out = $("#prefs-result");
  const floors = {};
  Object.entries(FLOOR_IDS).forEach(([k, id]) => { const n = floorValue($(id).value); if (n !== null) floors[k] = n; });
  const rate = $("#currency-rate").value.trim();   // left empty: keep the saved rate
  const res = await api.save_preferences(floors, parseInt($("#growth-age").value, 10), $("#currency-symbol").value,
                                         rate === "" ? null : Number(rate));
  if (!res.ok) { out.textContent = res.error; out.className = "result bad"; return; }
  if (state.save) {
    const col = await api.set_club_colours($("#colour-primary").value, $("#colour-secondary").value);
    if (!col.ok) { out.textContent = col.error; out.className = "result bad"; return; }
  }
  out.textContent = "Saved."; out.className = "result ok";
  await refreshState();
  if (state.view === "squad") loadSquad();
  const open = state.panel;                                // re-draw an open panel so new settings apply at once
  if (open) open.kind === "player" ? openPlayer(open.id) : openStaff(open.id);
}

/* ---------- tab tours ---------- */
const TOURS = {
  squad: [
    { sel: "#view-squad .segmented", title: "Your squads", text: "Switch between your first team, B team, U19, players out on loan, and Planning: a depth chart for this season and the next two." },
    { sel: "#pitches", title: "Your best XI", text: "Your first-team tactic, filled with your strongest players by role stars: in possession on the left, out of possession on the right." },
    { sel: "#squad-scroll", title: "Every player", text: "Role stars are the app's own estimate, not a number from the game. Click a player for attributes, development and season stats." },
  ],
  matches: [
    { sel: "#match-summary", title: "Your season so far", text: "First-team results this season at a glance." },
    { sel: "#view-matches .table-wrap", title: "Every match", text: "Team rating is the average of your players' match ratings. Click a match to see each player's rating, goals and passing." },
  ],
  staff: [
    { sel: "#view-staff .staff-switch", title: "Three views", text: "Your staff, who coaches which training area, and a search for coaches at other clubs or out of work." },
    { sel: "#staff-own .table-wrap", title: "Coaching stars", text: "Estimates that matched FM27 on 111 of 112 checks. Click anyone to see every training area and set their preferred jobs." },
  ],
  scouting: [
    { sel: "#pool-read", title: "Read every player", text: "The first time, read all players in your save. It takes a while, then searching is instant." },
    { sel: "#pool-filters", title: "Search", text: "Filter by position, role, stars, age, potential, value and contract. 'Hidden floors' are set in Settings." },
    { sel: "#scout-switch", title: "Targets", text: "For your weakest starters, the app suggests better players: ideal ones, and realistic ones within your transfer budget and wage room." },
  ],
  nextmatch: [
    { sel: "#next-read", title: "Read your next opponents", text: "Reads your next two first-team opponents from your save. Read again after you save a new day in FM." },
    { sel: "#next-match", title: "Them and us", text: "Their likely XI, how they attack and where they're weak are guesses from the save. Our XI says who needs rest, who comes on late and how long to play someone before a bigger match." },
  ],
  office: [
    { sel: "#office", title: "Your desk", text: "Bids, board objectives, promises you've made to players, and board requests, all from your save. The number on the Office tab counts promises due within 30 days or overdue." },
  ],
  backroom: [
    { sel: "#view-backroom .br-side", title: "What your staff see", text: "Tick what the AI may read about your club, or use a quick question." },
    { sel: "#view-backroom .composer", title: "Ask your staff", text: "Ask anything about your squad, a player or your coaches. You can paste an FM screenshot. It needs an AI key: set one in Settings → AI provider." },
  ],
};
const tourSteps = (view, isShown) => (TOURS[view] || []).filter((s) => isShown(s.sel));
const shouldTour = (view, seen, hasSave, busy) => hasSave && !busy && view in TOURS && !seen.includes(view);
const tourBusy = () => ["#loading", "#wizard", "#settings", "#about", "#info-panel"].some((s) => !$(s).hidden);
const panelShown = (sel) => { const el = $(sel); return !!el && el.offsetParent !== null && el.getBoundingClientRect().height > 0; };
let tour = null;   // the open tour: { view, steps, i, root }

function startTour(view) {
  if (tour || !state.save || tourBusy()) return;
  const steps = tourSteps(view, panelShown);
  if (!steps.length) return;   // nothing on screen to explain yet: try again on a later visit
  const root = document.createElement("div");
  root.id = "tour";
  root.innerHTML = `<div class="tour-block"></div><div class="tour-hole"></div>
    <div class="tour-note" role="dialog" aria-modal="true" aria-labelledby="tour-title"><h3 id="tour-title"></h3><p></p>
    <div class="tour-foot"><span class="tour-count muted small"></span><button class="btn btn-quiet tour-skip">Skip</button><button class="btn btn-primary tour-next">Next</button></div></div>`;
  document.body.appendChild(root);
  tour = { view, steps, i: 0, root };
  root.querySelector(".tour-skip").addEventListener("click", () => endTour(true));
  root.querySelector(".tour-next").addEventListener("click", () => {
    if (tour.i + 1 >= tour.steps.length) endTour(true); else { tour.i += 1; tourStep(); }
  });
  root.querySelector(".tour-block").addEventListener("mousedown", (e) => e.preventDefault());   // focus stays on the note
  document.addEventListener("keydown", trapTourTab, true);
  window.addEventListener("resize", placeTour);
  window.addEventListener("scroll", placeTour, true);
  tourStep();
}

function trapTourTab(e) {   // Tab and Shift+Tab move only between Skip and Next, wherever focus is
  if (!tour || e.key !== "Tab") return;
  const [skip, next] = [tour.root.querySelector(".tour-skip"), tour.root.querySelector(".tour-next")];
  e.preventDefault();
  (document.activeElement === next ? skip : next).focus();
}

function tourStep() {
  const s = tour.steps[tour.i], root = tour.root;
  root.querySelector("#tour-title").textContent = s.title;
  root.querySelector(".tour-note p").textContent = s.text;
  root.querySelector(".tour-count").textContent = `${tour.i + 1} of ${tour.steps.length}`;
  root.querySelector(".tour-next").textContent = tour.i + 1 >= tour.steps.length ? "Done" : "Next";
  const el = $(s.sel);
  if (el) el.scrollIntoView({ block: "nearest" });
  placeTour();
  root.querySelector(".tour-next").focus();
}

function placeTour() {
  if (!tour) return;
  const el = $(tour.steps[tour.i].sel);
  if (!el) return;
  const pad = 6, gap = 12, vw = window.innerWidth, vh = window.innerHeight;
  const r = el.getBoundingClientRect();
  const top = Math.max(0, r.top - pad), left = Math.max(0, r.left - pad);
  const hole = tour.root.querySelector(".tour-hole"), note = tour.root.querySelector(".tour-note");
  Object.assign(hole.style, { top: `${top}px`, left: `${left}px`,
    width: `${Math.min(vw, r.right + pad) - left}px`, height: `${Math.min(vh, r.bottom + pad) - top}px` });
  const nh = note.offsetHeight, nw = note.offsetWidth;
  const below = r.bottom + pad + gap, above = r.top - pad - gap - nh;
  const y = below + nh <= vh ? below : above >= 0 ? above : Math.max(gap, vh - nh - gap);   // tall panel: overlap its bottom
  note.style.top = `${y}px`;
  note.style.left = `${Math.min(Math.max(gap, r.left), vw - nw - gap)}px`;
}

function endTour(markSeen) {
  if (!tour) return;
  const { view, root } = tour;
  tour = null;
  root.remove();
  document.removeEventListener("keydown", trapTourTab, true);
  window.removeEventListener("resize", placeTour);
  window.removeEventListener("scroll", placeTour, true);
  if (!markSeen) return;
  const seen = (state.prefs && state.prefs.tours_seen) || [];
  if (!seen.includes(view) && state.prefs) state.prefs.tours_seen = [...seen, view];
  api.mark_tour_seen(view).catch(() => {});
}

/* ---------- wizard ---------- */
function wizardStep(n) {
  document.querySelectorAll("#wizard .step").forEach((s) => (s.hidden = s.dataset.step !== String(n)));
  document.querySelectorAll("#wizard .steps li").forEach((li) => {
    li.classList.toggle("is-on", li.dataset.step === String(n));
    li.classList.toggle("is-done", +li.dataset.step < n);
  });
  if (n === 3) fillSaves();
}
async function openWizard(startAt) {
  const st = await api.get_state();
  const found = await api.detect_saves();
  const dirs = found.ok ? found.dirs : [];
  $("#dirs-found").textContent = dirs.length ? "Found your FM27 save folder:" : "";
  $("#dirs-list").innerHTML = dirs.map((d) => `<li>${esc(d)}</li>`).join("");
  $("#dirs-none").hidden = dirs.length > 0;
  if (st.ok) {
    $("#provider").value = st.settings.provider;
    $("#model").value = st.settings.model;
    $("#vision-model").value = st.settings.vision_model || "";
    $("#base-url").value = st.settings.provider === "custom" ? st.settings.base_url : "";
    $("#base-url-field").hidden = st.settings.provider !== "custom";
    $("#api-key").placeholder = st.has_key ? "Saved. Leave empty to keep it" : "Paste your API key";
    $("#key-insecure").hidden = !(st.has_key && st.key_insecure);
  }
  $("#finish").disabled = !(st.ok && st.save);
  $("#settings").hidden = true;
  endTour(false);
  $("#wizard").hidden = false;
  wizardStep(startAt || 1);
}
async function fillSaves() {
  const found = await api.detect_saves();
  const saves = found.ok ? found.saves.slice(0, 8) : [];
  $("#saves-list").innerHTML = saves.length
    ? saves.map((s, i) => `<li><button data-i="${i}"><span>${esc(s.name)}</span><span class="when">${esc(ago(s.modified))}</span></button></li>`).join("")
    : '<li class="muted">No saves found automatically. Browse for one below.</li>';
  $("#saves-list").querySelectorAll("button").forEach((b) => b.addEventListener("click", () => wizardLoad(saves[+b.dataset.i].path)));
}
async function wizardLoad(path) {
  $("#finish").disabled = true;
  $("#finish").disabled = !(await startLoad(path, $("#wizard-load")));
}
async function saveAi() {
  const res = await api.save_ai_settings($("#provider").value, $("#base-url").value, $("#model").value, $("#api-key").value,
    $("#vision-model").value);
  $("#api-key").value = "";
  return res;
}
async function closeWizard() {
  $("#wizard").hidden = true;
  const st = await refreshState();
  show(st && st.save ? state.view : "backroom");
}

/* ---------- wiring ---------- */
function wire() {
  $("#chat-attach").addEventListener("click", () => $("#chat-file").click());
  $("#chat-file").addEventListener("change", (e) => attachShot(e.target.files[0]));
  $("#chat-shot-remove").addEventListener("click", clearShot);
  $("#chat-input").addEventListener("paste", (e) => {
    // Only take over the paste for a picture the app can send; text (and any other content) pastes as usual.
    const items = [...(e.clipboardData?.items || [])];
    const item = items.find((i) => /^image\/(png|jpeg|webp)$/.test(i.type));
    if (item && !items.some((i) => i.type === "text/plain")) { e.preventDefault(); attachShot(item.getAsFile()); }
    else if (item) attachShot(item.getAsFile());
  });
  document.querySelectorAll(".rail-item").forEach((b) => b.addEventListener("click", () => show(b.dataset.view)));
  document.querySelectorAll(".seg[data-team]").forEach((b) => b.addEventListener("click", () => {
    state.team = +b.dataset.team;
    document.querySelectorAll(".seg[data-team]").forEach((x) => x.classList.toggle("is-on", x === b));
    drawSquad();
  }));
  document.querySelectorAll(".seg[data-staffview]").forEach((b) => b.addEventListener("click", () => {
    const view = b.dataset.staffview;
    document.querySelectorAll(".seg[data-staffview]").forEach((x) => x.classList.toggle("is-on", x === b));
    $("#staff-own").hidden = view !== "own"; $("#coach-search").hidden = view !== "find";
    $("#coach-grid").hidden = view !== "grid";
    if (view === "find" && !state.coaches) searchCoaches();
    if (view === "grid") loadCoachGrid();
  }));
  $("#panel-body").addEventListener("submit", async (e) => {
    const form = e.target.closest("#name-player");
    if (!form) return;
    e.preventDefault();
    const pid = +form.dataset.player, fromPool = !!state.panelFromPool;
    const res = await api.name_player(pid, form.querySelector("input").value);
    if (!res.ok) { form.querySelector("p").textContent = res.error; return; }
    state.poolRows = null;                         // lists show the new name on their next draw
    await openPlayer(pid, fromPool);
    show(state.view);
  });
  document.querySelectorAll(".seg[data-scoutview]").forEach((b) => b.addEventListener("click", () => {
    const targets = b.dataset.scoutview === "targets";
    document.querySelectorAll(".seg[data-scoutview]").forEach((x) => x.classList.toggle("is-on", x === b));
    $("#pool-search-view").hidden = targets; $("#targets").hidden = !targets;
    if (targets) loadTargets();
  }));
  $("#office").addEventListener("click", (e) => {
    if (e.target.closest("#ask-offers")) { askBootroomChip("office_offers"); return; }
    const a = e.target.closest("[data-office-player]");
    if (a) { e.preventDefault(); openPlayer(+a.dataset.officePlayer, false); }
  });
  $("#planning").addEventListener("click", (e) => {
    if (e.target.closest("#ask-plan")) { askBootroomPlan(); return; }
    const a = e.target.closest("[data-plan-player]");
    if (a) { e.preventDefault(); openPlayer(+a.dataset.planPlayer, a.dataset.away === "1"); }
  });
  $("#targets").addEventListener("click", (e) => {
    const a = e.target.closest("[data-pool]");
    if (a) { e.preventDefault(); openPlayer(+a.dataset.pool, true); }
  });
  $("#coach-grid").addEventListener("click", async (e) => {
    const who = e.target.closest("[data-poolstaff]");
    if (who) { e.preventDefault(); openPoolStaff(+who.dataset.poolstaff); return; }
    if (!e.target.closest("#apply-best")) return;
    e.target.disabled = true;
    for (const c of state.grid.best.changes) {
      const res = await api.set_coach_assignment(c.id, c.area, c.on);
      if (!res.ok) { $("#load-status").textContent = res.error; break; }
    }
    loadCoachGrid();
  });
  $("#coach-grid").addEventListener("change", async (e) => {
    const box = e.target.closest("input[data-coach]");
    if (!box) return;
    const res = await api.set_coach_assignment(+box.dataset.coach, box.dataset.area, box.checked);
    if (!res.ok) $("#load-status").textContent = res.error;
    loadCoachGrid();                         // redraw from what was saved, success or not
  });
  $("#c-search").addEventListener("click", searchCoaches);
  $("#load-save").addEventListener("click", loadFromTopbar);
  $("#open-settings").addEventListener("click", openSettings);
  document.querySelectorAll(".tour-help").forEach((b) => b.addEventListener("click", () => { endTour(false); startTour(b.dataset.tour); }));
  $("#tours-reset").addEventListener("click", async () => {
    const r = await api.reset_tours();
    if (r.ok && state.prefs) state.prefs.tours_seen = [];
    $("#prefs-result").textContent = r.ok ? "Done. The tips show again on each tab." : r.error;
  });
  $("#settings-close").addEventListener("click", () => ($("#settings").hidden = true));
  $("#open-about").addEventListener("click", async () => {
    const a = await api.about();
    $("#about-body").innerHTML = a.ok ? aboutHtml(a) : esc(a.error);
    endTour(false);
    $("#about").hidden = false;
  });
  $("#about-close").addEventListener("click", () => ($("#about").hidden = true));
  $("#prefs-save").addEventListener("click", saveSettings);
  $("#names-import").addEventListener("click", async () => {
    const res = await api.import_player_names($("#names-text").value);
    $("#names-result").textContent = importNamesText(res);
    if (res.ok && res.named) { state.poolRows = null; show(state.view); }
  });
  $("#cnames-import").addEventListener("click", async () => {
    const res = await api.import_competition_names($("#cnames-text").value);
    $("#cnames-result").textContent = competitionNamesText(res);
    if (res.ok) { $("#cnames-text").value = ""; state.poolRows = null; show(state.view); }
  });
  $("#cnames-clear").addEventListener("click", async () => {
    const res = await api.clear_competition_names();
    $("#cnames-result").textContent = res.ok ? "Removed. Leagues show unnamed again." : res.error;
    if (res.ok) { state.poolRows = null; show(state.view); }
  });
  $("#colours-reset").addEventListener("click", () => { $("#colour-primary").value = DEFAULT_COLOURS.primary; $("#colour-secondary").value = DEFAULT_COLOURS.secondary; drawMagnetPreview(); });
  ["#colour-primary", "#colour-secondary"].forEach((id) => $(id).addEventListener("input", drawMagnetPreview));
  $("#open-ai").addEventListener("click", () => openWizard(2));
  $("#panel-close").addEventListener("click", closePanel);
  $("#chat-send").addEventListener("click", () => sendChat());
  $("#chat-input").addEventListener("keydown", (e) => { if (e.key === "Enter" && !e.shiftKey && !e.isComposing) { e.preventDefault(); sendChat(); } });
  $("#run-compact").addEventListener("click", () => runBriefing("compact"));
  $("#run-full").addEventListener("click", () => runBriefing("full"));
  $("#copy-prompt").addEventListener("click", copyPrompt);
  $("#chat-unpin").addEventListener("click", () => pinBriefing(null));
  $("#pool-read").addEventListener("click", readPool);
  $("#next-read").addEventListener("click", readNextMatches);
  $("#f-position").addEventListener("change", fillRoles);
  $("#pool-filters").addEventListener("submit", (e) => { e.preventDefault(); searchPool(true); });
  $("#pool-prev").addEventListener("click", () => searchPool(false, (state.poolPage || 0) - 1));
  $("#pool-next").addEventListener("click", () => searchPool(false, (state.poolPage || 0) + 1));
  $("#chat-clear").addEventListener("click", async () => { await api.clear_chat(); loadBackroom(); });
  $("#panel-backdrop").addEventListener("click", closePanel);   // click outside the popup closes it
  $("#provider").addEventListener("change", () => ($("#base-url-field").hidden = $("#provider").value !== "custom"));
  document.querySelectorAll("#wizard [data-next]").forEach((b) => b.addEventListener("click", async () => {
    if (b.id === "ai-next") { const r = await saveAi(); if (!r.ok) { $("#ai-result").textContent = r.error; $("#ai-result").className = "result bad"; return; } }
    wizardStep(+b.dataset.next);
  }));
  $("#test-ai").addEventListener("click", async () => {
    const out = $("#ai-result");
    const saved = await saveAi();
    if (!saved.ok) { out.textContent = saved.error; out.className = "result bad"; return; }
    out.textContent = "Testing…"; out.className = "result";
    const r = await api.test_ai();
    out.textContent = r.message || r.error; out.className = `result ${r.ok ? "ok" : "bad"}`;
  });
  $("#browse-save").addEventListener("click", async () => {
    const pick = await api.pick_save_file();
    if (pick.ok && pick.path) wizardLoad(pick.path);
  });
  $("#finish").addEventListener("click", async () => {
    await api.finish_wizard();
    $("#wizard").hidden = true;
    await refreshState();
    show("squad");
  });
  $("#wizard-close").addEventListener("click", closeWizard);
  document.addEventListener("keydown", (e) => {
    if (e.key !== "Escape") return;
    if (!$("#loading").hidden) return;   // a load can't be cancelled, and the wizard behind it stays
    if (tour) { endTour(true); return; }   // Esc = Skip
    if (!$("#wizard").hidden) closeWizard();
    else if (!$("#settings").hidden) $("#settings").hidden = true;
    else if (!$("#about").hidden) $("#about").hidden = true;
    else closePanel();
  });
}

function syncTopbarHeight() {   // the Squad table box sizes itself to the window below the top bar
  const bar = document.querySelector(".topbar");
  if (bar) document.documentElement.style.setProperty("--topbar-h", `${bar.offsetHeight}px`);
}

async function start() {
  api = window.pywebview.api;
  syncTopbarHeight();
  window.addEventListener("resize", syncTopbarHeight);
  wire();
  const st = await refreshState();
  if (!st || !st.ok) { $("#load-status").textContent = "Could not read your settings. Restart the app."; return; }
  if (st.first_run) await openWizard(1);
  show(st.save ? "squad" : "backroom");
}

if (window.pywebview && window.pywebview.api) start();
else window.addEventListener("pywebviewready", start);
