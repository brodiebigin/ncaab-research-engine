import unittest
from app.daily import merge_schedule_sources


class ScheduleMergeTests(unittest.TestCase):
    def test_keeps_ncaa_ids_and_adds_espn_only_matchups(self):
        ncaa = [{
            "game_id": "ncaa-1", "home_team": "Washington St.",
            "away_team": "Southern Ill.", "status": "scheduled",
        }]
        espn = [
            {"espn_event_id": "e1", "home_team": "Washington State",
             "away_team": "Southern Illinois", "status": "STATUS_IN_PROGRESS"},
            {"espn_event_id": "e2", "home_team": "Duke",
             "away_team": "Harvard", "status": "STATUS_SCHEDULED"},
        ]
        merged, added = merge_schedule_sources(ncaa, espn)
        self.assertEqual(len(merged), 2)
        self.assertEqual(added, 1)
        self.assertEqual(merged[0]["game_id"], "ncaa-1")
        self.assertEqual(merged[1]["game_id"], "espn:e2")
        self.assertEqual(merged[1]["home_team"], "Duke")


if __name__ == "__main__":
    unittest.main()
