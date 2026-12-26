"use strict";
const $ = id => document.getElementById(id);
const DONE = ["OFF", "FINAL"], LIVE = ["LIVE", "CRIT"];
const RANK = { Average: 0, Good: 1, Great: 2 };
// What the page calls each rating. Change the names here and in index.html's Rating filter.
const LABELS = { Average: "Snoozer", Good: "Solid", Great: "Banger" };
const SPORTS = {
  hockey: {
    saved: "nhl", title: "NHL schedule", one: "game", many: "games", final: "Final", sides: ["away", "home"], versus: "at",
    parts: {
      quality: "Team quality", evenness: "Evenness", stakes: "Playoff stakes",
      scoring_form: "Scoring and form", rivalry: "Rivalry", bad_blood: "Bad blood", home_and_home: "Home-and-home",
    },
  },
  soccer: {
    saved: "soccer", title: "Premier League schedule", one: "match", many: "matches", final: "Full time", sides: ["home", "away"], versus: "v",
    parts: {
      quality: "Team quality", evenness: "Evenness", stakes: "Title, Europe, relegation",
      scoring_form: "Goals and form", rivalry: "Rivalry", bad_blood: "Bad blood",
    },
  },
};
SPORTS.laliga = { ...SPORTS.soccer, saved: "laliga", title: "La Liga schedule" };
SPORTS.baseball = {
  ...SPORTS.hockey, saved: "baseball", title: "MLB schedule", preseason: "Spring training",
  parts: {
    quality: "Team quality", stakes: "Playoff race", pitching: "Starting pitchers",
    evenness: "Evenness", rivalry: "Rivalry", scoring_form: "Runs and form",
  },
};
SPORTS.football = {
  ...SPORTS.hockey, saved: "football", title: "NFL schedule",
  parts: {
    quality: "Team quality", stakes: "Playoff race", evenness: "Evenness",
    scoring_form: "Points and form", rivalry: "Rivalry",
  },
};
SPORTS.wjc = {
  ...SPORTS.hockey, saved: "wjc", title: "World Juniors schedule", noPlayers: true,
  parts: {
    stakes: "What's at stake", quality: "Team quality", evenness: "Evenness",
    rivalry: "Rivalry", home_crowd: "Home crowd",
  },
};
const isSoccer = () => sport === "soccer" || sport === "laliga";
const isHockey = () => sport === "hockey" || sport === "wjc";

// Which leagues appear at the top: each device can turn some off. Saved as the ones turned
// off, so leagues added later show up on their own.
const GROUPS = { hockey: ["hockey", "wjc"], soccer: ["soccer", "laliga"], baseball: ["baseball"], football: ["football"] };
const GROUP_NAMES = { hockey: "Hockey", soccer: "Soccer", baseball: "Baseball", football: "Football" };
const LEAGUE_NAMES = { hockey: "NHL", wjc: "World Juniors", soccer: "Premier League", laliga: "La Liga", baseball: "MLB", football: "NFL" };
const ALL_SPORTS = Object.values(GROUPS).flat();
let hiddenSports = [];
try { hiddenSports = JSON.parse(read("hiddenSports") || "[]").filter(s => ALL_SPORTS.includes(s)); } catch { /* show all */ }
if (ALL_SPORTS.every(s => hiddenSports.includes(s))) hiddenSports = [];
const isShown = s => !hiddenSports.includes(s);
const groupOf = s => Object.keys(GROUPS).find(g => GROUPS[g].includes(s));
// The league to open in a group: the one used last if it's still shown, otherwise its first shown one.
const leagueIn = (group, last) => GROUPS[group].includes(last) && isShown(last) ? last : GROUPS[group].find(isShown);
// When the current league is turned off: another league of the same sport, or the first shown.
const fallback = s => leagueIn(groupOf(s), s) || ALL_SPORTS.find(isShown);
// True for the website version, which has no PC behind it.
const HOSTED = document.documentElement.hasAttribute("data-hosted");
// Friendlier names for the feed's abbreviations; anything else is shown as is.
const NETWORKS = {
  NHLN: "NHL Network", "HBO MAX": "HBO Max", HULU: "Hulu", SCRIPPS: "Scripps Sports",
  SN: "Sportsnet", "SN+": "Sportsnet+", SN1: "Sportsnet One", SN360: "Sportsnet 360",
  SNW: "Sportsnet West", SNP: "Sportsnet Pacific", SNE: "Sportsnet East", SNO: "Sportsnet Ontario",
  TVAS: "TVA Sports", TVAS2: "TVA Sports 2", RDSI: "RDS Info", MSGSN: "MSG Sportsnet",
  "MSG-B": "MSG Buffalo", "SN-PIT": "SportsNet Pittsburgh", MNMT: "Monumental Sports",
  CHSN: "Chicago Sports Network", NBCSP: "NBC Sports Philadelphia", NBCSCA: "NBC Sports California",
  ALT: "Altitude", "FOXLA+": "FOX LA Plus", "USA Net": "USA Network", MLBN: "MLB Network", Tele: "Telemundo",
};

