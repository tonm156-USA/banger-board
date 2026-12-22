"""Game ratings (0-100). Pure functions: no network or disk access.

To change what matters, edit WEIGHTS (they should add up to 100).
To change how many games count as Great or Good, edit GREAT and GOOD.
The page shows Great, Good and Average as Banger, Solid and Snoozer (LABELS in static/app.js).
"""
from collections import defaultdict
from datetime import date

WEIGHTS = {
    "quality": 25,        # how strong both teams are
    "evenness": 15,       # how closely matched they are
    "stakes": 20,         # standings and playoff race (grows through the season)
    "scoring_form": 15,   # goals per game and last 10 games
    "rivalry": 10,        # rivalries.json, or same division
    "bad_blood": 10,      # penalty minutes in earlier meetings
    "home_and_home": 5,   # back-to-back games against each other
}
GREAT = 54
GOOD = 36

FULL_TRUST_GAMES = 10     # before this, numbers are blended toward league average
EARLY_ESTIMATE_DAYS = 21  # games further away than this are marked as early estimates
HOME_AND_HOME_DAYS = 4
NO_HISTORY = 0.2          # bad-blood score when teams have no recorded meetings
UNPLAYED = ("PPD", "CNCL")
FINISHED = ("OFF", "FINAL")


def scale(value, low, high):
    return max(0.0, min(1.0, (value - low) / (high - low)))


def day(text):
    return date.fromisoformat(text)


def label_for(score):
    return "Great" if score >= GREAT else "Good" if score >= GOOD else "Average"


def prepare_teams(standings):
    """Blend small samples toward average and work out each team's strength."""
    keys = ("pts_pct", "gd", "gf", "l10")
    played = [t for t in standings.values() if t["gp"]]
    default = {"pts_pct": 0.55, "gd": 0.0, "gf": 3.0, "l10": 0.55}
    avg = {k: sum(t[k] for t in played) / len(played) if played else default[k] for k in keys}
    teams = {}
    for abbrev, t in standings.items():
        trust = min(t["gp"] / FULL_TRUST_GAMES, 1)
        new = dict(t)
        for k in keys:
            new[k] = trust * t[k] + (1 - trust) * avg[k]
        teams[abbrev] = new
    teams[None] = {**avg, "gp": 0, "division": None, "conference": None, "wildcard": None}
    for t in teams.values():
        t["strength"] = 0.6 * scale(t["pts_pct"], 0.40, 0.70) + 0.4 * scale(t["gd"], -0.8, 0.8)
    return teams


def playoff_cutoffs(teams):
    """Points percentage at the playoff line in each conference."""
    line = defaultdict(list)
    for t in teams.values():
        if t["wildcard"] in (2, 3):  # last team in, first team out
            line[t["conference"]].append(t["pts_pct"])
    return {c: sum(v) / len(v) for c, v in line.items()}


def find_home_and_homes(games):
    """Return {game id: 1 or 2} for the first and second game of each pair."""
    found, last = {}, {}
    real = [g for g in games if g["type"] == 2 and g["schedule"] not in UNPLAYED]
    for g in sorted(real, key=lambda g: (g["start"], g["id"])):
        home, away = g["home"]["abbrev"], g["away"]["abbrev"]
        prev = last.get(home)
        if (prev and prev is last.get(away) and prev["home"]["abbrev"] == away
                and not prev["neutral"] and not g["neutral"]
                and (day(g["date"]) - day(prev["date"])).days <= HOME_AND_HOME_DAYS):
            found.setdefault(prev["id"], 1)
            found[g["id"]] = 2
        last[home] = last[away] = g
    return found


def build_meetings(games, pims):
    """Return {pair: [(date, season, penalty minutes), ...]}, newest first."""
    meetings = defaultdict(list)
    for g in games:
        total = pims.get(str(g["id"]))
        if total is not None:
            meetings[frozenset((g["home"], g["away"]))].append((g["date"], g["season"], total))
    for m in meetings.values():
        m.sort(reverse=True)
    return meetings


def bad_blood(meetings, season, league_avg):
    """Return (score 0-1, average of last 3 meetings, number averaged)."""
    if not meetings or not league_avg:
        return NO_HISTORY, None, 0
    # One imaginary league-average meeting stops a single wild game dominating.
    total, weight = league_avg * 0.5, 0.5
    for i, (_, game_season, minutes) in enumerate(meetings):
        w = (1.0 if game_season == season else 0.6) * 0.85 ** i
        total += w * minutes
        weight += w
    recent = [m[2] for m in meetings[:3]]
    return scale(total / weight / league_avg, 0.8, 1.8), sum(recent) / len(recent), len(recent)


