import sys
import tempfile
import unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import wjc_data as wd
import wjc_rating as wr

US_TV = {"network": "NHLN", "skip_rounds": ["Relegation Round"], "skip_games": [["2026-12-31", "SVK", "FIN"]]}
SETTINGS = {"strength": {"CAN": 1.0, "USA": 1.0, "SWE": 0.9, "FIN": 0.85, "NOR": 0.3, "LAT": 0.4},
            "rivalries": [["CAN", "USA", "Canada v USA"]], "us_tv": US_TV}


def item(i, away="NOR", home="CZE", status="Pre-Game", score=(None, None), shown="", title="Preliminary Round",
         date="2026-12-26", when="2026-12-26T18:00:00", venue="Rogers Place", stations=("TSN1", "RDS", "TSN")):
    side = lambda abbrev, s: {"shortName": abbrev, "name": abbrev + " land", "score": s}
    return {"eventId": i, "date": date, "isDeleted": False, "event": {
        "status": status, "statusId": 4 if status == "Final" else 1 if status == "Pre-Game" else 2,
        "formattedTime": shown or status, "venue": venue, "dateGMT": when, "noTimeSet": False, "title": title,
        "top": side(away, score[0]), "bottom": side(home, score[1]),
        "broadcastStations": [{"callLetters": c} for c in stations]}}


def game(i, **kw):
    return wd.clean_game(item(i, **kw), US_TV)


def final(i, away, home, a, h, shown="Final", venue="Rogers Place"):
    return game(i, away=away, home=home, status="Final", score=(a, h), shown=shown, venue=venue)


def group(teams, venue):
    """Every pair once, all still to be played."""
    out, n, base = [], len(teams), 1000 if venue == "Rogers Place" else 2000
    for x in range(n):
        for y in range(x + 1, n):
            out.append(game(base + 10 * x + y, away=teams[x], home=teams[y], venue=venue))
    return out


class Feed(unittest.TestCase):
    def test_game(self):
        g = final(1, "NOR", "CZE", 3, 8)
        self.assertEqual((g["state"], g["ending"], g["type"]), ("OFF", None, 2))
        self.assertEqual((g["away"]["abbrev"], g["away"]["score"], g["home"]["score"]), ("NOR", 3, 8))
        self.assertEqual(g["start"], "2026-12-26T18:00:00Z")
        self.assertTrue(g["home"]["logo"].startswith("https://a.espncdn.com/") and "/cze.png" in g["home"]["logo"])
        self.assertEqual(game(9, away="XYZ")["away"]["logo"], "")   # no known flag: the code is shown
        # NHL Network for the US; the numbered TSN channel replaces plain "TSN".
        self.assertEqual([(t["network"], t["country"]) for t in g["tv"]], [("NHLN", "US"), ("TSN1", "CA"), ("RDS", "CA")])

    def test_states_and_endings(self):
        self.assertEqual(final(1, "A", "B", 2, 3, shown="Final (OT)")["ending"], "OT")
        self.assertEqual(final(1, "A", "B", 2, 3, shown="Final (SO)")["ending"], "SO")
        live = game(2, status="In-Progress", score=(1, 0))
        self.assertEqual((live["state"], live["away"]["score"]), ("LIVE", 1))
        self.assertEqual(game(3, status="Postponed")["schedule"], "PPD")
        upcoming = game(4, score=(0, 0))
        self.assertEqual((upcoming["state"], upcoming["home"]["score"]), ("FUT", None))

    def test_us_tv_skips(self):
        nets = lambda g: [t["network"] for t in g["tv"]]
        self.assertNotIn("NHLN", nets(game(1, away="SVK", home="FIN", date="2026-12-31", stations=("TSN",))))
        self.assertNotIn("NHLN", nets(game(2, away="TBD", home="TBD", title="Relegation Round")))
        self.assertIn("NHLN", nets(game(3, away="SVK", home="FIN", date="2026-12-30")))
        self.assertEqual(nets(game(4, stations=("RDSInfo", "TSN"))), ["NHLN", "RDSI", "TSN"])

    def test_playoff_placeholders(self):
        g = game(5, away="TBD", home="TBD", title="Gold Medal Game", date="2027-01-05")
        self.assertEqual((g["type"], g["home"]["name"], g["home"]["logo"]), (3, "To be decided", ""))
        self.assertEqual(wd.tournament_year([g]), 2027)


class Standings(unittest.TestCase):
    def setUp(self):
        self.games = group(["CAN", "LAT", "NOR", "SUI", "CZE"], "Rogers Place") + group(["USA", "SWE", "FIN", "GER", "SVK"], "Marchant Crane Centrium")

    def test_groups_and_points(self):
        games = self.games + [final(91, "NOR", "CZE", 3, 8), final(92, "SUI", "CAN", 2, 3, shown="Final (OT)")]
        groups, rows = wr.group_tables(games)
        self.assertEqual(sorted(map(sorted, groups)), [["CAN", "CZE", "LAT", "NOR", "SUI"], ["FIN", "GER", "SVK", "SWE", "USA"]])
        self.assertEqual((rows["CZE"]["pts"], rows["CAN"]["pts"], rows["SUI"]["pts"], rows["NOR"]["pts"]), (3, 2, 1, 0))
        self.assertEqual((rows["CAN"]["otw"], rows["SUI"]["otl"]), (1, 1))

        tables = wd.standings(games)
        self.assertEqual([t["name"] for t in tables], ["Edmonton group", "Red Deer group"])
        edmonton = tables[0]["rows"]
        self.assertEqual([r["abbrev"] for r in edmonton], ["CZE", "CAN", "SUI", "LAT", "NOR"])  # LAT unplayed, NOR lost
        self.assertEqual([r["cut"] for r in edmonton], [False, False, False, True, False])
        self.assertEqual(edmonton[0]["cells"], [1, 1, 0, 0, 0, 8, 3, 3])
        self.assertTrue(tables[-1]["legend"])


