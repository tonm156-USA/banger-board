"""NFL game ratings (0-100). Pure functions: no network or disk access.

To change what matters, edit WEIGHTS (they should add up to 100).
To change how many games count as Great or Good, edit GREAT and GOOD.
The page shows Great, Good and Average as Banger, Solid and Snoozer.
"""
from collections import defaultdict

from rating import EARLY_ESTIMATE_DAYS, day, scale

WEIGHTS = {
    "quality": 25,        # how strong both teams are
    "stakes": 25,         # division titles, wild cards, the top seed (grows through the season)
    "evenness": 18,       # the betting line when there is one, otherwise team strength
    "scoring_form": 17,   # points per game and the last 4 results
    "rivalry": 15,        # football_rivalries.json, or same division
}
GREAT = 60
GOOD = 38

FULL_TRUST_GAMES = 6      # before this, last season's results still count
CARRY_OVER = 0.5          # how much of last season's gap from average carries over
AVERAGE_TEAM = {"pct": 0.5, "pd": 0.0, "pf": 22.0}
PLAYOFF_PLACES = 7        # per conference


def label_for(score):
    return "Great" if score >= GREAT else "Good" if score >= GOOD else "Average"


def prepare_teams(now, last):
    teams = {None: {**AVERAGE_TEAM, "division": None, "conference": None, "out": False}}
    for abbrev in {*now, *last}:
        n, p = now.get(abbrev), last.get(abbrev)
        trust = min(n["gp"] / FULL_TRUST_GAMES, 1) if n else 0
        t = {}
        for k, average in AVERAGE_TEAM.items():
            start = average + CARRY_OVER * (p[k] - average) if p and p["gp"] else average
            t[k] = trust * n[k] + (1 - trust) * start if n else start
        base = n or p
        teams[abbrev] = {**t, "division": base["division"], "conference": base["conference"],
                         "out": bool(n and n["gp"] and n["out"])}
    for t in teams.values():
        t["strength"] = 0.6 * scale(t["pct"], 0.25, 0.75) + 0.4 * scale(t["pd"], -10, 10)
    return teams


def find_races(teams):
    """How close each team is to its division lead, the wild card line or the top seed, 0 to 1."""
    divisions, conferences = defaultdict(list), defaultdict(list)
    for t in teams.values():
        if t["division"]:
            divisions[t["division"]].append(t["pct"])
            conferences[t["conference"]].append(t["pct"])
    for group in (*divisions.values(), *conferences.values()):
        group.sort(reverse=True)
    races = {}
    for abbrev, t in teams.items():
        division, conference = divisions.get(t["division"], []), conferences.get(t["conference"], [])
        if t["out"]:
            races[abbrev] = {"division": 0.0, "wild": 0.0, "top": 0.0}
        elif len(division) < 2 or len(conference) <= PLAYOFF_PLACES:
            races[abbrev] = {"division": 0.3, "wild": 0.3, "top": 0.3}
        else:
            rival = division[1] if t["pct"] == division[0] else division[0]
            line = (conference[PLAYOFF_PLACES - 1] + conference[PLAYOFF_PLACES]) / 2
            leader = conference[1] if t["pct"] == conference[0] else conference[0]
            races[abbrev] = {"division": 1 - scale(abs(t["pct"] - rival), 0, 0.15),
                             "wild": 0.9 * (1 - scale(abs(t["pct"] - line), 0, 0.15)),
                             "top": 0.8 * (1 - scale(abs(t["pct"] - leader), 0, 0.1)) if t["pct"] >= 0.6 else 0}
    return races


def recent_form(games):
    """Share of each team's last 4 finished games that it won."""
    results = defaultdict(list)
    for g in sorted(games, key=lambda g: g["start"]):
        h, a = g["home"]["score"], g["away"]["score"]
        if g["type"] == 2 and g["state"] == "OFF" and h is not None and a is not None:
            results[g["home"]["abbrev"]].append(1 if h > a else 0.5 if h == a else 0)
            results[g["away"]["abbrev"]].append(1 if a > h else 0.5 if h == a else 0)
    return {t: sum(r[-4:]) / len(r[-4:]) for t, r in results.items()}


