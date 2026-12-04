import unittest
from datetime import date
from unittest.mock import patch

from collectors.espn_season import fetch_season_scoreboard


class ESPNSeasonTests(unittest.TestCase):
    @patch("collectors.espn_season.get_json")
    def test_fetches_bounded_windows_and_deduplicates_events(self, get_json):
        get_json.side_effect = [
            {"events": [{"id": "1"}, {"id": "2"}]},
            {"events": [{"id": "2"}, {"id": "3"}]},
        ]
        payload = fetch_season_scoreboard(date(2026, 11, 1), date(2026, 11, 15))
        self.assertEqual({x["id"] for x in payload["events"]}, {"1", "2", "3"})
        self.assertEqual(get_json.call_count, 2)
        self.assertEqual(get_json.call_args_list[0].kwargs["params"]["dates"], "20261101-20261114")
        self.assertEqual(get_json.call_args_list[1].kwargs["params"]["dates"], "20261115-20261115")


if __name__ == "__main__":
    unittest.main()
