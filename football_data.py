"""Fetches NFL data from ESPN's public feed and builds what the page shows."""
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime

import football_rating
import rosters
import tables
from soccer_data import fetch
from store import PARALLEL, ROOT, BaseStore, read_json, write_json

SCOREBOARD = "site/v2/sports/football/nfl/scoreboard"
STANDINGS = "v2/sports/football/nfl/standings?level=3"
WEEKS = {1: 4, 2: 18, 3: 5}      # preseason, regular season, playoffs
TYPES = {1: 1, 2: 2, 3: 3}
SCHEDULE_STATES = {"STATUS_POSTPONED": "PPD", "STATUS_CANCELED": "CNCL", "STATUS_SUSPENDED": "SUSP"}
NETWORKS = {"Fox": "FOX", "NFL Net": "NFL Network", "ESPN Unlmtd": "ESPN Unlimited"}


def clean_team(side, started):
    t = side.get("team", {})
    abbrev = t.get("abbreviation") or "TBD"
    return {"abbrev": abbrev, "place": "", "name": t.get("displayName") or "TBD", "logo": t.get("logo", ""),
            "dark": t.get("logo", "").replace("/500/", "/500-dark/") if t.get("logo") else "",
            "score": int(side["score"]) if started and str(side.get("score", "")).isdigit() else None}


def clean_game(e, kind, year):
    c, status = e["competitions"][0], e["status"]["type"]
    state = "OFF" if status.get("completed") else "LIVE" if status.get("state") == "in" else "FUT"
    schedule = SCHEDULE_STATES.get(status["name"]) or ("OK" if c.get("timeValid", True) else "TBD")
    if schedule != "OK" and state != "FUT":
        schedule = "OK"
    sides = {s["homeAway"]: clean_team(s, state != "FUT") for s in c["competitors"]}
    if {sides["home"]["abbrev"], sides["away"]["abbrev"]} & {"AFC", "NFC"}:
        kind = 1  # the Pro Bowl: shown, not rated
    networks = dict.fromkeys(NETWORKS.get(n, n) for b in c.get("broadcasts") or [] for n in b.get("names", []))
    line = (c.get("odds") or [{}])[0].get("spread")
    note = next((n.get("headline") for n in c.get("notes", []) if n.get("headline")), None)
    return {
        "id": int(e["id"]), "season": year, "type": TYPES[kind], "date": e["date"][:10], "start": e["date"],
        "venue": (c.get("venue") or {}).get("fullName", ""), "neutral": bool(c.get("neutralSite")),
        "state": state, "schedule": schedule, "ending": None, "event": note,
        "home": sides["home"], "away": sides["away"],
        "tv": [{"network": n, "market": "N", "country": "US"} for n in networks],
        "spread": float(line) if isinstance(line, (int, float)) and state == "FUT" else None,
    }


def mark_regional(games):
    """CBS and FOX show several Sunday games at once, each in different areas.

    The feed calls them all national, so a game counts as regional when its
    network has another game starting at the same time.
    """
    together = Counter((g["start"], b["network"]) for g in games for b in g["tv"])
    for g in games:
        for b in g["tv"]:
            if together[g["start"], b["network"]] > 1:
                b["market"] = "R"
    return games


def merge_weeks(pages, year):
    games = {}
    for kind, page in pages:
        for e in page.get("events", []):
            games[e["id"]] = clean_game(e, kind, year)
    return mark_regional(sorted(games.values(), key=lambda g: (g["start"], g["id"])))


def clean_standings(raw):
    teams = {}
    for conference in raw.get("children", []):
        for division in conference.get("children", []):
            for row in division["standings"]["entries"]:
                s = {x["name"]: x for x in row["stats"]}
                value = lambda k: float(s[k].get("value") or 0) if k in s else 0.0
                wins, losses, ties = value("wins"), value("losses"), value("ties")
                gp = wins + losses + ties
                teams[row["team"]["abbreviation"]] = {
                    "gp": int(gp), "pct": (wins + ties / 2) / gp if gp else 0,
                    "pd": value("pointDifferential") / gp if gp else 0, "pf": value("pointsFor") / gp if gp else 0,
                    "record": f"{int(wins)}-{int(losses)}" + (f"-{int(ties)}" if ties else ""),
                    "out": s.get("clincher", {}).get("displayValue") == "e",
                    "division": division["name"], "conference": conference["name"],
                }
    return teams


class FootballStore(BaseStore):
    source = "ESPN"

    def __init__(self, folder=ROOT / "data" / "football", get=fetch):
        super().__init__(folder, get)
        if self.saved:
            self.previous = read_json(self.previous_file(), [])
            self.rebuild()

    def refresh(self):
        year = self.get(SCOREBOARD)["leagues"][0]["season"]["year"]
        weeks = [(kind, week) for kind, count in WEEKS.items() for week in range(1, count + 1)]
        with ThreadPoolExecutor(PARALLEL) as pool:
            pages = list(pool.map(lambda w: (w[0], self.get(f"{SCOREBOARD}?dates={year}&seasontype={w[0]}&week={w[1]}")), weeks))
        games = merge_weeks(pages, year)
        if not any(g["type"] == 2 for g in games):
            raise ValueError("The ESPN feed returned no NFL games")
        self.keep({"fetched": time.time(), "season": year, "previous_season": year - 1,
                   "games": games, "teams": clean_standings(self.get(STANDINGS))})

    def load_extra(self):
        """Last season's table, fetched once. It starts off this season's ratings."""
        if self.previous:
            return
        self.previous = read_json(self.previous_file(), [])
        if not self.previous:
            self.previous = clean_standings(self.get(f'{STANDINGS}&season={self.saved["previous_season"]}'))
            write_json(self.previous_file(), self.previous)
        self.rebuild()

    def rosters(self, saved):
        return rosters.nfl_rosters(self.get)

    def tables(self, saved):
        return tables.nfl_tables(self.get)

    def make_view(self):
        saved, previous = self.saved, self.previous or {}
        ratings = football_rating.rate_all(saved["games"], saved["teams"], previous,
                                           read_json(ROOT / "football_rivalries.json", []), datetime.now().date())
        teams = {}
        for g in saved["games"]:
            if g["type"] != 2:
                continue
            for t in (g["home"], g["away"]):
                now, last = saved["teams"].get(t["abbrev"]), previous.get(t["abbrev"])
                record = now["record"] if now and now["gp"] else f'{saved["previous_season"]}: {last["record"]}' if last else ""
                teams[t["abbrev"]] = {**{k: t[k] for k in ("abbrev", "place", "name", "logo", "dark")}, "record": record}
        started = any(t["gp"] for t in saved["teams"].values())
        return {"season": saved["season"], "teams": sorted(teams.values(), key=lambda t: t["name"]),
                "basis": None if started else f'{saved["previous_season"]} results',
                "games": [{**g, "rating": ratings.get(g["id"])} for g in saved["games"]]}
