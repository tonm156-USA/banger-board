"""Soccer match ratings (0-100). Pure functions: no network or disk access.

To change what matters, edit WEIGHTS (they should add up to 100).
To change how many matches count as Great or Good, edit GREAT and GOOD.
The page shows Great, Good and Average as Banger, Solid and Snoozer.
"""
from collections import defaultdict

from rating import EARLY_ESTIMATE_DAYS, bad_blood, build_meetings, day, scale

WEIGHTS = {
    "quality": 25,        # how strong both teams are
    "stakes": 25,         # title, European places, relegation (grows through the season)
    "evenness": 15,       # how closely matched they are
    "scoring_form": 15,   # goals per match and last 5 results
    "rivalry": 12,        # soccer_rivalries.json
    "bad_blood": 8,       # cards in earlier meetings
}
GREAT = 55
GOOD = 34

RED_CARD = 3              # a red counts as much as this many yellows
FULL_TRUST_MATCHES = 8    # before this, numbers are blended toward league average
REACH = 9                 # points gap (three wins) at which a race stops mattering
RACES = {"title": (1.0, "Title race"), "europe": (0.8, "Race for Europe"),
         "relegation": (0.85, "Relegation battle")}


def label_for(score):
    return "Great" if score >= GREAT else "Good" if score >= GOOD else "Average"


def brief(g):
    return {"id": g["id"], "season": g["season"], "date": g["date"],
            "home": g["home"]["abbrev"], "away": g["away"]["abbrev"], "cards": g["cards"]}


def recent_form(games):
    """Share of available points each team took from its last 5 finished matches."""
    results = defaultdict(list)
    for g in sorted(games, key=lambda g: g["start"]):
        h, a = g["home"]["score"], g["away"]["score"]
        if g["state"] == "OFF" and h is not None and a is not None:
            results[g["home"]["abbrev"]].append(3 if h > a else 1 if h == a else 0)
            results[g["away"]["abbrev"]].append(3 if a > h else 1 if h == a else 0)
    return {t: sum(r[-5:]) / (3 * len(r[-5:])) for t, r in results.items()}


def prepare_teams(table, form):
    """Blend small samples toward average and work out each team's strength."""
    default = {"ppg": 1.37, "gd": 0.0, "gf": 1.4, "form": 0.46}
    raw = {}
    for abbrev, t in table.items():
        gp = t["gp"]
        raw[abbrev] = {"ppg": t["points"] / gp, "gd": t["gd"] / gp, "gf": t["gf"] / gp,
                       "form": form.get(abbrev, default["form"])} if gp else dict(default)
    played = [raw[a] for a, t in table.items() if t["gp"]]
    avg = {k: sum(t[k] for t in played) / len(played) if played else default[k] for k in default}
    teams = {None: {**avg, "gp": 0, "points": 0, "rank": None}}
    for abbrev, t in table.items():
        trust = min(t["gp"] / FULL_TRUST_MATCHES, 1)
        teams[abbrev] = {**{k: trust * raw[abbrev][k] + (1 - trust) * avg[k] for k in avg},
                         "gp": t["gp"], "points": t["points"], "rank": t["rank"] if t["gp"] else None}
    for t in teams.values():
        t["strength"] = 0.6 * scale(t["ppg"], 0.7, 2.2) + 0.4 * scale(t["gd"], -1.1, 1.1)
    return teams


def race_lines(table):
    """Points per match at the top, at the last European place and at the relegation line."""
    rows = sorted((t for t in table.values() if t["gp"]), key=lambda t: t["rank"])
    if len(rows) < 10:
        return {}
    ppg = [t["points"] / t["gp"] for t in rows]
    # Count down from the top: a cup winner lower in the table can also hold a place.
    last_europe = next((i for i, t in enumerate(rows) if not t["europe"]), 0) - 1
    if last_europe < 0:
        last_europe = 4
    edge = len(rows) - 3  # bottom three go down
    return {"title": ppg[0], "europe": (ppg[last_europe] + ppg[last_europe + 1]) / 2,
            "relegation": (ppg[edge - 1] + ppg[edge]) / 2}


def team_races(team, lines):
    """How close a team is to each line, from 0 to 1."""
    if not lines or not team["rank"]:
        return {}
    return {race: RACES[race][0] * (1 - scale(abs(team["ppg"] - line) * team["gp"], 0, REACH))
            for race, line in lines.items()}


