import unittest

from collectors.the_odds_api import normalize_events


class TheOddsApiNormalizerTests(unittest.TestCase):
    def test_normalizes_moneyline_spread_and_total_with_provider_timestamps(self):
        events = [{
            "id": "event-1",
            "commence_time": "2026-12-04T23:00:00Z",
            "home_team": "Home University",
            "away_team": "Away College",
            "bookmakers": [{
                "key": "draftkings",
                "title": "DraftKings",
                "markets": [
                    {
                        "key": "h2h",
                        "last_update": "2026-12-04T20:00:00Z",
                        "outcomes": [
                            {"name": "Home University", "price": -120},
                            {"name": "Away College", "price": 100},
                        ],
                    },
                    {
                        "key": "spreads",
                        "last_update": "2026-12-04T20:01:00Z",
                        "outcomes": [
                            {"name": "Home University", "price": -110, "point": -2.5},
                            {"name": "Away College", "price": -110, "point": 2.5},
                        ],
                    },
                    {
                        "key": "totals",
                        "last_update": "2026-12-04T20:02:00Z",
                        "outcomes": [
                            {"name": "Over", "price": -105, "point": 145.5},
                            {"name": "Under", "price": -115, "point": 145.5},
                        ],
                    },
                ],
            }],
        }]
        rows = normalize_events(events)
        self.assertEqual(len(rows), 6)
        self.assertEqual({row["market"] for row in rows}, {"moneyline", "spread", "total"})
        self.assertTrue(all(row["source"] == "The Odds API" for row in rows))
        self.assertTrue(all(row["odds_format"] == "american" for row in rows))
        self.assertTrue(all(row["captured_at"] for row in rows))
        spread_rows = [row for row in rows if row["market"] == "spread"]
        self.assertEqual({row["line"] for row in spread_rows}, {-2.5, 2.5})
        self.assertTrue(all(row["line_convention"] == "selected_side" for row in spread_rows))

    def test_ignores_unrecognized_team_and_market_outcomes(self):
        events = [{
            "id": "event-2",
            "commence_time": "2026-12-04T23:00:00Z",
            "home_team": "Home",
            "away_team": "Away",
            "bookmakers": [{
                "title": "Book",
                "markets": [{
                    "key": "h2h",
                    "last_update": "2026-12-04T20:00:00Z",
                    "outcomes": [{"name": "Draw", "price": 500}],
                }],
            }],
        }]
        self.assertEqual(normalize_events(events), [])


if __name__ == "__main__":
    unittest.main()
