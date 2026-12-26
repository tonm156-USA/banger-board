"""Fetches the IIHF World Junior Championship from TSN's public score feed.

The feed lists every game of the tournament with its Canadian channels. It has no
standings, so the group tables are worked out from the results.
"""
import os
import time
from datetime import datetime, timezone

import wjc_rating
from store import ROOT, BaseStore, fetch_json, read_json

API = os.environ.get("TSN_API_BASE", "https://next-gen.sports.bellmedia.ca/v2/")
SCHEDULE = "schedule/sports/hockey/leagues/wjc?brand=tsn&lang=en"
SETTINGS = ROOT / "wjc_teams.json"
PLAYOFF_ROUNDS = ("Quarter-Final Round", "Semi-Final Round", "Bronze Medal Game", "Gold Medal Game", "Relegation Round")
CITIES = {"Rogers Place": "Edmonton", "Marchant Crane Centrium": "Red Deer"}
STATIONS = {"RDSInfo": "RDSI", "RDS Info": "RDSI"}
# Country flags from ESPN, by the same three-letter codes the feed uses. Only codes known to
# have a flag are used; any other team shows its code instead.
FLAG = "https://a.espncdn.com/combiner/i?img=/i/teamlogos/countries/500/{}.png&w=80&h=80"
FLAGS = {"AUT", "BLR", "CAN", "CZE", "DEN", "FIN", "FRA", "GBR", "GER", "HUN", "ITA", "JPN", "KAZ",
         "KOR", "LAT", "NOR", "POL", "RUS", "SLO", "SUI", "SVK", "SWE", "UKR", "USA"}
COLUMNS = ["GP", "W", "OTW", "OTL", "L", "GF", "GA", "PTS"]
LEGEND = ("Top 4 in each group reach the quarter-finals; the two last-placed teams play a relegation game. "
          "Wins are worth 3 points, overtime and shootout wins 2, overtime and shootout losses 1. "
          "Ties are shown by goal difference; the IIHF breaks them on results between the tied teams first.")


def fetch(path):
    return fetch_json(API + path)


def state_of(e):
    status = (e.get("status") or "").lower()
    if e.get("statusId") == 4 or status.startswith("final"):
        return "OFF", "OK"
    if "postpon" in status:
        return "FUT", "PPD"
    if "cancel" in status:
        return "FUT", "CNCL"
    if e.get("statusId") == 1 or status in ("pre-game", "scheduled", ""):
        return "FUT", "OK"
    return "LIVE", "OK"


def clean_team(side, started):
    abbrev = side.get("shortName") or "TBD"
    return {"abbrev": abbrev, "place": "", "name": "To be decided" if abbrev == "TBD" else side.get("name") or abbrev,
            "logo": FLAG.format(abbrev.lower()) if abbrev in FLAGS else "", "dark": "",
            "score": side["score"] if started and isinstance(side.get("score"), int) else None}


def channels(e, date, home, away, us_tv):
    names = [STATIONS.get(b.get("callLetters"), b.get("callLetters")) for b in e.get("broadcastStations") or []]
    names = [n for n in dict.fromkeys(names) if n]
    if any(n.startswith("TSN") and n != "TSN" for n in names):
        names = [n for n in names if n != "TSN"]   # the numbered channel says more
    tv = [{"network": n, "market": "N", "country": "CA"} for n in names]
    skipped = (e.get("title") in us_tv.get("skip_rounds", [])
               or any(d == date and {x, y} == {home, away} for d, x, y in us_tv.get("skip_games", [])))
    if us_tv.get("network") and not skipped:
        tv.insert(0, {"network": us_tv["network"], "market": "N", "country": "US"})
    return tv