class Ratings(unittest.TestCase):
    def test_weights(self):
        self.assertEqual(sum(wr.WEIGHTS.values()), 100)

    def rate(self, games):
        return wr.rate_all(games, SETTINGS)

    def test_rounds_rank_in_order(self):
        rounds = ["Gold Medal Game", "Semi-Final Round", "Quarter-Final Round", "Relegation Round"]
        games = [game(i, away="TBD", home="TBD", title=r) for i, r in enumerate(rounds)]
        r = self.rate(games)
        scores = [r[i]["score"] for i in range(len(rounds))]
        self.assertEqual(scores, sorted(scores, reverse=True))
        self.assertEqual(r[0]["label"], "Great")
        self.assertEqual(r[3]["label"], "Average")
        self.assertEqual(r[0]["reasons"][0], "Gold medal game")

    def test_matchups(self):
        games = [game(1, away="USA", home="CAN"), game(2, away="NOR", home="LAT"), final(3, "SWE", "FIN", 1, 2)]
        r = self.rate(games)
        self.assertGreater(r[1]["score"], r[2]["score"])
        self.assertIn("Canada v USA", r[1]["reasons"])
        self.assertEqual(r[1]["label"], "Great")
        self.assertNotIn(3, r)   # finished games aren't rated
        self.assertEqual(set(r[1]["parts"]), set(wr.WEIGHTS))

    def test_results_move_strength(self):
        rows = {"NOR": {"gp": 4, "pts": 12, "gf": 20, "ga": 4}, "CAN": {"gp": 4, "pts": 0, "gf": 2, "ga": 20}}
        s = wr.strengths(SETTINGS["strength"], rows)
        self.assertGreater(s["NOR"], 0.3)
        self.assertLess(s["CAN"], 1.0)

    def test_quarter_final_race(self):
        teams = ["CAN", "LAT", "NOR", "SUI", "CZE"]
        games = group(teams, "Rogers Place")
        done = [final(100 + i, a, h, 1, 2) for i, (a, h) in enumerate(
            [("LAT", "CAN"), ("NOR", "CAN"), ("SUI", "CZE"), ("NOR", "CZE"), ("LAT", "SUI"), ("NOR", "SUI")])]
        last = game(200, away="NOR", home="LAT")
        r = self.rate(games + done + [last])[200]
        self.assertIn("A quarter-final place on the line", r["reasons"])


class Store(unittest.TestCase):
    def test_refresh_and_empty_feed(self):
        feed = {"2026-12-26": [item(1, status="Final", score=(3, 8))], "2027-01-05": [item(2, away="TBD", home="TBD", title="Gold Medal Game", date="2027-01-05")]}
        store = wd.WJCStore(tempfile.mkdtemp(), get=lambda path: feed)
        store.update()
        p = store.payload()
        self.assertTrue(p["status"]["ready"])
        self.assertEqual((p["season"], len(p["games"])), (2027, 2))
        self.assertEqual([t["abbrev"] for t in p["teams"]], ["CZE", "NOR"])
        self.assertEqual(p["tables"]["leaders"], [])
        self.assertEqual(p["games"][1]["rating"]["label"], "Great")
        # Between tournaments the feed may be empty: keep showing the last one.
        feed.clear()
        store.saved["fetched"] = 0
        store.update()
        self.assertEqual(len(store.payload()["games"]), 2)
        self.assertIsNone(store.error)


class Website(unittest.TestCase):
    def test_feed_down_still_builds_the_rest(self):
        import json
        import build_site

        def down(path):
            raise OSError("down")
        tmp = Path(tempfile.mkdtemp())
        working = wd.WJCStore(tmp / "other", get=lambda path: {"2026-12-26": [item(1)]})
        build_site.build({"other": working, "wjc": wd.WJCStore(tmp / "wjc", get=down)}, tmp / "site")
        status = json.loads((tmp / "site/data/wjc-status.json").read_text("utf-8"))
        self.assertFalse(status["ready"])
        self.assertIn("TSN", status["error"])
        self.assertEqual(len(json.loads((tmp / "site/data/other.json").read_text("utf-8"))["games"]), 1)
        # Any other sport still stops the build, leaving the live website alone.
        with self.assertRaises(SystemExit):
            build_site.build({"hockey": wd.WJCStore(tmp / "h", get=down)}, tmp / "site2")


if __name__ == "__main__":
    unittest.main()
