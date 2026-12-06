import unittest

from app.recommendation_performance import build_recommendation_performance


def rec(recommendation_id, purpose="straight_bet", bucket="official", **overrides):
    row = {
        "event_id": "recommendation-" + recommendation_id,
        "recommendation_id": recommendation_id,
        "event_type": "recommendation",
        "recorded_at_utc": "2026-12-01T12:00:00Z",
        "game_date": "2026-12-01",
        "game_id": "game-" + recommendation_id,
        "away_team": "Away",
        "home_team": "Home",
        "purpose": purpose,
        "bucket": bucket,
        "market": "moneyline",
        "period": "ft",
        "side": "home",
        "book": "Book",
        "odds": "-150",
        "odds_format": "american",
        "quote_timestamp_utc": "2026-12-01T11:59:00Z",
    }
    row.update(overrides)
    return row


def settlement(recommendation_id, result, **overrides):
    row = {
        "event_id": "settlement-" + recommendation_id,
        "recommendation_id": recommendation_id,
        "event_type": "settlement",
        "recorded_at_utc": "2026-12-01T15:00:00Z",
        "result": result,
    }
    row.update(overrides)
    return row


class RecommendationPerformanceTests(unittest.TestCase):
    def test_counts_each_recommendation_once_and_separates_purpose_and_bucket(self):
        rows = [
            rec("a", purpose="likely_winner"),
            rec("b", purpose="parlay_leg", bucket="research"),
            rec("c", purpose="straight_bet", bucket="official"),
            settlement("a", "WIN"),
            settlement("b", "LOSS"),
            settlement("c", "WIN"),
        ]
        summaries, detail = build_recommendation_performance(rows)
        self.assertEqual(len(detail), 3)
        likely = next(x for x in summaries if x["group_by"] == "purpose" and x["category"] == "likely_winner")
        self.assertEqual((likely["wins"], likely["losses"]), (1, 0))
        research = next(x for x in summaries if x["group_by"] == "bucket" and x["category"] == "research")
        self.assertEqual((research["wins"], research["losses"]), (0, 1))

    def test_latest_recommendation_price_snapshot_is_not_double_counted(self):
        rows = [
            rec("a", odds="-140"),
            rec("a", odds="-125", recorded_at_utc="2026-12-01T12:05:00Z"),
            settlement("a", "WIN", recorded_at_utc="2026-12-01T15:00:00Z"),
        ]
        summaries, detail = build_recommendation_performance(rows)
        self.assertEqual(len(detail), 1)
        self.assertEqual(detail[0]["odds"], "-125")
        official = next(x for x in summaries if x["group_by"] == "bucket")
        self.assertEqual(official["recommendations"], 1)

    def test_correction_overrides_result_and_blank_fields_preserve_recorded_profit(self):
        rows = [
            rec("a", stake_units="1"),
            settlement("a", "WIN", profit_units="0.67", stake_units="1"),
            {
                "recommendation_id": "a", "event_type": "correction",
                "recorded_at_utc": "2026-12-01T16:00:00Z", "result": "LOSS", "profit_units": "-1",
            },
        ]
        summaries, detail = build_recommendation_performance(rows)
        self.assertEqual(detail[0]["result"], "LOSS")
        self.assertEqual(detail[0]["profit_units"], -1.0)
        summary = next(x for x in summaries if x["group_by"] == "bucket")
        self.assertEqual(summary["losses"], 1)
        self.assertEqual(summary["profit_units"], -1.0)

    def test_missing_stake_or_profit_never_creates_roi(self):
        rows = [rec("a"), settlement("a", "WIN", profit_units="0.5")]
        summaries, detail = build_recommendation_performance(rows)
        summary = next(x for x in summaries if x["group_by"] == "bucket")
        self.assertEqual(summary["wins"], 1)
        self.assertIsNone(summary["roi_pct"])
        self.assertEqual(summary["units_status"], "INCOMPLETE_UNITS_NOT_ESTIMATED")

    def test_unplaced_b_tier_has_no_official_units_but_preserves_hit_rate(self):
        rows = [
            rec("b", purpose="straight_bet", bucket="b_tier", stake_units="0.5"),
            settlement("b", "WIN", profit_units="0.45", stake_units="0.5"),
        ]
        summaries, detail = build_recommendation_performance(rows)
        summary = next(x for x in summaries if x["group_by"] == "bucket")
        self.assertEqual(summary["wins"], 1)
        self.assertIsNone(detail[0]["profit_units"])
        self.assertIsNone(summary["roi_pct"])
        self.assertEqual(summary["units_status"], "INCOMPLETE_UNITS_NOT_ESTIMATED")

    def test_placed_b_tier_can_record_actual_units(self):
        rows = [
            rec("b", purpose="straight_bet", bucket="b_tier", stake_units="0.5"),
            {
                "recommendation_id": "b", "event_type": "placement",
                "recorded_at_utc": "2026-12-01T12:01:00Z", "placed_by_user": "True",
                "stake_units": "0.5",
            },
            settlement("b", "WIN", profit_units="0.45", stake_units="0.5"),
        ]
        summaries, detail = build_recommendation_performance(rows)
        summary = next(x for x in summaries if x["group_by"] == "bucket")
        self.assertEqual(summary["profit_units"], 0.45)
        self.assertEqual(summary["roi_pct"], 90.0)

    def test_user_placement_event_does_not_create_second_recommendation(self):
        rows = [
            rec("a", purpose="parlay_leg", bucket="research"),
            {"recommendation_id": "a", "event_type": "placement", "recorded_at_utc": "2026-12-01T12:01:00Z", "placed_by_user": "True"},
            settlement("a", "WIN"),
        ]
        summaries, detail = build_recommendation_performance(rows)
        self.assertEqual(len(detail), 1)
        self.assertEqual(detail[0]["bucket"], "research")


if __name__ == "__main__":
    unittest.main()
