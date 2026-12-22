"""Standings and league leaders for each sport, in one shape the page can draw.

Each function returns
  {"standings": [group, ...], "leaders": [category, ...], "basis": text or None}
where a group is {"name", "columns", "rows", "legend"} and each row is
  {"abbrev", "name", "cells", "mark", "zone", "cut"}:
"mark" is a clinch letter, "zone" a coloured band (soccer), and "cut" draws the
playoff line under the row. A category is {"name", "rows": [{"rank", "name", "team", "value", "note"}]}.
"""
import re
from collections import defaultdict

LEADERS = 10
HEX = re.compile(r"^#[0-9A-Fa-f]{6}$")


def ranked(rows, key):
    """Number rows 1, 2, 2, 4 ... by an already sorted value."""
    out, last = [], object()
    for i, r in enumerate(rows[:LEADERS]):
        if r[key] != last:
            rank, last = i + 1, r[key]
        out.append({**r, "rank": rank})
    return out


def streak(code, count):
    return f"{code}{count}" if code and count else ""


def signed(n):
    return f"+{n}" if n > 0 else str(n)


# ---------------------------------------------------------------- hockey
NHL_COLUMNS = ["GP", "W", "L", "OT", "PTS", "GD", "L10", "STRK"]
NHL_SKATERS = [("points", "Points"), ("goals", "Goals"), ("assists", "Assists"), ("plusMinus", "Plus/minus")]
NHL_GOALIES = [("wins", "Goalie wins"), ("savePctg", "Save percentage"), ("goalsAgainstAverage", "Goals against average"), ("shutouts", "Shutouts")]
NHL_LEGEND = ("The top 3 in each division make the playoffs, plus 2 wild cards in each conference. "
              "x clinched a playoff spot, y the division, p the Presidents' Trophy, z the conference, e eliminated.")


def nhl_row(t):
    return {"abbrev": t["teamAbbrev"]["default"], "name": t["teamName"]["default"],
            "mark": t.get("clinchIndicator") or "", "zone": None, "cut": False,
            "cells": [t["gamesPlayed"], t["wins"], t["losses"], t["otLosses"], t["points"],
                      signed(t["goalDifferential"]),
                      f'{t.get("l10Wins", 0)}-{t.get("l10Losses", 0)}-{t.get("l10OtLosses", 0)}',
                      streak(t.get("streakCode"), t.get("streakCount"))]}


def nhl_standings(raw):
    rows = raw.get("standings", [])
    groups = []
    for conference in ("Eastern", "Western"):
        teams = [t for t in rows if t.get("conferenceName") == conference]
        divisions = sorted({t["divisionName"] for t in teams}, key=lambda d: d != "Atlantic" and d != "Central")
        for division in divisions:
            top = sorted((t for t in teams if t["divisionName"] == division and not t.get("wildcardSequence")),
                         key=lambda t: t["divisionSequence"])
            groups.append({"name": f"{division} Division", "columns": NHL_COLUMNS, "rows": [nhl_row(t) for t in top]})
        wild = sorted((t for t in teams if t.get("wildcardSequence")), key=lambda t: t["wildcardSequence"])
        group = {"name": f"{conference} Conference wild card", "columns": NHL_COLUMNS, "rows": [nhl_row(t) for t in wild]}
        if len(group["rows"]) > 2:
            group["rows"][1]["cut"] = True
        if group["rows"]:
            groups.append(group)
    if groups:
        groups[-1]["legend"] = NHL_LEGEND
    return groups


def nhl_value(key, v):
    if key == "savePctg":
        return f"{v:.3f}".lstrip("0")
    if key == "goalsAgainstAverage":
        return f"{v:.2f}"
    return signed(v) if key == "plusMinus" else str(v)


def nhl_leaders(skaters, goalies):
    out = []
    for raw, names in ((skaters, NHL_SKATERS), (goalies, NHL_GOALIES)):
        for key, title in names:
            rows = [{"name": f'{p["firstName"]["default"]} {p["lastName"]["default"]}', "team": p["teamAbbrev"],
                     "note": p.get("position", ""), "sort": p["value"], "value": nhl_value(key, p["value"])}
                    for p in raw.get(key, [])]
            if rows:
                out.append({"name": title, "rows": [{k: v for k, v in r.items() if k != "sort"} for r in ranked(rows, "sort")]})
    return out


