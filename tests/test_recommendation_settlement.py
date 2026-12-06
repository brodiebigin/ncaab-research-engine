import tempfile
import unittest
from pathlib import Path

import pandas as pd

from app.recommendation_ledger import append_recommendation_events
from app.recommendation_settlement import settle_recommendation_ledger
from app.settle import _game_key, _settle, _valid_final_score


def recommendation(**overrides):
    row = {
        "event_id": "rec-event-1",
        "recommendation_id": "rec-1",
        "event_type": "recommendation",
        "recorded_at_utc": "2026-12-01T12:00:00Z",
        "game_date": "2026-12-01",
        "game_id": "game-1",
        "away_team": "Away U",
        "home_team": "Home U",
        "purpose": "straight_bet",
        "bucket": "official",
        "market": "moneyline",
        "period": "ft",
        "side": "home",
        "book": "Book",
        "odds": "-150",
        "odds_format": "american",
        "quote_timestamp_utc": "2026-12-01T11:59:00Z",
        "stake_units": "1",
    }
    row.update(overrides)
    return row


class RecommendationSettlementTests(unittest.TestCase):
    def test_settles_verified_full_game_recommendation_and_is_idempotent(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "recommendation_events.csv"
            appended = append_recommendation_events(path, [recommendation()])
            self.assertEqual(appended["appended"], 1)
            stored = pd.read_csv(path, dtype=str).fillna("").iloc[0].to_dict()
            self.assertEqual(stored["game_id"], "game-1")
            self.assertEqual(stored["event_type"], "recommendation")
            self.assertEqual(stored["period"], "ft")
            self.assertEqual(stored["purpose"], "straight_bet")
            self.assertEqual(_game_key(stored["game_id"]), "game-1")
            score = {"home_score": 80, "away_score": 70}
            self.assertTrue(_valid_final_score(score))
            normalized = dict(stored)
            normalized["line"] = None
            self.assertEqual(_settle(normalized, score), "win")
            scores = {"game-1": score}
            first = settle_recommendation_ledger(path, scores)
            second = settle_recommendation_ledger(path, scores)
            saved = pd.read_csv(path, dtype=str).fillna("")
            settlements = saved[saved["event_type"] == "settlement"]
            self.assertEqual(len(first), 1)
            self.assertEqual(first[0]["result"], "WIN")
            self.assertAlmostEqual(float(first[0]["profit_units"]), 0.6667)
            self.assertEqual(second, [])
            self.assertEqual(len(settlements), 1)

    def test_does_not_settle_first_half_or_unmatched_game(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "recommendation_events.csv"
            append_recommendation_events(path, [
                recommendation(event_id="r1", recommendation_id="r1", period="h1"),
                recommendation(event_id="r2", recommendation_id="r2", game_id="missing"),
            ])
            updates = settle_recommendation_ledger(
                path, {"game-1": {"home_score": 80, "away_score": 70}}
            )
            self.assertEqual(updates, [])
            saved = pd.read_csv(path, dtype=str).fillna("")
            self.assertEqual((saved["event_type"] == "settlement").sum(), 0)

    def test_revised_score_creates_new_immutable_settlement(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "recommendation_events.csv"
            append_recommendation_events(path, [recommendation()])
            settle_recommendation_ledger(
                path, {"game-1": {"home_score": 80, "away_score": 70}}
            )
            updates = settle_recommendation_ledger(
                path, {"game-1": {"home_score": 65, "away_score": 70}}
            )
            saved = pd.read_csv(path, dtype=str).fillna("")
            settlements = saved[saved["event_type"] == "settlement"]
            self.assertEqual(len(settlements), 2)
            self.assertEqual(updates[0]["result"], "LOSS")


if __name__ == "__main__":
    unittest.main()
