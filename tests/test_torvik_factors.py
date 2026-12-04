import unittest
import pandas as pd

from collectors.torvik_factors import validate_team_factors


class TorvikFourFactorsTests(unittest.TestCase):
    def test_validates_and_normalizes_four_factors(self):
        rows = []
        for index in range(300):
            rows.append({
                "team": f"Team {index}", "efg_pct": 50.0, "efg_pct_def": 48.0,
                "ftr": 0.32, "ftr_def": 0.28, "or_pct": 31.0, "dr_pct": 70.0,
                "to_pct": 17.0, "to_pct_def": 19.0, "fg3_pct": 35.0,
                "fg3_pct_def": 33.0, "fg2_pct": 52.0, "fg2_pct_def": 49.0,
            })
        result = validate_team_factors(pd.DataFrame(rows))
        self.assertEqual(len(result), 300)
        self.assertEqual(result.loc[0, "efg_pct"], 50.0)
        self.assertEqual(result.loc[0, "to_pct_def"], 19.0)

    def test_rejects_incomplete_or_duplicate_exports(self):
        incomplete = pd.DataFrame([{
            "team": "Only Team", "efg_pct": 50, "efg_pct_def": 49,
            "ftr": .3, "ftr_def": .2, "or_pct": 30, "dr_pct": 70,
            "to_pct": 18,
        }])
        with self.assertRaises(ValueError):
            validate_team_factors(incomplete, minimum_rows=1)
        duplicate = pd.DataFrame([{
            "team": "Team A", "efg_pct": 50, "efg_pct_def": 49,
            "ftr": .3, "ftr_def": .2, "or_pct": 30, "dr_pct": 70,
            "to_pct": 18, "to_pct_def": 19,
        }] * 2)
        with self.assertRaises(ValueError):
            validate_team_factors(duplicate, minimum_rows=1)


if __name__ == "__main__":
    unittest.main()
