"""Fetches MLB data from MLB's public feed and builds what the page shows."""
import os
import re
import time
from datetime import date, datetime

import baseball_rating
import rosters
import tables
from store import ROOT, BaseStore, fetch_json, read_json, write_json

API = os.environ.get("MLB_API_BASE", "https://statsapi.mlb.com/api/v1/")
SCHEDULE_FIELDS = ("dates,games,gamePk,gameDate,officialDate,gameType,status,abstractGameState,detailedState,"
                   "startTimeTBD,teams,away,home,team,id,abbreviation,teamName,name,score,venue,broadcasts,type,"
                   "isNational,homeAway,language,doubleHeader,gameNumber,probablePitcher,fullName")
PITCHER_FIELDS = "stats,splits,stat,era,whip,inningsPitched,player,id"
TYPES = {"S": 1, "R": 2, "F": 3, "D": 3, "L": 3, "W": 3}
SCHEDULE_STATES = {"Postponed": "PPD", "Cancelled": "CNCL", "Suspended": "SUSP"}
# Capitals matter: Sportsnet is Canadian, but SportsNet LA and SportsNet Pittsburgh are not.
CANADIAN = re.compile(r"^(Sportsnet|SN1|SN360|SN Now|TSN|TVA|RDS)")


def fetch(path):
    return fetch_json(API + path)


def clean_tv(broadcasts):
    """TV channels without sponsors or repeats. National ones are listed under both teams."""
    tv = {}
    for b in broadcasts:
        if b.get("type") != "TV" or b.get("language") != "en":
            continue
        name = re.sub(r"\s+presented by.*", "", b["name"], flags=re.I).strip()
        market = "N" if b.get("isNational") else "H" if b.get("homeAway") == "home" else "A"
        tv[name, market] = {"network": name, "market": market, "country": "CA" if CANADIAN.match(name) else "US"}
    return list(tv.values())


def clean_team(side, started):
    t = side["team"]
    return {"abbrev": t.get("abbreviation", "TBD"), "place": "", "name": t["name"],
            "logo": f'https://www.mlbstatic.com/team-logos/team-cap-on-light/{t["id"]}.svg',
            "dark": f'https://www.mlbstatic.com/team-logos/team-cap-on-dark/{t["id"]}.svg',
            "score": side.get("score") if started else None}


def clean_game(g, season):
    status, pitchers = g["status"], {}
    detail = status.get("detailedState", "")
    schedule = next((code for word, code in SCHEDULE_STATES.items() if detail.startswith(word)),
                    "TBD" if status.get("startTimeTBD") else "OK")
    state = {"Final": "OFF", "Live": "LIVE"}.get(status["abstractGameState"], "FUT")
    if schedule in ("PPD", "CNCL", "SUSP"):
        state = "FUT"
    elif state != "FUT":
        schedule = "OK"
    for side in ("away", "home"):
        p = g["teams"][side].get("probablePitcher")
        if p:
            pitchers[side] = {"id": p["id"], "name": p["fullName"]}
    return {
        "id": g["gamePk"], "season": season, "type": TYPES[g["gameType"]],
        "date": g["officialDate"], "start": g["gameDate"],
        "venue": g.get("venue", {}).get("name", ""), "neutral": False,
        "state": state, "schedule": schedule, "ending": None,
        "event": f'Doubleheader, game {g["gameNumber"]}' if g.get("doubleHeader", "N") != "N" else None,
        "home": clean_team(g["teams"]["home"], state != "FUT"),
        "away": clean_team(g["teams"]["away"], state != "FUT"),
        "tv": clean_tv(g.get("broadcasts", [])), "starters": pitchers,
    }


def clean_schedule(raw, season):
    """A postponed game is listed on both its old and new dates; keep the new one."""
    games = {}
    for d in raw.get("dates", []):
        for g in d["games"]:
            if g["gameType"] not in TYPES:
                continue
            new = clean_game(g, season)
            if new["id"] not in games or new["schedule"] != "PPD":
                games[new["id"]] = new
    return sorted(games.values(), key=lambda g: (g["date"], g["start"], g["id"]))


def clean_standings(raw):
    teams = {}
    for division in raw.get("records", []):
        for t in division["teamRecords"]:
            gp = t["wins"] + t["losses"]
            ten = next((r for r in t.get("records", {}).get("splitRecords", []) if r["type"] == "lastTen"), None)
            played = ten["wins"] + ten["losses"] if ten else 0
            teams[t["team"]["abbreviation"]] = {
                "gp": gp, "wins": t["wins"], "losses": t["losses"],
                "pct": t["wins"] / gp if gp else 0,
                "rd": t["runDifferential"] / gp if gp else 0, "rs": t["runsScored"] / gp if gp else 0,
                "l10": ten["wins"] / played if played else 0.5,
                "division": division["division"]["id"], "league": division["league"]["id"],
            }
    return teams