// Settings are saved per device. The page still works if storage is blocked.
// Each sport has its own.
let sport = "hockey", settings;
function read(key) { try { return localStorage.getItem(key); } catch { return null; } }
function write(key, value) { try { localStorage.setItem(key, value); } catch { /* not saved */ } }
function save() { write(SPORTS[sport].saved, JSON.stringify(settings)); }
function loadSettings() {
  settings = { favorites: [], team: "", min: "", sort: "time", region: "both", national: false, hide: false, hot: false, home: "", roster: "" };
  try { Object.assign(settings, JSON.parse(read(SPORTS[sport].saved) || "{}")); } catch { /* defaults */ }
}
if (read("sport") in SPORTS) sport = read("sport");
if (!isShown(sport)) sport = fallback(sport);
if (isSoccer()) write("league", sport);
if (isHockey()) write("hockeyLeague", sport);
loadSettings();

const nothing = () => ({ games: [], teams: [], byAbbrev: {} });
let data = nothing(), version = null, anchor = midnight(new Date()), timer, round = 0;
const opened = new Set();

function midnight(d) { return new Date(d.getFullYear(), d.getMonth(), d.getDate()); }
function addDays(d, n) { return new Date(d.getFullYear(), d.getMonth(), d.getDate() + n); }
function iso(d) { return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`; }
function fromIso(s) { const [y, m, d] = s.split("-").map(Number); return new Date(y, m - 1, d); }
function shortDay(d) { return d.toLocaleDateString([], { weekday: "short", month: "short", day: "numeric" }); }

// Build elements from text, so nothing from the feed is treated as HTML.
function el(tag, cls, ...kids) {
  const e = document.createElement(tag);
  if (cls) e.className = cls;
  e.append(...kids.filter(k => k != null && k !== false));
  return e;
}

// Logos can be turned off on each device; then teams show their abbreviation and no logo is downloaded.
let showLogos = read("logos") !== "off";
function logo(team, label = true) {
  if (!showLogos || !team.logo && label && team.abbrev !== "TBD") return label ? el("span", "logo abbrev", team.abbrev) : null;
  const p = el("picture", "logo");
  if (!team.logo) return p;
  if (team.dark) {
    const s = el("source"); s.media = "(prefers-color-scheme: dark)"; s.srcset = team.dark; p.append(s);
  }
  const i = el("img"); i.alt = ""; i.loading = "lazy"; i.width = i.height = 40;
  // Some teams have no dark version; fall back to the regular logo.
  i.addEventListener("error", () => p.querySelector("source")?.remove(), { once: true });
  i.src = team.logo;
  p.append(i);
  return p;
}

const isFavorite = g => settings.favorites.includes(g.home.abbrev) || settings.favorites.includes(g.away.abbrev);
const inRegion = b => sport === "football" || settings.region === "both" || b.country === settings.region;
const national = g => g.tv.some(b => b.market === "N" && inRegion(b));
// Channels carrying the user's home team in its own area. These count whatever the region setting.
// NFL regional games (market R) are always shown in both teams' home areas.
const isLocal = (g, b) => !!settings.home && (b.market === "H" && g.home.abbrev === settings.home
  || b.market === "A" && g.away.abbrev === settings.home
  || b.market === "R" && [g.home.abbrev, g.away.abbrev].includes(settings.home));
const watchable = g => national(g) || g.tv.some(b => isLocal(g, b));
// NHL Center Ice (US) carries out-of-market games. The feed doesn't list it, so this is a
// best guess: regular season, not on US national TV, and not the home team's own game.
const likelyCenterIce = g => sport === "hockey" && g.type === 2 && settings.region !== "CA"
  && !g.tv.some(b => b.market === "N" && b.country === "US")
  && ![g.home.abbrev, g.away.abbrev].includes(settings.home);
const unplayed = g => ["PPD", "CNCL"].includes(g.schedule);

function passes(g) {
  if (settings.team === "favorites" ? !isFavorite(g)
    : settings.team && ![g.home.abbrev, g.away.abbrev].includes(settings.team)) return false;
  if (settings.min && !(g.rating && RANK[g.rating.label] >= RANK[settings.min])) return false;
  return !settings.national || watchable(g);
}

function timeText(g) {
  if (g.schedule === "PPD") return "Postponed";
  if (g.schedule === "CNCL") return "Cancelled";
  if (g.schedule === "SUSP") return "Suspended";
  if (DONE.includes(g.state)) return ["OT", "SO"].includes(g.ending) && !settings.hide ? `Final (${g.ending})` : SPORTS[sport].final;
  if (LIVE.includes(g.state)) return "Live now";
  if (g.schedule === "TBD") return isSoccer() ? "Date and time not final" : "Time to be decided";
  return g.when.toLocaleTimeString([], { hour: "numeric", minute: "2-digit" });
}

function badge(r) {
  return el("span", `badge ${r.label.toLowerCase()}`, el("b", "", String(r.score)), " ", LABELS[r.label]);
}

function teamRow(g, side) {
  const t = g[side], fav = settings.favorites.includes(t.abbrev);
  const started = DONE.includes(g.state) || LIVE.includes(g.state);
  const info = data.byAbbrev[t.abbrev];
  return el("div", "team", logo(t),
    el("span", "name", `${t.place} ${t.name}`.trim(),
      fav && el("span", "star", " ★", el("span", "sr", " favorite"))),
    started
      ? el("span", "score", settings.hide || t.score == null ? "–" : String(t.score))
      : el("span", "record", info ? info.record : ""));
}

function channels(g) {
  const box = el("dl", "tv");
  const shown = g.tv.filter(b => inRegion(b) || isLocal(g, b));
  for (const [market, title] of [["N", isSoccer() ? "US TV" : "National"], ["R", "Regional"], ["H", g.home.name], ["A", g.away.name]]) {
    const list = shown.filter(b => b.market === market);
    if (!list.length) continue;
    const names = list.map(b => (NETWORKS[b.network] || b.network)
      + (settings.region === "both" && b.country === "CA" ? " (CA)" : ""));
    const mine = list.some(b => isLocal(g, b));
    box.append(el("div", mine ? "mine" : "", el("dt", "", title),
      el("dd", "", [...new Set(names)].join(", "), mine ? el("span", "quiet", " (your local TV)")
        : market === "R" && el("span", "quiet", " (only in some areas)"))));
  }
  if (!g.tv.length && sport === "baseball") {
    box.append(el("div", "", el("dt", "", "TV"), el("dd", "", "Channels not announced yet")));
  } else if (!box.children.length && isSoccer()) {
    box.append(el("div", "", el("dt", "", "TV"), el("dd", "", "US channel not announced yet")));
  } else if (!box.children.length) {
    const where = { US: " in the US", CA: " in Canada", both: "" }[settings.region];
    box.append(el("div", "", el("dt", "", "TV"), el("dd", "", `No channel listed${where}`)));
  }
  if (likelyCenterIce(g)) box.append(el("div", "", el("dt", "", "Center Ice"), el("dd", "", "Likely, with a subscription")));
  return box;
}

function breakdown(g) {
  const d = el("details", "", el("summary", "", "How it scored"));
  const t = el("table");
  for (const [key, [points, max]] of Object.entries(g.rating.parts)) {
    const th = el("th", "", SPORTS[sport].parts[key] || key); th.scope = "row";
    t.append(el("tr", "", th, el("td", "", `${points.toFixed(1)} of ${max.toFixed(1)}`)));
  }
  d.append(t);
  d.open = opened.has(g.id);
  d.addEventListener("toggle", () => d.open ? opened.add(g.id) : opened.delete(g.id));
  return d;
}

function card(g, showDate) {
  const c = el("article", "game" + (isFavorite(g) ? " favorite" : "") + (LIVE.includes(g.state) ? " live" : ""));
  c.append(
    el("div", "top", el("span", "time", showDate && `${shortDay(g.local)}, `, timeText(g)),
      g.rating ? badge(g.rating) : g.type === 1 && el("span", "quiet", SPORTS[sport].preseason || "Preseason")),
    ...SPORTS[sport].sides.map(side => teamRow(g, side)),
    el("p", "venue", (g.neutral ? "Neutral site: " : "") + g.venue, g.event && ` · ${g.event}`));
  if (g.rating && g.starters) {
    const { away, home } = g.starters;
    c.append(el("p", "starters", away || home
      ? `Starting pitchers: ${away ? away.name : "not announced"} v ${home ? home.name : "not announced"}` : "Starting pitchers not announced yet"));
  }
  if (g.rating) c.append(el("p", "why", g.rating.reasons.join(" · "),
    g.rating.early && el("span", "early", `Early estimate, based on ${data.basis || `today's ${isSoccer() ? "table" : "standings"}`}`)));
  if (!DONE.includes(g.state) && !unplayed(g)) c.append(channels(g));
  if (g.rating) c.append(breakdown(g));
  return c;
}

const byTime = (a, b) => a.when - b.when || a.id - b.id;
const byRating = (a, b) => (b.rating?.score ?? -1) - (a.rating?.score ?? -1) || byTime(a, b);

function renderBest() {
  const now = new Date(), end = addDays(now, 7);
  const top = data.games.filter(g => g.rating && g.when > now && g.local < end).sort(byRating).slice(0, 5);
  $("best").hidden = settings.hot || !top.length;
  const { sides: [first, second], versus } = SPORTS[sport];
  $("best-list").replaceChildren(...top.map(g => {
    const b = el("button", "", badge(g.rating),
      el("span", "match", logo(g[first], false), `${g[first].abbrev} ${versus} ${g[second].abbrev}`, logo(g[second], false)),
      el("span", "quiet", `${shortDay(g.local)}, ${timeText(g)}`),
      el("span", "first-why", g.rating.reasons[0]));
    b.type = "button";
    b.addEventListener("click", () => jump(g));
    return el("li", "", b);
  }));
}

function jump(g) {
  // Clear filters that would hide the game, then go to it.
  if (!passes(g)) { settings.team = settings.min = ""; settings.national = false; save(); syncControls(); }
  anchor = g.local;
  renderGames();
  const target = document.querySelector(`[data-id="${g.id}"]`);
  if (target) { target.scrollIntoView({ block: "center" }); target.focus({ preventScroll: true }); }
}

function grid(games, showDate) {
  return el("div", "grid", ...games.map(g => {
    const c = card(g, showDate); c.dataset.id = g.id; c.tabIndex = -1; return c;
  }));
}

// A heading and a grid of games for each day.
function byDay(games) {
  const days = new Map();
  for (const g of [...games].sort(byTime)) {
    const key = iso(g.local);
    if (!days.has(key)) days.set(key, []);
    days.get(key).push(g);
  }
  return [...days].sort((a, b) => a[0] < b[0] ? -1 : 1).flatMap(([key, list]) => {
    const name = fromIso(key).toLocaleDateString([], { weekday: "long", month: "long", day: "numeric" });
    return [el("h2", "", key === iso(new Date()) ? `Today, ${name}` : name,
      el("span", "quiet", ` ${list.length} ${list.length === 1 ? SPORTS[sport].one : SPORTS[sport].many}`)), grid(list, false)];
  });
}

// Every Banger still to be finished. For hockey it must be on national TV or the home team's
// local TV. Soccer channels are announced too late to require one, and baseball games count
// until theirs are announced.
function hotGames() {
  const now = new Date(), recent = now - 4 * 3600 * 1000;  // keeps games in progress
  return data.games.filter(g => g.rating?.label === "Great" && (isSoccer() || watchable(g) || sport === "baseball" && !g.tv.length)
    && (g.when > recent || g.schedule === "TBD" && g.local >= midnight(now))).sort(byTime);
}

function renderHot() {
  const all = hotGames(), end = addDays(midnight(new Date()), 7);
  const week = all.filter(g => g.local < end), next = all.find(g => g.local >= end);
  const home = data.byAbbrev[settings.home];
  const tv = { US: "US national TV", CA: "Canadian national TV", both: "national TV" }[settings.region]
    + (home ? ` or ${home.place} ${home.name} local TV` : "");
  const out = [el("h2", "", "Hot list: Bangers in the next 7 days"),
    el("p", "quiet", isSoccer() ? "Every Banger, including matches whose US channel isn't announced yet. Team and rating filters don't apply here."
      : `Every Banger on ${tv}${sport === "baseball" ? ", plus games whose channels aren't announced yet" : ""}. `
      + (home || sport === "wjc" ? "" : "Choose your home team above to include its local channels. ")
      + "Team and rating filters don't apply here.")];
  if (week.length) out.push(...byDay(week));
  else {
    out.push(el("p", "empty", isSoccer() ? "No Bangers in the next 7 days." : "No Bangers on these channels in the next 7 days."));
    if (next) out.push(el("h2", "", "Next Banger"), grid([next], true));
  }
  $("games").replaceChildren(...out);
}

function renderGames() {
  document.body.classList.toggle("hot", settings.hot);
  showFilters();
  $("national-text").textContent = settings.home ? "National or my local TV only" : "National TV only";
  $("hot").setAttribute("aria-pressed", settings.hot);
  if (settings.hot && data.games.length) return renderHot();
  $("date").value = iso(anchor);
  const end = addDays(anchor, 7);
  const week = data.games.filter(g => g.local >= anchor && g.local < end && passes(g));
  const out = [];
  if (settings.sort === "rating") {
    if (week.length) out.push(el("h2", "", "This week, highest rated first"), grid(week.sort(byRating), true));
  } else {
    out.push(...byDay(week));
  }
  if (!out.length) {
    const none = settings.team === "favorites" && !settings.favorites.length;
    out.push(el("p", "empty", !data.games.length ? "Loading the schedule…"
      : none ? "You haven't picked any favorite teams yet. Use the Favorite teams button above."
        : `No ${SPORTS[sport].many} to show this week. Try another week or loosen the filters.`));
    const next = data.games.filter(g => g.local >= end && passes(g)).sort(byTime)[0];
    if (next && !none) {
      const b = el("button", "", `Go to the next ${SPORTS[sport].many}: ${shortDay(next.local)}`); b.type = "button";
      b.addEventListener("click", () => { anchor = next.local; renderGames(); $("date").focus(); });
      out.push(el("p", "empty-next", b));
    }
  }
  $("games").replaceChildren(...out);
}

// ---- Standings and Stats views ----
// The view (Schedule, Standings or Stats) is shared by every sport.
let view = ["schedule", "standings", "stats"].includes(read("view")) ? read("view") : "schedule";
const favoriteTeam = abbrev => settings.favorites.includes(abbrev);
const teamInfo = abbrev => data.byAbbrev[abbrev] || { abbrev, logo: "" };

function standingsTable(group) {
  const t = el("table", "standings");
  // Columns left out on phones, so the ones that decide the order still fit.
  const minor = group.columns.map(c => ["GF", "GA", "PF", "PA", "DIV", "L10"].includes(c) ? " minor" : "");
  const head = el("tr", "", ...["#", "Team", ...group.columns].map((c, i) => {
    const th = el("th", i > 1 ? "num" + minor[i - 2] : "", c); th.scope = "col"; return th;
  }));
  t.append(el("caption", "sr", group.name), el("thead", "", head));
  const body = el("tbody");
  group.rows.forEach((r, i) => {
    const fav = favoriteTeam(r.abbrev);
    const name = el("th", "team-cell", el("span", "team-inner", logo(teamInfo(r.abbrev)),
      el("span", "full", r.name), el("abbr", "short", r.abbrev), r.mark && el("span", "mark", ` ${r.mark}`),
      fav && el("span", "star", " ★", el("span", "sr", " favorite"))));
    name.querySelector("abbr").title = r.name;
    name.scope = "row";
    const row = el("tr", [fav && "fav", r.cut && "cut", r.zone && "zone"].filter(Boolean).join(" "),
      el("td", "num", String(i + 1)), name, ...r.cells.map((c, i) => el("td", "num" + minor[i], String(c))));
    if (r.zone?.color) row.style.setProperty("--zone", r.zone.color);
    if (r.zone) row.title = r.zone.name;
    body.append(row);
  });
  t.append(body);
  const out = [el("h2", "", group.name), el("div", "table-wrap", t)];
  if (group.zones?.length) out.push(el("ul", "zones", ...group.zones.map(z => {
    const li = el("li", "", z.name); if (z.color) li.style.setProperty("--zone", z.color); return li;
  })));
  if (group.legend) out.push(el("p", "quiet legend", group.legend));
  return out;
}

function leaderCard(cat) {
  const list = el("ol", "leaders", ...cat.rows.map(r => {
    const fav = favoriteTeam(r.team);
    return el("li", fav ? "fav" : "",
      el("span", "rank", String(r.rank)),
      el("span", "who", el("span", "player", r.name, fav && el("span", "star", " ★", el("span", "sr", " favorite team"))),
        el("span", "quiet", [r.team, r.note].filter(Boolean).join(" · "))),
      el("span", "value", r.value));
  }));
  return el("section", "leader-card", el("h2", "", cat.name), list);
}

function renderTables() {
  const t = data.tables, out = [];
  if (!t) {
    out.push(el("p", "empty", !data.games.length ? "Loading…" : "Standings and stats aren't available yet. They arrive with the next update."));
  } else if (view === "standings") {
    if (t.basis) out.push(el("p", "basis", `Final standings from the ${t.basis}. This season hasn't started yet.`));
    out.push(...t.standings.flatMap(standingsTable));
  } else if (SPORTS[sport].noPlayers) {
    out.push(el("p", "empty", "Player stats aren't available for this tournament. Standings are under Standings."));
  } else {
    out.push(rosterPicker());
    if (settings.roster && data.byAbbrev[settings.roster]) out.push(...renderRoster());
    else {
      if (t.basis) out.push(el("p", "basis", `Leaders from the ${t.basis}. This season hasn't started yet.`));
      out.push(el("p", "quiet", "League leaders, top 10. Players on your favorite teams are starred. Pick a team above to see its players."),
        el("div", "leader-grid", ...t.leaders.map(leaderCard)));
      if (!t.leaders.length) out.push(el("p", "empty", "No stats yet this season."));
    }
  }
  $("tables").replaceChildren(...out);
}

