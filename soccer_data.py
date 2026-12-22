"""Fetches soccer leagues from ESPN's public feed and builds what the page shows."""
import os
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime

import soccer_rating
import rosters
import tables
from store import PARALLEL, ROOT, BaseStore, fetch_json, read_json, write_json

API = os.environ.get("ESPN_API_BASE", "https://site.api.espn.com/apis/")
# Name used by the page and the saved copy: the feed's code for the league.
# To add one, also add it to SPORTS in static/app.js, the league buttons in static/index.html
# and soccer_rivalries.json.
LEAGUES = {"soccer": "eng.1", "laliga": "esp.1"}
SCHEDULE_STATES = {"STATUS_POSTPONED": "PPD", "STATUS_CANCELED": "CNCL",
                   "STATUS_ABANDONED": "SUSP", "STATUS_SUSPENDED": "SUSP"}


def fetch(path):
    return fetch_json(path if path.startswith("https://") else API + path)


def months(year):
    """August to May, the months a season runs."""
    return [f"{year}{m:02}" for m in range(8, 13)] + [f"{year + 1}{m:02}" for m in range(1, 6)]


def season_code(year):
    return year * 10000 + year + 1


def clean_team(side, started):
    t = side["team"]
    logo = t.get("logo", "")
    return {"abbrev": t["abbreviation"], "place": "", "name": t["displayName"], "logo": logo,
            "dark": logo.replace("/soccer/500/", "/soccer/500-dark/"),
            "score": int(side["score"]) if started and str(side.get("score", "")).isdigit() else None}


def clean_match(e, year):
    c, status = e["competitions"][0], e["status"]["type"]
    state = "OFF" if status.get("completed") else "LIVE" if status.get("state") == "in" else "FUT"
    schedule = SCHEDULE_STATES.get(status["name"]) or ("OK" if c.get("timeValid", True) else "TBD")
    if schedule != "OK":
        state = "FUT"
    sides = {s["homeAway"]: clean_team(s, state != "FUT") for s in c["competitors"]}
    networks = dict.fromkeys(n for b in c.get("broadcasts") or [] for n in b.get("names", []))
    events = c.get("details") or []
    return {
        "id": int(e["id"]), "season": season_code(year), "type": 2,
        "date": e["date"][:10], "start": e["date"],
        "venue": (c.get("venue") or {}).get("fullName", ""), "neutral": False,
        "state": state, "schedule": schedule, "ending": None, "event": None,
        "home": sides["home"], "away": sides["away"],
        "tv": [{"network": n, "market": "N", "country": "US"} for n in networks],
        "cards": [sum(bool(x.get("yellowCard")) for x in events),
                  sum(bool(x.get("redCard")) for x in events)] if state == "OFF" else None,
    }


def merge_months(pages, year):
    games = {e["id"]: clean_match(e, year) for p in pages for e in p.get("events", [])}
    return sorted(games.values(), key=lambda g: (g["start"], g["id"]))


def clean_table(raw, year):
    table = {}
    for group in raw.get("children", []):
        standings = group["standings"]
        current = standings.get("season") == year
        for row in standings["entries"]:
            s = {x["name"]: x.get("value") or 0 for x in row["stats"]}
            table[row["team"]["abbreviation"]] = {
                # Before a season starts the feed may still show last season's table.
                "gp": int(s["gamesPlayed"]) if current else 0,
                "points": int(s["points"]), "gd": s["pointDifferential"], "gf": s["pointsFor"],
                "rank": int(s["rank"]),
                "europe": "League" in ((row.get("note") or {}).get("description") or ""),
            }
    return table


def ordinal(n):
    return f"{n}{'th' if 10 <= n % 100 <= 20 else {1: 'st', 2: 'nd', 3: 'rd'}.get(n % 10, 'th')}"


class SoccerStore(BaseStore):
    source = "ESPN"

    def __init__(self, folder, get=fetch, league="eng.1"):
        super().__init__(folder, get)
        self.league = league
        self.scoreboard = f"site/v2/sports/soccer/{league}/scoreboard"
        if self.saved:
            self.previous = read_json(self.previous_file(), [])
            self.rebuild()

    def season(self, year):
        with ThreadPoolExecutor(PARALLEL) as pool:
            pages = list(pool.map(lambda m: self.get(f"{self.scoreboard}?dates={m}&limit=200"), months(year)))
        return merge_months(pages, year)

    def refresh(self):
        year = self.get(self.scoreboard)["leagues"][0]["season"]["year"]
        games = self.season(year)
        if not games:
            raise ValueError("The ESPN feed returned no matches")
        table = clean_table(self.get(f"v2/sports/soccer/{self.league}/standings"), year)
        self.keep({"fetched": time.time(), "season": season_code(year), "previous_season": year - 1,
                   "games": games, "table": table})

    def load_extra(self):
        """Last season's cards, fetched once."""
        if self.previous:
            return
        self.previous = read_json(self.previous_file(), [])
        if not self.previous:
            games = self.season(self.saved["previous_season"])
            self.previous = [soccer_rating.brief(g) for g in games if g["cards"]]
            write_json(self.previous_file(), self.previous)
        self.rebuild()

    def rosters(self, saved):
        return rosters.soccer_rosters(self.get, self.league)

    def tables(self, saved):
        return tables.soccer_tables(self.get, self.league)

    def make_view(self):
        games, table = self.saved["games"], self.saved["table"]
        rivalries = read_json(ROOT / "soccer_rivalries.json", {}).get(self.league, [])
        ratings = soccer_rating.rate_all(games, table, self.previous, rivalries, datetime.now().date())
        teams = {}
        for g in games:
            for t in (g["home"], g["away"]):
                row = table.get(t["abbrev"])
                record = f'{ordinal(row["rank"])}, {row["points"]} pts' if row and row["gp"] else ""
                teams[t["abbrev"]] = {**{k: t[k] for k in ("abbrev", "place", "name", "logo", "dark")},
                                      "record": record}
        return {"season": self.saved["season"], "teams": sorted(teams.values(), key=lambda t: t["name"]),
                "games": [{**g, "rating": ratings.get(g["id"])} for g in games]}


def soccer_stores():
    return {name: SoccerStore(ROOT / "data" / name, league=code) for name, code in LEAGUES.items()}