def nhl_tables(get):
    skaters = ",".join(k for k, _ in NHL_SKATERS)
    goalies = ",".join(k for k, _ in NHL_GOALIES)
    return {"standings": nhl_standings(get("standings/now")), "basis": None,
            "leaders": nhl_leaders(get(f"skater-stats-leaders/current?categories={skaters}&limit={LEADERS}"),
                                   get(f"goalie-stats-leaders/current?categories={goalies}&limit={LEADERS}"))}


# ---------------------------------------------------------------- soccer
SOCCER_COLUMNS = ["P", "W", "D", "L", "GF", "GA", "GD", "PTS"]


def soccer_standings(raw):
    groups = []
    for child in raw.get("children", []):
        entries = sorted(child["standings"]["entries"],
                         key=lambda r: next((s.get("value") or 99 for s in r["stats"] if s["name"] == "rank"), 99))
        rows, zones = [], {}
        for r in entries:
            s = {x["name"]: x.get("displayValue", "") for x in r["stats"]}
            note = r.get("note") or {}
            zone = None
            if note.get("description"):
                zone = {"name": note["description"], "color": note["color"] if HEX.match(note.get("color") or "") else ""}
                zones.setdefault(zone["name"], zone)
            rows.append({"abbrev": r["team"]["abbreviation"], "name": r["team"]["displayName"], "mark": "", "cut": False,
                         "zone": zone, "cells": [s.get(k, "") for k in ("gamesPlayed", "wins", "ties", "losses",
                                                                     "pointsFor", "pointsAgainst", "pointDifferential", "points")]})
        groups.append({"name": "Table", "columns": SOCCER_COLUMNS, "rows": rows, "zones": list(zones.values()),
                       "legend": "P played, D drawn, GF and GA goals for and against."})
    return groups[:1]


def soccer_leaders(raw):
    out = []
    for stat, title in (("goalsLeaders", "Goals"), ("assistsLeaders", "Assists")):
        cat = next((s for s in raw.get("stats", []) if s.get("name") == stat), None)
        if not cat:
            continue
        rows = []
        for l in cat.get("leaders", []):
            a = l.get("athlete") or {}
            played = re.search(r"Matches: (\d+)", l.get("displayValue") or "")
            rows.append({"name": a.get("displayName", ""), "team": (a.get("team") or {}).get("abbreviation", ""),
                         "note": f"{played[1]} matches" if played else "", "sort": l.get("value") or 0,
                         "value": str(int(l.get("value") or 0))})
        rows.sort(key=lambda r: -r["sort"])
        out.append({"name": title, "rows": [{k: v for k, v in r.items() if k != "sort"} for r in ranked(rows, "sort")]})
    return out


def soccer_tables(get, league):
    return {"standings": soccer_standings(get(f"v2/sports/soccer/{league}/standings")), "basis": None,
            "leaders": soccer_leaders(get(f"site/v2/sports/soccer/{league}/statistics"))}


# ---------------------------------------------------------------- baseball
MLB_COLUMNS = ["W", "L", "PCT", "GB", "L10", "STRK", "DIFF"]
MLB_HITTING = [("battingAverage", "Batting average"), ("homeRuns", "Home runs"), ("runsBattedIn", "Runs batted in"),
               ("stolenBases", "Stolen bases"), ("onBasePlusSlugging", "On-base plus slugging")]
MLB_PITCHING = [("earnedRunAverage", "Earned run average"), ("strikeouts", "Strikeouts"), ("wins", "Pitching wins"),
                ("saves", "Saves")]
DIVISION_ORDER = {"East": 0, "Central": 1, "West": 2}


def mlb_standings(raw):
    groups = []
    for d in raw.get("records", []):
        name = d["division"].get("name") or ""
        rows = []
        for t in sorted(d["teamRecords"], key=lambda t: int(t.get("divisionRank") or 99)):
            ten = next((r for r in t.get("records", {}).get("splitRecords", []) if r["type"] == "lastTen"), None)
            rows.append({"abbrev": t["team"]["abbreviation"], "name": t["team"]["name"], "mark": t.get("clinchIndicator") or "",
                         "zone": None, "cut": False,
                         "cells": [t["wins"], t["losses"], t.get("winningPercentage", ""), t.get("gamesBack", ""),
                                   f'{ten["wins"]}-{ten["losses"]}' if ten else "", (t.get("streak") or {}).get("streakCode", ""),
                                   signed(t.get("runDifferential", 0))]})
        groups.append((d["league"]["id"], DIVISION_ORDER.get(name.split()[-1], 9),
                       {"name": name, "columns": MLB_COLUMNS, "rows": rows}))
    groups = [g for *_, g in sorted(groups, key=lambda g: g[:2])]
    if groups:
        groups[-1]["legend"] = ("Division winners and 3 wild cards in each league make the playoffs. "
                                "x clinched a playoff spot, y the division, z a first-round bye, w a wild card.")
    return groups


