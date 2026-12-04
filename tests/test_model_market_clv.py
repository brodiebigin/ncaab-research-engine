import tempfile
import unittest
from pathlib import Path
import pandas as pd
from app.model_market_clv import build_model_market_clv

class ModelMarketCLVTests(unittest.TestCase):
    def row(self,side,line,odds,at,market="total",model="v1",book="A"):
        return {"game_id":"g","date":"2026-12-05T01:00:00Z","home_team":"Home U","away_team":"Away U",
          "book":book,"period":"ft","market":market,"side":side,"line":line,"odds":odds,
          "odds_format":"american","captured_at":at,"model_probability":.55 if side in ("over","home") else .45,
          "edge_probability":.03 if side in ("over","home") else -.03,"model_version":model}
    def run_rows(self,rows):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"m.csv"; pd.DataFrame(rows).to_csv(p,index=False); return build_model_market_clv(p)
    def test_paired_no_vig_and_point_clv(self):
        rows=[self.row("over",140.5,-110,"2026-12-04T18:00:00Z"),self.row("under",140.5,-110,"2026-12-04T18:00:00Z"),
          self.row("over",141.5,-120,"2026-12-05T00:30:00Z"),self.row("under",141.5,100,"2026-12-05T00:30:00Z")]
        result,summary=self.run_rows(rows); self.assertEqual(len(result),1)
        self.assertAlmostEqual(result.iloc[0].point_clv,1.0)
        self.assertTrue(pd.isna(result.iloc[0].no_vig_probability_clv))
        self.assertTrue(pd.isna(result.iloc[0].entry_no_vig_probability))
        self.assertTrue(pd.isna(result.iloc[0].close_no_vig_probability))
        self.assertEqual(int(summary.iloc[0].point_clv_observations),1)
        self.assertEqual(summary.iloc[0].status,"INSUFFICIENT_SAMPLE")
        self.assertFalse(bool(summary.iloc[0].true_close_verified))
        self.assertFalse(bool(summary.iloc[0].bet_roi_inferred))
    def test_same_line_odds_change_reports_no_vig_probability_clv(self):
        rows=[self.row("over",140.5,-110,"2026-12-04T18:00:00Z"),self.row("under",140.5,-110,"2026-12-04T18:00:00Z"),
          self.row("over",140.5,-120,"2026-12-05T00:30:00Z"),self.row("under",140.5,100,"2026-12-05T00:30:00Z")]
        result,summary=self.run_rows(rows)
        self.assertEqual(len(result),1)
        self.assertGreater(result.iloc[0].no_vig_probability_clv,0)
        self.assertAlmostEqual(result.iloc[0].point_clv,0.0)
        self.assertEqual(int(summary.iloc[0].no_vig_probability_observations),1)

    def test_multiple_books_count_as_one_game_in_summary(self):
        rows=[self.row("over",140.5,-110,"2026-12-04T18:00:00Z",book="A"),
          self.row("under",140.5,-110,"2026-12-04T18:00:00Z",book="A"),
          self.row("over",140.5,-105,"2026-12-04T18:00:00Z",book="B"),
          self.row("under",140.5,-115,"2026-12-04T18:00:00Z",book="B"),
          self.row("over",140.5,-120,"2026-12-05T00:30:00Z",book="A"),
          self.row("under",140.5,100,"2026-12-05T00:30:00Z",book="A"),
          self.row("over",140.5,-125,"2026-12-05T00:30:00Z",book="B"),
          self.row("under",140.5,105,"2026-12-05T00:30:00Z",book="B")]
        result,summary=self.run_rows(rows)
        self.assertEqual(len(result),2)
        self.assertEqual(int(summary.iloc[0].observations),1)
        self.assertEqual(int(summary.iloc[0].book_level_rows),2)

    def test_stale_close_excluded(self):
        rows=[self.row("over",140.5,-110,"2026-12-04T18:00:00Z"),self.row("under",140.5,-110,"2026-12-04T18:00:00Z"),
          self.row("over",141.5,-110,"2026-12-04T22:00:00Z"),self.row("under",141.5,-110,"2026-12-04T22:00:00Z")]
        result,summary=self.run_rows(rows); self.assertTrue(result.empty); self.assertTrue(summary.empty)
    def test_one_snapshot_is_not_zero_clv(self):
        rows=[self.row("over",140.5,-110,"2026-12-05T00:30:00Z"),self.row("under",140.5,-110,"2026-12-05T00:30:00Z")]
        result,summary=self.run_rows(rows); self.assertTrue(result.empty); self.assertTrue(summary.empty)
    def test_other_book_cannot_supply_close(self):
        rows=[self.row("over",140.5,-110,"2026-12-04T18:00:00Z"),self.row("under",140.5,-110,"2026-12-04T18:00:00Z"),
          self.row("over",141.5,-110,"2026-12-05T00:30:00Z",book="B"),self.row("under",141.5,-110,"2026-12-05T00:30:00Z",book="B")]
        result,_=self.run_rows(rows); self.assertTrue(result.empty)
    def test_post_tip_quote_excluded(self):
        rows=[self.row("over",140.5,-110,"2026-12-04T18:00:00Z"),self.row("under",140.5,-110,"2026-12-04T18:00:00Z"),
          self.row("over",141.5,-110,"2026-12-05T01:01:00Z"),self.row("under",141.5,-110,"2026-12-05T01:01:00Z")]
        result,_=self.run_rows(rows); self.assertTrue(result.empty)
    def test_spread_point_clv_is_oriented_to_selected_side(self):
        # Provider spread line is the home-team handicap for both sides.
        # Moving from home -4.5 to -5.5 benefits home, but worsens away +4.5.
        rows = [
            {**self.row("away", -4.5, -110, "2026-12-04T18:00:00Z", market="spread"),
             "model_probability": .55, "edge_probability": .03},
            {**self.row("home", -4.5, -110, "2026-12-04T18:00:00Z", market="spread"),
             "model_probability": .45, "edge_probability": -.03},
            {**self.row("away", -5.5, -120, "2026-12-05T00:30:00Z", market="spread"),
             "model_probability": .55, "edge_probability": .03},
            {**self.row("home", -5.5, 100, "2026-12-05T00:30:00Z", market="spread"),
             "model_probability": .45, "edge_probability": -.03},
        ]
        result, _ = self.run_rows(rows)
        self.assertEqual(len(result), 1)
        self.assertEqual(result.iloc[0].side, "away")
        self.assertAlmostEqual(result.iloc[0].point_clv, -1.0)

    def test_moneyline_probability_clv_without_point_clv(self):
        rows=[self.row("home",None,-110,"2026-12-04T18:00:00Z",market="moneyline"),self.row("away",None,-110,"2026-12-04T18:00:00Z",market="moneyline"),
          self.row("home",None,-120,"2026-12-05T00:30:00Z",market="moneyline"),self.row("away",None,100,"2026-12-05T00:30:00Z",market="moneyline")]
        result,_=self.run_rows(rows); self.assertEqual(len(result),1); self.assertTrue(pd.isna(result.iloc[0].point_clv))
        self.assertGreater(result.iloc[0].no_vig_probability_clv,0)

if __name__=="__main__": unittest.main()
