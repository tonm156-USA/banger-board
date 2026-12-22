import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import football_data as fd
import football_rating as fr


def event(i, when="2026-12-27T18:00Z", home="T00", away="T01", status="STATUS_SCHEDULED", nets=("CBS",), score=("0", "0"), note=None):
    done = status == "STATUS_FINAL"
    side = lambda where, a, s: {"homeAway": where, "score": s, "team": {"abbreviation": a, "displayName": a + " Club", "logo": "https://x/nfl/500/a.png"}}
    return {"id": str(i), "date": when, "status": {"type": {"name": status, "completed": done, "state": "post" if done else "pre"}},
            "competitions": [{"competitors": [side("home", home, score[0]), side("away", away, score[1])],
                              "broadcasts": [{"names": list(nets)}], "notes": [{"headline": note}] if note else []}]}


def game(i, kind=2, spread=None, **kw):
    return {**fd.clean_game(event(i, **kw), kind, 2026), "spread": spread}


def table(gp=15, **pct):
    """Two conferences of 16 in divisions of 4, T00 strongest."""
    teams = {}
    for i in range(32):
        p = pct.get(f"T{i:02}", 0.85 - 0.045 * (i % 16))
        teams[f"T{i:02}"] = {"gp": gp, "pct": p, "pd": (p - 0.5) * 20, "pf": 22 + (p - 0.5) * 10, "record": "",
                             "out": p < 0.3, "division": f"D{i // 4}", "conference": f"C{i // 16}"}
    return teams


def rate(g, now=None, last=None, rivalries=(), today=date(2026, 12, 21), others=()):
    ends = [game(900, when="2026-09-10T00:20Z", home="X", away="Y"), game(901, when="2027-01-10T18:00Z", home="X", away="Y")]
    return fr.rate_all([g, *others, *ends], table() if now is None else now, last or {}, rivalries, today)[g["id"]]


class Ratings(unittest.TestCase):
    def test_weights(self):
        self.assertEqual(sum(fr.WEIGHTS.values()), 100)
        self.assertAlmostEqual(sum(p[1] for p in rate(game(1))["parts"].values()), 100, delta=0.3)

    def test_good_teams_beat_bad_and_eliminated_teams_lose_stakes(self):
        top, bottom = rate(game(1)), rate(game(1, home="T14", away="T15"))
        self.assertGreater(top["score"], bottom["score"])
        self.assertLess(bottom["parts"]["stakes"][0], top["parts"]["stakes"][0])
        self.assertIn("Both teams out of the playoffs", bottom["reasons"])

    def test_betting_line_decides_evenness(self):
        close, wide = rate(game(1, spread=-1.0, home="T00", away="T15")), rate(game(1, spread=-13.5))
        self.assertGreater(close["parts"]["evenness"][0], wide["parts"]["evenness"][0])
        self.assertIn("Expected to be close", close["reasons"])

    def test_division_and_rivalry(self):
        self.assertIn("Division title race", rate(game(1))["reasons"])
        self.assertEqual(rate(game(1), rivalries=[["T01", "T00", "Feud"]])["parts"]["rivalry"][0], 15)
        self.assertEqual(rate(game(1, away="T20"))["parts"]["rivalry"][0], 0)

    def test_playoffs(self):
        r = rate(game(1, kind=3, when="2027-02-14T23:30Z", note="Super Bowl LXI"))
        self.assertEqual(r["reasons"][0], "Super Bowl LXI")
        self.assertEqual(r["parts"]["stakes"][0], 25)

    def test_unknown_teams_not_rated(self):
        g = game(1, kind=3, home="TBD", away="TBD")
        self.assertNotIn(1, fr.rate_all([g], table(), {}, [], date(2027, 1, 1)))

    def test_last_season_until_games_are_played(self):
        fresh = fr.prepare_teams(table(gp=0), table())
        self.assertAlmostEqual(fresh["T00"]["pct"], 0.5 + fr.CARRY_OVER * 0.35)
        self.assertFalse(fresh["T15"]["out"])

    def test_form(self):
        wins = [game(10 + i, when=f"2026-11-0{i + 1}T18:00Z", status="STATUS_FINAL", score=("30", "10")) for i in range(5)]
        self.assertEqual(fr.recent_form(wins), {"T00": 1.0, "T01": 0.0})

    def test_nothing_known(self):
        self.assertTrue(0 <= rate(game(1), now={})["score"] <= 100)


class Cleaning(unittest.TestCase):
    def test_regional_games(self):
        games = fd.merge_weeks([(2, {"events": [
            event(1, nets=("CBS",)), event(2, home="T02", away="T03", nets=("CBS",)),
            event(3, home="T04", away="T05", nets=("Fox",)),
            event(4, when="2026-12-28T01:20Z", home="T06", away="T07", nets=("NBC", "Peacock"))]})], 2026)
        self.assertEqual([[(b["network"], b["market"]) for b in g["tv"]] for g in games],
                         [[("CBS", "R")], [("CBS", "R")], [("FOX", "N")], [("NBC", "N"), ("Peacock", "N")]])

    def test_pro_bowl_not_rated(self):
        self.assertEqual(fd.clean_game(event(1, home="AFC", away="NFC"), 3, 2026)["type"], 1)

    def test_standings(self):
        stat = lambda n, v, d=None: {"name": n, "value": v, "displayValue": d}
        raw = {"children": [{"name": "AFC", "children": [{"name": "AFC East", "standings": {"entries": [
            {"team": {"abbreviation": "BUF"}, "stats": [stat("wins", 12), stat("losses", 2), stat("ties", 1),
             stat("pointDifferential", 115), stat("pointsFor", 424), stat("clincher", None, "e")]}]}}]}]}
        t = fd.clean_standings(raw)["BUF"]
        self.assertEqual((t["gp"], t["record"], t["out"], t["division"]), (15, "12-2-1", True, "AFC East"))
        self.assertAlmostEqual(t["pct"], 12.5 / 15)


class Store(unittest.TestCase):
    def test_fetch_and_previous_season(self):
        asked = []

        def feed(path):
            asked.append(path)
            if "standings" in path:
                return {"children": []}
            if "week=" not in path:
                return {"leagues": [{"season": {"year": 2026}}]}
            return {"events": [event(1)]} if "seasontype=2&week=16" in path else {"events": []}
        with tempfile.TemporaryDirectory() as tmp:
            store = fd.FootballStore(Path(tmp), feed)
            store.update()
            self.assertIsNone(store.error)
            self.assertEqual(len(store.payload()["games"]), 1)
        self.assertEqual(sum("week=" in p for p in asked), 27)
        self.assertTrue(any(p.endswith("season=2025") for p in asked))


if __name__ == "__main__":
    unittest.main()
