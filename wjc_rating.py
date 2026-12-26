"""World Juniors game ratings (0-100). Pure functions: no network or disk access.

A short tournament, so what matters most is what's at stake: the medal games and
elimination games rate highest. Team strength starts from wjc_teams.json and
moves toward each team's results as the tournament goes on.

To change what matters, edit WEIGHTS (they should add up to 100).
To change how many games count as Great or Good, edit GREAT and GOOD.
"""
from collections import defaultdict

from rating import scale

WEIGHTS = {
    "stakes": 35,       # medal games, elimination, the race for a quarter-final place
    "quality": 25,      # how strong both teams are
    "evenness": 20,     # how close they are
    "rivalry": 15,      # wjc_teams.json
    "home_crowd": 5,    # Canada playing at home
}
GREAT = 54
GOOD = 36

PRELIMINARY = "Preliminary Round"
# What's at stake in each knockout round, and what to expect before the teams are known:
# (stakes, quality, evenness, rivalry)
ROUNDS = {
    "Gold Medal Game": (1.0, 0.9, 0.75, 0.4),
    "Semi-Final Round": (0.85, 0.85, 0.75, 0.4),
    "Bronze Medal Game": (0.6, 0.8, 0.75, 0.3),
    "Quarter-Final Round": (0.65, 0.75, 0.5, 0.1),
    "Relegation Round": (0.3, 0.3, 0.7, 0.0),
}
ROUND_REASONS = {
    "Gold Medal Game": "Gold medal game",
    "Semi-Final Round": "Semi-final: the winner plays for gold",
    "Bronze Medal Game": "Bronze medal game",
    "Quarter-Final Round": "Quarter-final: lose and you're out",
    "Relegation Round": "Relegation game: the loser drops a division",
}
UNKNOWN_TEAM = 0.35       # strength of a country not in the list
TRUST_RESULTS = 0.5       # how far results can move a team's strength after 4 games
QUARTER_FINAL_PLACES = 4  # per group
HOST = "CAN"


def label_for(score):
    return "Great" if score >= GREAT else "Good" if score >= GOOD else "Average"


def known(abbrev):
    return abbrev and abbrev != "TBD"


def group_tables(games):
    """Groups, worked out from who plays whom in the preliminary round, with points so far.

    IIHF points: 3 for a win in regulation, 2 for a win in overtime or a shootout, 1 for
    an overtime or shootout loss.
    """
    links = defaultdict(set)
    for g in games:
        if g["event"] == PRELIMINARY and known(g["home"]["abbrev"]) and known(g["away"]["abbrev"]):
            links[g["home"]["abbrev"]].add(g["away"]["abbrev"])
            links[g["away"]["abbrev"]].add(g["home"]["abbrev"])
    groups, seen = [], set()
    for team in sorted(links):
        if team in seen:
            continue
        group, todo = set(), [team]
        while todo:
            t = todo.pop()
            if t not in group:
                group.add(t)
                todo.extend(links[t])
        seen |= group
        groups.append(group)

    rows = {t: {"gp": 0, "w": 0, "otw": 0, "otl": 0, "l": 0, "gf": 0, "ga": 0, "pts": 0} for t in links}
    for g in games:
        if g["event"] != PRELIMINARY or g["state"] != "OFF" or g["home"]["abbrev"] not in rows:
            continue
        h, a = g["home"], g["away"]
        if h["score"] is None or a["score"] is None or h["score"] == a["score"]:
            continue
        extra = g["ending"] in ("OT", "SO")
        for me, them in ((h, a), (a, h)):
            r = rows[me["abbrev"]]
            r["gp"] += 1
            r["gf"] += me["score"]
            r["ga"] += them["score"]
            if me["score"] > them["score"]:
                r["otw" if extra else "w"] += 1
                r["pts"] += 2 if extra else 3
            else:
                r["otl" if extra else "l"] += 1
                r["pts"] += 1 if extra else 0
    return groups, rows


def ranked(group, rows):
    # The IIHF breaks ties on head-to-head results first; goal difference is close enough here.
    # Teams still level are listed alphabetically.
    return sorted(group, key=lambda t: (-rows[t]["pts"], -(rows[t]["gf"] - rows[t]["ga"]), -rows[t]["gf"], t))


