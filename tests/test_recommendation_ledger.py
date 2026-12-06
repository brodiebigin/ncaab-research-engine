import tempfile
import unittest
from pathlib import Path
import pandas as pd

from app.recommendation_ledger import (
    RECOMMENDATION_EVENT_FIELDS,
    append_recommendation_events,
    validate_recommendation_event,
)


def recommendation(**overrides):
    row = {
        "event_id": "evt-001", "recommendation_id": "rec-001",
        "event_type": "recommendation", "recorded_at_utc": "2026-12-06T17:00:00Z",
        "game_date": "2026-12-06", "game_id": "game-1",
        "away_team": "Away U", "home_team": "Home U",
        "purpose": "parlay_leg", "bucket": "b_tier",
        "market": "moneyline", "period": "ft", "side": "home",
        "book": "Book A", "odds": "-250", "odds_format": "american",
        "quote_timestamp_utc": "2026-12-06T16:59:00Z",
        "model_version": "v1", "probability_status": "UNCALIBRATED",
    }
    row.update(overrides)
    return row


class RecommendationLedgerTests(unittest.TestCase):
    def test_schema_has_explicit_purpose_and_exact_price_provenance(self):
        self.assertIn("purpose", RECOMMENDATION_EVENT_FIELDS)
        self.assertIn("quote_timestamp_utc", RECOMMENDATION_EVENT_FIELDS)
        clean = validate_recommendation_event(recommendation())
        self.assertEqual(clean["purpose"], "parlay_leg")
        self.assertEqual(clean["odds"], "-250")

    def test_rejects_naive_or_invalid_recorded_timestamp(self):
        for value in ("2026-12-06T17:00:00", "not-a-time", ""):
            with self.subTest(value=value):
                with self.assertRaisesRegex(ValueError, "recorded_at_utc"):
                    validate_recommendation_event(recommendation(recorded_at_utc=value))

    def test_rejects_quote_timestamp_after_recommendation_timestamp(self):
        with self.assertRaisesRegex(ValueError, "before its quoted price"):
            validate_recommendation_event(recommendation(
                recorded_at_utc="2026-12-06T17:00:00Z",
                quote_timestamp_utc="2026-12-06T17:01:00Z",
            ))

    def test_rejects_recommendation_published_at_or_after_tip(self):
        with self.assertRaisesRegex(ValueError, "before scheduled tip"):
            validate_recommendation_event(recommendation(
                recorded_at_utc="2026-12-06T17:00:00Z",
                quote_timestamp_utc="2026-12-06T16:59:00Z",
                tip_time_utc="2026-12-06T17:00:00Z",
            ))

    def test_rejects_executable_pick_without_quote_timestamp(self):
        with self.assertRaisesRegex(ValueError, "quote_timestamp_utc"):
            validate_recommendation_event(recommendation(quote_timestamp_utc=""))

    def test_rejects_false_calibration_label_without_probability(self):
        with self.assertRaisesRegex(ValueError, "requires a probability"):
            validate_recommendation_event(recommendation(
                probability_status="CALIBRATED", model_probability=""
            ))

    def test_append_is_idempotent_but_conflicting_reuse_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "recommendation_events.csv"
            row = recommendation()
            first = append_recommendation_events(path, [row])
            replay = append_recommendation_events(path, [row])
            self.assertEqual(first["appended"], 1)
            self.assertEqual(replay["appended"], 0)
            self.assertEqual(replay["duplicates"], 1)
            with self.assertRaisesRegex(ValueError, "immutable event_id"):
                append_recommendation_events(path, [recommendation(odds="-300")])
            self.assertEqual(len(pd.read_csv(path)), 1)

    def test_parlay_leg_and_straight_bet_are_distinct_purposes(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "recommendation_events.csv"
            rows = [
                recommendation(event_id="leg-1", recommendation_id="r1", purpose="parlay_leg"),
                recommendation(event_id="straight-1", recommendation_id="r2", purpose="straight_bet", bucket="official"),
            ]
            result = append_recommendation_events(path, rows)
            saved = pd.read_csv(path)
            self.assertEqual(result["appended"], 2)
            self.assertEqual(set(saved["purpose"]), {"parlay_leg", "straight_bet"})


if __name__ == "__main__":
    unittest.main()
