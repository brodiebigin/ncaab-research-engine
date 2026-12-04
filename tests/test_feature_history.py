import tempfile
import unittest
from pathlib import Path

import pandas as pd

from app.feature_history import (
    append_team_factor_snapshot,
    select_team_factor_snapshot_asof,
)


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

    def test_out_of_order_source_snapshot_is_appended_and_remains_asof_eligible(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "team_factors_history.csv"
            later = pd.DataFrame([
                {"team": "Team A", "efg_pct": 52.0},
                {"team": "Team B", "efg_pct": 49.0},
            ])
            earlier = pd.DataFrame([
                {"team": "Team A", "efg_pct": 50.0},
            ])
            append_team_factor_snapshot(
                path, 2027, "2026-12-04T14:37:17.737573+00:00", later
            )
            combined = append_team_factor_snapshot(
                path, 2027, "2026-12-04T11:31:22+00:00", earlier
            )
            earlier_rows = combined[
                combined["observed_at_utc"].eq("2026-12-04T11:31:22+00:00")
            ]
            self.assertEqual(len(combined), 3)
            self.assertEqual(len(earlier_rows), 1)
            selected = select_team_factor_snapshot_asof(
                combined, "Team A", 2027, "2026-12-04T12:00:00Z"
            )
            self.assertEqual(selected["efg_pct"], 50.0)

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



    def test_asof_selection_uses_latest_snapshot_strictly_before_tip(self):
        history = pd.DataFrame([
            {"season": 2027, "team": "Team A", "observed_at_utc": "2026-12-03T14:00:00Z", "efg_pct": 50.0},
            {"season": 2027, "team": "team a", "observed_at_utc": "2026-12-04T14:00:00Z", "efg_pct": 52.0},
            {"season": 2027, "team": "team   a", "observed_at_utc": "2026-12-04T16:00:00Z", "efg_pct": 53.0},
            {"season": 2027, "team": "Team A", "observed_at_utc": "2026-12-04T22:00:00Z", "efg_pct": 55.0},
            {"season": 2026, "team": "Team A", "observed_at_utc": "2026-12-04T13:00:00Z", "efg_pct": 48.0},
        ])
        selected = select_team_factor_snapshot_asof(
            history, " Team A ", 2027, "2026-12-04T22:00:00Z"
        )
        self.assertEqual(selected["efg_pct"], 53.0)
        self.assertEqual(selected["observed_at_utc"], "2026-12-04T16:00:00Z")

    def test_asof_selection_uses_canonical_ncaab_team_aliases(self):
        history = pd.DataFrame([
            {"season": 2027, "team": "Sam Houston St", "observed_at_utc": "2026-12-04T14:00:00Z", "efg_pct": 52.0},
        ])
        selected = select_team_factor_snapshot_asof(
            history, "Sam Houston", 2027, "2026-12-04T15:00:00Z"
        )
        self.assertIsNotNone(selected)
        self.assertEqual(selected["team"], "Sam Houston St")

    def test_append_rejects_duplicate_canonical_team_aliases(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "team_factors_history.csv"
            factors = pd.DataFrame([
                {"team": "Sam Houston", "efg_pct": 50.0},
                {"team": "Sam Houston St", "efg_pct": 51.0},
            ])
            with self.assertRaises(ValueError):
                append_team_factor_snapshot(
                    path, 2027, "2026-12-04T12:00:00Z", factors
                )

    def test_asof_selection_returns_none_when_no_prior_snapshot_exists(self):
        history = pd.DataFrame([
            {"season": 2027, "team": "Team A", "observed_at_utc": "2026-12-04T22:00:00Z", "efg_pct": 55.0},
        ])
        self.assertIsNone(select_team_factor_snapshot_asof(
            history, "Team A", 2027, "2026-12-04T22:00:00Z"
        ))

if __name__ == "__main__":
    unittest.main()