// ---- team rosters: a separate file per sport, loaded only when a team is picked ----
const rosters = {};   // sport -> { data, at } or { loading: true }
const teamName = t => `${t.place} ${t.name}`.trim();

function rosterPicker() {
  const opt = (v, text) => { const o = el("option", "", text); o.value = v; return o; };
  const mine = data.teams.filter(t => settings.favorites.includes(t.abbrev));
  const select = el("select", "", opt("", "League leaders"),
    mine.length > 0 && el("optgroup", "", ...mine.map(t => opt(t.abbrev, `★ ${teamName(t)}`))),
    ...data.teams.map(t => opt(t.abbrev, teamName(t))));
  if (mine.length) select.querySelector("optgroup").label = "Favorites";
  select.id = "roster-team";
  select.value = data.byAbbrev[settings.roster] ? settings.roster : "";
  select.addEventListener("change", () => { settings.roster = select.value; save(); renderTables(); $("roster-team").focus(); });
  return el("div", "roster-pick", el("label", "", "Show ", select));
}

async function loadRosters(which) {
  const have = rosters[which];
  if (have?.loading || have && Date.now() - have.at < 10 * 60 * 1000) return;
  rosters[which] = { ...have, loading: true };
  try {
    rosters[which] = { data: await getJson(`data/${which}-rosters.json`), at: Date.now() };
  } catch (e) {
    console.error(e);
    rosters[which] = { ...have, failed: true, at: Date.now() - 9 * 60 * 1000 };  // try again in a minute
  }
  if (which === sport && view === "stats" && settings.roster) renderTables();
}

