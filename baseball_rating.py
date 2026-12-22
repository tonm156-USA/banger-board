"""MLB game ratings (0-100). Pure functions: no network or disk access.

To change what matters, edit WEIGHTS (they should add up to 100).
To change how many games count as Great or Good, edit GREAT and GOOD.
The page shows Great, Good and Average as Banger, Solid and Snoozer.
"""
from collections import defaultdict

from rating import EARLY_ESTIMATE_DAYS, day, scale

WEIGHTS = {
    "quality": 22,        # how strong both teams are
    "stakes": 20,         # division and wild card races (grows through the season)
    "pitching": 20,       # the two starting pitchers
    "evenness": 13,       # how closely matched the teams are
    "rivalry": 13,        # baseball_rivalries.json, or same division
    "scoring_form": 12,   # runs per game and last 10 games
}
GREAT = 54
GOOD = 42

FULL_TRUST_GAMES = 40     # before this, last season's results still count
CARRY_OVER = 0.6          # how much of last season's gap from average carries over
AVERAGE_TEAM = {"pct": 0.5, "rd": 0.0, "rs": 4.45, "l10": 0.5}
AVERAGE_PITCHER = (4.2, 1.3)   # earned run average, walks and hits per inning
UNKNOWN_STARTER = 0.4     # pitching score until a starter is announced
PLAYOFF_PLACES = 6        # per league


def label_for(score):
    return "Great" if score >= GREAT else "Good" if score >= GOOD else "Average"


def prepare_teams(now, last):
    """Start from last season's results and move to this season's as games are played."""
    teams = {None: {**AVERAGE_TEAM, "division": None, "league": None}}
    for abbrev in {*now, *last}:
        n, p = now.get(abbrev), last.get(abbrev)
        trust = min(n["gp"] / FULL_TRUST_GAMES, 1) if n else 0
        t = {}
        for k, average in AVERAGE_TEAM.items():
            start = average + CARRY_OVER * (p[k] - average) if p and p["gp"] and k != "l10" else average
            t[k] = trust * n[k] + (1 - trust) * start if n else start
        teams[abbrev] = {**t, "division": (n or p)["division"], "league": (n or p)["league"]}
    for t in teams.values():
        t["strength"] = 0.6 * scale(t["pct"], 0.40, 0.60) + 0.4 * scale(t["rd"], -1, 1)
    return teams


def find_races(teams):
    """How close each team is to its division lead or the wild card line, from 0 to 1."""
    divisions, leagues = defaultdict(list), defaultdict(list)
    for abbrev, t in teams.items():
        if t["division"]:
            divisions[t["division"]].append(t["pct"])
            leagues[t["league"]].append(t["pct"])
    for group in (*divisions.values(), *leagues.values()):
        group.sort(reverse=True)
    races = {}
    for abbrev, t in teams.items():
        division, league = divisions.get(t["division"], []), leagues.get(t["league"], [])
        if len(division) < 2 or len(league) <= PLAYOFF_PLACES:
            races[abbrev] = {"division": 0.3, "wild": 0.3}
            continue
        rival = division[1] if t["pct"] == division[0] else division[0]
        line = (league[PLAYOFF_PLACES - 1] + league[PLAYOFF_PLACES]) / 2
        races[abbrev] = {"division": 1 - scale(abs(t["pct"] - rival), 0, 0.07),
                         "wild": 0.9 * (1 - scale(abs(t["pct"] - line), 0, 0.07))}
    return races


def pitcher_score(player, now, last):
    """0 to 1 from earned run average and baserunners, steadied with average innings."""
    innings, era, whip = 40.0, AVERAGE_PITCHER[0] * 40, AVERAGE_PITCHER[1] * 40
    for stats, weight in ((now.get(str(player)), 1.0), (last.get(str(player)), 0.5)):
        if stats:
            innings += weight * stats[0]
            era += weight * stats[0] * stats[1]
            whip += weight * stats[0] * stats[2]
    return 0.6 * scale(era / innings, 5.0, 2.8) + 0.4 * scale(whip / innings, 1.45, 1.0)


