import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

from app.daily import unwrap_splits
from collectors.playbook import (
    load_splits_cache, save_splits_cache, load_splits_attempt,
    save_splits_attempt, sanitize_splits_error,
)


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


    def test_cache_is_bound_to_the_expected_eastern_slate_date(self):
        now = datetime(2026, 12, 4, 12, 0, tzinfo=timezone.utc)
        with tempfile.TemporaryDirectory() as tmp:
            cache = Path(tmp) / "splits.json"
            meta = Path(tmp) / "splits_meta.json"
            payload = [{"gameId": "game-1"}]
            save_splits_cache(cache, meta, payload, now=now, slate_date="2026-12-04")
            same, state, _ = load_splits_cache(
                cache, meta, now=now, expected_slate_date="2026-12-04"
            )
            self.assertEqual(same, payload)
            self.assertEqual(state, "FRESH")
            other, state, _ = load_splits_cache(
                cache, meta, now=now, expected_slate_date="2026-12-05"
            )
            self.assertIsNone(other)
            self.assertEqual(state, "SLATE_DATE_MISMATCH")

    def test_fresh_empty_response_is_cacheable_for_same_slate(self):
        now = datetime(2026, 12, 4, 12, 0, tzinfo=timezone.utc)
        with tempfile.TemporaryDirectory() as tmp:
            cache = Path(tmp) / "splits.json"
            meta = Path(tmp) / "splits_meta.json"
            save_splits_cache(cache, meta, [], now=now, slate_date="2026-12-04")
            payload, state, age = load_splits_cache(
                cache, meta, now=now, expected_slate_date="2026-12-04"
            )
            self.assertEqual(payload, [])
            self.assertEqual(state, "FRESH")
            self.assertEqual(age, 0.0)

    def test_cache_rejects_non_dictionary_rows(self):
        now = datetime(2026, 12, 4, 12, 0, tzinfo=timezone.utc)
        with tempfile.TemporaryDirectory() as tmp:
            cache = Path(tmp) / "splits.json"
            meta = Path(tmp) / "splits_meta.json"
            cache.write_text('["not-a-game-object"]', encoding="utf-8")
            meta.write_text(
                '{"fetched_at_utc":"2026-12-04T12:00:00+00:00","slate_date":"2026-12-04"}',
                encoding="utf-8",
            )
            payload, state, _ = load_splits_cache(
                cache, meta, now=now, expected_slate_date="2026-12-04"
            )
            self.assertIsNone(payload)
            self.assertEqual(state, "INVALID")

    def test_playbook_error_redaction_and_retry_cooldown(self):
        error = "429 https://api.playbook-api.com/v1/splits?league=NCAAB&api_key=secret-value"
        safe = sanitize_splits_error(error)
        self.assertNotIn("secret-value", safe)
        self.assertIn("api_key=[REDACTED]", safe)

        now = datetime(2026, 12, 4, 12, 0, tzinfo=timezone.utc)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "attempt.json"
            save_splits_attempt(path, now=now, status="ERROR", error=error)
            recent, age = load_splits_attempt(
                path, now=datetime(2026, 12, 4, 17, 0, tzinfo=timezone.utc),
                cooldown_hours=6,
            )
            self.assertEqual(recent["status"], "ERROR")
            self.assertEqual(age, 5.0)
            self.assertNotIn("secret-value", recent["error"])

            expired, age = load_splits_attempt(
                path, now=datetime(2026, 12, 4, 19, 0, tzinfo=timezone.utc),
                cooldown_hours=6,
            )
            self.assertIsNone(expired)
            self.assertEqual(age, 7.0)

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
