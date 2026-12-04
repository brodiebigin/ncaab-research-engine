import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

from app.daily import unwrap_splits
from collectors.playbook import load_splits_cache, save_splits_cache


class PlaybookSplitTests(unittest.TestCase):
    def test_percent_suffix_is_removed_and_values_are_mapped(self):
        payload = [{
            "gameId": "pbk_1",
            "startTime": "2026-12-03T19:00:00Z",
            "homeTeamName": "Home U",
            "awayTeamName": "Away U",
            "splits": {
                "spread": {
                    "bets": {"homePercent": 58, "awayPercent": 42},
                    "money": {"homePercent": 74, "awayPercent": 26},
                    "source": {"booksUsed": 8},
                },
                "total": {
                    "bets": {"overPercent": 45, "underPercent": 55},
                    "money": {"overPercent": 30, "underPercent": 70},
                    "source": {"booksUsed": 7},
                },
            },
        }]
        rows = unwrap_splits(payload)
        by_side = {(r["market"], r["side"]): r for r in rows}

        self.assertEqual(len(rows), 4)
        self.assertEqual(by_side[("spread", "home")]["ticket_pct"], 58.0)
        self.assertEqual(by_side[("spread", "home")]["money_pct"], 74.0)
        self.assertEqual(by_side[("spread", "home")]["money_minus_ticket_pct"], 16.0)
        self.assertEqual(by_side[("spread", "home")]["signal_type"], "aggregate money-share lead")
        self.assertEqual(by_side[("total", "over")]["money_minus_ticket_pct"], -15.0)
        self.assertEqual(by_side[("total", "over")]["signal_type"], "aggregate ticket-share lead")
        self.assertFalse(by_side[("spread", "home")]["individual_large_wager_verified"])


    def test_playbook_cache_fresh_stale_future_and_expired_states(self):
        now = datetime(2026, 12, 4, 12, 0, tzinfo=timezone.utc)
        with tempfile.TemporaryDirectory() as tmp:
            cache = Path(tmp) / "splits.json"
            meta = Path(tmp) / "splits_meta.json"
            payload = [{"gameId": "game-1"}]
            save_splits_cache(cache, meta, payload, now=now)
            fresh, state, age = load_splits_cache(cache, meta, now=now, max_age_hours=6)
            self.assertEqual(fresh, payload)
            self.assertEqual(state, "FRESH")
            self.assertEqual(age, 0.0)

            stale, state, age = load_splits_cache(
                cache, meta, now=datetime(2026, 12, 4, 20, 0, tzinfo=timezone.utc),
                max_age_hours=6, stale_max_age_hours=168,
            )
            self.assertEqual(stale, payload)
            self.assertEqual(state, "STALE")
            self.assertEqual(age, 8.0)

            future, state, age = load_splits_cache(
                cache, meta, now=datetime(2026, 12, 4, 11, 0, tzinfo=timezone.utc)
            )
            self.assertIsNone(future)
            self.assertEqual(state, "FUTURE_TIMESTAMP")

            expired, state, age = load_splits_cache(
                cache, meta, now=datetime(2026, 12, 12, 12, 0, tzinfo=timezone.utc),
                max_age_hours=6, stale_max_age_hours=168,
            )
            self.assertIsNone(expired)
            self.assertEqual(state, "EXPIRED")

if __name__ == "__main__":
    unittest.main()
