import sys
import tempfile
import time
import unittest
from datetime import datetime, timezone
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import nhl_data


def raw_game(i, season=20262027, state="FUT", day="2027-01-10"):
    def t(a):
        return {"abbrev": a, "placeName": {"default": a}, "commonName": {"default": a}}
    return {"id": i, "season": season, "gameType": 2, "gameDate": day, "startTimeUTC": day + "T23:00:00Z",
            "gameState": state, "gameScheduleState": "OK", "homeTeam": t("TOR"), "awayTeam": t("MTL"),
            "tvBroadcasts": [{"network": "ABTV ", "market": "H", "countryCode": "US"}]}


class Feed:
    """Stands in for the NHL feed."""
    def __init__(self):
        self.down, self.calls = False, []

    def __call__(self, path):
        self.calls.append(path)
        if self.down:
            raise OSError("offline")
        if path.startswith("standings"):
            return {"standings": []}
        if "right-rail" in path:
            return {"teamGameStats": [{"category": "pim", "awayValue": 10, "homeValue": 6}]}
        if path.endswith("20252026"):
            return {"games": [raw_game(1, 20252026, "OFF", "2025-11-01")]}
        return {"currentSeason": 20262027, "previousSeason": 20252026,
                "games": [raw_game(2, state="OFF", day="2026-11-01"), raw_game(3)]}


class Data(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder, self.feed = Path(tmp.name) / "data", Feed()

    def store(self):
        return nhl_data.Store(self.folder, self.feed)

    def test_duplicates_removed_and_sorted(self):
        late, early = raw_game(1, day="2027-02-01"), raw_game(2)
        games = nhl_data.merge_schedules([{"games": [late, early]}, {"games": [early, late]}])
        self.assertEqual([g["id"] for g in games], [2, 1])
        self.assertEqual(games[0]["tv"][0]["network"], "ABTV")

    def test_load_then_survive_restart_while_offline(self):
        s = self.store()
        s.refresh()
        s.load_penalties()
        self.assertEqual(s.pims, {"1": 16, "2": 16})
        self.feed.down = True
        again = self.store()
        self.assertEqual(len(again.payload()["games"]), 2)
        self.assertTrue(again.status()["ready"])
        with self.assertRaises(OSError):
            again.refresh()
        self.assertEqual(len(again.payload()["games"]), 2)

    def test_penalties_fetched_once(self):
        s = self.store()
        s.refresh()
        s.load_penalties()
        self.feed.calls.clear()
        s.load_penalties()
        self.assertEqual(self.feed.calls, [])

    def test_damaged_saved_copy_is_ignored(self):
        self.folder.mkdir()
        (self.folder / "season.json").write_text("{oops")
        self.assertFalse(self.store().status()["ready"])

    def test_stale(self):
        s = self.store()
        self.assertTrue(s.is_stale())
        s.refresh()
        self.assertFalse(s.is_stale())
        s.saved["fetched"] = time.time() - nhl_data.MAX_AGE - 1
        self.assertTrue(s.is_stale())

    def test_last_seasons_table_is_not_used(self):
        row = {"seasonId": 1, "gamesPlayed": 82, "points": 100, "goalDifferential": 9, "goalFor": 250,
               "l10GamesPlayed": 10, "l10Points": 12, "teamAbbrev": {"default": "TOR"},
               "wins": 1, "losses": 1, "otLosses": 1, "wildcardSequence": 2}
        self.assertEqual(nhl_data.clean_standings({"standings": [row]}, 2)["TOR"]["gp"], 0)
        self.assertEqual(nhl_data.clean_standings({"standings": [row]}, 1)["TOR"]["gp"], 82)

    def test_just_finished_game_waits(self):
        now = datetime(2027, 1, 11, 3, tzinfo=timezone.utc)
        g = nhl_data.clean_game(raw_game(1, state="FINAL"))
        self.assertFalse(nhl_data.is_settled(g, now))
        self.assertTrue(nhl_data.is_settled({**g, "state": "OFF"}, now))


if __name__ == "__main__":
    unittest.main()
