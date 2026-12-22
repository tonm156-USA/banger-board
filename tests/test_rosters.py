import sys
import tempfile
import time
import unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import rosters
from store import BaseStore


def name(first, last):
    return {"firstName": {"default": first}, "lastName": {"default": last}}


class Rosters(unittest.TestCase):
    def test_hockey(self):
        raw = {"skaters": [
            {**name("A", "Low"), "positionCode": "D", "gamesPlayed": 30, "goals": 1, "assists": 4, "points": 5, "plusMinus": -2,
             "penaltyMinutes": 8, "shots": 20, "avgTimeOnIcePerGame": 1259.6},
            {**name("B", "High"), "positionCode": "C", "gamesPlayed": 30, "goals": 20, "assists": 20, "points": 40, "plusMinus": 9,
             "penaltyMinutes": 2, "shots": 99, "avgTimeOnIcePerGame": 1200}],
            "goalies": [{**name("G", "Keeper"), "gamesPlayed": 20, "wins": 12, "losses": 6, "overtimeLosses": 2,
                         "goalsAgainstAverage": 2.456, "savePercentage": 0.9171, "shutouts": 2}]}
        skaters, goalies = rosters.nhl_team(raw)
        self.assertEqual([r["name"] for r in skaters["rows"]], ["B High", "A Low"])
        self.assertEqual(skaters["rows"][0]["cells"], [30, 20, 20, 40, "+9", 2, 99, "20:00"])
        self.assertEqual(skaters["rows"][1]["cells"][-1], "21:00")
        self.assertEqual(goalies["rows"][0]["cells"], [20, 12, 6, 2, "2.46", ".917", 2])

    def test_baseball_splits_by_team_and_leaves_out_pitchers_batting(self):
        def get(path):
            if path.startswith("teams"):
                return {"teams": [{"id": 1, "abbreviation": "AAA"}, {"id": 2, "abbreviation": "BBB"}]}
            hit = {"gamesPlayed": 9, "atBats": 30, "runs": 4, "hits": 9, "homeRuns": 2, "rbi": 6, "stolenBases": 1,
                   "avg": ".300", "obp": ".350", "ops": ".850", "plateAppearances": 33}
            pitch = {"gamesPlayed": 5, "gamesStarted": 5, "wins": 3, "losses": 1, "saves": 0, "inningsPitched": "30.1",
                     "strikeOuts": 33, "era": "2.10", "whip": "1.01", "battersFaced": 120}
            if "group=hitting" in path:
                return {"stats": [{"splits": [
                    {"team": {"id": 1}, "player": {"fullName": "Hitter"}, "position": {"abbreviation": "SS"}, "stat": hit},
                    {"team": {"id": 1}, "player": {"fullName": "Pitcher Bats"}, "position": {"abbreviation": "P"}, "stat": hit},
                    {"player": {"fullName": "Traded, both teams"}, "position": {"abbreviation": "C"}, "stat": hit}]}]}
            return {"stats": [{"splits": [{"team": {"id": 2}, "player": {"fullName": "Ace"}, "stat": pitch}]}]}
        r = rosters.mlb_rosters(get, 2026, "2026 season")
        self.assertEqual(r["basis"], "2026 season")
        self.assertEqual([x["name"] for x in r["teams"]["AAA"][0]["rows"]], ["Hitter"])
        self.assertEqual(r["teams"]["BBB"][1]["rows"][0]["cells"][5], "30.1")
        self.assertEqual(r["teams"]["AAA"][1]["rows"], [])

    def test_football_sections(self):
        cats = [{"name": "passing", "names": ["passingAttempts", "passingYards"]},
                {"name": "rushing", "names": ["rushingAttempts", "rushingYards"]}]
        athlete = lambda n, team, pas, rush: {"athlete": {"displayName": n, "teamShortName": team, "position": {"abbreviation": "QB"}},
                                               "categories": [{"name": "passing", "totals": pas}, {"name": "rushing", "totals": rush}]}
        pages = {1: {"pagination": {"pages": 2}, "categories": cats, "athletes": [athlete("Q", "BUF", ["400", "3,377"], ["98", "499"])]},
                 2: {"athletes": [athlete("R", "BUF", ["-", "-"], ["290", "1,441"]), athlete("Free agent", None, ["1", "1"], ["1", "1"])]}}
        r = rosters.nfl_rosters(lambda url: pages[int(url.rsplit("=", 1)[1])])
        sections = {s["name"]: s for s in r["teams"]["BUF"]}
        self.assertEqual(list(sections), ["Passing", "Rushing"])
        self.assertEqual([x["name"] for x in sections["Passing"]["rows"]], ["Q"])
        self.assertEqual([x["name"] for x in sections["Rushing"]["rows"]], ["R", "Q"])   # by yards, commas understood
        self.assertEqual(sections["Passing"]["rows"][0]["cells"][1], "400")
        self.assertEqual(set(r["teams"]), {"BUF"})

    def test_soccer_leaves_out_unused_players(self):
        def player(n, pos, **stats):
            return {"displayName": n, "position": {"abbreviation": pos},
                    "statistics": {"splits": {"categories": [{"stats": [{"name": k, "value": v} for k, v in stats.items()]}]}}}
        raw = {"athletes": [player("Bench", "D", appearances=0), player("Scorer", "F", appearances=10, totalGoals=7),
                            player("Mid", "M", appearances=12, totalGoals=1, goalAssists=5),
                            player("Keeper", "G", appearances=12, saves=30, goalsConceded=9)]}
        players, keepers = rosters.soccer_team(raw)
        self.assertEqual([x["name"] for x in players["rows"]], ["Scorer", "Mid"])
        self.assertEqual(keepers["rows"][0]["cells"], [12, 30, 9, 0, 0])


class Sport(BaseStore):
    source = "TEST"
    calls = 0
    broken = False

    def refresh(self):
        self.keep({"fetched": time.time(), "season": 1, "games": []})

    def make_view(self):
        return {"games": [], "teams": []}

    def rosters(self, saved):
        self.calls += 1
        if self.broken:
            raise OSError("down")
        return {"teams": {"AAA": []}, "basis": None}


class StoreRosters(unittest.TestCase):
    def test_fetched_rarely_saved_and_kept_on_failure(self):
        with tempfile.TemporaryDirectory() as tmp:
            s = Sport(Path(tmp), None)
            s.update()
            s.update()
            self.assertEqual(s.calls, 1)                       # fresh enough: not fetched again
            self.assertEqual(Sport(Path(tmp), None).roster_payload()["teams"], {"AAA": []})   # saved to disk
            s.roster["fetched"] -= 4 * 3600
            s.broken = True
            s.update()
            self.assertEqual(s.calls, 2)
            self.assertEqual(s.roster_payload()["teams"], {"AAA": []})   # old copy kept
            self.assertIsNone(s.error)                                   # the schedule isn't affected

    def test_none_yet(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(Sport(Path(tmp), None).roster_payload(), {"teams": {}, "basis": None, "fetched": None})


if __name__ == "__main__":
    unittest.main()
