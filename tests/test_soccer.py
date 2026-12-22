import json
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import build_site
import soccer_data
import soccer_rating as sr


def event(i, day="2027-02-01", home="AAA", away="BBB", status="STATUS_SCHEDULED", score=("0", "0"), cards=()):
    def side(where, a, s):
        return {"homeAway": where, "score": s, "team": {"abbreviation": a, "displayName": a + " FC",
                "logo": "https://x/soccer/500/1.png"}}
    done = status == "STATUS_FULL_TIME"
    return {"id": str(i), "date": day + "T15:00Z",
            "status": {"type": {"name": status, "completed": done, "state": "post" if done else "pre"}},
            "competitions": [{"competitors": [side("home", home, score[0]), side("away", away, score[1])],
                              "broadcasts": [{"names": ["NBC", "Peacock"]}, {"names": ["NBC"]}],
                              "details": [{"yellowCard": c == "Y", "redCard": c == "R"} for c in cards]}]}


def match(i, **kw):
    return soccer_data.clean_match(event(i, **kw), 2026)


def table(**points):
    """20 teams, spaced 2 points apart unless given."""
    names = [chr(65 + i) * 3 for i in range(20)]
    pts = {n: points.get(n, 50 - 2 * i) for i, n in enumerate(names)}
    order = sorted(names, key=lambda n: -pts[n])
    return {n: {"gp": 20, "points": pts[n], "gd": pts[n] - 31, "gf": 28, "rank": i + 1, "europe": i < 5}
            for i, n in enumerate(order)}


def rate(g, t=None, others=(), previous=(), rivalries=(), today=date(2027, 1, 31)):
    ends = [match(900, day="2026-08-15", home="X", away="Y"), match(901, day="2027-05-23", home="X", away="Y")]
    return sr.rate_all([g, *others, *ends], table() if t is None else t, list(previous), rivalries, today)[g["id"]]


class Ratings(unittest.TestCase):
    def test_weights(self):
        self.assertEqual(sum(sr.WEIGHTS.values()), 100)
        self.assertAlmostEqual(sum(p[1] for p in rate(match(1))["parts"].values()), 100, delta=0.3)

    def test_top_match_beats_mid_table(self):
        self.assertGreater(rate(match(1))["score"], rate(match(1, home="KKK", away="LLL"))["score"])
        self.assertIn("Title race", rate(match(1))["reasons"])

    def test_relegation_battle_has_stakes(self):
        low, mid = rate(match(1, home="QQQ", away="RRR")), rate(match(1, home="KKK", away="LLL"))
        self.assertIn("Relegation battle", low["reasons"])
        self.assertGreater(low["parts"]["stakes"][0], mid["parts"]["stakes"][0])

    def test_cup_winner_does_not_move_the_european_line(self):
        normal, cup = table(), table()
        cup["JJJ"]["europe"] = True  # 10th place
        self.assertEqual(sr.race_lines(cup), sr.race_lines(normal))

    def test_stakes_grow(self):
        self.assertGreater(rate(match(1, day="2027-05-01"))["parts"]["stakes"][1],
                           rate(match(1, day="2026-09-01"))["parts"]["stakes"][1])

    def test_rivalry(self):
        r = rate(match(1), rivalries=[["BBB", "AAA", "Derby"]])
        self.assertEqual(r["parts"]["rivalry"][0], 12)
        self.assertIn("Derby", r["reasons"])

    def test_bad_blood_counts_reds_more(self):
        def old(cards, day):
            return sr.brief(match(hash((cards, day)), day=day, status="STATUS_FULL_TIME", cards=cards))
        calm = [sr.brief(match(50 + i, home="X", away="Y", status="STATUS_FULL_TIME", cards="YY")) for i in range(9)]
        red = rate(match(1), previous=calm + [old("YYRR", "2026-02-01")])
        yellow = rate(match(1), previous=calm + [old("YYYY", "2026-02-01")])
        self.assertGreater(red["parts"]["bad_blood"][0], yellow["parts"]["bad_blood"][0])
        self.assertIn("4 cards in last meeting", red["reasons"])

    def test_form(self):
        wins = [match(10 + i, day=f"2027-01-0{i + 1}", status="STATUS_FULL_TIME", score=("2", "0")) for i in range(3)]
        self.assertEqual(sr.recent_form(wins), {"AAA": 1.0, "BBB": 0.0})

    def test_empty_table_and_unknown_teams(self):
        self.assertTrue(0 <= rate(match(1), t={})["score"] <= 100)
        fresh = {n: {**r, "gp": 0} for n, r in table().items()}
        self.assertTrue(0 <= rate(match(1), t=fresh)["score"] <= 100)

    def test_only_upcoming_matches_rated(self):
        games = [match(1), match(2, status="STATUS_FULL_TIME"), match(3, status="STATUS_POSTPONED")]
        self.assertEqual(list(sr.rate_all(games, table(), [], [], date(2027, 1, 1))), [1])


