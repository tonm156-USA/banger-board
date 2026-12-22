"""Each team's players and their season stats, for the Stats view.

Every function returns {"teams": {abbrev: [section, ...]}, "basis": text or None}.
A section is {"name", "columns", "rows": [{"name", "note", "cells"}]}: one table on the page,
such as Skaters or Goalies. Rows come sorted, most involved players first.
"""
from concurrent.futures import ThreadPoolExecutor

from store import PARALLEL


def number(text):
    """The feeds send numbers as text, sometimes with commas or '-' for none."""
    try:
        return float(str(text).replace(",", ""))
    except ValueError:
        return 0.0


def section(name, columns, rows, key):
    rows = sorted(rows, key=key, reverse=True)
    return {"name": name, "columns": columns, "rows": [{k: r[k] for k in ("name", "note", "cells")} for r in rows]}


# ---------------------------------------------------------------- hockey
def clock(seconds):
    seconds = round(seconds or 0)
    return f"{seconds // 60}:{seconds % 60:02}"


def nhl_team(raw):
    name = lambda p: f'{p["firstName"]["default"]} {p["lastName"]["default"]}'
    skaters = [{"name": name(p), "note": p.get("positionCode", ""), "points": p["points"], "gp": p["gamesPlayed"],
                "cells": [p["gamesPlayed"], p["goals"], p["assists"], p["points"],
                          f'+{p["plusMinus"]}' if p["plusMinus"] > 0 else p["plusMinus"], p["penaltyMinutes"],
                          p.get("shots", 0), clock(p.get("avgTimeOnIcePerGame"))]}
               for p in raw.get("skaters", [])]
    goalies = [{"name": name(p), "note": "G", "gp": p["gamesPlayed"],
                "cells": [p["gamesPlayed"], p.get("wins", 0), p.get("losses", 0), p.get("overtimeLosses", 0),
                          f'{p.get("goalsAgainstAverage") or 0:.2f}', f'{p.get("savePercentage") or 0:.3f}'.lstrip("0"),
                          p.get("shutouts", 0)]}
               for p in raw.get("goalies", [])]
    return [section("Skaters", ["GP", "G", "A", "PTS", "+/-", "PIM", "SOG", "TOI"], skaters, lambda r: (r["points"], r["gp"])),
            section("Goalies", ["GP", "W", "L", "OT", "GAA", "SV%", "SO"], goalies, lambda r: r["gp"])]


def nhl_rosters(get, abbrevs):
    with ThreadPoolExecutor(PARALLEL) as pool:
        raw = list(pool.map(lambda t: get(f"club-stats/{t}/now"), abbrevs))
    return {"teams": {t: nhl_team(r) for t, r in zip(abbrevs, raw)}, "basis": None}


# ---------------------------------------------------------------- baseball
def mlb_rosters(get, season, basis):
    teams = {t["id"]: t["abbreviation"] for t in get(f"teams?sportId=1&season={season}")["teams"]}
    split = lambda group: get(f"stats?stats=season&group={group}&season={season}&sportId=1&playerPool=ALL&limit=3000")["stats"][0]["splits"]
    out = {abbrev: {"hitters": [], "pitchers": []} for abbrev in teams.values()}
    for s in split("hitting"):
        team, st, pos = teams.get((s.get("team") or {}).get("id")), s["stat"], (s.get("position") or {}).get("abbreviation", "")
        if team and st.get("plateAppearances") and pos != "P":
            out[team]["hitters"].append({"name": s["player"]["fullName"], "note": pos, "pa": st["plateAppearances"],
                                         "cells": [st["gamesPlayed"], st["atBats"], st["runs"], st["hits"], st["homeRuns"],
                                                   st["rbi"], st["stolenBases"], st["avg"], st["obp"], st["ops"]]})
    for s in split("pitching"):
        team, st = teams.get((s.get("team") or {}).get("id")), s["stat"]
        if team and st.get("battersFaced"):
            out[team]["pitchers"].append({"name": s["player"]["fullName"], "note": "P", "ip": number(st["inningsPitched"]),
                                          "cells": [st["gamesPlayed"], st["gamesStarted"], st["wins"], st["losses"], st["saves"],
                                                    st["inningsPitched"], st["strikeOuts"], st["era"], st["whip"]]})
    return {"basis": basis, "teams": {abbrev: [
        section("Hitters", ["G", "AB", "R", "H", "HR", "RBI", "SB", "AVG", "OBP", "OPS"], t["hitters"], lambda r: r["pa"]),
        section("Pitchers", ["G", "GS", "W", "L", "SV", "IP", "SO", "ERA", "WHIP"], t["pitchers"], lambda r: r["ip"]),
    ] for abbrev, t in out.items()}}


