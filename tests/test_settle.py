import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import pandas as pd

from app.settle import settle_all, _profit, _game_key, _settle


class HistoricalSettlementTests(unittest.TestCase):
    def test_game_id_numeric_formats_match(self):
        self.assertEqual(_game_key(123.0), "123")
        self.assertEqual(_game_key("123"), "123")
    def test_spread_settlement_uses_selected_team_line(self):
        score = {"home_score": 78, "away_score": 76}
        self.assertEqual(_settle({"market":"spread","side":"away","line":3.5}, score), "win")
        self.assertEqual(_settle({"market":"spread","side":"home","line":-3.5}, score), "loss")
        self.assertEqual(_settle({"market":"spread","side":"away","line":2.0}, score), "push")
        self.assertEqual(_settle({"market":"spread","side":"away","line":-3.5,
                                  "line_convention":"home_handicap"}, score), "win")

    def test_missing_spread_or_total_line_is_not_settled_as_loss(self):
        score = {"home_score": 80, "away_score": 70}
        self.assertIsNone(_settle({"market":"spread","side":"home","line":None}, score))
        self.assertIsNone(_settle({"market":"total","side":"over","line":None}, score))
        self.assertIsNone(_settle({"market":"total","side":"invalid","line":145.5}, score))

    def test_team_total_settlement(self):
        score = {"home_score": 82, "away_score": 61}
        self.assertEqual(_settle({"market":"team_total_home","side":"over","line":80.5}, score), "win")
        self.assertEqual(_settle({"market":"team_total_away","side":"under","line":62.5}, score), "win")
        self.assertEqual(_settle({"market":"team_total_away","side":"over","line":61.0}, score), "push")

    def test_settlement_falls_back_to_verified_matchup_when_provider_id_differs(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            data, tracker = root / "data", root / "tracker"
            data.mkdir()
            tracker.mkdir()
            pd.DataFrame([{
                "game_id": 999, "status": "final", "home_team": "VCU",
                "away_team": "Coppin St.", "home_score": 80, "away_score": 55,
            }]).to_csv(data / "schedule_history.csv", index=False)
            pd.DataFrame([{
                "date": "2026-12-03", "game_id": 1641409811,
                "home_team": "VCU", "away_team": "Coppin State",
                "market": "spread", "side": "home", "line": -20.5,
                "odds": 1.91, "odds_format": "decimal", "stake_units": 1.0,
                "result": "pending", "profit_units": 0.0,
            }]).to_csv(tracker / "official_picks.csv", index=False)
            for name, headers in [
                ("b_tier_picks.csv", ["game_id", "result", "placed_by_user"]),
                ("user_placed_bets.csv", ["game_id", "result"]),
            ]:
                pd.DataFrame(columns=headers).to_csv(tracker / name, index=False)
            with patch("app.settle.DATA", data), patch("app.settle.TRACKER", tracker):
                updates = settle_all()
            self.assertEqual(len(updates), 1)
            self.assertEqual(updates[0]["result"], "win")

    def test_zero_zero_false_final_is_not_settled_by_id_or_pair(self):
        from app.settle import _valid_final_score
        self.assertFalse(_valid_final_score({"home_score": 0, "away_score": 0}))
        self.assertFalse(_valid_final_score({"home_score": None, "away_score": 70}))
        self.assertTrue(_valid_final_score({"home_score": 1, "away_score": 2}))
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            data, tracker = root / "data", root / "tracker"
            data.mkdir()
            tracker.mkdir()
            pd.DataFrame([{
                "game_id": 123, "status": "final", "home_team": "Home U",
                "away_team": "Away U", "home_score": 0, "away_score": 0,
            }]).to_csv(data / "schedule_history.csv", index=False)
            pd.DataFrame([{
                "game_id": 123, "home_team": "Home U", "away_team": "Away U",
                "market": "moneyline", "side": "home", "odds": -110,
                "stake_units": 1.0, "result": "pending",
            }]).to_csv(tracker / "official_picks.csv", index=False)
            for name, headers in [
                ("b_tier_picks.csv", ["game_id", "result", "placed_by_user"]),
                ("user_placed_bets.csv", ["game_id", "result"]),
            ]:
                pd.DataFrame(columns=headers).to_csv(tracker / name, index=False)
            with patch("app.settle.DATA", data), patch("app.settle.TRACKER", tracker):
                updates = settle_all()
            self.assertEqual(updates, [])
            settled = pd.read_csv(tracker / "official_picks.csv")
            self.assertEqual(settled.loc[0, "result"], "pending")

    def test_decimal_odds_profit(self):
        self.assertAlmostEqual(_profit(0.5, 1.91, "win", "decimal"), 0.455, places=6)
        self.assertAlmostEqual(_profit(0.5, 1.91, "loss", "decimal"), -0.5, places=6)

    def test_uses_persistent_history_for_prior_date_bets(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            data = root / "data"
            tracker = root / "tracker"
            data.mkdir()
            tracker.mkdir()
            pd.DataFrame([{
                "game_id": 123, "status": "final", "home_score": 78,
                "away_score": 70, "date": "12/02/2026"
            }]).to_csv(data / "schedule_history.csv", index=False)
            pd.DataFrame([{
                "date": "12/02/2026", "game_id": 123, "market": "spread",
                "side": "home", "line": -3.5, "odds": -110,
                "stake_units": 1.0, "result": "pending", "profit_units": 0.0
            }]).to_csv(tracker / "official_picks.csv", index=False)
            for name, headers in [
                ("b_tier_picks.csv", ["game_id", "result", "placed_by_user"]),
                ("user_placed_bets.csv", ["game_id", "result"]),
            ]:
                pd.DataFrame(columns=headers).to_csv(tracker / name, index=False)
            with patch("app.settle.DATA", data), patch("app.settle.TRACKER", tracker):
                updates = settle_all()
            self.assertEqual(len(updates), 1)
            self.assertEqual(updates[0]["result"], "win")
            settled = pd.read_csv(tracker / "official_picks.csv")
            self.assertEqual(settled.loc[0, "result"], "win")
            self.assertAlmostEqual(settled.loc[0, "profit_units"], 100/110, places=4)


if __name__ == "__main__":
    unittest.main()