def clean_pitchers(raw):
    """Return {player id: [innings, earned run average, walks and hits per inning]}."""
    out = {}
    for s in (raw.get("stats") or [{}])[0].get("splits", []):
        whole, _, thirds = str(s["stat"].get("inningsPitched", "0")).partition(".")
        innings = int(whole) + int(thirds or 0) / 3
        try:
            out[str(s["player"]["id"])] = [round(innings, 2), float(s["stat"]["era"]), float(s["stat"]["whip"])]
        except (KeyError, ValueError):
            pass  # no outs recorded yet, shown as -.--
    return out


class BaseballStore(BaseStore):
    source = "MLB"

    def __init__(self, folder=ROOT / "data" / "baseball", get=fetch, today=date.today):
        super().__init__(folder, get)
        self.today = today
        if self.saved:
            self.previous = read_json(self.previous_file(), [])
            self.rebuild()

    def schedule(self, season):
        raw = self.get(f"schedule?sportId=1&season={season}&gameType={','.join(TYPES)}"
                       f"&hydrate=broadcasts(all),team,probablePitcher&fields={SCHEDULE_FIELDS}")
        return clean_schedule(raw, season)

    def results(self, season):
        standings = self.get(f"standings?leagueId=103,104&season={season}&standingsTypes=regularSeason&hydrate=team")
        pitchers = self.get("stats?stats=season&group=pitching&playerPool=ALL&limit=3000&sportId=1"
                            f"&season={season}&fields={PITCHER_FIELDS}")
        return {"teams": clean_standings(standings), "pitchers": clean_pitchers(pitchers)}

    def refresh(self):
        today = self.today()
        season = today.year
        ended = self.get(f"seasons/{season}?sportId=1")["seasons"][0]["postSeasonEndDate"]
        games = []
        if today.isoformat() > ended:  # off-season: show next year once its schedule is out
            games = self.schedule(season + 1)
            season += bool(games)
        games = games or self.schedule(season)
        if not games:
            raise ValueError("The MLB feed returned no games")
        self.keep({"fetched": time.time(), "season": season, "previous_season": season - 1,
                   "games": games, **self.results(season)})

    def load_extra(self):
        """Last season's results, fetched once. They start off this season's ratings."""
        if self.previous:
            return
        self.previous = read_json(self.previous_file(), [])
        if not self.previous:
            self.previous = self.results(self.saved["previous_season"])
            write_json(self.previous_file(), self.previous)
        self.rebuild()

    def stats_season(self, saved):
        """Until this season starts, standings and stats show last season's."""
        started = any(t["gp"] for t in saved["teams"].values())
        season = saved["season"] if started else saved["previous_season"]
        return season, None if started else f"{season} season"

    def tables(self, saved):
        return tables.mlb_tables(self.get, *self.stats_season(saved))

    def rosters(self, saved):
        return rosters.mlb_rosters(self.get, *self.stats_season(saved))

    def make_view(self):
        saved, previous = self.saved, self.previous or {"teams": {}, "pitchers": {}}
        ratings = baseball_rating.rate_all(saved["games"], saved, previous,
                                           read_json(ROOT / "baseball_rivalries.json", []), datetime.now().date())
        teams = {}
        for g in saved["games"]:
            if g["type"] != 2:
                continue  # spring training includes visiting teams from outside MLB
            for t in (g["home"], g["away"]):
                now, last = saved["teams"].get(t["abbrev"]), previous["teams"].get(t["abbrev"])
                record = (f'{now["wins"]}-{now["losses"]}' if now and now["gp"]
                          else f'{saved["previous_season"]}: {last["wins"]}-{last["losses"]}' if last else "")
                teams[t["abbrev"]] = {**{k: t[k] for k in ("abbrev", "place", "name", "logo", "dark")},
                                      "record": record}
        started = any(t["gp"] for t in saved["teams"].values())
        return {"season": saved["season"], "teams": sorted(teams.values(), key=lambda t: t["name"]),
                "basis": None if started else f'{saved["previous_season"]} results',
                "games": [{**g, "rating": ratings.get(g["id"])} for g in saved["games"]]}
