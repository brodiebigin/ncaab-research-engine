import unittest
from datetime import date
from unittest.mock import patch

from collectors.the_odds_api import normalize_events, fetch_odds
from models.projection import grade_market_rows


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

    @patch("collectors.the_odds_api.get_json")
    def test_fetch_uses_local_slate_bounds_and_preserves_provider_quote_time(self, mock_get):
        mock_get.return_value = [{
            "id": "event-local-date",
            "commence_time": "2026-12-05T01:00:00Z",
            "home_team": "Home",
            "away_team": "Away",
            "bookmakers": [{
                "title": "Book",
                "markets": [{
                    "key": "totals",
                    "last_update": "2026-12-04T22:15:00Z",
                    "outcomes": [
                        {"name": "Over", "price": -110, "point": 150.5},
                        {"name": "Under", "price": -110, "point": 150.5},
                    ],
                }],
            }],
        }]
        rows, meta = fetch_odds("test-key", date(2026, 12, 4), "America/Chicago")
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0]["captured_at"], "2026-12-04T22:15:00+00:00")
        self.assertEqual(meta["status"], "OK")
        params = mock_get.call_args.kwargs["params"]
        self.assertEqual(params["commenceTimeFrom"], "2026-12-04T06:00:00+00:00")
        self.assertEqual(params["commenceTimeTo"], "2026-12-05T05:59:59.999999+00:00")

    @patch("collectors.the_odds_api.get_json")
    def test_request_errors_never_expose_api_key_or_request_url(self, mock_get):
        class Response:
            status_code = 422

        class RequestFailure(Exception):
            response = Response()

        mock_get.side_effect = RequestFailure(
            "422 Client Error: Unprocessable Entity for url: "
            "https://example.test/odds?apiKey=super-secret"
        )
        with self.assertRaises(RuntimeError) as caught:
            fetch_odds("super-secret", date(2026, 12, 4))
        self.assertIn("HTTP 422", str(caught.exception))
        self.assertNotIn("super-secret", str(caught.exception))
        self.assertNotIn("apiKey", str(caught.exception))
        self.assertNotIn("https://", str(caught.exception))

    def test_normalized_quotes_flow_through_market_grader_as_american_odds(self):
        projection = {
            "projected_margin_home": 5.0,
            "projected_total": 145.0,
            "projected_home": 75.0,
            "projected_away": 70.0,
        }
        rows = [
            {"period": "ft", "market": "moneyline", "side": "home",
             "odds": -120, "odds_format": "american"},
            {"period": "ft", "market": "spread", "side": "home",
             "line": -2.5, "line_convention": "selected_side",
             "odds": -110, "odds_format": "american"},
            {"period": "ft", "market": "total", "side": "over",
             "line": 140.5, "odds": -105, "odds_format": "american"},
        ]
        graded = grade_market_rows(projection, rows)
        self.assertEqual(len(graded), 3)
        self.assertTrue(all(row["odds_format"] == "american" for row in graded))
        self.assertTrue(all(row["model_probability"] > 0 for row in graded))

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
