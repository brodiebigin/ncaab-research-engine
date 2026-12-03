import tempfile
import unittest
from pathlib import Path

import pandas as pd

from app.backtest import update_projection_history, evaluate_backtest


class BacktestTests(unittest.TestCase):
    def test_keeps_first_baseline_and_enriches_first_v2_snapshot(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            history = root / "projection_history.csv"
            schedule = root / "schedule_history.csv"
            baseline = {
                "game_id": "10.0", "projected_margin_home": 5.0,
                "projected_total": 150.0, "model": "baseline",
                "projected_at_utc": "2026-12-03T12:00:00Z",
            }
            update_projection_history(history, [baseline])
            v2_snapshot = {
                **baseline,
                "projected_margin_home": 9.0,
                "projected_total": 160.0,
                "projected_at_utc": "2026-12-03T18:00:00Z",
                "v2_projected_margin_home": 6.0,
                "v2_projected_total": 152.0,
                "v2_projected_home": 79.0,
                "v2_projected_away": 73.0,
                "v2_projected_pace": 68.0,
                "v2_model": "experimental",
            }
            update_projection_history(history, [v2_snapshot])
            later_v2 = {
                **v2_snapshot,
                "projected_at_utc": "2026-12-03T19:00:00Z",
                "v2_projected_margin_home": 10.0,
                "v2_projected_total": 160.0,
            }
            saved = update_projection_history(history, [later_v2])
            self.assertEqual(len(saved), 1)
            self.assertEqual(saved.loc[0, "projected_margin_home"], 5.0)
            self.assertEqual(saved.loc[0, "projected_total"], 150.0)
            self.assertEqual(saved.loc[0, "v2_projected_margin_home"], 6.0)
            self.assertEqual(saved.loc[0, "v2_projected_total"], 152.0)
            self.assertEqual(saved.loc[0, "projected_at_utc"], "2026-12-03T12:00:00Z")
            self.assertEqual(saved.loc[0, "v2_projected_at_utc"], "2026-12-03T18:00:00Z")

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
            self.assertEqual(summary["v2_vs_v1_margin_mae_delta"], -1.0)
            self.assertEqual(summary["v2_vs_v1_total_mae_delta"], -2.0)
            self.assertTrue(summary["v2_comparison_is_paired"])


if __name__ == "__main__":
    unittest.main()
