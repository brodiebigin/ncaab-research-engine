import unittest
import pandas as pd
from collectors.torvik import validate_ratings


class TorvikValidationTests(unittest.TestCase):
    def test_accepts_complete_unique_ratings(self):
        frame = pd.DataFrame([
            {"team": "Team A", "adjoe": "110", "adjde": "95", "adjt": "68"},
            {"team": "Team B", "adjoe": "105", "adjde": "100", "adjt": "66"},
        ])
        result = validate_ratings(frame, minimum_rows=2)
        self.assertEqual(len(result), 2)
        self.assertTrue(pd.api.types.is_numeric_dtype(result["adjoe"]))
        self.assertEqual(float(result.loc[0, "adjoe"]), 110.0)

    def test_rejects_missing_rows_and_duplicate_names(self):
        with self.assertRaises(ValueError):
            validate_ratings(pd.DataFrame([
                {"team": "Team A", "adjoe": 110, "adjde": 95, "adjt": 68}
            ]), minimum_rows=2)
        with self.assertRaises(ValueError):
            validate_ratings(pd.DataFrame([
                {"team": "Team A", "adjoe": 110, "adjde": 95, "adjt": 68},
                {"team": "Team A", "adjoe": 111, "adjde": 96, "adjt": 67},
            ]), minimum_rows=2)


if __name__ == "__main__":
    unittest.main()
