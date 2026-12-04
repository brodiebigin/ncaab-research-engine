import unittest
from unittest.mock import patch

from collectors.espn_injuries import fetch_injuries


class ESPNInjuryTests(unittest.TestCase):
    @patch("collectors.espn_injuries.get_json")
    def test_empty_feed_is_valid_empty_result(self, get_json):
        get_json.return_value = {"injuries": []}
        rows, payload = fetch_injuries()
        self.assertEqual(rows, [])
        self.assertEqual(payload, {"injuries": []})

    @patch("collectors.espn_injuries.get_json")
    def test_records_secondary_endpoint_when_primary_endpoint_fails(self, get_json):
        get_json.side_effect = [
            RuntimeError("primary endpoint unavailable"),
            {"injuries": [{
                "athlete": {"displayName": "Example Player"},
                "team": {"displayName": "Example University"},
                "status": "Questionable",
            }]},
        ]
        rows, _ = fetch_injuries()
        self.assertEqual(len(rows), 1)
        self.assertIn("site.web.api.espn.com", rows[0]["source_url"])

    @patch("collectors.espn_injuries.get_json")
    def test_preserves_athlete_and_team_ids(self, get_json):
        get_json.return_value = {
            "injuries": [{
                "athlete": {"id": "12345", "displayName": "Example Player"},
                "team": {"id": "100", "displayName": "Example University"},
                "status": "Questionable",
            }]
        }
        rows, _ = fetch_injuries()
        self.assertEqual(rows[0]["athlete_id"], "12345")
        self.assertEqual(rows[0]["team_id"], "100")

    @patch("collectors.espn_injuries.get_json")
    def test_normalizes_reported_injury_without_claiming_available(self, get_json):
        get_json.return_value = {
            "injuries": [{
                "athlete": {"displayName": "Example Player"},
                "team": {"displayName": "Example University"},
                "status": "Out",
                "type": "Ankle",
                "shortComment": "Unavailable",
                "date": "2026-12-03",
            }]
        }
        rows, _ = fetch_injuries()
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["team"], "Example University")
        self.assertEqual(rows[0]["player"], "Example Player")
        self.assertEqual(rows[0]["status"], "Out")
        self.assertFalse(rows[0]["confirmed_available"])
        self.assertEqual(rows[0]["source_class"], "SECONDARY_AGGREGATOR_REPORT")
        self.assertEqual(rows[0]["availability_confirmation"], "NOT_CONFIRMED")
        self.assertTrue(rows[0]["fetched_at_utc"])
        self.assertTrue(rows[0]["source_url"].endswith("/injuries"))


if __name__ == "__main__":
    unittest.main()