def stakes(home, away, cutoffs):
    gap = 1 - scale(abs(home["pts_pct"] - away["pts_pct"]), 0, 0.12)
    if home["division"] and home["division"] == away["division"]:
        closeness = gap
    elif home["conference"] and home["conference"] == away["conference"]:
        closeness = gap * 0.85
    else:
        closeness = gap * 0.3

    def bubble(t):
        line = cutoffs.get(t["conference"])
        return 0.3 if line is None else 1 - scale(abs(t["pts_pct"] - line), 0, 0.12)
    bubbles = (bubble(home), bubble(away))
    return 0.5 * closeness + 0.25 * sum(bubbles), closeness, bubbles


def rate_game(g, ctx):
    teams = ctx["teams"]
    h, a = g["home"]["abbrev"], g["away"]["abbrev"]
    home, away = teams.get(h, teams[None]), teams.get(a, teams[None])
    pair = frozenset((h, a))
    playoff = g["type"] == 3

    strengths = (home["strength"], away["strength"])
    quality = 0.65 * sum(strengths) / 2 + 0.35 * min(strengths)
    evenness = 1 - scale(abs(strengths[0] - strengths[1]), 0, 0.6)
    stake, closeness, bubbles = stakes(home, away, ctx["cutoffs"])
    goals = (home["gf"] + away["gf"]) / 2
    form = (home["l10"] + away["l10"]) / 2
    rivalry_name = ctx["rivalries"].get(pair)
    same_division = home["division"] and home["division"] == away["division"]
    blood, pim_avg, pim_n = bad_blood(ctx["meetings"].get(pair), g["season"], ctx["league_pim"])
    series = ctx["home_and_homes"].get(g["id"])

    scores = {
        "quality": quality,
        "evenness": evenness,
        "stakes": 1.0 if playoff else stake,
        "scoring_form": 0.5 * scale(goals, 2.5, 3.7) + 0.5 * scale(form, 0.35, 0.75),
        "rivalry": 1.0 if rivalry_name else 0.5 if same_division else 0.0,
        "bad_blood": blood,
        "home_and_home": {2: 1.0, 1: 0.6}.get(series, 0.0),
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

    score = round(sum(scores[k] * weights[k] for k in weights))
    reasons = []

    def why(importance, text):
        reasons.append((importance, text))
    if playoff:
        why(3, "Playoff game")
    if rivalry_name:
        why(2.5, rivalry_name)
    elif same_division:
        why(0.8, "Division matchup")
    if series:
        why(2.4, "Second game of a home-and-home" if series == 2 else "First game of a home-and-home")
    if pim_n and pim_avg >= 1.25 * ctx["league_pim"]:
        meet = "last meeting" if pim_n == 1 else f"last {pim_n} meetings"
        why(2.3, f"Averaged {pim_avg:.0f} penalty minutes in {meet}" if pim_n > 1
            else f"{pim_avg:.0f} penalty minutes in {meet}")
    if min(strengths) >= 0.6:
        why(2.2, "Two of the stronger teams")
    if not playoff and progress > 0.3:
        if min(bubbles) >= 0.6:
            why(2.1, "Both teams near the playoff cutoff")
        elif closeness >= 0.75:
            why(1.5, "Close together in the standings")
    if goals >= 3.4:
        why(1.6, "High-scoring teams")
    if min(home["l10"], away["l10"]) >= 0.65:
        why(1.7, "Both teams in good form")
    if evenness >= 0.85:
        why(1.0, "Evenly matched")
    elif evenness <= 0.35:
        why(1.0, "Lopsided on paper")
    if not reasons:
        why(0, "No standout factors")
    reasons.sort(key=lambda r: -r[0])
    return {
        "score": score,
        "label": label_for(score),
        "early": (day(g["date"]) - ctx["today"]).days > EARLY_ESTIMATE_DAYS,
        "reasons": [text for _, text in reasons[:3]],
        "parts": {k: [round(scores[k] * weights[k], 1), round(weights[k], 1)] for k in weights},
    }


def rate_all(games, standings, history, pims, rivalries, today):
    """Return {game id: rating} for every unfinished regular-season or playoff game."""
    teams = prepare_teams(standings)
    regular = [day(g["date"]) for g in games if g["type"] == 2] or [today]
    values = [pims[str(g["id"])] for g in history if pims.get(str(g["id"])) is not None]
    ctx = {
        "teams": teams,
        "cutoffs": playoff_cutoffs(teams),
        "rivalries": {frozenset((r[0], r[1])): r[2] for r in rivalries},
        "meetings": build_meetings(history, pims),
        "league_pim": sum(values) / len(values) if values else 0,
        "home_and_homes": find_home_and_homes(games),
        "season_dates": (min(regular), max(regular)),
        "today": today,
    }
    return {g["id"]: rate_game(g, ctx) for g in games
            if g["type"] in (2, 3) and g["state"] not in FINISHED and g["schedule"] not in UNPLAYED}
