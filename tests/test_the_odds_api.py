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


    def test_normalizes_alternate_spreads_and_totals_as_distinct_lines(self):
        events = [{"id": "event-alt", "commence_time": "2026-12-04T23:00:00Z",
                   "home_team": "Home University", "away_team": "Away College",
                   "bookmakers": [{"title": "DraftKings", "markets": [
                       {"key": "alternate_spreads", "last_update": "2026-12-04T20:00:00Z",
                        "outcomes": [{"name": "Home University", "price": -150, "point": -1.5},
                                     {"name": "Away College", "price": 125, "point": 1.5},
                                     {"name": "Home University", "price": 110, "point": -4.5},
                                     {"name": "Away College", "price": -130, "point": 4.5}]},
                       {"key": "alternate_totals", "last_update": "2026-12-04T20:01:00Z",
                        "outcomes": [{"name": "Over", "price": -120, "point": 141.5},
                                     {"name": "Under", "price": 100, "point": 141.5}]}]}]}]
        rows = normalize_events(events)
        self.assertEqual(len(rows), 6)
        self.assertTrue(all(row["is_alternate_line"] for row in rows))
        self.assertEqual({row["market"] for row in rows}, {"spread", "total"})
        graded = grade_market_rows({"projected_margin_home": 3.0, "projected_total": 145.0,
                                    "projected_home": 74.0, "projected_away": 71.0}, rows)
        self.assertEqual(len(graded), 6)

    @patch("collectors.the_odds_api.get_json")
    def test_fetch_alternates_only_requests_candidate_events(self, mock_get):
        mock_get.side_effect = [
            [{"id": "candidate-event", "commence_time": "2026-12-05T01:00:00Z",
              "home_team": "Home University", "away_team": "Away College"},
             {"id": "other-event", "commence_time": "2026-12-05T02:00:00Z",
              "home_team": "Other Home", "away_team": "Other Away"}],
            {"id": "candidate-event", "commence_time": "2026-12-05T01:00:00Z",
             "home_team": "Home University", "away_team": "Away College",
             "bookmakers": [{"title": "Book", "markets": [{
                 "key": "alternate_totals", "last_update": "2026-12-04T22:00:00Z",
                 "outcomes": [{"name": "Over", "price": -110, "point": 140.5},
                              {"name": "Under", "price": -110, "point": 140.5}]}]}]},
        ]
        from collectors.the_odds_api import fetch_alternate_odds
        rows, meta = fetch_alternate_odds("test-key", date(2026, 12, 4),
            [{"home_team": "Home University", "away_team": "Away College"}],
            max_events=4, timezone_name="America/Chicago")
        self.assertEqual(len(rows), 2)
        self.assertEqual(meta["events_requested"], 1)
        self.assertEqual(meta["status"], "OK")
        self.assertEqual(mock_get.call_count, 2)
        self.assertTrue(all(row["is_alternate_line"] for row in rows))

if __name__ == "__main__":
    unittest.main()
