import unittest
from unittest.mock import patch
from collectors.espn_scoreboard import normalize_espn_scoreboard, is_complete_schedule_crosscheck, fetch_scoreboard


class ESPNScoreboardTests(unittest.TestCase):
    @patch("collectors.espn_scoreboard.get_json")
    def test_uses_most_complete_host_response(self, get_json):
        short = {"events": [{}]}
        complete = {"events": [{}, {}, {}, {}]}
        get_json.side_effect = [short, complete, {"events": [{}, {}]}, short]
        result = fetch_scoreboard(2026, 12, 3)
        self.assertEqual(len(result["events"]), 4)
        self.assertEqual(get_json.call_count, 4)

    def test_normalizes_event_and_scores(self):
        payload = {
            "events": [{
                "id": "123",
                "date": "2026-12-03T19:00Z",
                "status": {"type": {"name": "STATUS_FINAL"}},
                "competitions": [{
                    "neutralSite": True,
                    "venue": {"id": "999", "fullName": "Neutral Arena", "address": {"city": "Las Vegas", "state": "NV", "country": "USA"}},
                    "competitors": [
                        {"homeAway": "home", "score": "78", "team": {"id": "100", "displayName": "Home U"}},
                        {"homeAway": "away", "score": "71", "team": {"id": "200", "displayName": "Away U"}},
                    ],
                }],
            }]
        }
        rows = normalize_espn_scoreboard(payload)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["home_team"], "Home U")
        self.assertEqual(rows[0]["away_team"], "Away U")
        self.assertEqual(rows[0]["home_score"], "78")
        self.assertEqual(rows[0]["date"], "2026-12-03")
        self.assertEqual(rows[0]["tip_time"], "2:00 PM ET")
        self.assertTrue(rows[0]["neutral_site"])
        self.assertEqual(rows[0]["home_team_espn_id"], "100")
        self.assertEqual(rows[0]["away_team_espn_id"], "200")
        self.assertEqual(rows[0]["venue_city"], "Las Vegas")
        self.assertEqual(rows[0]["venue_id"], "999")

    def test_partial_secondary_feed_cannot_expand_primary_slate(self):
        self.assertFalse(is_complete_schedule_crosscheck(29, 1))
        self.assertTrue(is_complete_schedule_crosscheck(29, 29))
        self.assertTrue(is_complete_schedule_crosscheck(2, 2))
        self.assertFalse(is_complete_schedule_crosscheck(0, 1))
        self.assertTrue(is_complete_schedule_crosscheck(0, 3))


if __name__ == "__main__":
    unittest.main()
