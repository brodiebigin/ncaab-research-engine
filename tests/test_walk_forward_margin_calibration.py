import unittest

import pandas as pd

from app.ratings_history import _apply_walk_forward_linear_margin_calibration


class WalkForwardMarginCalibrationTests(unittest.TestCase):
    def _history(self, current_rows=None, prior_games=110):
        rows = []
        for i in range(prior_games):
            prediction = float((i % 21) - 10)
            rows.append({
                "date": "2026-11-01",
                "projected_margin_home": prediction,
                "v2_projected_margin_home": prediction,
                "actual_margin_home": 3.0 + 2.0 * prediction,
            })
        rows.extend(current_rows or [{
            "date": "2026-11-02",
            "projected_margin_home": 4.0,
            "v2_projected_margin_home": 4.0,
            "actual_margin_home": 100.0,
        }])
        return pd.DataFrame(rows)

    def test_uses_only_prior_dates_and_applies_conservative_shrinkage(self):
        history = self._history()
        calibrated = _apply_walk_forward_linear_margin_calibration(
            history, "v2_projected_margin_home", "v2_margin_calibration"
        )
        current = calibrated[calibrated["date"] == "2026-11-02"].iloc[0]

        self.assertEqual(current["v2_margin_calibration_calibration_training_games"], 110)
        self.assertAlmostEqual(current["v2_margin_calibration_calibration_slope"], 2.0)
        self.assertAlmostEqual(current["v2_margin_calibration_calibration_intercept"], 3.0)
        self.assertAlmostEqual(
            current["v2_margin_calibration_calibrated_projected_margin_home"], 7.5
        )
        self.assertAlmostEqual(current["v2_projected_margin_home"], 4.0)

    def test_same_day_outcomes_do_not_change_same_day_calibration(self):
        first = self._history()
        second = self._history(current_rows=[
            {
                "date": "2026-11-02",
                "projected_margin_home": 4.0,
                "v2_projected_margin_home": 4.0,
                "actual_margin_home": 100.0,
            },
            {
                "date": "2026-11-02",
                "projected_margin_home": -3.0,
                "v2_projected_margin_home": -3.0,
                "actual_margin_home": -999.0,
            },
        ])
        a = _apply_walk_forward_linear_margin_calibration(
            first, "v2_projected_margin_home", "v2_margin_calibration"
        )
        b = _apply_walk_forward_linear_margin_calibration(
            second, "v2_projected_margin_home", "v2_margin_calibration"
        )
        self.assertAlmostEqual(
            a.iloc[-1]["v2_margin_calibration_calibrated_projected_margin_home"],
            b.iloc[-2]["v2_margin_calibration_calibrated_projected_margin_home"],
        )

    def test_margin_calibration_adjustment_is_capped(self):
        history = self._history(current_rows=[{
            "date": "2026-11-02",
            "projected_margin_home": 100.0,
            "v2_projected_margin_home": 100.0,
            "actual_margin_home": 100.0,
        }])
        calibrated = _apply_walk_forward_linear_margin_calibration(
            history, "v2_projected_margin_home", "v2_margin_calibration",
            max_adjustment_points=5.0,
        )
        current = calibrated[calibrated["date"] == "2026-11-02"].iloc[0]
        self.assertEqual(current["v2_margin_calibration_calibration_adjustment_points"], 5.0)
        self.assertEqual(
            current["v2_margin_calibration_calibrated_projected_margin_home"], 105.0
        )


    def test_insufficient_prior_sample_leaves_projection_unchanged(self):
        history = self._history(prior_games=50)
        calibrated = _apply_walk_forward_linear_margin_calibration(
            history, "v2_projected_margin_home", "v2_margin_calibration"
        )
        current = calibrated[calibrated["date"] == "2026-11-02"].iloc[0]
        self.assertEqual(current["v2_margin_calibration_calibration_training_games"], 50)
        self.assertAlmostEqual(
            current["v2_margin_calibration_calibrated_projected_margin_home"], 4.0
        )


if __name__ == "__main__":
    unittest.main()
