import unittest

import numpy as np
import pandas as pd

from models.adaptive_learned_factors import (
    _select_alpha_walk_forward,
    apply_walk_forward_adaptive_four_factors,
)
from models.learned_factors import MARGIN_FEATURES, TOTAL_FEATURES


class AdaptiveLearnedFactorTests(unittest.TestCase):
    def _frame(self, n_dates=240):
        rows = []
        for i in range(n_dates):
            mf = [float((i % 17) - 8), float((i % 11) - 5), float((i % 7) - 3), float((i % 5) - 2)]
            tf = [float((i % 13) - 6), float((i % 9) - 4), float((i % 6) - 2), float((i % 4) - 1)]
            bm, bt = float((i % 19) - 9), 140.0 + float(i % 13)
            mr = 0.7 * mf[0] + 0.2 * mf[1] - 0.1 * mf[2] + 0.4 * mf[3]
            tr = -0.2 * tf[0] + 0.3 * tf[1] + 0.15 * tf[2] + 0.5 * tf[3]
            row = {
                "date": (pd.Timestamp("2026-10-01") + pd.Timedelta(days=i)).date().isoformat(),
                "season": 2027, "base_v2_projected_margin": bm,
                "base_v2_projected_total": bt, "actual_margin_home": bm + mr,
                "actual_total": bt + tr,
            }
            row.update(dict(zip(MARGIN_FEATURES, mf)))
            row.update(dict(zip(TOTAL_FEATURES, tf)))
            rows.append(row)
        return pd.DataFrame(rows)

    def test_alpha_selection_uses_trailing_dates_and_returns_scores(self):
        frame = self._frame()
        x = frame[MARGIN_FEATURES]
        residual = frame["actual_margin_home"] - frame["base_v2_projected_margin"]
        result = _select_alpha_walk_forward(
            x, residual, frame["date"], minimum_training_games=100,
            minimum_validation_dates=5,
        )
        self.assertEqual(result["status"], "SELECTED")
        self.assertIn(result["alpha"], (5.0, 25.0, 100.0))
        self.assertGreaterEqual(result["validation_dates"], 5)
        self.assertGreater(result["validation_games"], 0)

    def test_target_date_outcomes_cannot_change_its_prediction(self):
        frame = self._frame()
        kwargs = {"minimum_prior_games": 150, "minimum_tuning_training_games": 100}
        baseline = apply_walk_forward_adaptive_four_factors(frame, **kwargs)
        target_date = frame["date"].iloc[-1]
        changed = frame.copy()
        mask = changed["date"].eq(target_date)
        changed.loc[mask, "actual_margin_home"] = 9999.0
        changed.loc[mask, "actual_total"] = -9999.0
        altered = apply_walk_forward_adaptive_four_factors(changed, **kwargs)
        cols = ["v6_learned_margin", "v6_learned_total", "v6_margin_alpha", "v6_total_alpha"]
        pd.testing.assert_frame_equal(
            baseline.loc[mask, cols].reset_index(drop=True),
            altered.loc[mask, cols].reset_index(drop=True),
        )

    def test_margin_and_total_tune_on_independent_samples(self):
        frame = self._frame()
        frame.loc[0, TOTAL_FEATURES] = np.nan
        result = apply_walk_forward_adaptive_four_factors(
            frame, minimum_prior_games=150, minimum_tuning_training_games=100
        )
        target = result[result["date"].eq(frame["date"].iloc[-1])]
        self.assertEqual(int(target.iloc[0]["v6_margin_training_games"]), 239)
        self.assertEqual(int(target.iloc[0]["v6_total_training_games"]), 238)
        self.assertEqual(set(target["v6_margin_status"]), {"APPLIED"})
        self.assertEqual(set(target["v6_total_status"]), {"APPLIED"})

    def test_insufficient_chronological_history_fails_closed(self):
        frame = self._frame(120)
        result = apply_walk_forward_adaptive_four_factors(
            frame, minimum_prior_games=100, minimum_tuning_training_games=100
        )
        target = result[result["date"].eq(frame["date"].iloc[-1])]
        self.assertEqual(set(target["v6_margin_status"]), {"INSUFFICIENT_TUNING_TRAINING_GAMES"})
        self.assertTrue(target["v6_margin_alpha"].isna().all())


if __name__ == "__main__":
    unittest.main()
