import tempfile
import unittest
from pathlib import Path

import pandas as pd

from app.feature_history import append_team_factor_snapshot


class FeatureHistoryTests(unittest.TestCase):
    def test_snapshots_are_append_only_idempotent_and_keep_source_time(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "team_factors_history.csv"
            factors = pd.DataFrame([
                {"team": "Team A", "efg_pct": 52.1, "to_pct": 17.0},
                {"team": "Team B", "efg_pct": 49.8, "to_pct": 19.2},
            ])

            first = append_team_factor_snapshot(
                path, 2027, "2026-12-03T14:00:00Z", factors
            )
            repeated = append_team_factor_snapshot(
                path, 2027, "2026-12-03T14:00:00Z", factors
            )
            later = append_team_factor_snapshot(
                path, 2027, "2026-12-04T14:00:00Z", factors
            )

            self.assertEqual(len(first), 2)
            self.assertEqual(len(repeated), 2)
            self.assertEqual(len(later), 4)
            self.assertEqual(set(later["observed_at_utc"]), {
                "2026-12-03T14:00:00+00:00",
                "2026-12-04T14:00:00+00:00",
            })
            self.assertEqual(set(later["season"]), {2027})

    def test_stale_cache_timestamp_is_not_replaced_by_current_run_time(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "team_factors_history.csv"
            factors = pd.DataFrame([{"team": "Team A", "efg_pct": 50.0}])
            result = append_team_factor_snapshot(
                path, 2027, "2026-11-30T12:00:00Z", factors
            )
            self.assertEqual(
                result.iloc[0]["observed_at_utc"], "2026-11-30T12:00:00+00:00"
            )

    def test_rejects_duplicate_normalized_team_names(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "team_factors_history.csv"
            factors = pd.DataFrame([
                {"team": "Team A", "efg_pct": 50.0},
                {"team": " team   a ", "efg_pct": 51.0},
            ])
            with self.assertRaises(ValueError):
                append_team_factor_snapshot(
                    path, 2027, "2026-12-04T12:00:00Z", factors
                )

    def test_rejects_missing_or_invalid_observation_timestamp(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "team_factors_history.csv"
            factors = pd.DataFrame([{"team": "Team A", "efg_pct": 50.0}])
            with self.assertRaises(ValueError):
                append_team_factor_snapshot(path, 2027, "not-a-time", factors)


if __name__ == "__main__":
    unittest.main()
