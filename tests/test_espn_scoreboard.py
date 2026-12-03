import unittest
from collectors.espn_scoreboard import normalize_espn_scoreboard


class ESPNScoreboardTests(unittest.TestCase):
    def test_normalizes_event_and_scores(self):
        payload = {
            "events": [{
                "id": "123",
                "date": "2026-12-03T19:00Z",
                "status": {"type": {"name": "STATUS_FINAL"}},
                "competitions": [{
                    "neutralSite": True,
                    "venue": {"fullName": "Neutral Arena"},
                    "competitors": [
                        {"homeAway": "home", "score": "78", "team": {"displayName": "Home U"}},
                        {"homeAway": "away", "score": "71", "team": {"displayName": "Away U"}},
                    ],
                }],
            }]
        }
        rows = normalize_espn_scoreboard(payload)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["home_team"], "Home U")
        self.assertEqual(rows[0]["away_team"], "Away U")
        self.assertEqual(rows[0]["home_score"], "78")
        self.assertTrue(rows[0]["neutral_site"])


if __name__ == "__main__":
    unittest.main()