# ---------------------------------------------------------------- football
NFL_SECTIONS = [
    # name, columns, (category, stat) for each column, the stat that decides who's listed and the order
    ("Passing", ["CMP", "ATT", "YDS", "TD", "INT", "RTG"],
     [("passing", "completions"), ("passing", "passingAttempts"), ("passing", "passingYards"),
      ("passing", "passingTouchdowns"), ("passing", "interceptions"), ("passing", "QBRating")], ("passing", "passingAttempts")),
    ("Rushing", ["CAR", "YDS", "AVG", "TD", "LNG"],
     [("rushing", "rushingAttempts"), ("rushing", "rushingYards"), ("rushing", "yardsPerRushAttempt"),
      ("rushing", "rushingTouchdowns"), ("rushing", "longRushing")], ("rushing", "rushingAttempts")),
    ("Receiving", ["REC", "TGT", "YDS", "AVG", "TD"],
     [("receiving", "receptions"), ("receiving", "receivingTargets"), ("receiving", "receivingYards"),
      ("receiving", "yardsPerReception"), ("receiving", "receivingTouchdowns")], ("receiving", "receptions")),
    ("Defense", ["TOT", "SOLO", "SACK", "TFL", "PD", "INT"],
     [("defensive", "totalTackles"), ("defensive", "soloTackles"), ("defensive", "sacks"), ("defensive", "tacklesForLoss"),
      ("defensive", "passesDefended"), ("defensiveinterceptions", "interceptions")], ("defensive", "totalTackles")),
    ("Kicking", ["FGM", "FGA", "FG%", "LNG", "XPM", "XPA"],
     [("kicking", "fieldGoalsMade"), ("kicking", "fieldGoalAttempts"), ("kicking", "fieldGoalPct"),
      ("kicking", "longFieldGoalMade"), ("kicking", "extraPointsMade"), ("kicking", "extraPointAttempts")], ("kicking", "extraPointAttempts")),
]
NFL_ORDER = {"Passing": ("passing", "passingYards"), "Rushing": ("rushing", "rushingYards"),
             "Receiving": ("receiving", "receivingYards"), "Defense": ("defensive", "totalTackles"),
             "Kicking": ("kicking", "fieldGoalsMade")}


def shown(text):
    return "0" if text in (None, "", "-") else text


def nfl_player_stats(athlete, categories):
    """{(category, stat): text} for one player of the byathlete feed."""
    stats = {}
    for c in athlete.get("categories", []):
        names = categories.get(c.get("name"), [])
        for n, v in zip(names, c.get("totals", [])):
            stats[c["name"], n] = v
    return stats


def nfl_rosters(get):
    url = "https://site.web.api.espn.com/apis/common/v3/sports/football/nfl/statistics/byathlete?limit=1000&isqualified=false"
    first = get(url + "&page=1")
    pages = [first] + [get(f"{url}&page={p}") for p in range(2, first.get("pagination", {}).get("pages", 1) + 1)]
    categories = {c["name"]: c.get("names", []) for c in first.get("categories", [])}
    rows = {}
    for page in pages:
        for a in page.get("athletes", []):
            info = a.get("athlete", {})
            team = info.get("teamShortName")
            if not team:
                continue
            stats = nfl_player_stats(a, categories)
            for name, columns, picks, listed in NFL_SECTIONS:
                if number(stats.get(listed, 0)) <= 0:
                    continue
                rows.setdefault(team, {}).setdefault(name, []).append({
                    "name": info.get("displayName", ""), "note": (info.get("position") or {}).get("abbreviation", ""),
                    "order": number(stats.get(NFL_ORDER[name], 0)),
                    "cells": [shown(stats.get(p)) for p in picks]})
    return {"basis": None, "teams": {team: [section(name, columns, sections.get(name, []), lambda r: r["order"])
                                            for name, columns, *_ in NFL_SECTIONS if sections.get(name)]
                                     for team, sections in rows.items()}}


# ---------------------------------------------------------------- soccer
def soccer_player(a):
    s = {st["name"]: st.get("value") or 0 for c in ((a.get("statistics") or {}).get("splits") or {}).get("categories", [])
         for st in c.get("stats", [])}
    return a.get("displayName", ""), (a.get("position") or {}).get("abbreviation", ""), s


def soccer_team(raw):
    players, keepers = [], []
    for a in raw.get("athletes", []):
        name, pos, s = soccer_player(a)
        if not s.get("appearances"):
            continue
        i = lambda k: int(s.get(k) or 0)
        if pos == "G":
            keepers.append({"name": name, "note": pos, "apps": i("appearances"),
                            "cells": [i("appearances"), i("saves"), i("goalsConceded"), i("yellowCards"), i("redCards")]})
        else:
            players.append({"name": name, "note": pos, "order": (i("totalGoals"), i("goalAssists"), i("appearances")),
                            "cells": [i("appearances"), i("subIns"), i("totalGoals"), i("goalAssists"), i("totalShots"),
                                      i("shotsOnTarget"), i("yellowCards"), i("redCards")]})
    return [section("Players", ["APP", "SUB", "G", "A", "SH", "SOG", "YC", "RC"], players, lambda r: r["order"]),
            section("Goalkeepers", ["APP", "SV", "GA", "YC", "RC"], keepers, lambda r: r["apps"])]


def soccer_rosters(get, league):
    entries = get(f"v2/sports/soccer/{league}/standings")["children"][0]["standings"]["entries"]
    ids = [(e["team"]["abbreviation"], e["team"]["id"]) for e in entries]
    with ThreadPoolExecutor(PARALLEL) as pool:
        raw = list(pool.map(lambda t: get(f"site/v2/sports/soccer/{league}/teams/{t[1]}/roster"), ids))
    return {"basis": None, "teams": {abbrev: soccer_team(r) for (abbrev, _), r in zip(ids, raw)}}
