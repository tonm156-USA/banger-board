"""Fetches NHL data, keeps a saved copy in data/, and builds what the page shows."""
import os
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

import rating
import rosters
import tables
from store import MAX_AGE, PARALLEL, ROOT, BaseStore, fetch_json, read_json, write_json

API = os.environ.get("NHL_API_BASE", "https://api-web.nhle.com/v1/")
BATCH = 100


def fetch(path):
    return fetch_json(API + path)


def clean_team(t):
    return {"abbrev": t.get("abbrev", "TBD"),
            "place": t.get("placeName", {}).get("default", ""),
            "name": t.get("commonName", {}).get("default", "TBD"),
            "logo": t.get("logo", ""), "dark": t.get("darkLogo", ""),
            "score": t.get("score")}


def clean_game(g):
    return {
        "id": g["id"], "season": g["season"], "type": g["gameType"],
        "date": g["gameDate"], "start": g["startTimeUTC"],
        "venue": g.get("venue", {}).get("default", ""),
        "neutral": bool(g.get("neutralSite")),
        "state": g["gameState"], "schedule": g.get("gameScheduleState", "OK"),
        "ending": g.get("gameOutcome", {}).get("lastPeriodType"),
        "event": g.get("specialEvent", {}).get("name", {}).get("default"),
        "home": clean_team(g["homeTeam"]), "away": clean_team(g["awayTeam"]),
        "tv": [{"network": b["network"].strip(), "market": b["market"], "country": b["countryCode"]}
               for b in sorted(g.get("tvBroadcasts", []), key=lambda b: b.get("sequenceNumber", 0))],
    }


def merge_schedules(schedules):
    """Every game is in both teams' schedules; keep one of each, in time order."""
    games = {g["id"]: clean_game(g) for s in schedules for g in s.get("games", [])}
    return sorted(games.values(), key=lambda g: (g["start"], g["id"]))


def clean_standings(raw, season):
    teams = {}
    for t in raw.get("standings", []):
        # Before a season starts the feed may still show last season's table.
        gp = t["gamesPlayed"] if t["seasonId"] == season else 0
        l10 = t.get("l10GamesPlayed") or 0
        teams[t["teamAbbrev"]["default"]] = {
            "gp": gp,
            "pts_pct": t["points"] / (2 * gp) if gp else 0,
            "gd": t["goalDifferential"] / gp if gp else 0,
            "gf": t["goalFor"] / gp if gp else 0,
            "l10": t["l10Points"] / (2 * l10) if gp and l10 else 0,
            "division": t.get("divisionName"), "conference": t.get("conferenceName"),
            "wildcard": t.get("wildcardSequence") if gp else None,
            "record": f'{t["wins"]}-{t["losses"]}-{t["otLosses"]}' if gp else "",
        }
    return teams


def penalty_minutes(detail):
    for s in detail.get("teamGameStats", []):
        if s["category"] == "pim":
            return s["awayValue"] + s["homeValue"]
    return None


def is_settled(game, now):
    """Finished long enough ago that its penalty minutes are final."""
    if game["type"] not in (2, 3):
        return False
    start = datetime.fromisoformat(game["start"].replace("Z", "+00:00"))
    return game["state"] == "OFF" or (game["state"] == "FINAL" and now - start > timedelta(hours=12))


def brief(game):
    return {"id": game["id"], "season": game["season"], "date": game["date"],
            "home": game["home"]["abbrev"], "away": game["away"]["abbrev"]}


class Store(BaseStore):
    source = "NHL"

    def __init__(self, folder=ROOT / "data", get=fetch):
        super().__init__(folder, get)
        self.pims = read_json(self.folder / "penalties.json", {})
        if self.saved:
            self.previous = read_json(self.previous_file(), [])
            self.rebuild()

    def load_extra(self):
        self.load_penalties()

    def refresh(self):
        first = self.get("club-schedule-season/TOR/now")
        season, previous = first["currentSeason"], first["previousSeason"]
        # Every team plays every other team, so one schedule names them all.
        abbrevs = {t["abbrev"] for g in first["games"] if g["gameType"] == 2
                   for t in (g["homeTeam"], g["awayTeam"])}
        with ThreadPoolExecutor(PARALLEL) as pool:
            schedules = list(pool.map(
                lambda t: self.get(f"club-schedule-season/{t}/{season}"), sorted(abbrevs)))
        games = merge_schedules(schedules)
        if not games:
            raise ValueError("The NHL feed returned no games")
        standings = clean_standings(self.get("standings/now"), season)
        self.keep({"fetched": time.time(), "season": season, "previous_season": previous,
                   "teams": sorted(abbrevs), "games": games, "standings": standings})

    def load_penalties(self):
        if not self.previous:
            season = self.saved["previous_season"]
            self.previous = read_json(self.previous_file(), [])
            if not self.previous:
                with ThreadPoolExecutor(PARALLEL) as pool:
                    schedules = list(pool.map(
                        lambda t: self.get(f"club-schedule-season/{t}/{season}"), self.saved["teams"]))
                now = datetime.now(timezone.utc)
                self.previous = [brief(g) for g in merge_schedules(schedules) if is_settled(g, now)]
                write_json(self.previous_file(), self.previous)
        needed = [g["id"] for g in reversed(self.history()) if str(g["id"]) not in self.pims]
        if not needed:
            return

        def one(game_id):
            try:
                return game_id, penalty_minutes(self.get(f"gamecenter/{game_id}/right-rail"))
            except (OSError, ValueError):
                return game_id, None
        self.progress = [0, len(needed)]
        with ThreadPoolExecutor(PARALLEL) as pool:
            for i in range(0, len(needed), BATCH):
                results = [r for r in pool.map(one, needed[i:i + BATCH]) if r[1] is not None]
                self.pims.update({str(k): v for k, v in results})
                write_json(self.folder / "penalties.json", self.pims)
                self.progress = [min(i + BATCH, len(needed)), len(needed)]
                if not results:
                    break  # feed trouble; what's missing is tried again later
        self.rebuild()

    def history(self):
        now = datetime.now(timezone.utc)
        return self.previous + [brief(g) for g in self.saved["games"] if is_settled(g, now)]

    def rosters(self, saved):
        return rosters.nhl_rosters(self.get, saved["teams"])

    def tables(self, saved):
        return tables.nhl_tables(self.get)

    def make_view(self):
        saved = self.saved
        rivalries = read_json(ROOT / "rivalries.json", [])
        ratings = rating.rate_all(saved["games"], saved["standings"], self.history(), self.pims,
                                  rivalries, datetime.now().date())
        info = {}
        for g in saved["games"]:
            for t in (g["home"], g["away"]):
                info[t["abbrev"]] = {**{k: t[k] for k in ("abbrev", "place", "name", "logo", "dark")},
                                     "record": saved["standings"].get(t["abbrev"], {}).get("record", "")}
        return {"season": saved["season"],
                "teams": sorted((info[a] for a in saved["teams"] if a in info),
                                key=lambda t: (t["place"], t["name"])),
                "games": [{**g, "rating": ratings.get(g["id"])} for g in saved["games"]]}
