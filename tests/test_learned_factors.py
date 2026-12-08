import unittest

import numpy as np
import pandas as pd

from models.learned_factors import apply_walk_forward_learned_four_factors


class LearnedFourFactorTests(unittest.TestCase):
    def _frame(self):
        rows = []
        for i in range(180):
            efg = float((i % 13) - 6)
            turnover = float((i % 9) - 4)
            rebound = float((i % 7) - 3)
            free_throw = float((i % 5) - 2) / 10.0
            base_margin = float((i % 17) - 8)
            base_total = 140.0 + float(i % 11)
            margin_residual = 0.65 * efg + 0.35 * turnover - 0.2 * rebound + 0.8 * free_throw
            total_residual = -0.15 * efg + 0.25 * turnover + 0.45 * rebound + 0.6 * free_throw
            rows.append({
                "date": (pd.Timestamp("2026-10-01") + pd.Timedelta(days=i)).date().isoformat(),
                "season": 2027,
                "ff_efg_advantage": efg,
                "ff_turnover_advantage": turnover,
                "ff_rebound_advantage": rebound,
                "ff_free_throw_advantage": free_throw,
                "base_v2_projected_margin": base_margin,
                "base_v2_projected_total": base_total,
                "actual_margin_home": base_margin + margin_residual,
                "actual_total": base_total + total_residual,
            })
        for j in range(2):
            rows.append({
                "date": "2027-05-01",
                "season": 2027,
                "ff_efg_advantage": 4.0 + j,
                "ff_turnover_advantage": 2.0,
                "ff_rebound_advantage": -1.0,
                "ff_free_throw_advantage": 0.2,
                "base_v2_projected_margin": 3.0 + j,
                "base_v2_projected_total": 145.0 + j,
                "actual_margin_home": 500.0 + j,
                "actual_total": 10.0 + j,
            })
        return pd.DataFrame(rows)

    def test_learns_only_from_prior_same_season_dates(self):
        frame = self._frame()
        result = apply_walk_forward_learned_four_factors(frame, minimum_prior_games=150)
        target = result[result["date"].eq("2027-05-01")]
        self.assertEqual(set(target["v5_status"]), {"APPLIED"})
        self.assertEqual(set(target["v5_training_games"]), {180})
        self.assertTrue(np.isfinite(target["v5_learned_margin"]).all())
        self.assertTrue(np.isfinite(target["v5_learned_total"]).all())
        self.assertTrue(result.iloc[:149]["v5_status"].eq("INSUFFICIENT_PRIOR_GAMES").all())

    def test_same_day_outcomes_do_not_change_predictions(self):
        frame = self._frame()
        baseline = apply_walk_forward_learned_four_factors(frame, minimum_prior_games=150)
        altered = frame.copy()
        target_mask = altered["date"].eq("2027-05-01")
        altered.loc[target_mask, "actual_margin_home"] = -900.0
        altered.loc[target_mask, "actual_total"] = 900.0
        changed = apply_walk_forward_learned_four_factors(altered, minimum_prior_games=150)
        cols = ["v5_learned_margin", "v5_learned_total"]
        pd.testing.assert_frame_equal(
            baseline.loc[target_mask, cols].reset_index(drop=True),
            changed.loc[target_mask, cols].reset_index(drop=True),
        )

    def test_other_seasons_never_enter_training(self):
        frame = self._frame()
        other = frame.iloc[:30].copy()
        other["season"] = 2026
        other["date"] = pd.date_range("2025-10-01", periods=30).strftime("%Y-%m-%d")
        combined = pd.concat([frame, other], ignore_index=True)
        result = apply_walk_forward_learned_four_factors(combined, minimum_prior_games=150)
        target = result[result["date"].eq("2027-05-01")]
        self.assertEqual(set(target["v5_training_games"]), {180})


if __name__ == "__main__":
    unittest.main()