def clean_game(item, us_tv):
    e = item["event"]
    state, schedule = state_of(e)
    if e.get("noTimeSet") and state == "FUT" and schedule == "OK":
        schedule = "TBD"
    started = state != "FUT"
    away, home = clean_team(e["top"], started), clean_team(e["bottom"], started)
    ending = next((x for x in ("OT", "SO") if f"({x})" in (e.get("formattedTime") or "")), None) if state == "OFF" else None
    title = e.get("title") or ""
    return {
        "id": item["eventId"], "season": None, "type": 3 if title in PLAYOFF_ROUNDS else 2,
        "date": item["date"], "start": e["dateGMT"] + "Z",
        "venue": e.get("venue") or "", "neutral": False,
        "state": state, "schedule": schedule, "ending": ending, "event": title or None,
        "home": home, "away": away,
        "tv": channels(e, item["date"], home["abbrev"], away["abbrev"], us_tv),
    }


def clean_schedule(raw, us_tv):
    games = {}
    for items in raw.values():
        for item in items if isinstance(items, list) else []:
            if item.get("isDeleted") or not item.get("event"):
                continue
            g = clean_game(item, us_tv)
            games[g["id"]] = g
    return sorted(games.values(), key=lambda g: (g["start"], g["id"]))


def tournament_year(games):
    """The year the gold medal is decided, which is how the tournament is named."""
    return max(int(g["date"][:4]) for g in games) if games else datetime.now(timezone.utc).year


def standings(games):
    groups, rows = wjc_rating.group_tables(games)
    out = []
    for group in groups:
        venues = [g["venue"] for g in games if g["event"] == wjc_rating.PRELIMINARY and g["home"]["abbrev"] in group]
        venue = max(set(venues), key=venues.count) if venues else ""
        names = {t["abbrev"]: t["name"] for g in games for t in (g["home"], g["away"])}
        order = wjc_rating.ranked(group, rows)
        out.append({
            "name": f"{CITIES.get(venue, venue)} group" if venue else "Group",
            "columns": COLUMNS, "zones": [], "legend": "",
            "rows": [{"abbrev": t, "name": names.get(t, t), "mark": "", "zone": None,
                      "cut": i == wjc_rating.QUARTER_FINAL_PLACES - 1 and len(order) > wjc_rating.QUARTER_FINAL_PLACES,
                      "cells": [rows[t][k] for k in ("gp", "w", "otw", "otl", "l", "gf", "ga", "pts")]}
                     for i, t in enumerate(order)],
        })
    out.sort(key=lambda g: g["name"])
    if out:
        out[-1]["legend"] = LEGEND
    return out


class WJCStore(BaseStore):
    source = "TSN"

    def __init__(self, folder=ROOT / "data" / "wjc", get=fetch):
        super().__init__(folder, get)
        if self.saved:
            self.rebuild()

    def refresh(self):
        games = clean_schedule(self.get(SCHEDULE), read_json(SETTINGS, {}).get("us_tv", {}))
        # Between tournaments the feed can be empty; keep the last one until the next is listed.
        if not games and self.saved and self.saved["games"]:
            games = self.saved["games"]
        year = tournament_year(games)
        for g in games:
            g["season"] = year
        self.keep({"fetched": time.time(), "season": year, "games": games})

    def tables(self, saved):
        # No player stats in the feed, so there are no leaders.
        return {"standings": standings(saved["games"]), "leaders": [], "basis": None}

    def make_view(self):
        games = self.saved["games"]
        ratings = wjc_rating.rate_all(games, read_json(SETTINGS, {}))
        _, rows = wjc_rating.group_tables(games)
        teams = {}
        for g in games:
            for t in (g["home"], g["away"]):
                if t["abbrev"] == "TBD":
                    continue
                r = rows.get(t["abbrev"])
                record = f'{r["pts"]} pts in {r["gp"]} game{"s" if r["gp"] > 1 else ""}' if r and r["gp"] else ""
                teams[t["abbrev"]] = {**{k: t[k] for k in ("abbrev", "place", "name", "logo", "dark")}, "record": record}
        return {"season": self.saved["season"], "teams": sorted(teams.values(), key=lambda t: t["name"]),
                "basis": None, "games": [{**g, "rating": ratings.get(g["id"])} for g in games]}
