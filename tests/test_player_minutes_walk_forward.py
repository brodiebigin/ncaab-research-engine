import unittest

import pandas as pd

from collectors.player_minutes_backtest import evaluate_player_minutes_walk_forward


class PlayerMinutesWalkForwardTests(unittest.TestCase):
    def test_uses_only_strictly_prior_eastern_dates_and_includes_dnp_zeroes(self):
        frame = pd.DataFrame([
            {"game_id":"g1","game_date":"2026-11-01T23:00:00Z","athlete_id":"p1","team_id":"t1","athlete_display_name":"Player One","minutes":30},
            {"game_id":"g2","game_date":"2026-11-02T23:00:00Z","athlete_id":"p1","team_id":"t1","athlete_display_name":"Player One","minutes":0},
            {"game_id":"g3","game_date":"2026-11-03T23:00:00Z","athlete_id":"p1","team_id":"t1","athlete_display_name":"Player One","minutes":30},
            # Same Eastern calendar date as target, earlier UTC timestamp: must not leak.
            {"game_id":"same-day","game_date":"2026-11-04T14:00:00Z","athlete_id":"p1","team_id":"t1","athlete_display_name":"Player One","minutes":65},
            {"game_id":"target","game_date":"2026-11-04T23:00:00Z","athlete_id":"p1","team_id":"t1","athlete_display_name":"Player One","minutes":40},
            {"game_id":"future","game_date":"2026-11-05T23:00:00Z","athlete_id":"p1","team_id":"t1","athlete_display_name":"Player One","minutes":5},
        ])
        detail, summary = evaluate_player_minutes_walk_forward(
            frame, minimum_prior_games=3, minimum_review_rows=1000
        )
        target = detail[detail["game_id"] == "target"].iloc[0]
        self.assertEqual(target["prior_games"], 3)
        self.assertEqual(target["last5_games"], 3)
        self.assertAlmostEqual(target["season_average_minutes"], 20.0)
        self.assertAlmostEqual(target["last5_average_minutes"], 20.0)
        self.assertEqual(target["actual_minutes"], 40.0)
        self.assertNotIn("same-day", set(detail["game_id"]))
        self.assertNotIn("future", set(detail["game_id"]))
        self.assertEqual(len(summary), 2)
        self.assertTrue(summary["status"].eq("INSUFFICIENT_SAMPLE").all())
        self.assertFalse(summary["parameter_fitting"].any())

    def test_rejects_duplicate_player_game_rows(self):
        frame = pd.DataFrame([
            {"game_id":"g1","game_date":"2026-11-01T23:00:00Z","athlete_id":"p1","team_id":"t1","minutes":10},
            {"game_id":"g1","game_date":"2026-11-01T23:00:00Z","athlete_id":"p1","team_id":"t1","minutes":15},
        ])
        detail, summary = evaluate_player_minutes_walk_forward(frame)
        self.assertTrue(detail.empty)
        self.assertTrue(summary.empty)


if __name__ == "__main__":
    unittest.main()
