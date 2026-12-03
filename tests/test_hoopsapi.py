import unittest
from datetime import date

from collectors.hoopsapi import filter_odds_rows_to_date, normalize_odds


class HoopsAPITests(unittest.TestCase):
    def test_filters_utc_dates_by_eastern_slate_date(self):
        rows = [
            {"game_id": 1, "date": "2026-12-04T03:00:00Z"},
            {"game_id": 2, "date": "2026-12-05T00:00:00Z"},
        ]
        filtered = filter_odds_rows_to_date(rows, date(2026, 12, 3))
        self.assertEqual([row["game_id"] for row in filtered], [1])

    def test_normalized_hoopsapi_prices_are_marked_decimal(self):
        games = [{
            "game_id": 9, "start_time": "2026-12-03T23:00:00Z",
            "home": "Home U", "away": "Away U",
            "periods": {"ft": {"book": {"moneyline": {"home": 1.5, "away": 2.6}}}},
        }]
        rows = normalize_odds(games)
        self.assertEqual(len(rows), 2)
        self.assertTrue(all(row["odds_format"] == "decimal" for row in rows))

    def test_handles_explicit_eastern_offset(self):
        rows = [{"game_id": 3, "date": "2026-12-03T19:00:00-05:00"}]
        filtered = filter_odds_rows_to_date(rows, date(2026, 12, 3))
        self.assertEqual(len(filtered), 1)


if __name__ == "__main__":
    unittest.main()