def rate_game(g, ctx):
    teams = ctx["teams"]
    h, a = g["home"]["abbrev"], g["away"]["abbrev"]
    home, away = teams.get(h, teams[None]), teams.get(a, teams[None])
    races = [ctx["races"].get(t, ctx["races"][None]) for t in (h, a)]
    playoff = g["type"] == 3

    strengths = (home["strength"], away["strength"])
    evenness = 1 - scale(abs(strengths[0] - strengths[1]), 0, 0.7)
    gap = 1 - scale(abs(home["pct"] - away["pct"]), 0, 0.1)
    same_division = bool(home["division"]) and home["division"] == away["division"]
    same_league = bool(home["league"]) and home["league"] == away["league"]
    closeness = gap * (1 if same_division else 0.8 if same_league else 0.25)
    stakes = 0.4 * closeness + 0.3 * sum(max(r.values()) for r in races)
    starters = {side: pitcher_score(p["id"], ctx["pitchers"], ctx["last_pitchers"])
                for side, p in g["starters"].items()}
    arms = [starters.get(side, UNKNOWN_STARTER) for side in ("away", "home")]
    runs, form = (home["rs"] + away["rs"]) / 2, (home["l10"] + away["l10"]) / 2
    rivalry_name = ctx["rivalries"].get(frozenset((h, a)))

    scores = {
        "quality": 0.65 * sum(strengths) / 2 + 0.35 * min(strengths),
        "stakes": 1.0 if playoff else stakes,
        "pitching": 0.7 * sum(arms) / 2 + 0.3 * min(arms),
        "evenness": evenness,
        "rivalry": 1.0 if rivalry_name else 0.4 if same_division else 0.0,
        "scoring_form": 0.5 * scale(runs, 3.9, 5.1) + 0.5 * scale(form, 0.3, 0.7),
    }

    # Early in the season the standings mean little, so part of the stakes
    # weight moves to quality and evenness.
    first, last = ctx["season_dates"]
    progress = 1.0 if playoff else scale((day(g["date"]) - first).days, 0, max((last - first).days, 1))
    weights = dict(WEIGHTS)
    weights["stakes"] = WEIGHTS["stakes"] * (0.3 + 0.7 * progress)
    spare = WEIGHTS["stakes"] - weights["stakes"]
    base = WEIGHTS["quality"] + WEIGHTS["evenness"]
    for k in ("quality", "evenness"):
        weights[k] += spare * WEIGHTS[k] / base

    reasons = []
    names = {side: p["name"] for side, p in g["starters"].items()}
    if playoff:
        reasons.append((3, "Playoff game"))
    if rivalry_name:
        reasons.append((2.5, rivalry_name))
    elif same_division:
        reasons.append((0.8, "Division matchup"))
    if len(starters) == 2 and min(starters.values()) >= 0.6:
        reasons.append((2.4, f'Strong pitching matchup: {names["away"]} and {names["home"]}'))
    elif starters and max(starters.values()) >= 0.7:
        reasons.append((1.9, f"Top pitcher: {names[max(starters, key=starters.get)]}"))
    if not playoff and progress > 0.3:
        if same_division and min(r["division"] for r in races) >= 0.6:
            reasons.append((2.3, "Division race"))
        elif min(r["wild"] for r in races) >= 0.55:
            reasons.append((2.1, "Both teams in the playoff race"))
    if min(strengths) >= 0.6:
        reasons.append((2.2, "Two of the stronger teams"))
    if min(home["l10"], away["l10"]) >= 0.6:
        reasons.append((1.7, "Both teams in good form"))
    if runs >= 4.75:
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


def rate_all(games, now, last, rivalries, today):
    """Return {game id: rating} for unfinished regular-season and playoff games.

    now and last each hold one season's {"teams": ..., "pitchers": ...}.
    """
    teams = prepare_teams(now["teams"], last["teams"])
    regular = [day(g["date"]) for g in games if g["type"] == 2] or [today]
    ctx = {
        "teams": teams, "races": find_races(teams),
        "pitchers": now["pitchers"], "last_pitchers": last["pitchers"],
        "rivalries": {frozenset((r[0], r[1])): r[2] for r in rivalries},
        "season_dates": (min(regular), max(regular)), "today": today,
    }
    return {g["id"]: rate_game(g, ctx) for g in games
            if g["type"] in (2, 3) and g["state"] != "OFF" and g["schedule"] in ("OK", "TBD")}
