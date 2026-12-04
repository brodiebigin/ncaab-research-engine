import tempfile
import unittest
from pathlib import Path

import pandas as pd

from app.backtest import evaluate_first_half_market_probability_history


class FirstHalfBacktestTests(unittest.TestCase):
    def test_first_half_market_evaluator_uses_latest_verified_halftime_revision(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            market_path = root / "model_market_history.csv"
            results_path = root / "first_half_history_v2.csv"
            start = "2026-12-04T23:00:00Z"
            captured = "2026-12-04T22:00:00Z"
            market_rows = []
            for book in ("Book A", "Book B"):
                market_rows.extend([
                    {
                        "game_id": "provider-1", "date": start,
                        "home_team": "Home U", "away_team": "Away U",
                        "book": book, "period": "h1", "market": "spread",
                        "side": "home", "line": -7.5, "home_handicap_line": -7.5,
                        "model_probability": 0.60, "model_version": "v1",
                        "captured_at": captured,
                    },
                    {
                        "game_id": "provider-1", "date": start,
                        "home_team": "Home U", "away_team": "Away U",
                        "book": book, "period": "h1", "market": "total",
                        "side": "over", "line": 70.5,
                        "model_probability": 0.60, "model_version": "v1",
                        "captured_at": captured,
                    },
                    {
                        "game_id": "provider-1", "date": start,
                        "home_team": "Home U", "away_team": "Away U",
                        "book": book, "period": "ft", "market": "spread",
                        "side": "home", "line": -7.5, "home_handicap_line": -7.5,
                        "model_probability": 0.99, "model_version": "v1",
                        "captured_at": captured,
                    },
                ])
            pd.DataFrame(market_rows).to_csv(market_path, index=False)
            pd.DataFrame([
                {
                    "event_id": "espn-1", "date": start,
                    "home_team": "Home University Hawks", "away_team": "Away University Owls",
                    "home_first_half_score": 40, "away_first_half_score": 32,
                    "score_basis": "ESPN_PERIOD_1_FIRST_HALF_ONLY",
                    "observed_at_utc": "2026-12-05T00:10:00Z",
                },
                {
                    "event_id": "espn-1", "date": start,
                    "home_team": "Home U", "away_team": "Away U",
                    "home_first_half_score": 39, "away_first_half_score": 32,
                    "score_basis": "ESPN_PERIOD_1_FIRST_HALF_ONLY",
                    "observed_at_utc": "2026-12-05T01:10:00Z",
                },
                {
                    "event_id": "espn-1", "date": start,
                    "home_team": "Home U", "away_team": "Away U",
                    "home_first_half_score": 99, "away_first_half_score": 99,
                    "score_basis": "LEGACY_PERIOD_SUM_NOT_HALFTIME",
                    "observed_at_utc": "2026-12-05T02:10:00Z",
                },
            ]).to_csv(results_path, index=False)

            detail, summary = evaluate_first_half_market_probability_history(
                market_path, results_path
            )
            self.assertEqual(set(detail["period"]), {"h1"})
            outcomes = dict(zip(detail["market"], detail["outcome"]))
            self.assertEqual(outcomes["spread"], 0)
            self.assertEqual(outcomes["total"], 1)
            self.assertEqual(set(summary["period"]), {"h1"})
            self.assertEqual(int(summary["observations"].sum()), 2)


if __name__ == "__main__":
    unittest.main()
