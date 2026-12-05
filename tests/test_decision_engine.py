import unittest

from app.decision_engine import build_decision_ledger


class DecisionEngineTests(unittest.TestCase):
    def test_positive_ev_is_research_priority_never_official_without_gates(self):
        rows = build_decision_ledger(
            [{
                "game_id": "g1", "model_version": "original_baseline_v1",
                "expected_value_per_unit": 0.08, "model_probability": 0.58,
                "break_even_probability": 0.52, "edge_probability": 0.06,
                "market": "spread", "side": "home", "line": -3.5,
                "odds": -110, "captured_at": "2026-12-03T18:00:00+00:00",
            }, {
                "game_id": "g1", "model_version": "experimental_interaction_v2",
                "expected_value_per_unit": 0.20,
            }],
            [{
                "game_id": "g1", "qualitative_research_status": "PARTIAL_EVIDENCE_ONLY",
                "availability_alert_count": 0,
                "travel_assessment": "UNKNOWN_NO_VERIFIED_TEAM_AND_VENUE_COORDINATES",
                "venue_metadata_source": "NOT_AVAILABLE",
            }],
            [{"game_id": "g1", "pregame_eligible": True,
              "projected_margin_home": 4, "v2_projected_margin_home": 5}],
            "2026-12-03T18:10:00+00:00",
        )
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["screen_status"], "RESEARCH_PRIORITY")
        self.assertFalse(rows[0]["official_bet_authorized"])
        self.assertEqual(rows[0]["decision_tier"], "NOT_ELIGIBLE_FOR_AUTOMATED_MODEL_CARD")
        self.assertIn("not proof of full player availability", rows[0]["research_gaps"])
        self.assertIn("calibration", rows[0]["research_gaps"])
        self.assertIn("Four Factors profile unavailable", rows[0]["research_gaps"])
        self.assertEqual(rows[0]["hard_gate_status"], "READY_FOR_HUMAN_ANALYST_DECISION")
        self.assertTrue(rows[0]["human_analyst_review_required"])
        self.assertFalse(rows[0]["official_bet_authorized"])

    def test_disagreement_is_prioritized_and_stale_market_is_blocked(self):
        rows = build_decision_ledger(
            [{
                "game_id": "g2", "model_version": "original_baseline_v1",
                "expected_value_per_unit": 0.05, "model_market_gap_points": 14,
                "market_gap_review": True, "captured_at": "2026-12-03T15:00:00+00:00",
            }],
            [], [{"game_id": "g2", "pregame_eligible": True}],
            "2026-12-03T18:00:00+00:00",
        )
        self.assertEqual(rows[0]["screen_status"], "DISAGREEMENT_REVIEW")
        self.assertIn("older than 45 minutes", rows[0]["decision_blockers"])


    def test_engine_observation_timestamp_cannot_satisfy_market_freshness(self):
        rows = build_decision_ledger(
            [{
                "game_id": "g-engine-only", "model_version": "original_baseline_v1",
                "home_team": "Home U", "away_team": "Away U",
                "expected_value_per_unit": 0.05, "market": "spread", "side": "home",
                "line": -3.5, "observed_at": "2026-12-04T18:00:00+00:00",
            }],
            [], [{"game_id": "g-engine-only", "pregame_eligible": True}],
            "2026-12-04T18:05:00+00:00",
            market_quality_rows=[{
                "game_id": "g-engine-only", "book": "Book A", "period": "ft",
                "market": "spread", "side": "home", "line": -3.5,
                "market_quality_flags": "ENGINE_OBSERVATION_ONLY",
                "quote_timestamp_basis": "ENGINE_OBSERVATION_TIMESTAMP",
                "quote_age_minutes": 5, "book_count": 1,
            }],
        )
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["market_timestamp_basis"], "ENGINE_OBSERVATION_TIMESTAMP")
        self.assertIsNone(rows[0]["market_age_minutes"])
        self.assertIn("Engine observation time does not establish sportsbook quote freshness",
                      rows[0]["decision_blockers"])
        self.assertFalse(rows[0]["official_bet_authorized"])

    def test_joins_different_provider_game_ids_by_team_pair(self):
        rows = build_decision_ledger(
            [{
                "game_id": "odds-provider-987", "model_version": "original_baseline_v1",
                "home_team": "Home U", "away_team": "Away U",
                "expected_value_per_unit": 0.05, "captured_at": "2026-12-03T18:00:00+00:00",
            }],
            [{
                "game_id": "ncaa-canonical-123", "home_team": "Home U", "away_team": "Away U",
                "qualitative_research_status": "PARTIAL_EVIDENCE_ONLY",
                "availability_alert_count": 0, "venue_metadata_source": "ESPN",
                "travel_assessment": "UNKNOWN_NO_VERIFIED_TEAM_AND_VENUE_COORDINATES",
            }],
            [{
                "game_id": "ncaa-canonical-123", "home_team": "Home U", "away_team": "Away U",
                "pregame_eligible": True, "projected_margin_home": 3,
                "v2_projected_margin_home": 4, "projected_total": 140, "v2_projected_total": 141,
            }],
            "2026-12-03T18:10:00+00:00",
        )
        self.assertEqual(rows[0]["schedule_game_id"], "ncaa-canonical-123")
        self.assertEqual(rows[0]["research_status"], "PARTIAL_EVIDENCE_ONLY")
        self.assertEqual(rows[0]["v1_margin"], 3)
        self.assertNotIn("No game-specific investigative dossier matched", rows[0]["decision_blockers"])
        self.assertNotIn("No eligible pregame projection", rows[0]["decision_blockers"])


    def test_joins_abbreviated_team_names_using_canonical_aliases(self):
        rows = build_decision_ledger(
            [{
                "game_id": "odds-arkansas", "model_version": "original_baseline_v1",
                "home_team": "Arkansas State", "away_team": "Missouri State",
                "expected_value_per_unit": 0.04, "captured_at": "2026-12-03T18:00:00+00:00",
            }],
            [{
                "game_id": "ncaa-arkansas", "home_team": "Arkansas St.",
                "away_team": "Missouri St.", "qualitative_research_status": "PARTIAL_EVIDENCE_ONLY",
                "availability_alert_count": 0, "venue_metadata_source": "ESPN",
                "travel_assessment": "UNKNOWN_NO_VERIFIED_TEAM_AND_VENUE_COORDINATES",
            }],
            [{
                "game_id": "ncaa-arkansas", "home_team": "Arkansas St.",
                "away_team": "Missouri St.", "pregame_eligible": True,
                "projected_margin_home": 5, "projected_total": 154,
            }],
            "2026-12-03T18:10:00+00:00",
        )
        self.assertEqual(rows[0]["schedule_game_id"], "ncaa-arkansas")
        self.assertEqual(rows[0]["v1_margin"], 5)
        self.assertEqual(rows[0]["research_status"], "PARTIAL_EVIDENCE_ONLY")

    def test_does_not_join_reversed_home_away_orientation(self):
        rows = build_decision_ledger(
            [{
                "game_id": "odds-oriented", "model_version": "original_baseline_v1",
                "home_team": "Team A", "away_team": "Team B",
                "expected_value_per_unit": 0.05, "captured_at": "2026-12-03T18:00:00+00:00",
            }],
            [{
                "game_id": "schedule-reversed", "home_team": "Team B", "away_team": "Team A",
                "qualitative_research_status": "PARTIAL_EVIDENCE_ONLY",
            }],
            [{
                "game_id": "projection-reversed", "home_team": "Team B", "away_team": "Team A",
                "pregame_eligible": True, "projected_margin_home": 7,
            }],
            "2026-12-03T18:10:00+00:00",
        )
        self.assertIsNone(rows[0]["schedule_game_id"])
        self.assertIsNone(rows[0]["v1_margin"])
        self.assertIn("No game-specific investigative dossier matched", rows[0]["research_gaps"])
        self.assertIn("No eligible pregame projection", rows[0]["decision_blockers"])

    def test_alert_without_exact_player_profile_adds_role_impact_blocker(self):
        rows = build_decision_ledger(
            [{
                "game_id": "g-alert", "model_version": "original_baseline_v1",
                "home_team": "Home U", "away_team": "Away U",
                "expected_value_per_unit": 0.05,
                "captured_at": "2026-12-03T18:00:00+00:00",
            }],
            [{
                "game_id": "g-alert", "home_team": "Home U", "away_team": "Away U",
                "qualitative_research_status": "PARTIAL_EVIDENCE_ONLY",
                "availability_alert_count": 1, "availability_alert_player_profile_matches": 0,
                "four_factors_source": "Bart Torvik public season Four Factors CSV",
                "four_factors_interpretation": "DESCRIPTIVE_TEAM_SEASON_PROFILE_NOT_MATCHUP_ADJUSTMENT",
                "venue_metadata_source": "ESPN",
                "travel_assessment": "UNKNOWN_NO_VERIFIED_TEAM_AND_VENUE_COORDINATES",
            }],
            [{"game_id": "g-alert", "home_team": "Home U", "away_team": "Away U",
              "pregame_eligible": True}],
            "2026-12-03T18:10:00+00:00",
        )
        self.assertIn("no exact player-season profile match", rows[0]["research_gaps"])
        self.assertEqual(rows[0]["availability_alert_player_profile_matches"], 0)

    def test_stale_matched_player_profile_adds_refresh_blocker(self):
        rows = build_decision_ledger(
            [{
                "game_id": "g-stale-player", "model_version": "original_baseline_v1",
                "home_team": "Home U", "away_team": "Away U",
                "expected_value_per_unit": 0.05,
                "captured_at": "2026-12-03T18:00:00+00:00",
            }],
            [{
                "game_id": "g-stale-player", "home_team": "Home U", "away_team": "Away U",
                "qualitative_research_status": "PARTIAL_EVIDENCE_ONLY",
                "availability_alert_count": 1, "availability_alert_player_profile_matches": 1,
                "player_profile_source_status": "STALE_CACHE",
                "four_factors_source": "Bart Torvik public season Four Factors CSV",
                "venue_metadata_source": "ESPN",
                "travel_assessment": "UNKNOWN_NO_VERIFIED_TEAM_AND_VENUE_COORDINATES",
            }],
            [{"game_id": "g-stale-player", "home_team": "Home U", "away_team": "Away U",
              "pregame_eligible": True}],
            "2026-12-03T18:10:00+00:00",
        )
        self.assertIn("stale cache", rows[0]["research_gaps"])
        self.assertEqual(rows[0]["player_profile_source_status"], "STALE_CACHE")

    def test_market_quality_joins_away_spread_after_selected_side_line_conversion(self):
        market = {
            "game_id": "g-quality", "model_version": "original_baseline_v1",
            "home_team": "Home U", "away_team": "Away U", "book": "Book A",
            "period": "ft", "market": "spread", "side": "away", "line": 3.5,
            "line_convention": "selected_side", "odds": 1.91,
            "captured_at": "2026-12-04T18:00:00+00:00",
            "expected_value_per_unit": 0.05,
        }
        quality = [{
            "game_id": "g-quality", "home_team": "Home U", "away_team": "Away U",
            "book": "Book A", "period": "ft", "market": "spread", "side": "away",
            "line": -3.5, "line_convention": "home_handicap",
            "market_quality_flags": "LOW_BOOK_COVERAGE|STALE_OR_FUTURE_TIMESTAMP",
            "quote_age_minutes": 120, "quote_timestamp_basis": "PROVIDER_CAPTURE_TIMESTAMP",
            "book_count": 1, "comparable_book_count": 1, "observed_book_count": 3,
            "best_available_book": None, "best_available_decimal_odds": None,
        }]
        rows = build_decision_ledger(
            [market], [], [{"game_id": "g-quality", "home_team": "Home U",
                            "away_team": "Away U", "pregame_eligible": True}],
            "2026-12-04T18:05:00+00:00", quality,
        )
        row = rows[0]
        self.assertEqual(row["market_quality_status"], "MATCHED")
        self.assertEqual(row["market_quality_flags"], "LOW_BOOK_COVERAGE|STALE_OR_FUTURE_TIMESTAMP")
        self.assertIn("stale or future-dated", row["decision_blockers"])
        self.assertIn("Fewer than two fresh books", row["research_gaps"])
        self.assertEqual(row["market_quality_comparable_book_count"], 1)

    def test_market_quality_missing_exact_line_is_a_decision_blocker(self):
        market = {
            "game_id": "g-quality-miss", "model_version": "original_baseline_v1",
            "home_team": "Home U", "away_team": "Away U", "book": "Book A",
            "period": "ft", "market": "total", "side": "over", "line": 140.5,
            "captured_at": "2026-12-04T18:00:00+00:00", "expected_value_per_unit": 0.05,
        }
        quality = [{
            "game_id": "g-quality-miss", "book": "Book A", "period": "ft",
            "market": "total", "side": "over", "line": 142.5,
            "line_convention": "home_handicap", "market_quality_flags": "NO_FLAG_IN_OBSERVED_SAMPLE",
        }]
        rows = build_decision_ledger(
            [market], [], [{"game_id": "g-quality-miss", "pregame_eligible": True}],
            "2026-12-04T18:05:00+00:00", quality,
        )
        self.assertEqual(rows[0]["market_quality_status"], "NO_MATCH")
        self.assertIn("did not match this exact book, market, side, and line", rows[0]["research_gaps"])

    def test_unknown_market_quality_timestamp_blocks_freshness_confidence(self):
        market = {
            "game_id": "g-quality-unknown", "model_version": "original_baseline_v1",
            "home_team": "Home U", "away_team": "Away U", "book": "Book A",
            "period": "ft", "market": "moneyline", "side": "home", "line": None,
            "expected_value_per_unit": 0.05,
        }
        quality = [{
            "game_id": "g-quality-unknown", "book": "Book A", "period": "ft",
            "market": "moneyline", "side": "home", "line": None,
            "market_quality_flags": "UNKNOWN_TIMESTAMP|LOW_BOOK_COVERAGE",
            "quote_timestamp_basis": "UNKNOWN_TIMESTAMP",
        }]
        rows = build_decision_ledger(
            [market], [], [{"game_id": "g-quality-unknown", "pregame_eligible": True}],
            "2026-12-04T18:05:00+00:00", quality,
        )
        self.assertEqual(rows[0]["market_quality_status"], "MATCHED")
        self.assertIn("timestamp is unknown", rows[0]["decision_blockers"])



    def test_market_quote_age_uses_45_minute_gate(self):
        base_market = {
            "game_id": "g-freshness-boundary",
            "model_version": "original_baseline_v1",
            "home_team": "Home U",
            "away_team": "Away U",
            "expected_value_per_unit": 0.05,
            "market": "moneyline",
            "side": "home",
        }
        projection = [{
            "game_id": "g-freshness-boundary",
            "home_team": "Home U",
            "away_team": "Away U",
            "pregame_eligible": True,
        }]
        fresh = dict(base_market, captured_at="2026-12-04T17:20:00+00:00")
        fresh_rows = build_decision_ledger(
            [fresh], [], projection, "2026-12-04T18:05:00+00:00"
        )
        self.assertNotIn("older than 45 minutes", fresh_rows[0]["decision_blockers"])

        stale = dict(base_market, captured_at="2026-12-04T17:19:00+00:00")
        stale_rows = build_decision_ledger(
            [stale], [], projection, "2026-12-04T18:05:00+00:00"
        )
        self.assertIn("older than 45 minutes", stale_rows[0]["decision_blockers"])

    def test_negative_ev_is_pass_and_missing_timestamp_is_unknown(self):
        rows = build_decision_ledger(
            [{"game_id": "g3", "model_version": "original_baseline_v1",
              "expected_value_per_unit": -0.02}],
            [], [{"game_id": "g3", "pregame_eligible": True}],
            "2026-12-03T18:00:00+00:00",
        )
        self.assertEqual(rows[0]["screen_status"], "PASS_MODEL_SCREEN")
        self.assertIn("timestamp unavailable", rows[0]["decision_blockers"])
        self.assertFalse(rows[0]["official_bet_authorized"])



    def test_optional_research_gaps_do_not_hide_positive_ev_candidate(self):
        rows = build_decision_ledger(
            [{
                "game_id": "g-optional", "model_version": "original_baseline_v1",
                "home_team": "Home U", "away_team": "Away U",
                "expected_value_per_unit": 0.055, "model_probability": 0.57,
                "break_even_probability": 0.524, "edge_probability": 0.046,
                "market": "spread", "side": "home", "line": -2.5,
                "odds": -110, "captured_at": "2026-12-04T18:00:00+00:00",
            }],
            [{
                "game_id": "g-optional", "home_team": "Home U", "away_team": "Away U",
                "availability_alert_count": 0,
                "qualitative_research_status": "PARTIAL_EVIDENCE_ONLY",
                "venue_metadata_source": "NOT_AVAILABLE",
                "travel_assessment": "UNKNOWN_NO_VERIFIED_TEAM_AND_VENUE_COORDINATES",
            }],
            [{
                "game_id": "g-optional", "home_team": "Home U", "away_team": "Away U",
                "pregame_eligible": True, "projected_margin_home": 4,
            }],
            "2026-12-04T18:10:00+00:00",
        )
        row = rows[0]
        self.assertEqual(row["candidate_tier"], "B_TIER_RESEARCH")
        self.assertIn("availability", row["research_gaps"].lower())
        self.assertIn("calibration", row["research_gaps"].lower())
        self.assertFalse(row["official_bet_authorized"])

    def test_pregame_projection_survives_missing_odds_as_unpriced_watchlist(self):
        rows = build_decision_ledger(
            [], [],
            [{
                "game_id": "g-no-odds", "home_team": "Home U", "away_team": "Away U",
                "date": "2026-12-04", "pregame_eligible": True,
                "projected_margin_home": 3.5, "projected_total": 145.5,
            }],
            "2026-12-04T18:10:00+00:00",
        )
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["candidate_tier"], "RESEARCH_ONLY_NO_MARKET_PRICE")
        self.assertIsNone(rows[0]["raw_model_ev_per_unit"])
        self.assertFalse(rows[0]["official_bet_authorized"])
        self.assertIn("no usable current sportsbook line", rows[0]["candidate_tier_reason"].lower())

    def test_stale_price_is_watchlist_not_deleted_candidate(self):
        rows = build_decision_ledger(
            [{
                "game_id": "g-stale-candidate", "model_version": "original_baseline_v1",
                "home_team": "Home U", "away_team": "Away U",
                "expected_value_per_unit": 0.07,
                "captured_at": "2026-12-04T16:00:00+00:00",
            }],
            [],
            [{
                "game_id": "g-stale-candidate", "home_team": "Home U", "away_team": "Away U",
                "pregame_eligible": True,
            }],
            "2026-12-04T18:00:00+00:00",
        )
        self.assertEqual(rows[0]["candidate_tier"], "WATCHLIST_REPRICE_REQUIRED")
        self.assertFalse(rows[0]["official_bet_authorized"])

    def test_negative_v1_ev_does_not_close_independent_matchup_research(self):
        rows = build_decision_ledger(
            [{"game_id": "g-independent", "model_version": "original_baseline_v1", "home_team": "Home U", "away_team": "Away U", "expected_value_per_unit": -0.04, "captured_at": "2026-12-04T18:00:00+00:00"}],
            [{"game_id": "g-independent", "home_team": "Home U", "away_team": "Away U", "qualitative_research_status": "PARTIAL_EVIDENCE_ONLY"}],
            [{"game_id": "g-independent", "home_team": "Home U", "away_team": "Away U", "pregame_eligible": True, "projected_margin_home": 5.0, "projected_total": 148.0}],
            "2026-12-04T18:05:00+00:00",
        )
        row = rows[0]
        self.assertEqual(row["screen_status"], "PASS_MODEL_SCREEN")
        self.assertEqual(row["candidate_tier"], "MODEL_SCREEN_PASS_RESEARCH_REMAINS_OPEN")
        self.assertEqual(row["independent_research_status"], "OPEN_FOR_ANALYST_REVIEW")
        self.assertEqual(row["model_screen_result"], "NO_POSITIVE_RAW_EV")
        self.assertFalse(row["official_bet_authorized"])

    def test_missing_market_price_keeps_independent_research_open(self):
        rows = build_decision_ledger([], [], [{"game_id": "g-no-price-research", "home_team": "Home U", "away_team": "Away U", "pregame_eligible": True, "projected_margin_home": 4.0, "projected_total": 151.0}], "2026-12-04T18:05:00+00:00")
        row = rows[0]
        self.assertEqual(row["candidate_tier"], "RESEARCH_ONLY_NO_MARKET_PRICE")
        self.assertEqual(row["independent_research_status"], "OPEN_FOR_ANALYST_REVIEW")
        self.assertEqual(row["market_actionability"], "NO_EXECUTABLE_PRICE_OBSERVED")
        self.assertFalse(row["official_bet_authorized"])

    def test_unpriced_matchup_remains_open_for_research_but_not_execution(self):
        rows = build_decision_ledger(
            [], [],
            [{"game_id": "g-unpriced", "home_team": "Home U", "away_team": "Away U",
              "pregame_eligible": True, "projected_margin_home": 3.0, "projected_total": 147.0}],
            "2026-12-05T18:00:00+00:00",
        )
        row = rows[0]
        self.assertEqual(row["independent_research_status"], "OPEN_FOR_ANALYST_REVIEW")
        self.assertEqual(row["market_actionability"], "NO_EXECUTABLE_PRICE_OBSERVED")
        self.assertEqual(row["hard_gate_status"], "BLOCKED_NO_EXECUTABLE_PRICE")
        self.assertTrue(row["human_analyst_review_required"])
        self.assertFalse(row["human_analyst_decision_allowed_after_hard_gates"])
        self.assertFalse(row["official_bet_authorized"])

if __name__ == "__main__":
    unittest.main()