function rosterTable(sec) {
  const t = el("table", "standings roster");
  const head = el("tr", "", ...["Player", ...sec.columns].map((c, i) => {
    const th = el("th", i ? "num" : "", c); th.scope = "col"; return th;
  }));
  t.append(el("caption", "sr", sec.name), el("thead", "", head),
    el("tbody", "", ...sec.rows.map(r => {
      const name = el("th", "team-cell", el("span", "player-name", r.name), r.note && el("span", "mark", ` ${r.note}`));
      name.scope = "row";
      return el("tr", "", name, ...r.cells.map(c => el("td", "num", String(c))));
    })));
  return [el("h2", "", sec.name, el("span", "quiet", ` ${sec.rows.length}`)), el("div", "table-wrap", t)];
}

function renderRoster() {
  const team = data.byAbbrev[settings.roster], got = rosters[sport];
  loadRosters(sport);
  const title = el("h2", "roster-title", logo(team), teamName(team));
  if (!got?.data) return [title, el("p", "empty", got?.failed ? "Couldn't load player stats. Trying again shortly." : "Loading players…")];
  const sections = got.data.teams[team.abbrev];
  if (!sections) return [title, el("p", "empty", got.data.fetched ? "No player stats for this team yet." : "Player stats are still being gathered. Try again in a minute.")];
  const out = [title];
  if (got.data.basis) out.push(el("p", "basis", `Players and stats from the ${got.data.basis}. This season hasn't started yet.`));
  const hours = Math.round((Date.now() / 1000 - got.data.fetched) / 3600);
  out.push(el("p", "quiet", "Season totals for everyone who has played for this team. "
    + `Player stats refresh every 3 hours; last updated ${hours < 1 ? "less than an hour ago" : hours === 1 ? "1 hour ago" : `${hours} hours ago`}.`));
  out.push(...sections.filter(s => s.rows.length).flatMap(rosterTable));
  return out;
}

