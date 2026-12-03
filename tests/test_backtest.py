import tempfile
import unittest
from pathlib import Path

import pandas as pd

from app.backtest import update_projection_history, evaluate_backtest


class BacktestTests(unittest.TestCase):
    def test_keeps_first_pre_game_projection_and_scores_errors(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            history = root / "projection_history.csv"
            schedule = root / "schedule_history.csv"
            base = {
                "game_id": "10.0", "projected_margin_home": 5.0,
                "projected_total": 150.0, "v2_projected_margin_home": 6.0,
                "v2_projected_total": 152.0, "model": "baseline",
            }
            update_projection_history(history, [{**base, "projected_at_utc": "2026-12-03T12:00:00Z"}])
            update_projection_history(history, [{**base, "projected_margin_home": 9.0, "projected_total": 160.0,
                                                 "projected_at_utc": "2026-12-03T18:00:00Z"}])
            saved = pd.read_csv(history)
            self.assertEqual(len(saved), 1)
            self.assertEqual(saved.loc[0, "projected_margin_home"], 5.0)
            pd.DataFrame([{
                "game_id": 10, "status": "final", "home_score": 80, "away_score": 72
            }]).to_csv(schedule, index=False)
            rows, summary = evaluate_backtest(schedule, history)
            self.assertEqual(summary["games"], 1)
            self.assertEqual(summary["status"], "INSUFFICIENT_SAMPLE")
            self.assertEqual(rows.iloc[0]["actual_margin_home"], 8)
            self.assertEqual(rows.iloc[0]["margin_error_home"], -3)
            self.assertEqual(rows.iloc[0]["total_error"], -2)
            self.assertEqual(summary["experimental_v2_games"], 1)
            self.assertEqual(summary["experimental_v2_margin_mae"], 2.0)
            self.assertEqual(summary["experimental_v2_total_mae"], 0.0)


if __name__ == "__main__":
    unittest.main()
