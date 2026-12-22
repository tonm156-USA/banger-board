import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import baseball_data as bd
import baseball_rating as br


def raw(i, day="2027-07-01", home="T00", away="T01", kind="R", state="Preview", detail="Scheduled", tv=(), **kw):
    def side(abbrev):
        return {"team": {"id": 1, "name": abbrev + " Club", "abbreviation": abbrev}, "score": 3}
    return {"gamePk": i, "gameType": kind, "gameDate": day + "T23:00:00Z", "officialDate": day,
            "status": {"abstractGameState": state, "detailedState": detail, "startTimeTBD": False},
            "teams": {"home": side(home), "away": side(away)}, "broadcasts": list(tv), **kw}


def game(i, starters=None, **kw):
    return {**bd.clean_game(raw(i, **kw), 2027), "starters": starters or {}}


def season(gp=80, **pct):
    """Two leagues of 15 teams in divisions of 5, T00 strongest."""
    teams = {}
    for i in range(30):
        name = f"T{i:02}"
        p = pct.get(name, 0.62 - 0.016 * (i % 15))
        teams[name] = {"gp": gp, "wins": round(p * gp), "losses": gp - round(p * gp), "pct": p, "rd": (p - .5) * 10,
                       "rs": 4.5, "l10": .5, "division": 1 + i // 5, "league": 1 + i // 15}
    return {"teams": teams, "pitchers": {"1": [100, 2.5, 0.95], "2": [100, 5.6, 1.6]}}


EMPTY = {"teams": {}, "pitchers": {}}
ACE, WEAK = {"id": 1, "name": "Ace"}, {"id": 2, "name": "Weak"}


def rate(g, now=None, last=EMPTY, rivalries=(), today=date(2027, 6, 30)):
    ends = [game(900, day="2027-03-25"), game(901, day="2027-09-26")]
    return br.rate_all([g, *ends], now or season(), last, rivalries, today)[g["id"]]


class Ratings(unittest.TestCase):
    def test_weights(self):
        self.assertEqual(sum(br.WEIGHTS.values()), 100)
        self.assertAlmostEqual(sum(p[1] for p in rate(game(1))["parts"].values()), 100, delta=0.3)

    def test_strong_teams_beat_weak_teams(self):
        self.assertGreater(rate(game(1))["score"], rate(game(1, home="T13", away="T14"))["score"])

    def test_pitching(self):
        aces = rate(game(1, {"home": ACE, "away": ACE}))
        unknown = rate(game(1))
        weak = rate(game(1, {"home": WEAK, "away": WEAK}))
        points = [r["parts"]["pitching"][0] for r in (aces, unknown, weak)]
        self.assertEqual(points, sorted(points, reverse=True))
        self.assertIn("Strong pitching matchup: Ace and Ace", aces["reasons"])
        one = rate(game(1, {"home": ACE}, home="T20", away="T07"))
        self.assertIn("Top pitcher: Ace", one["reasons"])

    def test_few_innings_prove_little(self):
        self.assertLess(br.pitcher_score(9, {"9": [5, 0.0, 0.5]}, {}), br.pitcher_score(1, season()["pitchers"], {}))

    def test_rivalry(self):
        self.assertEqual(rate(game(1), rivalries=[["T01", "T00", "Feud"]])["parts"]["rivalry"][0], 13)
        self.assertEqual(rate(game(1))["parts"]["rivalry"][0], 5.2)
        self.assertEqual(rate(game(1, away="T20"))["parts"]["rivalry"][0], 0)

    def test_stakes(self):
        self.assertGreater(rate(game(1, day="2027-09-20"))["parts"]["stakes"][1],
                           rate(game(1, day="2027-04-01"))["parts"]["stakes"][1])
        self.assertIn("Division race", rate(game(1))["reasons"])
        self.assertIn("Playoff game", rate(game(1, kind="D", day="2027-10-05"))["reasons"])

    def test_last_season_counts_until_games_are_played(self):
        fresh = br.prepare_teams(season(gp=0)["teams"], season()["teams"])
        self.assertAlmostEqual(fresh["T00"]["pct"], .5 + br.CARRY_OVER * .12)
        later = br.prepare_teams(season(gp=80, T00=.4)["teams"], season()["teams"])
        self.assertAlmostEqual(later["T00"]["pct"], .4)

    def test_nothing_known(self):
        self.assertTrue(0 <= rate(game(1), EMPTY)["score"] <= 100)

    def test_only_upcoming_real_games(self):
        games = [game(1, kind="S"), game(2, state="Final"), game(3, detail="Postponed", state="Final"), game(4)]
        self.assertEqual(list(br.rate_all(games, season(), EMPTY, [], date(2027, 5, 1))), [4])


class Cleaning(unittest.TestCase):
    def test_tv(self):
        def b(name, national, side, kind="TV", language="en"):
            return dict(name=name, isNational=national, homeAway=side, type=kind, language=language)
        tv = bd.clean_tv([b("FOX", True, "home"), b("FOX", True, "away"), b("Padres.TV Presented by X", False, "away"),
                          b("Sportsnet", False, "home"), b("KNBR", False, "home", "AM"), b("Uno", False, "home", language="es")])
        self.assertEqual([(t["network"], t["market"], t["country"]) for t in tv],
                         [("FOX", "N", "US"), ("Padres.TV", "A", "US"), ("Sportsnet", "H", "CA")])

    def test_us_sportsnets_are_not_canadian(self):
        tv = bd.clean_tv([dict(name=n, isNational=False, homeAway="home", type="TV", language="en")
                          for n in ("SportsNet LA", "SportsNet Pittsburgh", "Sportsnet ONE", "SN1")])
        self.assertEqual([t["country"] for t in tv], ["US", "US", "CA", "CA"])

    def test_rescheduled_game_kept_once(self):
        old = raw(1, day="2027-05-01", state="Final", detail="Postponed")
        new = raw(1, day="2027-06-01", doubleHeader="Y", gameNumber=2)
        for order in ([old, new], [new, old]):
            games = bd.clean_schedule({"dates": [{"games": [g]} for g in order]}, 2027)
            self.assertEqual([(g["date"], g["schedule"], g["event"]) for g in games],
                             [("2027-06-01", "OK", "Doubleheader, game 2")])

    def test_pitchers(self):
        def s(i, ip, era):
            return {"player": {"id": i}, "stat": {"inningsPitched": ip, "era": era, "whip": "1.00"}}
        self.assertEqual(bd.clean_pitchers({"stats": [{"splits": [s(1, "10.1", "3.00"), s(2, "0.0", "-.--")]}]}),
                         {"1": [10.33, 3.0, 1.0]})


class Seasons(unittest.TestCase):
    def build(self, today, next_year_ready=True):
        def feed(path):
            if path.startswith("seasons"):
                return {"seasons": [{"postSeasonEndDate": "2026-10-28"}]}
            if path.startswith("schedule"):
                year = 2027 if "season=2027" in path else 2026
                return {"dates": [{"games": [raw(1, day=f"{year}-05-01")]}] if year == 2026 or next_year_ready else []}
            return {}
        with tempfile.TemporaryDirectory() as tmp:
            store = bd.BaseballStore(Path(tmp) / "data", feed, lambda: today)
            store.update()
            self.assertIsNone(store.error)
            return store.payload()

    def test_season_choice(self):
        self.assertEqual(self.build(date(2026, 8, 1))["season"], 2026)
        self.assertEqual(self.build(date(2026, 12, 19))["season"], 2027)
        self.assertEqual(self.build(date(2026, 12, 19), next_year_ready=False)["season"], 2026)

    def test_says_what_ratings_are_based_on(self):
        self.assertEqual(self.build(date(2026, 12, 19))["basis"], "2026 results")


if __name__ == "__main__":
    unittest.main()
