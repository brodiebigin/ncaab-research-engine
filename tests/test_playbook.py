import unittest

from app.daily import unwrap_splits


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


if __name__ == "__main__":
    unittest.main()