function showView() {
  for (const name of ["schedule", "standings", "stats"]) document.body.classList.toggle(`view-${name}`, view === name);
  for (const b of document.querySelectorAll("[data-view]")) b.setAttribute("aria-pressed", b.dataset.view === view);
}

function render() {
  showView();
  if (view !== "schedule") return renderTables();
  renderBest(); renderGames();
}

function syncControls() {
  const opt = (v, t) => { const o = el("option", "", t); o.value = v; return o; };
  $("team").replaceChildren(opt("", "All teams"), opt("favorites", "★ My favorites"),
    ...data.teams.map(t => opt(t.abbrev, `${t.place} ${t.name}`.trim())));
  $("home").replaceChildren(opt("", "None"), ...data.teams.map(t => opt(t.abbrev, `${t.place} ${t.name}`)));
  for (const id of ["team", "min", "sort", "region", "home"]) $(id).value = settings[id];
  for (const id of ["national", "hide"]) $(id).checked = settings[id];
  $("logos").checked = showLogos;
}

function renderFavorites() {
  $("team-list").replaceChildren(...data.teams.map(t => {
    const box = el("input"); box.type = "checkbox"; box.checked = settings.favorites.includes(t.abbrev);
    box.addEventListener("change", () => {
      settings.favorites = settings.favorites.filter(a => a !== t.abbrev);
      if (box.checked) settings.favorites.push(t.abbrev);
      save(); render();
    });
    return el("label", "", box, logo(t), `${t.place} ${t.name}`.trim());
  }));
}

