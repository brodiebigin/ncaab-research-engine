import unittest

import numpy as np
import pandas as pd

from models.learned_factors import apply_walk_forward_learned_four_factors, MARGIN_FEATURES, TOTAL_FEATURES


class LearnedFourFactorTests(unittest.TestCase):
    def _frame(self):
        rows = []
        for i in range(180):
            margin_features = [float((i % 13) - 6), float((i % 9) - 4), float((i % 7) - 3), float((i % 5) - 2) / 10.0]
            total_features = [float((i % 11) - 5), float((i % 8) - 3), float((i % 6) - 2), float((i % 4) - 1) / 10.0]
            base_margin = float((i % 17) - 8)
            base_total = 140.0 + float(i % 11)
            margin_residual = 0.65 * margin_features[0] + 0.35 * margin_features[1] - 0.2 * margin_features[2] + 0.8 * margin_features[3]
            total_residual = -0.15 * total_features[0] + 0.25 * total_features[1] + 0.45 * total_features[2] + 0.6 * total_features[3]
            row = {
                "date": (pd.Timestamp("2026-10-01") + pd.Timedelta(days=i)).date().isoformat(),
                "season": 2027,
                "base_v2_projected_margin": base_margin,
                "base_v2_projected_total": base_total,
                "actual_margin_home": base_margin + margin_residual,
                "actual_total": base_total + total_residual,
            }
            row.update(dict(zip(MARGIN_FEATURES, margin_features)))
            row.update(dict(zip(TOTAL_FEATURES, total_features)))
            rows.append(row)
        for j in range(2):
            row = {
                "date": "2027-05-01",
                "season": 2027,
                "base_v2_projected_margin": 3.0 + j,
                "base_v2_projected_total": 145.0 + j,
                "actual_margin_home": 500.0 + j,
                "actual_total": 10.0 + j,
            }
            row.update(dict(zip(MARGIN_FEATURES, [4.0 + j, 2.0, -1.0, 0.2])))
            row.update(dict(zip(TOTAL_FEATURES, [2.0 + j, 1.0, -0.5, 0.1])))
            rows.append(row)
        return pd.DataFrame(rows)

    def test_learns_only_from_prior_same_season_dates(self):
        frame = self._frame()
        result = apply_walk_forward_learned_four_factors(frame, minimum_prior_games=150)
        target = result[result["date"].eq("2027-05-01")]
        self.assertEqual(set(target["v5_status"]), {"APPLIED"})
        self.assertEqual(set(target["v5_training_games"]), {180})
        self.assertEqual(set(target["v5_margin_training_games"]), {180})
        self.assertEqual(set(target["v5_total_training_games"]), {180})
        self.assertTrue(np.isfinite(target["v5_learned_margin"]).all())
        self.assertTrue(np.isfinite(target["v5_learned_total"]).all())
        self.assertTrue(result.iloc[:149]["v5_status"].eq("INSUFFICIENT_PRIOR_GAMES").all())

    def test_margin_and_total_use_independent_training_samples(self):
        frame = self._frame()
        # Remove one game's total inputs only; its valid margin observation must remain.
        frame.loc[0, TOTAL_FEATURES] = np.nan
        result = apply_walk_forward_learned_four_factors(frame, minimum_prior_games=150)
        target = result[result["date"].eq("2027-05-01")]
        self.assertEqual(set(target["v5_margin_training_games"]), {180})
        self.assertEqual(set(target["v5_total_training_games"]), {179})
        self.assertEqual(set(target["v5_status"]), {"APPLIED"})

        # Conversely, missing margin data must not remove a valid total observation.
        frame = self._frame()
        frame.loc[0, MARGIN_FEATURES] = np.nan
        result = apply_walk_forward_learned_four_factors(frame, minimum_prior_games=150)
        target = result[result["date"].eq("2027-05-01")]
        self.assertEqual(set(target["v5_margin_training_games"]), {179})
        self.assertEqual(set(target["v5_total_training_games"]), {180})
        self.assertEqual(set(target["v5_status"]), {"APPLIED"})

    def test_margin_can_apply_when_total_current_features_are_missing(self):
        frame = self._frame()
        target_mask = frame["date"].eq("2027-05-01")
        frame.loc[target_mask, TOTAL_FEATURES] = np.nan
        result = apply_walk_forward_learned_four_factors(frame, minimum_prior_games=150)
        target = result[target_mask]
        self.assertEqual(set(target["v5_margin_status"]), {"APPLIED"})
        self.assertEqual(set(target["v5_total_status"]), {"INVALID_CURRENT_FEATURES"})
        self.assertEqual(set(target["v5_status"]), {"PARTIAL"})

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
