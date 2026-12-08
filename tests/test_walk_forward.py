import unittest

import numpy as np
import pandas as pd

from models.walk_forward import apply_walk_forward_ridge_calibration


class WalkForwardRidgeTests(unittest.TestCase):
    def _frame(self):
        rows = []
        for i in range(200):
            margin = float((i % 21) - 10)
            pace = 64.0 + float(i % 9)
            neutral = bool(i % 4 == 0)
            total = 125.0 + pace * 0.35 + (i % 7)
            rows.append({
                "date": (pd.Timestamp("2026-11-01") + pd.Timedelta(days=i)).date().isoformat(),
                "season": 2027,
                "projected_margin_home": margin,
                "projected_total": total,
                "projected_pace": pace,
                "neutral_site": neutral,
                "actual_margin_home": 0.72 * margin + (0.8 if not neutral else -0.4),
                "actual_total": 0.94 * total + 0.15 * pace + (1.0 if neutral else 0.0),
            })
        for j in range(2):
            rows.append({
                "date": "2027-05-01",
                "season": 2027,
                "projected_margin_home": 5.0 + j,
                "projected_total": 150.0 + j,
                "projected_pace": 68.0,
                "neutral_site": bool(j),
                "actual_margin_home": 3.0 + j,
                "actual_total": 144.0 + j,
            })
        return pd.DataFrame(rows)

    def test_v4_uses_prior_same_season_games_and_is_diagnostic(self):
        frame = self._frame()
        result = apply_walk_forward_ridge_calibration(frame, minimum_prior_games=150)
        target = result[result["date"].eq("2027-05-01")]
        self.assertEqual(set(target["v4_ridge_status"]), {"APPLIED"})
        self.assertEqual(set(target["v4_ridge_training_games"]), {181})
        self.assertTrue(np.isfinite(target["v4_ridge_margin"]).all())
        self.assertTrue(np.isfinite(target["v4_ridge_total"]).all())
        self.assertIn("projected_margin_home", result.columns)
        self.assertIn("projected_total", result.columns)
        self.assertTrue(result.iloc[:149]["v4_ridge_status"].eq("INSUFFICIENT_PRIOR_GAMES").all())

    def test_same_day_and_future_outcomes_cannot_change_target_predictions(self):
        frame = self._frame()
        baseline = apply_walk_forward_ridge_calibration(frame, minimum_prior_games=150)
        changed = frame.copy()
        changed.loc[changed["date"].eq("2027-05-01"), "actual_margin_home"] = 500.0
        changed.loc[changed["date"].eq("2027-05-01"), "actual_total"] = 10.0
        altered = apply_walk_forward_ridge_calibration(changed, minimum_prior_games=150)
        cols = ["v4_ridge_margin", "v4_ridge_total"]
        pd.testing.assert_frame_equal(
            baseline.loc[baseline["date"].eq("2027-05-01"), cols].reset_index(drop=True),
            altered.loc[altered["date"].eq("2027-05-01"), cols].reset_index(drop=True),
        )

    def test_ridge_can_calibrate_v2_challenger_columns_without_overwriting_inputs(self):
        frame = self._frame()
        frame["v2_margin"] = frame["projected_margin_home"] * 1.15 + 1.25
        frame["v2_total"] = frame["projected_total"] + 3.5
        result = apply_walk_forward_ridge_calibration(
            frame,
            minimum_prior_games=150,
            margin_column="v2_margin",
            total_column="v2_total",
        )
        target = result[result["date"].eq("2027-05-01")]
        self.assertEqual(set(target["v4_ridge_status"]), {"APPLIED"})
        self.assertEqual(set(target["v4_ridge_training_games"]), {181})
        self.assertTrue(np.isfinite(target["v4_ridge_margin"]).all())
        self.assertTrue(np.isfinite(target["v4_ridge_total"]).all())
        np.testing.assert_allclose(result["v2_margin"], frame["v2_margin"])
        np.testing.assert_allclose(result["v2_total"], frame["v2_total"])
        self.assertFalse(np.allclose(
            target["v4_ridge_margin"].to_numpy(),
            target["projected_margin_home"].to_numpy(),
        ))

    def test_seasons_are_never_mixed(self):
        frame = self._frame()
        other = frame.iloc[:10].copy()
        other["season"] = 2026
        other["date"] = pd.date_range("2025-11-01", periods=10).strftime("%Y-%m-%d")
        combined = pd.concat([frame, other], ignore_index=True)
        result = apply_walk_forward_ridge_calibration(combined, minimum_prior_games=150)
        target = result[result["date"].eq("2027-05-01")]
        self.assertEqual(set(target["v4_ridge_training_games"]), {181})


if __name__ == "__main__":
    unittest.main()