def rate_game(g, ctx):
    teams = ctx["teams"]
    h, a = g["home"]["abbrev"], g["away"]["abbrev"]
    home, away = teams.get(h, teams[None]), teams.get(a, teams[None])
    races = [ctx["races"].get(t, {"division": 0.3, "wild": 0.3, "top": 0.3}) for t in (h, a)]
    playoff = g["type"] == 3

    strengths = (home["strength"], away["strength"])
    line = ctx["spreads"].get(g["id"])
    evenness = (1 - scale(abs(line), 0, 14)) if line is not None else 1 - scale(abs(strengths[0] - strengths[1]), 0, 0.7)
    same_division = bool(home["division"]) and home["division"] == away["division"]
    same_conference = bool(home["conference"]) and home["conference"] == away["conference"]
    closeness = (1 - scale(abs(home["pct"] - away["pct"]), 0, 0.2)) * (1 if same_division else 0.8 if same_conference else 0.25)
    stakes = 0.35 * closeness + 0.325 * sum(max(r.values()) for r in races)
    points = home["pf"] + away["pf"]
    form = [ctx["form"].get(t, 0.5) for t in (h, a)]
    rivalry_name = ctx["rivalries"].get(frozenset((h, a)))

    scores = {
        "quality": 0.65 * sum(strengths) / 2 + 0.35 * min(strengths),
        "stakes": 1.0 if playoff else stakes,
        "evenness": evenness,
        "scoring_form": 0.5 * scale(points, 38, 54) + 0.5 * scale(sum(form) / 2, 0.25, 0.75),
        "rivalry": 1.0 if rivalry_name else 0.6 if same_division else 0.0,
    }

    first, last = ctx["season_dates"]
    progress = 1.0 if playoff else scale((day(g["date"]) - first).days, 0, max((last - first).days, 1))
    weights = dict(WEIGHTS)
    weights["stakes"] = WEIGHTS["stakes"] * (0.3 + 0.7 * progress)
    spare = WEIGHTS["stakes"] - weights["stakes"]
    base = WEIGHTS["quality"] + WEIGHTS["evenness"]
    for k in ("quality", "evenness"):
        weights[k] += spare * WEIGHTS[k] / base

    reasons = []
    if playoff:
        reasons.append((3, g["event"] or "Playoff game"))
    if rivalry_name:
        reasons.append((2.5, rivalry_name))
    elif same_division:
        reasons.append((1.2, "Division game"))
    if not playoff and progress > 0.4:
        if home["out"] and away["out"]:
            reasons.append((1.5, "Both teams out of the playoffs"))
        elif same_division and min(r["division"] for r in races) >= 0.6:
            reasons.append((2.4, "Division title race"))
        elif min(r["top"] for r in races) >= 0.5:
            reasons.append((2.3, "Race for the top seed"))
        elif min(max(r.values()) for r in races) >= 0.55:
            reasons.append((2.1, "Both teams in the playoff race"))
    if min(strengths) >= 0.6:
        reasons.append((2.2, "Two of the stronger teams"))
    if line is not None and abs(line) <= 3:
        reasons.append((1.9, "Expected to be close"))
    if min(form) >= 0.75:
        reasons.append((1.7, "Both teams on a roll"))
    if points >= 50:
        reasons.append((1.6, "High-scoring teams"))
    if line is None and evenness >= 0.85:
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


def rate_all(games, now, last, rivalries, today, spreads=None):
    """Return {game id: rating} for unfinished regular-season and playoff games with known teams."""
    teams = prepare_teams(now, last)
    regular = [day(g["date"]) for g in games if g["type"] == 2] or [today]
    ctx = {
        "teams": teams, "races": find_races(teams), "form": recent_form(games),
        "spreads": spreads if spreads is not None else {g["id"]: g["spread"] for g in games if g.get("spread") is not None},
        "rivalries": {frozenset((r[0], r[1])): r[2] for r in rivalries},
        "season_dates": (min(regular), max(regular)), "today": today,
    }
    return {g["id"]: rate_game(g, ctx) for g in games
            if g["type"] in (2, 3) and g["state"] != "OFF" and g["schedule"] in ("OK", "TBD")
            and "TBD" not in (g["home"]["abbrev"], g["away"]["abbrev"])}
