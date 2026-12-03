import unittest
from app.daily import merge_schedule_sources, merge_schedule_history


class DailyScheduleTests(unittest.TestCase):
    def test_union_adds_espn_only_game_and_preserves_ncaa_id(self):
        ncaa = [{"game_id": "n1", "home_team": "UConn", "away_team": "Villanova"}]
        espn = [
            {"espn_event_id": "e1", "home_team": "Connecticut", "away_team": "Villanova"},
            {"espn_event_id": "e2", "home_team": "Duke", "away_team": "UNC"},
        ]
        merged, added = merge_schedule_sources(ncaa, espn)
        self.assertEqual(added, 1)
        self.assertEqual(len(merged), 2)
        self.assertEqual(merged[0]["game_id"], "n1")
        self.assertEqual(merged[1]["game_id"], "espn:e2")

    def test_final_result_cannot_be_overwritten_by_live_snapshot(self):
        final = {"game_id": "123", "status": "STATUS_FINAL", "home_score": 81, "away_score": 75}
        live = {"game_id": "123.0", "status": "STATUS_IN_PROGRESS", "home_score": 40, "away_score": 38}
        merged = merge_schedule_history([final], [live])
        self.assertEqual(len(merged), 1)
        self.assertEqual(merged[0]["home_score"], 81)
        self.assertEqual(merged[0]["status"], "STATUS_FINAL")

    def test_later_final_result_replaces_earlier_snapshot(self):
        old = {"game_id": "456", "status": "STATUS_IN_PROGRESS", "home_score": 40, "away_score": 38}
        final = {"game_id": "456", "status": "STATUS_FINAL", "home_score": 78, "away_score": 70}
        merged = merge_schedule_history([old], [final])
        self.assertEqual(merged[0]["home_score"], 78)
        self.assertEqual(merged[0]["status"], "STATUS_FINAL")


if __name__ == "__main__":
    unittest.main()