class Cleaning(unittest.TestCase):
    def test_match(self):
        g = match(1, status="STATUS_FULL_TIME", score=("2", "1"), cards="YYR")
        self.assertEqual((g["home"]["score"], g["away"]["score"], g["cards"], g["state"]), (2, 1, [2, 1], "OFF"))
        self.assertEqual([b["network"] for b in g["tv"]], ["NBC", "Peacock"])
        self.assertIsNone(match(1)["home"]["score"])
        self.assertEqual(match(1, status="STATUS_POSTPONED")["schedule"], "PPD")

    def test_months_and_ordinals(self):
        self.assertEqual((soccer_data.months(2026)[0], soccer_data.months(2026)[-1]), ("202608", "202705"))
        self.assertEqual([soccer_data.ordinal(n) for n in (1, 2, 3, 11, 12, 20)],
                         ["1st", "2nd", "3rd", "11th", "12th", "20th"])


class Leagues(unittest.TestCase):
    def test_rivalries_exist_for_every_league(self):
        lists = json.loads((soccer_data.ROOT / "soccer_rivalries.json").read_text("utf-8"))
        self.assertEqual(set(lists), set(soccer_data.LEAGUES.values()))

    def test_each_league_asks_for_its_own_data(self):
        asked = []

        def feed(path):
            asked.append(path)
            raise OSError("stop here")
        with tempfile.TemporaryDirectory() as tmp:
            soccer_data.SoccerStore(tmp, feed, "esp.1").update()
        self.assertEqual(asked, ["site/v2/sports/soccer/esp.1/scoreboard"])


class Website(unittest.TestCase):
    def feed(self, path):
        if self.down:
            raise OSError("offline")
        if "standings" in path:
            return {"children": []}
        if "dates=" not in path:
            return {"leagues": [{"season": {"year": 2026}}]}
        if "202608" in path:
            return {"events": [event(1, "2026-08-15", status="STATUS_FULL_TIME", cards="Y")]}
        return {"events": [event(2)]} if "202702" in path else {"events": []}

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp, self.down = Path(tmp.name), False

    def store(self):
        return soccer_data.SoccerStore(self.tmp / "data", self.feed)

    def test_build(self):
        build_site.build({"soccer": self.store()}, self.tmp / "site", "https://me.example/app")
        site = self.tmp / "site"
        self.assertEqual(len(json.loads((site / "data/soccer.json").read_text("utf-8"))["games"]), 2)
        self.assertIn("data-hosted", (site / "index.html").read_text("utf-8"))
        self.assertEqual(json.loads((site / "phone.json").read_text())["url"], "https://me.example/app/")

    def test_feed_down(self):
        self.down = True
        with self.assertRaises(SystemExit):  # nothing saved: leave the live website alone
            build_site.build({"soccer": self.store()}, self.tmp / "site")
        self.assertFalse((self.tmp / "site").exists())
        self.down = False
        self.store().update()
        self.down = True
        again = self.store()
        again.saved["fetched"] = 0
        build_site.build({"soccer": again}, self.tmp / "site")  # saved copy is used
        self.assertIn("ESPN", json.loads((self.tmp / "site/data/soccer-status.json").read_text())["error"])

    def test_long_address_has_no_code(self):
        self.assertIsNone(build_site.phone_file("https://" + "x" * 60)["code"])


if __name__ == "__main__":
    unittest.main()
