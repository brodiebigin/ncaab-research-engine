import unittest
from datetime import date
from unittest.mock import patch

from collectors.therundown import fetch_odds, normalize_events


class TheRundownTests(unittest.TestCase):
    def sample_event(self):
        return {
            "event_id": "rd-123",
            "event_date": "2026-12-07T23:00:00Z",
            "teams": [
                {"name": "Home University", "is_home": True, "is_away": False},
                {"name": "Away College", "is_home": False, "is_away": True},
            ],
            "markets": [
                {
                    "market_id": 1,
                    "name": "moneyline",
                    "participants": [
                        {"name": "Home University", "lines": [{"prices": {
                            "19": {"price": -150, "updated_at": "2026-12-07T20:00:00Z"}
                        }}]},
                        {"name": "Away College", "lines": [{"prices": {
                            "23": {"price": 130, "updated_at": "2026-12-07T20:01:00Z"}
                        }}]},
                    ],
                },
                {
                    "market_id": 2,
                    "name": "handicap",
                    "participants": [
                        {"name": "Home University", "lines": [{"value": -3.5, "prices": {
                            "19": {"price": -110, "updated_at": "2026-12-07T20:00:00Z"}
                        }}]},
                        {"name": "Away College", "lines": [{"value": 3.5, "prices": {
                            "23": {"price": -110, "updated_at": "2026-12-07T20:01:00Z"}
                        }}]},
                    ],
                },
                {
                    "market_id": 3,
                    "name": "totals",
                    "participants": [
                        {"name": "Over", "lines": [{"value": 145.5, "prices": {
                            "22": {"price": -105, "updated_at": "2026-12-07T20:00:00Z"}
                        }}]},
                        {"name": "Under", "lines": [{"value": 145.5, "prices": {
                            "22": {"price": -115, "updated_at": "2026-12-07T20:00:00Z"}
                        }}]},
                    ],
                },
            ],
        }

    def test_normalizes_all_three_free_markets_and_provider_timestamps(self):
        rows = normalize_events([self.sample_event()])
        self.assertEqual(len(rows), 6)
        self.assertEqual({row["market"] for row in rows}, {"moneyline", "spread", "total"})
        self.assertEqual({row["source"] for row in rows}, {"TheRundown"})
        self.assertTrue(all(row["captured_at"] for row in rows))
        self.assertTrue(all(row["odds_format"] == "american" for row in rows))

    def test_spreads_keep_selected_side_line_convention(self):
        rows = normalize_events([self.sample_event()])
        spreads = [row for row in rows if row["market"] == "spread"]
        self.assertEqual({row["side"] for row in spreads}, {"home", "away"})
        self.assertEqual({row["line"] for row in spreads}, {-3.5, 3.5})
        self.assertTrue(all(row["line_convention"] == "selected_side" for row in spreads))

    def test_skips_quotes_without_provider_timestamp(self):
        event = self.sample_event()
        event["markets"][0]["participants"][0]["lines"][0]["prices"]["19"].pop("updated_at")
        rows = normalize_events([event])
        self.assertFalse(any(row["market"] == "moneyline" and row["side"] == "home" for row in rows))

    @patch("collectors.therundown.get_json")
    def test_fetch_uses_ncaab_sport_and_free_main_markets(self, mock_get_json):
        mock_get_json.return_value = {"events": [self.sample_event()]}
        rows, meta = fetch_odds("test-key", date(2026, 12, 7))
        self.assertEqual(len(rows), 6)
        self.assertEqual(meta["status"], "OK")
        args, kwargs = mock_get_json.call_args
        self.assertIn("/sports/5/events/2026-12-07", args[0])
        self.assertEqual(kwargs["params"]["market_ids"], "1,2,3")
        self.assertEqual(kwargs["params"]["affiliate_ids"], "19,22,23")
        self.assertEqual(kwargs["params"]["offset"], 300)
        self.assertEqual(kwargs["params"]["hide_closed"], "true")
        self.assertEqual(kwargs["headers"]["X-TheRundown-Key"], "test-key")

    def test_missing_key_makes_no_request(self):
        rows, meta = fetch_odds("", date(2026, 12, 7))
        self.assertEqual(rows, [])
        self.assertEqual(meta["status"], "MISSING_KEY")


if __name__ == "__main__":
    unittest.main()
