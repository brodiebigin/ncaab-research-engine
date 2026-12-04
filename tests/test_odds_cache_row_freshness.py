import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

from collectors.odds_cache import load_same_day_odds


class OddsCachePerQuoteFreshnessTests(unittest.TestCase):
    def test_fresh_latest_row_does_not_make_stale_quotes_current(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "odds.csv"
            pd.DataFrame([
                {"game_id": "fresh", "captured_at": "2026-12-04T21:50:00Z", "odds": 1.91},
                {"game_id": "stale", "captured_at": "2026-12-04T20:00:00Z", "odds": 1.95},
            ]).to_csv(path, index=False)
            result = load_same_day_odds(
                path, datetime(2026, 12, 4, 22, 0, tzinfo=timezone.utc),
                max_age_hours=0.75,
            )
        self.assertEqual([row["game_id"] for row in result["rows"]], ["fresh"])
        self.assertEqual(result["accepted_quote_count"], 1)
        self.assertEqual(result["rejected_quote_count"], 1)

    def test_invalid_timestamp_row_is_never_returned_with_fresh_quote(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "odds.csv"
            pd.DataFrame([
                {"game_id": "fresh", "captured_at": "2026-12-04T21:50:00Z", "odds": 1.91},
                {"game_id": "unknown", "captured_at": "not-a-timestamp", "odds": 1.95},
            ]).to_csv(path, index=False)
            result = load_same_day_odds(
                path, datetime(2026, 12, 4, 22, 0, tzinfo=timezone.utc),
                max_age_hours=0.75,
            )
        self.assertEqual([row["game_id"] for row in result["rows"]], ["fresh"])
        self.assertEqual(result["rejected_quote_count"], 1)

    def test_future_dated_quote_is_filtered_without_discarding_fresh_quote(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "odds.csv"
            pd.DataFrame([
                {"game_id": "fresh", "captured_at": "2026-12-04T21:50:00Z", "odds": 1.91},
                {"game_id": "future", "captured_at": "2026-12-04T22:05:00Z", "odds": 1.95},
            ]).to_csv(path, index=False)
            result = load_same_day_odds(
                path, datetime(2026, 12, 4, 22, 0, tzinfo=timezone.utc),
                max_age_hours=0.75,
            )
        self.assertEqual([row["game_id"] for row in result["rows"]], ["fresh"])
        self.assertEqual(result["rejected_quote_count"], 1)


if __name__ == "__main__":
    unittest.main()