def mlb_leaders(raw, names):
    out = []
    order = {key: i for i, (key, _) in enumerate(names)}
    titles = dict(names)
    for c in sorted(raw.get("leagueLeaders", []), key=lambda c: order.get(c["leaderCategory"], 99)):
        if c["leaderCategory"] not in titles:
            continue
        rows = [{"rank": l["rank"], "name": l["person"]["fullName"], "team": l["team"].get("abbreviation", ""),
                 "note": "", "value": l["value"]} for l in c.get("leaders", [])[:LEADERS] if l["rank"] <= LEADERS]
        out.append({"name": titles[c["leaderCategory"]], "rows": rows})
    return out


def mlb_tables(get, season, basis):
    def leaders(names, group):
        keys = ",".join(k for k, _ in names)
        return mlb_leaders(get(f"stats/leaders?leaderCategories={keys}&statGroup={group}&season={season}"
                               f"&limit={LEADERS + 5}&hydrate=team"), names)
    standings = get(f"standings?leagueId=103,104&season={season}&standingsTypes=regularSeason&hydrate=team,division")
    return {"standings": mlb_standings(standings), "basis": basis,
            "leaders": leaders(MLB_HITTING, "hitting") + leaders(MLB_PITCHING, "pitching")}


# ---------------------------------------------------------------- football
NFL_COLUMNS = ["W", "L", "T", "PCT", "PF", "PA", "DIFF", "DIV", "STRK"]
NFL_LEADERS = [("passingYards", "Passing yards"), ("passingTouchdowns", "Passing touchdowns"),
               ("rushingYards", "Rushing yards"), ("receivingYards", "Receiving yards"), ("receptions", "Receptions"),
               ("totalTouchdowns", "Total touchdowns"), ("sacks", "Sacks"), ("interceptions", "Interceptions"),
               ("totalTackles", "Tackles")]


def nfl_standings(raw):
    groups = []
    for conference in raw.get("children", []):
        for division in conference.get("children", []):
            rows = []
            for r in division["standings"]["entries"]:
                s = {x["name"]: x for x in r["stats"]}
                shown = lambda k: (s.get(k) or {}).get("displayValue", "")
                rows.append((float((s.get("playoffSeed") or {}).get("value") or 99), {
                    "abbrev": r["team"]["abbreviation"], "name": r["team"]["displayName"],
                    "mark": shown("clincher"), "zone": None, "cut": False,
                    "cells": [shown("wins"), shown("losses"), shown("ties"), shown("winPercent"), shown("pointsFor"),
                              shown("pointsAgainst"), shown("pointDifferential"), shown("divisionRecord"), shown("streak")]}))
            groups.append({"name": division["name"], "columns": NFL_COLUMNS, "rows": [r for _, r in sorted(rows, key=lambda r: r[0])]})
    if groups:
        groups[-1]["legend"] = ("4 division winners and 3 wild cards in each conference make the playoffs. "
                                "x clinched a playoff spot, y a wild card, z the division, * the top seed and a bye, e eliminated.")
    return groups


def nfl_leaders(raw):
    cats = {c.get("name"): c for c in (raw.get("leaders") or {}).get("categories", [])}
    out = []
    for key, title in NFL_LEADERS:
        c = cats.get(key)
        if not c:
            continue
        rows = [{"name": (l.get("athlete") or {}).get("displayName", ""), "team": (l.get("team") or {}).get("abbreviation", ""),
                 "note": ((l.get("athlete") or {}).get("position") or {}).get("abbreviation", ""),
                 "sort": l.get("value") or 0, "value": l.get("displayValue", "")} for l in c.get("leaders", [])]
        out.append({"name": title, "rows": [{k: v for k, v in r.items() if k != "sort"} for r in ranked(rows, "sort")]})
    return out


def nfl_tables(get):
    return {"standings": nfl_standings(get("v2/sports/football/nfl/standings?level=3")), "basis": None,
            "leaders": nfl_leaders(get(f"https://site.web.api.espn.com/apis/site/v3/sports/football/nfl/leaders?limit={LEADERS}"))}
