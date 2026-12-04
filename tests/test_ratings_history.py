import tempfile
import unittest
from pathlib import Path

import pandas as pd

from app.ratings_history import append_ratings_snapshot, select_ratings_snapshot_asof


class RatingsHistoryTests(unittest.TestCase):
    def test_snapshots_are_append_only_idempotent_and_asof_safe(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "ratings_history.csv"
            first = pd.DataFrame([{"team": "Team A", "adjoe": 110, "adjde": 95, "adjt": 68}])
            later = pd.DataFrame([{"team": "Team A", "adjoe": 112, "adjde": 94, "adjt": 69}])
            append_ratings_snapshot(path, 2027, "2026-12-01T12:00:00Z", first)
            append_ratings_snapshot(path, 2027, "2026-12-01T12:00:00Z", first)
            history = append_ratings_snapshot(path, 2027, "2026-12-02T12:00:00Z", later)

            self.assertEqual(len(history), 2)
            before = select_ratings_snapshot_asof(
                history, "team a", 2027, "2026-12-02T12:00:00Z"
            )
            at_latest = select_ratings_snapshot_asof(
                history, "Team A", 2027, "2026-12-02T12:00:00.001Z"
            )
            self.assertEqual(before["adjoe"], 110)
            self.assertEqual(at_latest["adjoe"], 112)

    def test_future_and_wrong_season_snapshots_are_never_selected(self):
        history = pd.DataFrame([
            {"team": "Team A", "season": 2027, "observed_at_utc": "2026-12-04T22:00:00Z", "adjoe": 115},
            {"team": "Team A", "season": 2026, "observed_at_utc": "2026-12-04T13:00:00Z", "adjoe": 105},
        ])
        self.assertIsNone(select_ratings_snapshot_asof(
            history, "Team A", 2027, "2026-12-04T22:00:00Z"
        ))

    def test_invalid_timestamp_and_alias_collision_are_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "ratings_history.csv"
            frame = pd.DataFrame([
                {"team": "Team A", "adjoe": 110},
                {"team": "team a", "adjoe": 111},
            ])
            with self.assertRaises(ValueError):
                append_ratings_snapshot(path, 2027, "not-a-time", frame.iloc[:1])
            with self.assertRaises(ValueError):
                append_ratings_snapshot(path, 2027, "2026-12-04T12:00:00Z", frame)


if __name__ == "__main__":
    unittest.main()