function showStatus(s) {
  const bits = [];
  if (s.fetched) {
    const min = Math.round((Date.now() / 1000 - s.fetched) / 60);
    bits.push("Updated " + (min < 1 ? "just now" : min < 90 ? `${min} min ago`
      : new Date(s.fetched * 1000).toLocaleString([], { dateStyle: "medium", timeStyle: "short" })));
  }
  if (s.error) bits.push(s.error + (s.ready ? " Showing the saved copy." : " Trying again shortly."));
  if (s.penalties) bits.push(`Loading penalty history for ratings: ${s.penalties[0]} of ${s.penalties[1]} games`);
  if (HOSTED && s.fetched && Date.now() / 1000 - s.fetched > 3 * 3600) bits.push("You may be offline, or updates are running late");
  $("status").textContent = bits.join(" · ");
}

async function getJson(path) {
  const reply = await fetch(path);
  if (!reply.ok) throw new Error(`${path}: status ${reply.status}`);
  return reply.json();
}

async function update() {
  const mine = ++round, path = `data/${sport}`;  // a newer round, or a switch of sport, ends this one
  clearTimeout(timer);
  let wait = 60000;
  try {
    let s = await getJson(`${path}-status.json`);
    if (mine !== round) return;
    if (s.ready && s.version !== version) {
      const fresh = await getJson(`${path}.json`);
      if (mine !== round) return;
      s = fresh.status; version = s.version; data = fresh;
      data.byAbbrev = Object.fromEntries(data.teams.map(t => [t.abbrev, t]));
      for (const g of data.games) {
        g.when = new Date(g.start);
        g.local = g.schedule === "TBD" || unplayed(g) ? fromIso(g.date) : midnight(g.when);
      }
      const y = String(data.season);
      $("season").textContent = y.length > 4 ? `${y.slice(0, 4)}–${y.slice(6)}` : y;
      syncControls(); render();
    }
    showStatus(s);
    if (!s.ready || s.penalties) wait = 4000;
  } catch (e) {
    if (mine !== round) return;
    console.error(e);
    $("status").textContent = HOSTED ? "Can't load the latest data. Check your connection."
      : "Can't reach the app on your PC. Check that it's running, or close the black window and start it again.";
    wait = 15000;
  }
  timer = setTimeout(update, wait);
}

