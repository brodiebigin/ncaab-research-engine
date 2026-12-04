import unittest
from datetime import date
from unittest.mock import patch

from collectors.ncaa_season import fetch_season_results


class NCAASeasonArchiveTests(unittest.TestCase):
    @patch("collectors.ncaa_season.normalize_scoreboard")
    @patch("collectors.ncaa_season.fetch_day")
    def test_fetches_each_day_and_combines_rows(self, fetch_day, normalize):
        fetch_day.side_effect = [{"games": [{"game": {"id": "1"}}]},
                                 {"games": [{"game": {"id": "2"}}]},
                                 {"games": [{"game": {"id": "3"}}]}]
        normalize.side_effect = [[{"game_id": "1"}], [{"game_id": "2"}], [{"game_id": "3"}]]
        rows, errors = fetch_season_results(date(2026, 11, 1), date(2026, 11, 3))
        self.assertEqual([row["game_id"] for row in rows], ["1", "2", "3"])
        self.assertEqual(errors, [])
        self.assertEqual(fetch_day.call_count, 3)

    @patch("collectors.ncaa_season.normalize_scoreboard")
    @patch("collectors.ncaa_season.fetch_day")
    def test_retains_partial_results_and_reports_failed_dates(self, fetch_day, normalize):
        fetch_day.side_effect = [{"games": []}, RuntimeError("temporary failure")]
        normalize.return_value = [{"game_id": "1"}]
        rows, errors = fetch_season_results(date(2026, 11, 1), date(2026, 11, 2))
        self.assertEqual(len(rows), 1)
        self.assertEqual(len(errors), 1)
        self.assertIn("2026-11-02", errors[0])


if __name__ == "__main__":
    unittest.main()
