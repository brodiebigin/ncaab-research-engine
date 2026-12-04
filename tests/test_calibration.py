import unittest
import pandas as pd

from app.calibration import build_calibration_diagnostics


class CalibrationDiagnosticsTests(unittest.TestCase):
    def test_fixed_width_bins_and_summary_exclude_pushes_and_invalid_rows(self):
        detail = pd.DataFrame([
            {"model_version": "v1", "market": "spread", "model_probability": 0.10, "outcome": 0},
            {"model_version": "v1", "market": "spread", "model_probability": 0.20, "outcome": 1},
            {"model_version": "v1", "market": "spread", "model_probability": 1.00, "outcome": 1},
            {"model_version": "v1", "market": "spread", "model_probability": 0.50, "outcome": None},
            {"model_version": "v1", "market": "spread", "model_probability": 1.20, "outcome": 1},
        ])
        bins, summary = build_calibration_diagnostics(
            detail, period="full_game", bin_count=5, minimum_bin_sample=2
        )
        self.assertEqual(int(summary.iloc[0]["observations"]), 3)
        self.assertEqual(int(summary.iloc[0]["populated_bins"]), 3)
        self.assertEqual(int(summary.iloc[0]["underpowered_bins"]), 3)
        self.assertEqual(int(bins.iloc[-1]["bin_index"]), 4)
        self.assertEqual(bins.iloc[-1]["bin_upper"], 1.0)
        self.assertEqual(summary.iloc[0]["status"], "INSUFFICIENT_SAMPLE")
        self.assertFalse(bool(summary.iloc[0]["parameter_fitting"]))
        self.assertEqual(int(summary.iloc[0]["wins"]), 2)
        self.assertEqual(int(summary.iloc[0]["losses"]), 1)
        self.assertGreaterEqual(float(summary.iloc[0]["brier_score"]), 0.0)
        self.assertGreaterEqual(float(summary.iloc[0]["log_loss"]), 0.0)
        self.assertEqual(int(summary.iloc[0]["minimum_group_sample"]), 100)
        self.assertIsNone(summary.iloc[0]["calibration_slope"])
        self.assertEqual(summary.iloc[0]["slope_intercept_status"], "INSUFFICIENT_SAMPLE")

    def test_empty_or_missing_schema_returns_empty_outputs(self):
        bins, summary = build_calibration_diagnostics(pd.DataFrame())
        self.assertTrue(bins.empty)
        self.assertTrue(summary.empty)

    def test_calibration_in_large_and_ece_are_weighted(self):
        detail = pd.DataFrame([
            {"model_version": "v1", "market": "moneyline", "model_probability": 0.80, "outcome": 1},
            {"model_version": "v1", "market": "moneyline", "model_probability": 0.80, "outcome": 1},
            {"model_version": "v1", "market": "moneyline", "model_probability": 0.40, "outcome": 0},
        ])
        _, summary = build_calibration_diagnostics(detail, bin_count=2, minimum_bin_sample=1)
        row = summary.iloc[0]
        self.assertAlmostEqual(row["calibration_in_large"], 0.0)
        self.assertAlmostEqual(row["expected_calibration_error"], 0.266667, places=5)
        self.assertEqual(row["status"], "INSUFFICIENT_SAMPLE")
        self.assertAlmostEqual(row["brier_score"], 0.08, places=6)
        self.assertGreater(row["log_loss"], 0.0)
        self.assertFalse(bool(row["parameter_fitting"]))

    def test_slope_intercept_are_diagnostic_only_and_sample_gated(self):
        rows = []
        for probability, wins in [(0.2, 5), (0.4, 10), (0.6, 15), (0.8, 20)]:
            for index in range(25):
                rows.append({"model_version": "v1", "market": "spread", "model_probability": probability, "outcome": 1 if index < wins else 0})
        _, summary = build_calibration_diagnostics(pd.DataFrame(rows))
        row = summary.iloc[0]
        self.assertEqual(int(row["observations"]), 100)
        self.assertEqual(row["slope_intercept_status"], "DIAGNOSTIC_ONLY")
        self.assertAlmostEqual(float(row["calibration_intercept"]), 0.0, delta=0.05)
        self.assertAlmostEqual(float(row["calibration_slope"]), 1.0, delta=0.1)
        self.assertFalse(bool(row["parameter_fitting"]))

    def test_invalid_thresholds_raise(self):
        with self.assertRaises(ValueError):
            build_calibration_diagnostics(pd.DataFrame(), bin_count=0)

if __name__ == "__main__":
    unittest.main()