def rate_match(g, ctx):
    teams = ctx["teams"]
    h, a = g["home"]["abbrev"], g["away"]["abbrev"]
    home, away = teams.get(h, teams[None]), teams.get(a, teams[None])
    pair = frozenset((h, a))

    strengths = (home["strength"], away["strength"])
    evenness = 1 - scale(abs(strengths[0] - strengths[1]), 0, 0.7)
    races = (team_races(home, ctx["lines"]), team_races(away, ctx["lines"]))
    best = [max(r.values(), default=0.3) for r in races]
    shared = {r: min(races[0].get(r, 0), races[1].get(r, 0)) for r in RACES}
    top_race = max(shared, key=shared.get)
    goals = (home["gf"] + away["gf"]) / 2
    form = (home["form"] + away["form"]) / 2
    rivalry_name = ctx["rivalries"].get(pair)
    meetings = ctx["meetings"].get(pair)
    blood, _, _ = bad_blood(meetings, g["season"], ctx["league_cards"])

    scores = {
        "quality": 0.65 * sum(strengths) / 2 + 0.35 * min(strengths),
        "stakes": 0.6 * sum(best) / 2 + 0.4 * shared[top_race],
        "evenness": evenness,
        "scoring_form": 0.5 * scale(goals, 1.0, 2.1) + 0.5 * scale(form, 0.25, 0.75),
        "rivalry": 1.0 if rivalry_name else 0.0,
        "bad_blood": blood,
    }

    # Early in the season the table means little, so part of the stakes
    # weight moves to quality and evenness.
    first, last = ctx["season_dates"]
    progress = scale((day(g["date"]) - first).days, 0, max((last - first).days, 1))
    weights = dict(WEIGHTS)
    weights["stakes"] = WEIGHTS["stakes"] * (0.3 + 0.7 * progress)
    spare = WEIGHTS["stakes"] - weights["stakes"]
    base = WEIGHTS["quality"] + WEIGHTS["evenness"]
    for k in ("quality", "evenness"):
        weights[k] += spare * WEIGHTS[k] / base

    reasons = []
    if rivalry_name:
        reasons.append((2.5, rivalry_name))
    if progress > 0.25 and shared[top_race] >= 0.45:
        reasons.append((2.4, RACES[top_race][1]))
    if min(strengths) >= 0.6:
        reasons.append((2.2, "Two of the stronger teams"))
    recent = [ctx["card_counts"][key] for key in ctx["pair_ids"].get(pair, [])[:3]]
    if recent and blood >= 0.5:
        average = sum(recent) / len(recent)
        meet = "last meeting" if len(recent) == 1 else f"last {len(recent)} meetings"
        reasons.append((2.1, f"{average:.0f} cards in {meet}" if len(recent) == 1
                        else f"Averaged {average:.0f} cards in {meet}"))
    if min(home["form"], away["form"]) >= 0.6:
        reasons.append((1.7, "Both teams in good form"))
    if goals >= 1.7:
        reasons.append((1.6, "High-scoring teams"))
    if evenness >= 0.85:
        reasons.append((1.0, "Evenly matched"))
    elif evenness <= 0.35:
        reasons.append((1.0, "Lopsided on paper"))
    reasons.sort(key=lambda r: -r[0])

    score = round(sum(scores[k] * weights[k] for k in weights))
    return {
        "score": score, "label": label_for(score),
        "early": (day(g["date"]) - ctx["today"]).days > EARLY_ESTIMATE_DAYS,
        "reasons": [text for _, text in reasons[:3]] or ["No standout factors"],
        "parts": {k: [round(scores[k] * weights[k], 1), round(weights[k], 1)] for k in weights},
    }


def rate_all(games, table, previous, rivalries, today):
    """Return {match id: rating} for every match still to be finished."""
    history = list(previous) + [brief(g) for g in games if g["cards"]]
    points = {str(g["id"]): g["cards"][0] + RED_CARD * g["cards"][1] for g in history}
    pair_ids = defaultdict(list)
    for g in sorted(history, key=lambda g: g["date"], reverse=True):
        pair_ids[frozenset((g["home"], g["away"]))].append(g["id"])
    dates = [day(g["date"]) for g in games] or [today]
    ctx = {
        "teams": prepare_teams(table, recent_form(games)),
        "lines": race_lines(table),
        "rivalries": {frozenset((r[0], r[1])): r[2] for r in rivalries},
        "meetings": build_meetings(history, points),
        "league_cards": sum(points.values()) / len(points) if points else 0,
        "card_counts": {g["id"]: sum(g["cards"]) for g in history},
        "pair_ids": pair_ids,
        "season_dates": (min(dates), max(dates)),
        "today": today,
    }
    return {g["id"]: rate_match(g, ctx) for g in games
            if g["state"] != "OFF" and g["schedule"] in ("OK", "TBD")}