function showSport() {
  const { title } = SPORTS[sport];
  for (const [name, on] of [["soccer", isSoccer()], ["hockey", sport === "hockey"], ["wjc", sport === "wjc"], ["hockeys", isHockey()], ["baseball", sport === "baseball"], ["football", sport === "football"]])
    document.body.classList.toggle(name, on);
  $("title").textContent = title;
  document.title = `${title} · Banger Board`;
  $("season").textContent = "";
  for (const b of document.querySelectorAll("[data-sport]")) b.setAttribute("aria-pressed", b.dataset.sport === sport);
  $("soccer").setAttribute("aria-pressed", isSoccer());
  $("hockey").setAttribute("aria-pressed", isHockey());
  syncControls(); render(); update();
}
function choose(next) {
  if (next === sport) return;
  sport = next;
  write("sport", sport);
  if (isSoccer()) write("league", sport);  // Soccer and Hockey return to the league used last
  if (isHockey()) write("hockeyLeague", sport);
  loadSettings(); opened.clear();
  data = nothing(); version = null;
  anchor = midnight(new Date());  // seasons differ, so start from today
  showSport();
}
for (const b of document.querySelectorAll("[data-sport]")) b.addEventListener("click", () => choose(b.dataset.sport));
$("soccer").addEventListener("click", () => {
  if (!isSoccer()) choose(leagueIn("soccer", read("league")));
});
$("hockey").addEventListener("click", () => {
  if (!isHockey()) choose(leagueIn("hockey", read("hockeyLeague")));
});

function applySports() {
  for (const b of document.querySelectorAll("[data-group]")) b.hidden = !GROUPS[b.dataset.group].some(isShown);
  for (const row of document.querySelectorAll(".leagues")) {
    const buttons = [...row.querySelectorAll("button")];
    for (const b of buttons) b.hidden = !isShown(b.dataset.sport);
    row.classList.toggle("single", buttons.filter(b => !b.hidden).length < 2);  // no choice to make
  }
  for (const row of document.querySelectorAll(".sports:not(.views)")) {
    const buttons = [...row.querySelectorAll("button")], seen = buttons.filter(b => !b.hidden);
    for (const b of buttons) b.classList.toggle("first", b === seen[0]), b.classList.toggle("last", b === seen.at(-1));
  }
}

function renderSportList() {
  const onCount = ALL_SPORTS.filter(isShown).length;
  $("sport-list").replaceChildren(...Object.entries(GROUPS).map(([group, leagues]) => el("fieldset", "",
    el("legend", "", GROUP_NAMES[group]),
    ...leagues.map(s => {
      const box = el("input"); box.type = "checkbox"; box.checked = isShown(s);
      box.disabled = box.checked && onCount === 1;  // keep at least one
      box.addEventListener("change", () => {
        hiddenSports = box.checked ? hiddenSports.filter(x => x !== s) : [...hiddenSports, s];
        write("hiddenSports", JSON.stringify(hiddenSports));
        applySports(); renderSportList();
        if (!isShown(sport)) choose(fallback(sport));
      });
      return el("label", "", box, LEAGUE_NAMES[s]);
    }))));
}
$("edit-sports").addEventListener("click", () => { renderSportList(); $("sports").showModal(); });

// The filters fold away under one button; the count says how many are narrowing the list.
let filtersOpen = read("filtersOpen") === "yes";
function showFilters() {
  $("filters").hidden = !filtersOpen;
  $("filters-toggle").setAttribute("aria-expanded", filtersOpen);
  const on = [settings.team, settings.min, settings.national].filter(Boolean).length;
  $("filter-count").textContent = on ? ` · ${on} on` : "";
}
$("filters-toggle").addEventListener("click", () => {
  filtersOpen = !filtersOpen; write("filtersOpen", filtersOpen ? "yes" : "no"); showFilters();
});

for (const id of ["team", "min", "sort", "region", "home"])
  $(id).addEventListener("change", e => { settings[id] = e.target.value; save(); render(); });
for (const id of ["national", "hide"])
  $(id).addEventListener("change", e => { settings[id] = e.target.checked; save(); render(); });
$("logos").addEventListener("change", e => {
  showLogos = e.target.checked; write("logos", showLogos ? "on" : "off"); render();
});
for (const b of document.querySelectorAll("[data-view]")) b.addEventListener("click", () => {
  view = b.dataset.view; write("view", view); render();
});
$("hot").addEventListener("click", () => {
  if (view !== "schedule") { view = "schedule"; write("view", view); settings.hot = false; } settings.hot = !settings.hot; save(); render(); });
