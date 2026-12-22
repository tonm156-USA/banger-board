import sys
import unittest
from datetime import date
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import rating


def team(pts=0.55, gd=0.0, gf=3.0, l10=0.55, gp=40, div="A", conf="E", wildcard=0):
    return dict(gp=gp, pts_pct=pts, gd=gd, gf=gf, l10=l10, division=div, conference=conf, wildcard=wildcard)


def game(i, home="AAA", away="BBB", day="2027-01-10", **kw):
    return {"id": i, "season": 2, "type": 2, "date": day, "start": day + "T23:00:00Z", "neutral": False,
            "state": "FUT", "schedule": "OK", "home": {"abbrev": home}, "away": {"abbrev": away}, **kw}


def rate(standings, g=None, others=(), history=(), pims=None, rivalries=(), today=date(2027, 1, 9)):
    g = g or game(1)
    ends = [game(90, "X", "Y", "2026-10-01"), game(91, "X", "Y", "2027-04-10")]
    return rating.rate_all([g, *others, *ends], standings, list(history), pims or {}, rivalries, today)[g["id"]]


class Factors(unittest.TestCase):
    def part(self, r, name):
        return r["parts"][name][0]

    def test_weights_total_100(self):
        self.assertEqual(sum(rating.WEIGHTS.values()), 100)
        r = rate({"AAA": team(), "BBB": team()})
        self.assertAlmostEqual(sum(p[1] for p in r["parts"].values()), 100, delta=0.3)

    def test_strong_teams_beat_weak_teams(self):
        strong = rate({"AAA": team(.68, .8), "BBB": team(.68, .8)})
        weak = rate({"AAA": team(.42, -.8), "BBB": team(.42, -.8)})
        self.assertGreater(self.part(strong, "quality"), self.part(weak, "quality"))
        self.assertGreater(strong["score"], weak["score"])

    def test_evenness(self):
        even = rate({"AAA": team(), "BBB": team()})
        lopsided = rate({"AAA": team(.7, .8), "BBB": team(.4, -.8)})
        self.assertGreater(self.part(even, "evenness"), self.part(lopsided, "evenness"))
        self.assertIn("Lopsided on paper", lopsided["reasons"])

    def test_scoring_and_form(self):
        hot = rate({"AAA": team(gf=3.8, l10=.8), "BBB": team(gf=3.8, l10=.8)})
        self.assertAlmostEqual(self.part(hot, "scoring_form"), 15)
        self.assertIn("High-scoring teams", hot["reasons"])

    def test_stakes_grow_and_reward_the_bubble(self):
        s = {"AAA": team(wildcard=2), "BBB": team(wildcard=3)}
        self.assertGreater(self.part(rate(s, game(1, day="2027-04-01")), "stakes"),
                           self.part(rate(s, game(1, day="2026-10-05")), "stakes"))
        self.assertIn("Both teams near the playoff cutoff", rate(s)["reasons"])

    def test_rivalry(self):
        s = {"AAA": team(), "BBB": team(div="B"), "CCC": team()}
        self.assertEqual(self.part(rate(s), "rivalry"), 0)
        self.assertEqual(self.part(rate(s, rivalries=[["BBB", "AAA", "Big one"]]), "rivalry"), 10)
        self.assertEqual(self.part(rate(s, game(1, "AAA", "CCC")), "rivalry"), 5)

    def test_bad_blood(self):
        old = [{"id": i, "season": 2, "date": f"2026-11-0{i}", "home": h, "away": a}
               for i, h, a in [(5, "AAA", "BBB"), (6, "BBB", "AAA"), (7, "X", "Y"), (8, "X", "Y")]]
        s = {"AAA": team(), "BBB": team()}
        rough = rate(s, history=old, pims={"5": 50, "6": 40, "7": 10, "8": 10})
        calm = rate(s, history=old, pims={"5": 4, "6": 4, "7": 30, "8": 30})
        none = rate(s)
        self.assertIn("Averaged 45 penalty minutes in last 2 meetings", rough["reasons"])
        self.assertGreater(self.part(rough, "bad_blood"), self.part(none, "bad_blood"))
        self.assertEqual(self.part(calm, "bad_blood"), 0)
        self.assertEqual(self.part(none, "bad_blood"), 2)

    def test_recent_meetings_count_more(self):
        new_rough = rating.bad_blood([("2", 2, 40), ("1", 1, 10)], 2, 20)[0]
        old_rough = rating.bad_blood([("2", 2, 10), ("1", 1, 40)], 2, 20)[0]
        self.assertGreater(new_rough, old_rough)

    def test_early_season_is_blended(self):
        t = rating.prepare_teams({"AAA": team(pts=1.0, gp=1), "BBB": team(pts=.5, gp=20)})
        self.assertAlmostEqual(t["AAA"]["pts_pct"], .1 * 1.0 + .9 * .75)
        self.assertEqual(t["BBB"]["pts_pct"], .5)

    def test_no_standings_and_unknown_team(self):
        self.assertTrue(0 <= rate({})["score"] <= 100)

    def test_labels(self):
        self.assertEqual([rating.label_for(n) for n in
                          (rating.GREAT, rating.GREAT - 1, rating.GOOD, rating.GOOD - 1)],
                         ["Great", "Good", "Good", "Average"])

    def test_early_estimate_flag(self):
        self.assertFalse(rate({}, game(1, day="2027-01-30"))["early"])
        self.assertTrue(rate({}, game(1, day="2027-01-31"))["early"])

    def test_only_upcoming_real_games_are_rated(self):
        gs = [game(1, type=1), game(2, state="OFF"), game(3, schedule="PPD"), game(4)]
        self.assertEqual(list(rating.rate_all(gs, {}, [], {}, [], date(2027, 1, 1))), [4])


class HomeAndHome(unittest.TestCase):
    def find(self, *games):
        return rating.find_home_and_homes(games)

    def test_pair(self):
        a, b = game(1), game(2, "BBB", "AAA", "2027-01-11")
        self.assertEqual(self.find(a, b), {1: 1, 2: 2})
        s = {"AAA": team(), "BBB": team()}
        self.assertGreater(rate(s, b, [a])["parts"]["home_and_home"][0],
                           rate(s, a, [b])["parts"]["home_and_home"][0])

    def test_gap_limit(self):
        self.assertTrue(self.find(game(1), game(2, "BBB", "AAA", "2027-01-14")))
        self.assertFalse(self.find(game(1), game(2, "BBB", "AAA", "2027-01-19")))

    def test_things_that_are_not_a_home_and_home(self):
        back = game(2, "BBB", "AAA", "2027-01-12")
        self.assertFalse(self.find(game(1), game(2, day="2027-01-12")))
        self.assertFalse(self.find(game(1), game(3, "AAA", "CCC", "2027-01-11"), back))
        self.assertFalse(self.find(game(1, neutral=True), back))
        self.assertFalse(self.find(game(1, schedule="PPD"), back))


if __name__ == "__main__":
    unittest.main()
