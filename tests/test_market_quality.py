import unittest
from datetime import datetime, timezone

from collectors.market_quality import build_market_quality, market_quality_feed_status


class MarketQualityTests(unittest.TestCase):
    NOW = datetime(2026, 12, 4, 3, 0, tzinfo=timezone.utc)

    def row(self, book, line=4.5, odds=-110, captured="2026-12-04T02:50:00Z",
            market="spread", side="home", odds_format="american"):
        return {
            "game_id": "g1", "home_team": "Home U", "away_team": "Away U",
            "book": book, "period": "ft", "market": market, "side": side,
            "line": line, "odds": odds, "odds_format": odds_format,
            "captured_at": captured,
        }

    def test_best_available_price_and_consensus_are_computed_by_side(self):
        rows = [
            self.row("Book A", odds=-115),
            self.row("Book B", odds=-105),
        ]
        result = build_market_quality(rows, now=self.NOW)
        self.assertEqual(len(result), 2)
        self.assertTrue(all(r["book_count"] == 2 for r in result))
        self.assertTrue(all(r["best_available_book"] == "Book B" for r in result))
        self.assertTrue(all(r["consensus_median_line"] == 4.5 for r in result))

    def test_best_price_and_dispersion_are_compared_only_at_identical_lines(self):
        rows = [
            self.row("Book A", line=4.5, odds=105),
            self.row("Book B", line=5.5, odds=120),
            self.row("Book C", line=4.5, odds=-110),
        ]
        result = build_market_quality(rows, now=self.NOW)
        by_book = {r["book"]: r for r in result}
        self.assertEqual(by_book["Book A"]["best_available_book"], "Book A")
        self.assertEqual(by_book["Book A"]["best_available_line"], 4.5)
        self.assertEqual(by_book["Book A"]["comparable_book_count"], 2)
        self.assertEqual(by_book["Book B"]["best_available_book"], "Book B")
        self.assertEqual(by_book["Book B"]["comparable_book_count"], 1)
        self.assertIn("LOW_BOOK_COVERAGE", by_book["Book B"]["market_quality_flags"])
        self.assertLess(by_book["Book A"]["raw_implied_probability_range"], 0.04)
        self.assertEqual(by_book["Book B"]["raw_implied_probability_range"], 0.0)

    def test_stale_moneyline_quotes_are_not_counted_as_current_comparable_books(self):
        rows = [
            self.row("Book A", line=None, odds=1.90, odds_format="decimal", market="moneyline", side="home", captured="2026-12-04T01:00:00Z"),
            self.row("Book B", line=None, odds=2.00, odds_format="decimal", market="moneyline", side="home", captured="2026-12-04T01:05:00Z"),
        ]
        result = build_market_quality(rows, now=self.NOW)
        self.assertEqual(len(result), 2)
        self.assertTrue(all(row["observed_book_count"] == 2 for row in result))
        self.assertTrue(all(row["book_count"] == 0 for row in result))
        self.assertTrue(all(row["comparable_book_count"] == 0 for row in result))
        self.assertTrue(all("STALE_OR_FUTURE_TIMESTAMP" in row["market_quality_flags"] for row in result))

    def test_moneyline_quotes_with_missing_line_are_comparable_across_books(self):
        rows = [
            self.row("Book A", line=None, odds=1.90, odds_format="decimal", market="moneyline", side="home"),
            self.row("Book B", line=None, odds=2.00, odds_format="decimal", market="moneyline", side="home"),
        ]
        result = build_market_quality(rows, now=self.NOW)
        self.assertEqual(len(result), 2)
        self.assertTrue(all(row["comparable_book_count"] == 2 for row in result))
        self.assertTrue(all(row["book_count"] == 2 for row in result))
        self.assertTrue(all("LOW_BOOK_COVERAGE" not in row["market_quality_flags"] for row in result))
        self.assertTrue(all(row["best_available_book"] == "Book B" for row in result))

    def test_flags_line_outlier_and_wide_price_dispersion(self):
        rows = [
            self.row("Book A", line=4.5, odds=-110),
            self.row("Book B", line=6.0, odds=110),
            self.row("Book C", line=4.5, odds=-110),
            self.row("Book D", line=4.5, odds=110),
        ]
        result = build_market_quality(rows, now=self.NOW)
        by_book = {r["book"]: r for r in result}
        self.assertIn("LINE_OUTLIER", by_book["Book B"]["market_quality_flags"])
        self.assertNotIn("WIDE_PRICE_DISPERSION", by_book["Book B"]["market_quality_flags"])
        self.assertIn("WIDE_PRICE_DISPERSION", by_book["Book D"]["market_quality_flags"])

    def test_missing_and_stale_timestamps_are_not_treated_as_fresh(self):
        rows = [
            self.row("Book A", captured=None),
            self.row("Book B", captured="2026-12-04T01:00:00Z"),
        ]
        result = build_market_quality(rows, now=self.NOW)
        by_book = {r["book"]: r for r in result}
        self.assertIn("UNKNOWN_TIMESTAMP", by_book["Book A"]["market_quality_flags"])
        self.assertIn("STALE_OR_FUTURE_TIMESTAMP", by_book["Book B"]["market_quality_flags"])

    def test_duplicate_book_quotes_keep_latest_timestamp(self):
        rows = [
            self.row("Book A", odds=-130, captured="2026-12-04T02:40:00Z"),
            self.row("Book A", odds=-105, captured="2026-12-04T02:55:00Z"),
            self.row("Book B", odds=-110, captured="2026-12-04T02:50:00Z"),
        ]
        result = build_market_quality(rows, now=self.NOW)
        self.assertEqual(len(result), 2)
        book_a = next(r for r in result if r["book"] == "Book A")
        self.assertEqual(book_a["odds"], -105)

    def test_stale_better_price_is_not_called_best_available(self):
        rows = [
            self.row("Fresh A", odds=-110, captured="2026-12-04T02:55:00Z"),
            self.row("Stale B", odds=120, captured="2026-12-04T01:00:00Z"),
        ]
        result = build_market_quality(rows, now=self.NOW)
        self.assertTrue(all(r["best_available_book"] == "Fresh A" for r in result))
        self.assertTrue(all(r["book_count"] == 1 for r in result))
        self.assertTrue(all(r["observed_book_count"] == 2 for r in result))
        stale = next(r for r in result if r["book"] == "Stale B")
        self.assertNotIn("WIDE_PRICE_DISPERSION", stale["market_quality_flags"])

    def test_provider_and_engine_observation_timestamps_are_distinguished(self):
        rows = [
            self.row("Provider", captured="2026-12-04T02:55:00Z"),
            {**self.row("Engine", captured=None), "observed_at": "2026-12-04T02:55:00Z"},
            {**self.row("Unknown", captured=None), "observed_at": None},
        ]
        result = build_market_quality(rows, now=self.NOW)
        by_book = {r["book"]: r for r in result}
        self.assertEqual(by_book["Provider"]["quote_timestamp_basis"], "PROVIDER_CAPTURE_TIMESTAMP")
        self.assertEqual(by_book["Engine"]["quote_timestamp_basis"], "ENGINE_OBSERVATION_TIMESTAMP")
        self.assertIn("ENGINE_OBSERVATION_ONLY", by_book["Engine"]["market_quality_flags"])
        self.assertEqual(by_book["Engine"]["book_count"], 1)
        self.assertEqual(by_book["Unknown"]["quote_timestamp_basis"], "UNKNOWN_TIMESTAMP")
        self.assertIsNone(by_book["Unknown"]["quote_timestamp_utc"])

    def test_feed_status_is_stale_when_no_quotes_are_current(self):
        rows = build_market_quality([
            self.row("Book A", captured="2026-12-04T01:00:00Z"),
            self.row("Book B", captured="2026-12-04T01:05:00Z"),
        ], now=self.NOW)
        self.assertEqual(market_quality_feed_status(rows), "STALE")

    def test_feed_status_flags_unknown_and_low_coverage(self):
        unknown = build_market_quality([self.row("Unknown", captured=None)], now=self.NOW)
        self.assertEqual(market_quality_feed_status(unknown), "STALE")
        fresh = build_market_quality([self.row("Only Book", captured="2026-12-04T02:55:00Z")], now=self.NOW)
        self.assertEqual(market_quality_feed_status(fresh), "CHECK")

    def test_feed_status_ok_only_when_fresh_and_unflagged(self):
        rows = build_market_quality([
            self.row("Book A", captured="2026-12-04T02:55:00Z"),
            self.row("Book B", captured="2026-12-04T02:55:00Z"),
        ], now=self.NOW)
        self.assertEqual(market_quality_feed_status(rows), "OK")

    def test_engine_observation_time_does_not_make_unknown_source_quote_current(self):
        rows = build_market_quality([
            {**self.row("Engine Only", captured=None), "observed_at": "2026-12-04T02:59:00Z"},
        ], now=self.NOW)
        self.assertEqual(len(rows), 1)
        self.assertIn("ENGINE_OBSERVATION_ONLY", rows[0]["market_quality_flags"])
        self.assertEqual(rows[0]["book_count"], 0)
        self.assertIsNone(rows[0]["best_available_book"])
        self.assertEqual(market_quality_feed_status(rows), "STALE")

    def test_single_book_is_explicitly_low_coverage(self):
        result = build_market_quality([self.row("Book A")], now=self.NOW)
        self.assertIn("LOW_BOOK_COVERAGE", result[0]["market_quality_flags"])


if __name__ == "__main__":
    unittest.main()
