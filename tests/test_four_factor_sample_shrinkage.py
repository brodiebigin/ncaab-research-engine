"""Regression tests for V2 Four Factors sample-size safeguards."""

import unittest

import pandas as pd

from collectors.torvik_factors import validate_team_factors
from models.projection import _four_factor_efficiency_adjustment


class FourFactorSampleShrinkageTests(unittest.TestCase):
    def setUp(self):
        self.offense = {
            "efg_pct": 55.0,
            "to_pct": 17.0,
            "or_pct": 30.0,
            "ftr": 0.30,
            "games_played": 3,
        }
        self.opponent = {
            "efg_pct_def": 50.0,
            "to_pct_def": 18.0,
            "dr_pct": 70.0,
            "ftr_def": 0.30,
            "games_played": 4,
        }

    def test_adjustment_is_shrunk_by_smaller_team_sample(self):
        adjustment = _four_factor_efficiency_adjustment(
            self.offense, self.opponent
        )
        # Unshrunk prior is 3.2 points per 100; min(GP)=3 gives 3/(3+3).
        self.assertAlmostEqual(adjustment, 1.6, places=6)

    def test_missing_game_count_blocks_unshrunk_adjustment(self):
        offense = dict(self.offense)
        offense.pop("games_played")
        self.assertIsNone(
            _four_factor_efficiency_adjustment(offense, self.opponent)
        )

    def test_non_positive_game_count_blocks_adjustment(self):
        offense = dict(self.offense, games_played=0)
        self.assertIsNone(
            _four_factor_efficiency_adjustment(offense, self.opponent)
        )

    def test_torvik_game_count_alias_is_normalized(self):
        rows = []
        for index in range(3):
            rows.append({
                "team": f"Team {index}",
                "efg_pct": 55.0,
                "efg_pct_def": 50.0,
                "ftr": 0.30,
                "ftr_def": 0.30,
                "or_pct": 30.0,
                "dr_pct": 70.0,
                "to_pct": 17.0,
                "to_pct_def": 18.0,
                "GP": 8,
            })
        validated = validate_team_factors(pd.DataFrame(rows), minimum_rows=3)
        self.assertTrue(validated["games_played"].eq(8).all())


if __name__ == "__main__":
    unittest.main()
