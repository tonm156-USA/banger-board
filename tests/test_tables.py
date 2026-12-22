import sys
import tempfile
import unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import tables
from store import BaseStore


def nhl_team(abbrev, conference, division, seq, wild):
    return {"teamAbbrev": {"default": abbrev}, "teamName": {"default": abbrev + " Club"}, "conferenceName": conference,
            "divisionName": division, "divisionSequence": seq, "wildcardSequence": wild, "gamesPlayed": 30, "wins": 15,
            "losses": 10, "otLosses": 5, "points": 35, "goalDifferential": -3, "streakCode": "W", "streakCount": 2,
            "l10Wins": 5, "l10Losses": 4, "l10OtLosses": 1}


class Tables(unittest.TestCase):
    def test_ties_share_a_rank(self):
        rows = [{"sort": v} for v in (9, 7, 7, 5)]
        self.assertEqual([r["rank"] for r in tables.ranked(rows, "sort")], [1, 2, 2, 4])

    def test_nhl_divisions_then_wild_card(self):
        teams = [nhl_team(f"A{i}", "Eastern", "Atlantic", i, max(0, i - 3)) for i in range(1, 9)]
        teams += [nhl_team(f"M{i}", "Eastern", "Metropolitan", i, i + 2 if i > 3 else 0) for i in range(1, 9)]
        groups = tables.nhl_standings({"standings": teams})
        self.assertEqual([g["name"] for g in groups], ["Atlantic Division", "Metropolitan Division", "Eastern Conference wild card"])
        self.assertEqual([r["abbrev"] for r in groups[0]["rows"]], ["A1", "A2", "A3"])
        wild = groups[2]["rows"]
        self.assertEqual(len(wild), 10)
        self.assertEqual([r["cut"] for r in wild[:3]], [False, True, False])
        self.assertEqual(wild[0]["cells"], [30, 15, 10, 5, 35, "-3", "5-4-1", "W2"])
        self.assertIn("wild cards", groups[-1]["legend"])

    def test_soccer_zones_and_bad_colours(self):
        def entry(abbrev, rank, note=None):
            stats = [{"name": "rank", "value": rank, "displayValue": str(rank)}, {"name": "points", "displayValue": "30"}]
            return {"team": {"abbreviation": abbrev, "displayName": abbrev}, "stats": stats, "note": note}
        raw = {"children": [{"standings": {"entries": [
            entry("B", 2, {"description": "Champions League", "color": "red;background:url(x)"}),
            entry("A", 1, {"description": "Champions League", "color": "#81D6AC"}), entry("C", 3)]}}]}
        group = tables.soccer_standings(raw)[0]
        self.assertEqual([r["abbrev"] for r in group["rows"]], ["A", "B", "C"])
        self.assertEqual(group["zones"], [{"name": "Champions League", "color": "#81D6AC"}])
        self.assertEqual(group["rows"][1]["zone"]["color"], "")
        self.assertEqual(group["rows"][0]["cells"][-1], "30")

    def test_soccer_leaders(self):
        raw = {"stats": [{"name": "goalsLeaders", "leaders": [
            {"value": 9.0, "displayValue": "Matches: 12, Goals: 9", "athlete": {"displayName": "B", "team": {"abbreviation": "Y"}}},
            {"value": 15.0, "displayValue": "Matches: 16, Goals: 15", "athlete": {"displayName": "A", "team": {"abbreviation": "X"}}}]}]}
        goals = tables.soccer_leaders(raw)[0]
        self.assertEqual([(r["rank"], r["name"], r["team"], r["value"], r["note"]) for r in goals["rows"]],
                         [(1, "A", "X", "15", "16 matches"), (2, "B", "Y", "9", "12 matches")])

    def test_mlb_divisions_in_order(self):
        def division(league, name):
            return {"league": {"id": league}, "division": {"name": name}, "teamRecords": [
                {"team": {"abbreviation": "T2", "name": "Two"}, "divisionRank": "2", "wins": 1, "losses": 2},
                {"team": {"abbreviation": "T1", "name": "One"}, "divisionRank": "1", "wins": 2, "losses": 1,
                 "clinchIndicator": "y", "runDifferential": 5, "streak": {"streakCode": "W3"}}]}
        raw = {"records": [division(104, "National League West"), division(103, "American League West"),
                           division(103, "American League East")]}
        groups = tables.mlb_standings(raw)
        self.assertEqual([g["name"] for g in groups], ["American League East", "American League West", "National League West"])
        self.assertEqual(groups[0]["rows"][0]["cells"][:2] + groups[0]["rows"][0]["cells"][5:], [2, 1, "W3", "+5"])
        self.assertEqual(groups[0]["rows"][0]["mark"], "y")

    def test_nfl_ordered_by_seed(self):
        def row(abbrev, seed):
            return {"team": {"abbreviation": abbrev, "displayName": abbrev},
                    "stats": [{"name": "playoffSeed", "value": seed, "displayValue": str(seed)}, {"name": "wins", "displayValue": "9"}]}
        raw = {"children": [{"children": [{"name": "AFC East", "standings": {"entries": [row("MIA", 16), row("BUF", 1), row("NE", 8)]}}]}]}
        self.assertEqual([r["abbrev"] for r in tables.nfl_standings(raw)[0]["rows"]], ["BUF", "NE", "MIA"])


class Sport(BaseStore):
    source = "TEST"
    broken = False

    def refresh(self):
        self.keep({"fetched": 1e12, "season": 1, "games": []})

    def tables(self, saved):
        if self.broken:
            raise OSError("down")
        return {"standings": [], "leaders": [], "basis": None, "n": saved["fetched"]}

    def make_view(self):
        return {"games": [], "teams": []}


class StoreTables(unittest.TestCase):
    def test_tables_ride_along_and_survive_failures(self):
        with tempfile.TemporaryDirectory() as tmp:
            s = Sport(Path(tmp), None)
            s.update()
            self.assertEqual(s.payload()["tables"]["n"], 1e12)
            s.broken = True
            s.refresh()
            self.assertEqual(s.payload()["tables"]["n"], 1e12)   # last good tables kept
            self.assertIsNone(s.error)

    def test_old_saved_copy_without_tables_is_refreshed(self):
        with tempfile.TemporaryDirectory() as tmp:
            s = Sport(Path(tmp), None)
            s.saved = {"fetched": 1e12, "season": 1, "games": []}
            self.assertTrue(s.is_stale())


if __name__ == "__main__":
    unittest.main()