$("prev").addEventListener("click", () => { anchor = addDays(anchor, -7); renderGames(); });
$("next").addEventListener("click", () => { anchor = addDays(anchor, 7); renderGames(); });
$("today").addEventListener("click", () => { anchor = midnight(new Date()); renderGames(); });
$("date").addEventListener("change", e => { if (e.target.value) { anchor = fromIso(e.target.value); renderGames(); } });
$("edit-favorites").addEventListener("click", () => { renderFavorites(); $("favorites").showModal(); });
// Draws the QR code the app made on the PC; nothing is sent elsewhere.
function qrImage(rows, url) {
  const ns = "http://www.w3.org/2000/svg", size = rows.length + 8;  // 4 blank squares each side
  const svg = document.createElementNS(ns, "svg"), path = document.createElementNS(ns, "path");
  svg.setAttribute("viewBox", `0 0 ${size} ${size}`);
  svg.setAttribute("class", "qr");
  svg.setAttribute("role", "img");
  svg.setAttribute("aria-label", `QR code for ${url}`);
  path.setAttribute("d", rows.flatMap((row, y) => row.map((dark, x) => dark ? `M${x + 4} ${y + 4}h1v1h-1z` : "")).join(""));
  svg.append(path);
  return svg;
}

// On a phone, the same button offers to put the app on the home screen instead.
const IPHONE = /iPhone|iPad|iPod/.test(navigator.userAgent), ANDROID = /Android/.test(navigator.userAgent);
const INSTALLED = matchMedia("(display-mode: standalone)").matches || navigator.standalone === true;
let installer = null;  // Chrome's own install prompt, offered only to the website version
addEventListener("beforeinstallprompt", e => {
  if (!ANDROID) return;
  e.preventDefault(); installer = e;
  if ($("phone").open) showInstall();
});
const steps = list => el("ol", "", ...list.map(t => el("li", "", t)));

function openPhone(title, ...parts) {
  $("phone-title").textContent = title;
  $("phone-body").replaceChildren(...parts);
  if (!$("phone").open) $("phone").showModal();
}

function showInstall() {
  const out = [];
  if (installer) {
    const b = el("button", "primary", "Install"); b.type = "button";
    b.addEventListener("click", async () => {
      const ask = installer; installer = null;
      await ask.prompt();
      $("phone").close();
    });
    out.push(el("p", "", "Put Banger Board on your phone like any other app."), b);
  } else if (IPHONE) {
    out.push(steps(["Tap the Share button (a square with an arrow pointing up). In some versions it's behind the ••• menu.",
      "Choose Add to Home Screen. You may need to scroll down.", "Tap Add."]));
  } else {
    out.push(steps(["Open the browser menu (⋮).", "Choose Add to Home screen or Install app.", "Confirm to add it."]));
  }
  if (!HOSTED) out.push(el("p", "quiet", "This version comes from your PC. It opens only on your home Wi-Fi, while the app is running on the PC."));
  out.push(el("p", "quiet", IPHONE ? "Set your favorites after adding it. The home screen version keeps its own." : "Your favorites are saved on this phone."));
  openPhone("Add to your phone", ...out);
}

async function showPhone() {
  if (IPHONE || ANDROID) return showInstall();
  const out = [];
  try {
    const { url, code, hosted } = await getJson("phone.json");
    if (hosted) out.push(steps([url ? "Point your phone's camera at the code and tap the link." : "Open this page on your phone.", "Follow the steps on the phone to install it."]));
    else if (url) out.push(steps(["Connect your phone to the same Wi-Fi as this PC.", "Point the phone's camera at the code and tap the link.", "Follow the steps on the phone to add it to the home screen."]));
    else out.push(el("p", "", "Phones can't connect right now. Either this PC isn't on a network, or the app was started for this PC only."));
    if (url) {
      const link = el("a", "", url); link.href = url;
      if (code) out.push(qrImage(code, url));
      out.push(el("p", "address", code ? "Or type this address: " : "Address: ", link));
      out.push(el("p", "quiet", (hosted ? "" : "It works at home while the app is running on this PC. ") + "Favorites and other settings are separate on each device."));
    }
  } catch (e) {
    console.warn(e);
    out.push(el("p", "", HOSTED ? "Couldn't load this. Check your connection."
      : "Couldn't get the phone address. Close the black window, double-click Start Banger Board.bat again, then retry."));
  }
  openPhone("Use on your phone", ...out);
}
if (IPHONE || ANDROID) $("use-phone").textContent = "Add to phone";
$("use-phone").hidden = INSTALLED;
if (location.hash === "#app") {  // scanned from the QR code
  history.replaceState(null, "", location.pathname + location.search);
  if (!INSTALLED && (IPHONE || ANDROID)) showInstall();
}
$("use-phone").addEventListener("click", showPhone);
if (HOSTED && "serviceWorker" in navigator) navigator.serviceWorker.register("sw.js").catch(console.warn);
// Phones pause hidden pages, so check for news when the page comes back.
document.addEventListener("visibilitychange", () => { if (!document.hidden) update(); });
applySports();
showSport();
