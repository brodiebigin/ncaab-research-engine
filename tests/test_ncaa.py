import unittest
from collectors.ncaa import normalize_scoreboard

class NcaaScoreboardTests(unittest.TestCase):
    def test_normalizes_wrapped_game(self):
        payload = {
            "games": [{
                "game": {
                    "gameID": "98765",
                    "startDate": "2026-12-03",
                    "startTime": "7:00 PM",
                    "status": "final",
                    "home": {"names": {"full": "Home University"}, "score": 81},
                    "away": {"names": {"full": "Away College"}, "score": 74},
                }
            }]
        }
        rows = normalize_scoreboard(payload)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["home_team"], "Home University")
        self.assertEqual(rows[0]["away_team"], "Away College")
        self.assertEqual(rows[0]["home_score"], 81)
        self.assertEqual(rows[0]["away_score"], 74)

if __name__ == "__main__":
    unittest.main()