def strengths(base, rows):
    out = {}
    for team, r in rows.items():
        start = base.get(team, UNKNOWN_TEAM)
        if not r["gp"]:
            out[team] = start
            continue
        shown = 0.6 * r["pts"] / (3 * r["gp"]) + 0.4 * scale((r["gf"] - r["ga"]) / r["gp"], -4, 4)
        trust = TRUST_RESULTS * min(r["gp"] / 4, 1)
        out[team] = (1 - trust) * start + trust * shown
    return out


def prelim_stakes(g, ctx):
    """Grows through the round, more when a quarter-final place or first place is on the line."""
    h, a = g["home"]["abbrev"], g["away"]["abbrev"]
    rows, order = ctx["rows"], ctx["order"]
    played = (rows[h]["gp"] + rows[a]["gp"]) / 2
    stakes, reasons = 0.2 + 0.2 * scale(played, 0, 3), []
    if min(rows[h]["gp"], rows[a]["gp"]) >= 2:
        pos = {t: order[t] for t in (h, a)}
        line = [t for t in ctx["group_of"][h] if order[t] in (QUARTER_FINAL_PLACES - 1, QUARTER_FINAL_PLACES)]
        cut = min((rows[t]["pts"] for t in line), default=0)
        if any(p >= QUARTER_FINAL_PLACES - 1 or abs(rows[t]["pts"] - cut) <= 2 for t, p in pos.items()):
            stakes += 0.35
            reasons.append((2.5, "A quarter-final place on the line"))
        if max(pos.values()) <= 1 and abs(rows[h]["pts"] - rows[a]["pts"]) <= 3:
            stakes += 0.3
            reasons.append((2.4, "First place in the group at stake"))
    return min(stakes, 1.0), reasons


def rate_game(g, ctx):
    h, a = g["home"]["abbrev"], g["away"]["abbrev"]
    both = known(h) and known(a)
    reasons = []
    if g["event"] in ROUNDS:
        stakes, quality, evenness, rivalry = ROUNDS[g["event"]]
        reasons.append((3, ROUND_REASONS[g["event"]]))
    else:
        stakes, quality, evenness, rivalry = 0.2, 0.5, 0.5, 0.0
    if g["event"] == PRELIMINARY and both and h in ctx["rows"] and a in ctx["rows"]:
        stakes, more = prelim_stakes(g, ctx)
        reasons += more
    if both:
        s = [ctx["strength"].get(h, UNKNOWN_TEAM), ctx["strength"].get(a, UNKNOWN_TEAM)]
        quality = 0.65 * sum(s) / 2 + 0.35 * min(s)
        evenness = 1 - scale(abs(s[0] - s[1]), 0, 0.6)
        name = ctx["rivalries"].get(frozenset((h, a)))
        rivalry = 1.0 if name else 0.0
        if name:
            reasons.append((2.6, name))
        if min(s) >= 0.8:
            reasons.append((1.8, "Two of the top teams"))
        if evenness >= 0.85:
            reasons.append((1.0, "Evenly matched"))
        elif evenness <= 0.3:
            reasons.append((1.0, "Lopsided on paper"))
    crowd = 1.0 if HOST in (h, a) else 0.0
    if crowd:
        reasons.append((0.9, "Canada in front of a home crowd"))
    if not both and g["event"] in ROUNDS:
        reasons.append((0.5, "Teams decided by earlier results"))

    scores = {"stakes": stakes, "quality": quality, "evenness": evenness, "rivalry": rivalry, "home_crowd": crowd}
    reasons.sort(key=lambda r: -r[0])
    score = round(sum(scores[k] * WEIGHTS[k] for k in WEIGHTS))
    return {
        "score": score, "label": label_for(score), "early": False,
        "reasons": [text for _, text in reasons[:3]] or ["No standout factors"],
        "parts": {k: [round(scores[k] * WEIGHTS[k], 1), float(WEIGHTS[k])] for k in WEIGHTS},
    }


def rate_all(games, settings):
    """Return {game id: rating} for games not yet finished."""
    groups, rows = group_tables(games)
    order, group_of = {}, {}
    for group in groups:
        for i, t in enumerate(ranked(group, rows)):
            order[t], group_of[t] = i, group
    ctx = {
        "rows": rows, "order": order, "group_of": group_of,
        "strength": strengths(settings.get("strength", {}), rows),
        "rivalries": {frozenset((r[0], r[1])): r[2] for r in settings.get("rivalries", [])},
    }
    return {g["id"]: rate_game(g, ctx) for g in games
            if g["state"] != "OFF" and g["schedule"] in ("OK", "TBD")}
