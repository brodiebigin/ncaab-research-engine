import unittest

from collectors.investigative_research import build_investigative_research, _tip_bucket, _eastern_tip_datetime, _game_date


class InvestigativeResearchTests(unittest.TestCase):
    def test_utc_timestamps_use_eastern_local_game_date(self):
        # 01:30 UTC on Dec 5 is still the Dec 4 game date in Eastern time.
        self.assertEqual(_game_date({"date": "2026-12-05T01:30:00Z"}).isoformat(), "2026-12-04")
        # An Eastern offset is also normalized to the same local calendar date.
        self.assertEqual(_game_date({"date": "2026-12-04T23:30:00-05:00"}).isoformat(), "2026-12-04")

    def test_tip_time_buckets(self):
        self.assertEqual(_tip_bucket("11:00 AM ET"), "MORNING")
        self.assertEqual(_tip_bucket("2:30 PM ET"), "AFTERNOON")
        self.assertEqual(_tip_bucket("8:00 PM ET"), "EVENING")
        self.assertEqual(_tip_bucket("unknown"), "UNKNOWN")

    def test_uses_only_prior_completed_games_and_keeps_missing_factors_unknown(self):
        game = {
            "game_id": "today", "date": "12/03/2026", "tip_time": "8:00 PM ET",
            "home_team": "Home U", "away_team": "Away U", "venue": "Arena",
        }
        history = [
            {"game_id": "old", "date": "12/01/2026", "tip_time": "8:00 PM ET",
             "home_team": "Home U", "away_team": "Other U", "home_score": 80,
             "away_score": 70, "status": "STATUS_FINAL"},
            {"game_id": "future", "date": "12/04/2026", "tip_time": "8:00 PM ET",
             "home_team": "Home U", "away_team": "Other U", "home_score": 60,
             "away_score": 90, "status": "STATUS_FINAL"},
            {"game_id": "live", "date": "12/02/2026", "tip_time": "8:00 PM ET",
             "home_team": "Home U", "away_team": "Other U", "home_score": 40,
             "away_score": 30, "status": "STATUS_IN_PROGRESS"},
        ]
        rows = build_investigative_research([game], history, [], {})
        self.assertEqual(len(rows), 1)
        row = rows[0]
        self.assertEqual(row["home_rest_days_from_archive"], 1)
        self.assertEqual(row["home_tip_bucket_record"], "1-0")
        self.assertEqual(row["home_tip_bucket_sample"], 1)
        self.assertEqual(row["travel_assessment"], "UNKNOWN_NO_VERIFIED_TEAM_AND_VENUE_COORDINATES")
        self.assertIn("CURRENT_SEASON_ARCHIVE", row["comparable_matchups"])
        self.assertEqual(row["availability_alert_count"], 0)



    def test_attaches_travel_context_without_changing_model_guardrail(self):
        game = {
            "game_id": "travel-game", "date": "12/04/2026", "tip_time": "7:00 PM ET",
            "home_team": "Home U", "away_team": "Away U",
        }
        travel = {
            "travel-game": {
                "travel_assessment": "CITY_CENTROID_DISTANCE_CONTEXT",
                "home_travel_distance_km": 0.0,
                "away_travel_distance_km": 820.5,
                "venue_local_tip_time": "2026-12-04T19:00:00-05:00",
                "travel_time_status": "NOT_AVAILABLE_NO_VERIFIED_ROUTING_DATA",
                "travel_adjustment": "DESCRIPTIVE_ONLY_NO_MODEL_ADJUSTMENT",
            }
        }
        row = build_investigative_research([game], [], [], {}, travel_lookup=travel)[0]
        self.assertEqual(row["home_travel_distance_km"], 0.0)
        self.assertEqual(row["away_travel_distance_km"], 820.5)
        self.assertEqual(row["venue_local_tip_time"], "2026-12-04T19:00:00-05:00")
        self.assertEqual(row["travel_adjustment"], "DESCRIPTIVE_ONLY_NO_MODEL_ADJUSTMENT")


    def test_team_home_clock_tip_history_uses_timezone_and_strict_pre_tip_cutoff(self):
        game = {
            "game_id": "local-clock", "date": "12/04/2026", "tip_time": "7:00 PM ET",
            "home_team": "Home U", "away_team": "Away U",
        }
        history = [
            {"date": "12/01/2026", "tip_time": "7:00 PM ET", "home_team": "Home U",
             "away_team": "Other U", "home_score": 80, "away_score": 70, "status": "STATUS_FINAL"},
            {"date": "12/02/2026", "tip_time": "12:00 PM ET", "home_team": "Home U",
             "away_team": "Other U", "home_score": 60, "away_score": 70, "status": "STATUS_FINAL"},
            {"date": "12/03/2026", "tip_time": "8:00 PM ET", "home_team": "Other U",
             "away_team": "Home U", "home_score": 70, "away_score": 66, "status": "STATUS_FINAL"},
            {"date": "12/04/2026", "tip_time": "3:00 PM ET", "home_team": "Home U",
             "away_team": "Other U", "home_score": 75, "away_score": 65, "status": "STATUS_FINAL"},
            {"date": "12/04/2026", "tip_time": "8:00 PM ET", "home_team": "Home U",
             "away_team": "Other U", "home_score": 90, "away_score": 60, "status": "STATUS_FINAL"},
            {"date": "12/01/2026", "tip_time": "7:00 PM ET", "home_team": "Away U",
             "away_team": "Other U", "home_score": 70, "away_score": 60, "status": "STATUS_FINAL"},
            {"date": "12/03/2026", "tip_time": "7:00 PM ET", "home_team": "Other U",
             "away_team": "Away U", "home_score": 70, "away_score": 60, "status": "STATUS_FINAL"},
        ]
        travel = {
            "local-clock": {
                "home_origin_timezone": "America/Chicago",
                "away_origin_timezone": "America/Los_Angeles",
            }
        }
        self.assertIsNotNone(_eastern_tip_datetime(game["date"], game["tip_time"]))
        row = build_investigative_research([game], history, [], {}, travel_lookup=travel)[0]
        self.assertEqual(row["home_origin_timezone"], "America/Chicago")
        self.assertEqual(row["home_team_local_tip_time"], "6:00 PM")
        self.assertEqual(row["home_team_local_tip_bucket"], "EVENING")
        self.assertEqual(row["home_team_local_tip_history_sample"], 2)
        self.assertEqual(row["home_team_local_tip_history_record"], "1-1")
        self.assertEqual(row["home_team_local_tip_history_avg_margin"], 3.0)
        self.assertEqual(row["home_team_local_tip_history_prior_games"], 4)
        self.assertEqual(row["home_team_local_tip_history_status"], "LOW_SAMPLE")
        self.assertEqual(row["away_team_local_tip_time"], "4:00 PM")
        self.assertEqual(row["away_team_local_tip_bucket"], "AFTERNOON")
        self.assertEqual(row["away_team_local_tip_history_sample"], 2)
        self.assertEqual(row["away_team_local_tip_history_record"], "1-1")
        self.assertEqual(row["away_team_local_tip_history_avg_margin"], 0.0)
        self.assertIn("strict pre-tip cutoff", row["team_local_tip_time_basis"])

    def test_team_local_tip_history_remains_unknown_without_home_timezone(self):
        game = {
            "game_id": "no-zone", "date": "12/04/2026", "tip_time": "7:00 PM ET",
            "home_team": "Home U", "away_team": "Away U",
        }
        row = build_investigative_research([game], [], [], {})[0]
        self.assertEqual(row["home_team_local_tip_time"], None)
        self.assertEqual(row["home_team_local_tip_bucket"], "UNKNOWN")
        self.assertEqual(row["home_team_local_tip_history_status"], "HOME_TIMEZONE_UNKNOWN")
        self.assertEqual(row["home_team_local_tip_history_sample"], 0)

    def test_rest_days_count_full_calendar_days_off(self):
        history = [{
            "game_id": "prior", "date": "12/03/2026", "tip_time": "7:00 PM ET",
            "home_team": "Home U", "away_team": "Other U",
            "home_score": 80, "away_score": 70, "status": "STATUS_FINAL",
        }]
        def rest_on(day):
            game = {
                "date": day, "tip_time": "7:00 PM ET",
                "home_team": "Home U", "away_team": "Away U",
            }
            return build_investigative_research([game], history, [], {})[0]["home_rest_days_from_archive"]
        self.assertEqual(rest_on("12/04/2026"), 0)  # back-to-back
        self.assertEqual(rest_on("12/05/2026"), 1)  # one full day off
        self.assertEqual(rest_on("12/06/2026"), 2)  # two full days off

    def test_attaches_four_factors_as_descriptive_context_only(self):
        game = {"date": "12/03/2026", "tip_time": "7:00 PM ET",
                "home_team": "Home U", "away_team": "Away U"}
        factors = {
            "home u": {"efg_pct": 54.1, "efg_pct_def": 47.2, "to_pct": 15.0,
                       "to_pct_def": 21.0, "or_pct": 34.0, "dr_pct": 72.0,
                       "ftr": .31, "ftr_def": .22, "fg3_rate": .42},
            "away u": {"efg_pct": 49.0, "efg_pct_def": 51.0, "to_pct": 19.0,
                       "to_pct_def": 16.0, "or_pct": 27.0, "dr_pct": 68.0,
                       "ftr": .25, "ftr_def": .30, "fg3_rate": .36},
        }
        row = build_investigative_research([game], [], [], {}, factors)[0]
        self.assertEqual(row["home_off_efg_pct"], 54.1)
        self.assertEqual(row["away_def_turnover_pct_forced"], 16.0)
        self.assertEqual(row["four_factors_interpretation"],
                         "DESCRIPTIVE_TEAM_SEASON_PROFILE_NOT_MATCHUP_ADJUSTMENT")

    def test_matches_team_availability_alerts(self):
        game = {"date": "12/03/2026", "tip_time": "7:00 PM ET",
                "home_team": "Home U", "away_team": "Away U"}
        alerts = [{"team": "Home U", "player": "Player X", "status": "Questionable",
                   "source": "ESPN", "source_game_date": "2026-12-03",
                   "published_at_utc": "2026-12-03T18:00:00+00:00"}]
        row = build_investigative_research([game], [], alerts, {})[0]
        self.assertEqual(row["availability_alert_count"], 1)
        self.assertIn("Player X", row["availability_alerts"])

    def test_matches_alert_to_exact_player_profile_without_inventing_minutes_impact(self):
        game = {"date": "12/03/2026", "tip_time": "7:00 PM ET",
                "home_team": "Home U", "away_team": "Away U"}
        alerts = [{"team": "Home U", "player": "Player X", "status": "Questionable",
                   "source": "ESPN", "source_game_date": "2026-12-03",
                   "published_at_utc": "2026-12-03T18:00:00+00:00"}]
        profiles = {
            ("home u", "player x"): {
                "min_pct": 74.0, "usage": 25.5, "bpm": 6.2, "games": 9,
                "_profile_source_status": "OK", "_profile_fetched_at_utc": "2026-12-03T18:00:00+00:00",
            }
        }
        row = build_investigative_research([game], [], alerts, {}, None, profiles)[0]
        self.assertEqual(row["availability_alert_player_profile_matches"], 1)
        self.assertIn("usage_pct=25.5", row["availability_alert_player_profiles"])
        self.assertEqual(row["player_profile_interpretation"],
                         "SEASON_ROLE_CONTEXT_ONLY_NOT_EXPECTED_MINUTES_OR_INJURY_IMPACT")
        self.assertEqual(row["player_profile_source_status"], "OK")
        self.assertEqual(row["player_profile_fetched_at_utc"], "2026-12-03T18:00:00+00:00")

    def test_espn_player_profile_matches_by_exact_athlete_and_team_ids(self):
        game = {"date": "12/03/2026", "tip_time": "7:00 PM ET",
                "home_team": "Home U", "away_team": "Away U"}
        alerts = [{
            "team": "Home U", "team_id": "100", "player": "Alternate Name",
            "athlete_id": "12345", "status": "Questionable", "source": "ESPN",
            "source_game_date": "2026-12-03",
            "published_at_utc": "2026-12-03T18:00:00+00:00",
        }]
        profiles = {
            ("espn_id", "12345", "100"): {
                "player_name": "Canonical Player Name", "min_pct": 71.0,
                "usage": 22.5, "bpm": None, "games": 8,
                "_profile_source_status": "ESPN_FALLBACK_OK",
                "_profile_fetched_at_utc": "2026-12-03T08:46:48+00:00",
            }
        }
        row = build_investigative_research([game], [], alerts, {}, None, profiles)[0]
        self.assertEqual(row["availability_alert_player_profile_matches"], 1)
        self.assertEqual(
            row["availability_alert_player_profile_match_methods"],
            "EXACT_ESPN_ATHLETE_AND_TEAM_ID",
        )
        self.assertIn("usage_pct=22.5", row["availability_alert_player_profiles"])

    def test_structured_rss_team_and_player_attach_exact_profile(self):
        game = {
            "date": "12/04/2026", "tip_time": "7:00 PM ET",
            "home_team": "Washington", "away_team": "USC",
        }
        alerts = [{
            "team": "Washington", "player": "Lathan Sommerville",
            "status": "Questionable → Available",
            "title": "#24 Lathan Sommerville (Washington): Questionable → Available",
            "source": "Tip-Off Status RSS", "source_game_date": "2026-12-04",
            "published_at_utc": "2026-12-04T18:00:00+00:00",
        }]
        profiles = {
            ("washington", "lathan sommerville"): {
                "min_pct": 76.0, "usage": 24.0, "games": 8,
                "_profile_source_status": "ESPN_FALLBACK_OK",
                "_profile_fetched_at_utc": "2026-12-04T11:31:22+00:00",
            }
        }
        row = build_investigative_research([game], [], alerts, {}, None, profiles)[0]
        self.assertEqual(row["availability_alert_count"], 1)
        self.assertEqual(row["availability_alert_player_profile_matches"], 1)
        self.assertEqual(
            row["availability_alert_player_profile_match_methods"],
            "EXACT_NORMALIZED_NAME_AND_TEAM",
        )
        self.assertIn("Lathan Sommerville", row["availability_alert_player_profiles"])
        self.assertEqual(
            row["player_profile_interpretation"],
            "SEASON_ROLE_CONTEXT_ONLY_NOT_EXPECTED_MINUTES_OR_INJURY_IMPACT",
        )

    def test_stale_or_wrong_game_availability_alerts_are_excluded(self):
        game = {
            "date": "12/04/2026", "tip_time": "7:00 PM ET",
            "home_team": "Washington", "away_team": "USC",
        }
        alerts = [
            {
                "team": "Washington", "player": "Lathan Sommerville",
                "source_game_date": "2026-12-02",
                "published_at_utc": "2026-12-03T00:30:00+00:00",
                "title": "Lathan Sommerville (Washington): Questionable → Available",
            },
            {
                "team": "Washington", "player": "Lathan Sommerville",
                "source_game_date": "2026-12-04",
                "title": "Lathan Sommerville (Washington): Questionable → Available",
            },
        ]
        row = build_investigative_research([game], [], alerts, {})[0]
        self.assertEqual(row["availability_alert_count"], 0)
        self.assertEqual(row["availability_alert_excluded_count"], 2)
        self.assertEqual(
            row["availability_alert_freshness_status"],
            "TEAM_ALERTS_EXCLUDED_STALE_OR_UNTIMESTAMPED",
        )

    def test_id_mismatch_does_not_fall_back_to_name_match(self):
        game = {"date": "12/03/2026", "tip_time": "7:00 PM ET",
                "home_team": "Home U", "away_team": "Away U"}
        alerts = [{
            "team": "Home U", "team_id": "100", "player": "Player X",
            "athlete_id": "wrong-id", "status": "Questionable", "source": "ESPN",
            "source_game_date": "2026-12-03",
            "published_at_utc": "2026-12-03T18:00:00+00:00",
        }]
        profiles = {
            ("espn_id", "correct-id", "100"): {"min_pct": 74.0, "usage": 25.5, "bpm": 6.2, "games": 9},
            ("home u", "player x"): {"min_pct": 74.0, "usage": 25.5, "bpm": 6.2, "games": 9},
        }
        row = build_investigative_research([game], [], alerts, {}, None, profiles)[0]
        self.assertEqual(row["availability_alert_player_profile_matches"], 0)
        self.assertEqual(row["player_profile_interpretation"], "NO_EXACT_PLAYER_PROFILE_MATCH")

    def test_comparable_opponents_use_current_season_style_profiles(self):
        game = {"date": "12/03/2026", "tip_time": "7:00 PM ET",
                "home_team": "Home U", "away_team": "Target Opp"}
        ratings = {
            "target opp": {"adjoe": 110, "adjde": 95, "adjt": 68},
            "similar opp": {"adjoe": 111, "adjde": 96, "adjt": 69},
            "different opp": {"adjoe": 95, "adjde": 110, "adjt": 60},
        }
        history = [
            {"date": "12/01/2026", "tip_time": "7:00 PM ET",
             "home_team": "Home U", "away_team": "Similar Opp",
             "home_score": 80, "away_score": 70, "status": "STATUS_FINAL"},
            {"date": "11/29/2026", "tip_time": "7:00 PM ET",
             "home_team": "Different Opp", "away_team": "Home U",
             "home_score": 90, "away_score": 65, "status": "STATUS_FINAL"},
        ]
        row = build_investigative_research([game], history, [], ratings)[0]
        self.assertEqual(row["home_vs_opponents_similar_to_away_style_count"], 1)
        self.assertEqual(row["home_vs_similar_style_record"], "1-0")
        self.assertEqual(row["home_vs_similar_style_avg_margin"], 10.0)
        self.assertIn("Similar Opp", row["home_comparable_opponent_results"])


if __name__ == "__main__":
    unittest.main()
