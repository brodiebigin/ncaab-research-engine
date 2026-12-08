import unittest
import ast
import json
import tempfile
from pathlib import Path
import pandas as pd
from datetime import datetime, timezone
from app.daily import save_csv, merge_schedule_sources, merge_schedule_history, is_pregame_game, align_odds_rows_to_game, filter_split_rows_to_date, non_ncaa_d1_classification, classify_missing_market_schedule_events, enrich_schedule_context, load_player_stats_cache, add_odds_observation_timestamps, filter_cached_odds_to_slate, has_fresh_provider_quotes, build_odds_matchup_summary, canonicalize_odds_rows_to_schedule



class DailySaveCsvCallsiteTests(unittest.TestCase):
    def test_save_csv_calls_match_two_argument_helper_contract(self):
        source_path = Path(__file__).resolve().parents[1] / "app" / "daily.py"
        tree = ast.parse(source_path.read_text(encoding="utf-8"))
        invalid = []
        for node in ast.walk(tree):
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "save_csv":
                if len(node.args) != 2:
                    invalid.append((node.lineno, len(node.args)))
        self.assertEqual(invalid, [], f"save_csv calls must pass exactly (path, rows): {invalid}")


class DailyScheduleTests(unittest.TestCase):
    def test_union_adds_espn_only_game_and_preserves_ncaa_id(self):
        ncaa = [{"game_id": "n1", "home_team": "UConn", "away_team": "Villanova"}]
        espn = [
            {"espn_event_id": "e1", "home_team": "Connecticut", "away_team": "Villanova"},
            {"espn_event_id": "e2", "home_team": "Duke", "away_team": "UNC"},
        ]
        merged, added = merge_schedule_sources(ncaa, espn)
        self.assertEqual(added, 1)
        self.assertEqual(len(merged), 2)
        self.assertEqual(merged[0]["game_id"], "n1")
        self.assertEqual(merged[1]["game_id"], "espn:e2")

    def test_provider_event_ids_deduplicate_same_matchup_but_not_other_dates(self):
        rows = [
            {"game_id": "event-a", "date": "2026-12-04T23:00:00Z",
             "home_team": "Tennessee State", "away_team": "Grambling", "book": "Book A"},
            {"game_id": "event-b", "date": "2026-12-04T23:00:00Z",
             "home_team": "Grambling", "away_team": "Tennessee St.", "book": "Book B"},
            {"game_id": "event-c", "date": "2026-12-05T23:00:00Z",
             "home_team": "Tennessee St.", "away_team": "Grambling", "book": "Book C"},
            {"game_id": "event-d", "date": "2026-12-04T23:00:00Z",
             "home_team": "Duke", "away_team": "Harvard", "book": "Book D"},
        ]
        unique, pair_ids, duplicates = build_odds_matchup_summary(rows)
        self.assertEqual(len(unique), 3)
        key = ("2026-12-04", tuple(sorted(("tennessee st", "grambling st"))))
        self.assertEqual(pair_ids[key], ["event-a", "event-b"])
        self.assertEqual(len(duplicates), 1)
        self.assertEqual(duplicates[0]["provider_event_id_count"], 2)
        self.assertIn("Grambling @ Tennessee St.", duplicates[0]["provider_orientations"])

    def test_canonical_odds_alignment_unifies_duplicate_ids_and_reverses_markets(self):
        odds = [
            {
                "game_id": "event-b", "date": "2026-12-04T23:00:00Z",
                "home_team": "Grambling", "away_team": "Tennessee St.",
                "market": "spread", "side": "home", "line": -4.5,
                "line_convention": "home_handicap", "book": "Book B",
            },
            {
                "game_id": "event-a", "date": "2026-12-04T23:00:00Z",
                "home_team": "Tennessee State", "away_team": "Grambling",
                "market": "moneyline", "side": "home", "book": "Book A",
            },
        ]
        schedule = [{
            "game_id": "ncaa-1", "date": "12/04/2026",
            "home_team": "Tennessee State", "away_team": "Grambling",
        }]
        _, pair_ids, _ = build_odds_matchup_summary(odds)
        aligned = canonicalize_odds_rows_to_schedule(odds, schedule, pair_ids)
        self.assertEqual(len(aligned), 2)
        self.assertEqual({row["game_id"] for row in aligned}, {"event-a"})
        reversed_quote = next(row for row in aligned if row["provider_game_id"] == "event-b")
        self.assertEqual(reversed_quote["home_team"], "Tennessee State")
        self.assertEqual(reversed_quote["away_team"], "Grambling")
        self.assertEqual(reversed_quote["side"], "away")
        self.assertEqual(reversed_quote["line"], 4.5)
        self.assertEqual(reversed_quote["schedule_alignment_status"], "UNIQUE_SCHEDULE_MATCHUP")

    def test_ambiguous_schedule_matchup_is_not_arbitrarily_oriented(self):
        odds = [{
            "game_id": "event-a", "date": "2026-12-04T23:00:00Z",
            "home_team": "Grambling", "away_team": "Tennessee St.",
            "market": "spread", "side": "home", "line": -4.5,
            "line_convention": "home_handicap", "book": "Book A",
        }]
        schedule = [
            {"game_id": "ncaa-1", "date": "12/04/2026",
             "home_team": "Tennessee State", "away_team": "Grambling"},
            {"game_id": "ncaa-2", "date": "12/04/2026",
             "home_team": "Grambling", "away_team": "Tennessee State"},
        ]
        _, pair_ids, _ = build_odds_matchup_summary(odds)
        aligned = canonicalize_odds_rows_to_schedule(odds, schedule, pair_ids)
        self.assertEqual(len(aligned), 1)
        self.assertEqual(aligned[0]["schedule_alignment_status"], "AMBIGUOUS_SCHEDULE_MATCHUP")
        self.assertEqual(aligned[0]["home_team"], "Grambling")
        self.assertEqual(aligned[0]["side"], "home")
        self.assertEqual(aligned[0]["line"], -4.5)

    def test_fresh_odds_cache_must_contain_the_requested_slate_date(self):
        cached = {
            "rows": [
                {"game_id": "next-day", "date": "2026-12-04T23:00:00Z"},
                {"game_id": "target-day", "date": "2026-12-04T02:30:00Z"},
            ]
        }
        target_date = __import__("datetime").date(2026, 12, 3)
        wrong_date_only = {"rows": [cached["rows"][0]]}
        self.assertIsNone(filter_cached_odds_to_slate(wrong_date_only, target_date))
        selected = filter_cached_odds_to_slate(cached, target_date)
        self.assertEqual([row["game_id"] for row in selected], ["target-day"])
        self.assertIsNone(filter_cached_odds_to_slate({"rows": []}, __import__("datetime").date(2026, 12, 3)))


    def test_secondary_odds_is_needed_when_primary_quotes_are_stale(self):
        now = datetime(2026, 12, 4, 22, 0, tzinfo=timezone.utc)
        stale = [{"captured_at": "2026-12-04T20:00:00Z"}]
        self.assertFalse(has_fresh_provider_quotes(stale, now))
        fresh = [{"captured_at": "2026-12-04T21:30:00Z"}]
        self.assertTrue(has_fresh_provider_quotes(fresh, now))

    def test_engine_observation_time_never_makes_quote_fresh(self):
        now = datetime(2026, 12, 4, 22, 0, tzinfo=timezone.utc)
        observed_only = [{
            "captured_at": "",
            "observed_at": "2026-12-04T21:59:00Z",
        }]
        self.assertFalse(has_fresh_provider_quotes(observed_only, now))
        self.assertFalse(has_fresh_provider_quotes(
            [{"captured_at": "2026-12-04T22:01:00Z"}], now
        ))

    def test_market_quality_timestamp_fallback_preserves_provider_and_cache_times(self):
        rows = [
            {"book": "Provider", "captured_at": "2026-12-04T01:00:00Z"},
            {"book": "Cached", "captured_at": None},
            {"book": "Engine", "captured_at": "", "observed_at": "2026-12-04T00:50:00Z"},
            {"book": "Missing"},
        ]
        prepared = add_odds_observation_timestamps(rows, "2026-12-04T02:00:00+00:00")
        self.assertEqual(prepared[0]["captured_at"], "2026-12-04T01:00:00Z")
        self.assertNotIn("observed_at", prepared[0])
        self.assertEqual(prepared[1]["observed_at"], "2026-12-04T02:00:00+00:00")
        self.assertEqual(prepared[2]["observed_at"], "2026-12-04T00:50:00Z")
        self.assertEqual(prepared[3]["observed_at"], "2026-12-04T02:00:00+00:00")
        legacy_cache = add_odds_observation_timestamps([{"book": "Unknown legacy cache"}], None)
        self.assertNotIn("observed_at", legacy_cache[0])

    def test_aggregate_splits_are_filtered_to_eastern_slate_date(self):
        rows = [
            {"game_id":"today-late-utc","date":"2026-12-04T00:30:00Z"},
            {"game_id":"tomorrow","date":"2026-12-05T00:30:00Z"},
            {"game_id":"yesterday","date":"2026-12-03T03:30:00Z"},
        ]
        filtered = filter_split_rows_to_date(rows, __import__("datetime").date(2026, 12, 3))
        self.assertEqual([r["game_id"] for r in filtered], ["today-late-utc"])


    def test_missing_market_event_classification_only_marks_verified_non_d1(self):
        events = pd.DataFrame([
            {"home_team": "Virginia-Lynchburg", "away_team": "Duke"},
            {"home_team": "Mystery College", "away_team": "Kansas"},
        ])
        result = classify_missing_market_schedule_events(events)
        self.assertEqual(
            result.iloc[0]["division_classification_status"],
            "VERIFIED_NON_NCAA_D1_OPPONENT",
        )
        self.assertIn("Virginia-Lynchburg", result.iloc[0]["verified_non_d1_teams"])
        self.assertTrue(result.iloc[0]["classification_sources"])
        self.assertEqual(result.iloc[1]["division_classification_status"], "UNRESOLVED")
        self.assertEqual(result.iloc[1]["verified_non_d1_teams"], "")

    def test_verified_non_ncaa_d1_opponents_are_classified_not_mislabelled_missing(self):
        self.assertIn("NCCAA", non_ncaa_d1_classification("Virginia-Lynchburg")["classification"])
        self.assertIn("Division III", non_ncaa_d1_classification("Mitchell")["classification"])
        self.assertEqual(non_ncaa_d1_classification("St. Francis (IL)")["classification"], "NAIA")
        self.assertIn("NCCAA", non_ncaa_d1_classification("Mission U.")["classification"])
        self.assertIn("Division III", non_ncaa_d1_classification("North Central (MN)")["classification"])
        self.assertEqual(non_ncaa_d1_classification("Jarvis Christian")["classification"], "NAIA")
        self.assertIn("Division III", non_ncaa_d1_classification("Wartburg")["classification"])
        self.assertIn("Division III", non_ncaa_d1_classification("Augustana (IL)")["classification"])
        self.assertIn("USCAA", non_ncaa_d1_classification("Christendom")["classification"])
        self.assertIn("Division III", non_ncaa_d1_classification("York (NY)")["classification"])
        self.assertIn("Division III", non_ncaa_d1_classification("Warren Wilson")["classification"])
        self.assertIn("NCCAA", non_ncaa_d1_classification("Welch")["classification"])
        self.assertIn("NCCAA", non_ncaa_d1_classification("West Coast Baptist")["classification"])
        self.assertIn("Division III", non_ncaa_d1_classification("Southern Va.")["classification"])
        self.assertEqual(non_ncaa_d1_classification("Point U.")["classification"], "NAIA")
        self.assertEqual(non_ncaa_d1_classification("Evergreen St.")["classification"], "NAIA")
        self.assertIn("Division III", non_ncaa_d1_classification("JWU (Providence)")["classification"])
        self.assertIn("USCAA", non_ncaa_d1_classification("Bry. & Strat. (Alb.)")["classification"])
        self.assertEqual(non_ncaa_d1_classification("Defiance")["classification"], "NAIA")
        self.assertEqual(non_ncaa_d1_classification("St. Ambrose")["classification"], "NAIA")
        self.assertIn("NCCAA", non_ncaa_d1_classification("Bob Jones")["classification"])
        self.assertEqual(non_ncaa_d1_classification("Northwest (WA)")["classification"], "NAIA")
        self.assertIn("USCAA", non_ncaa_d1_classification("Grace (CA)")["classification"])
        self.assertIn("Division III", non_ncaa_d1_classification("SUNY Canton")["classification"])
        self.assertEqual(non_ncaa_d1_classification("UNT Dallas")["classification"], "NAIA")
        self.assertEqual(non_ncaa_d1_classification("St. Xavier")["classification"], "NAIA")
        self.assertIsNone(non_ncaa_d1_classification("Unrecognized College"))

    def test_started_games_are_excluded_from_pregame_samples(self):
        before_tip = datetime(2026, 12, 3, 22, 30, tzinfo=timezone.utc)
        after_tip = datetime(2026, 12, 3, 23, 1, tzinfo=timezone.utc)
        game = {"date":"12/03/2026", "tip_time":"6:00 PM ET", "status":"pre"}
        self.assertTrue(is_pregame_game(game, before_tip))
        espn_game = {"date":"2026-12-03", "tip_time":"6:00 PM ET", "status":"STATUS_SCHEDULED"}
        self.assertTrue(is_pregame_game(espn_game, before_tip))
        self.assertFalse(is_pregame_game(game, after_tip))
        self.assertFalse(is_pregame_game({**game, "status":"live"}, before_tip))
        self.assertFalse(is_pregame_game({"date":"12/03/2026"}, before_tip))

    def test_current_slate_state_name_odds_pairs_reconcile_and_flip_orientation(self):
        cases = [
            ("Tennessee St.", "Grambling", "Grambling", "Tennessee State", True),
            ("Seton Hall", "Kansas St.", "Seton Hall", "Kansas State", False),
            ("Norfolk St.", "Florida A&M", "Norfolk State", "Florida A&M", False),
        ]
        for schedule_home, schedule_away, provider_home, provider_away, reversed_orientation in cases:
            with self.subTest(schedule=(schedule_home, schedule_away)):
                game = {"home_team": schedule_home, "away_team": schedule_away}
                rows = [
                    {"home_team": provider_home, "away_team": provider_away,
                     "period": "ft", "market": "moneyline", "side": "home", "odds": 1.8},
                    {"home_team": provider_home, "away_team": provider_away,
                     "period": "ft", "market": "moneyline", "side": "away", "odds": 2.0},
                ]
                aligned = align_odds_rows_to_game(game, rows)
                self.assertEqual(len(aligned), 2)
                expected_sides = ["away", "home"] if reversed_orientation else ["home", "away"]
                self.assertEqual([row["side"] for row in aligned], expected_sides)
                from models.projection import _norm_team
                self.assertEqual(
                    {(_norm_team(row["home_team"]), _norm_team(row["away_team"])) for row in aligned},
                    {(_norm_team(schedule_home), _norm_team(schedule_away))},
                )

    def test_reversed_provider_orientation_is_normalized(self):
        game = {"home_team":"Team A", "away_team":"Team B"}
        rows = [
            {"home_team":"Team B","away_team":"Team A","market":"spread","side":"home","line":-4.5,"line_convention":"home_handicap","odds":1.91},
            {"home_team":"Team B","away_team":"Team A","market":"moneyline","side":"away","odds":2.2},
            {"home_team":"Team B","away_team":"Team A","market":"team_total_home","side":"over","line":80.5,"odds":1.9},
        ]
        aligned = align_odds_rows_to_game(game, rows)
        self.assertEqual(len(aligned), 3)
        self.assertEqual(aligned[0]["side"], "away")
        self.assertEqual(aligned[0]["line"], 4.5)
        self.assertEqual(aligned[1]["side"], "home")
        self.assertEqual(aligned[2]["market"], "team_total_away")
        self.assertEqual(aligned[2]["home_team"], "Team A")

    def test_cross_source_duplicate_games_collapse_to_ncaa_id(self):
        ncaa = {"game_id":"6654202", "date":"12/03/2026", "home_team":"Radford",
                "away_team":"Virginia-Lynchburg", "status":"STATUS_FINAL",
                "home_score":80, "away_score":70}
        espn = {"game_id":"espn:401922056", "date":"2026-12-03T23:00Z",
                "home_team":"Radford", "away_team":"VA Lynchburg",
                "status":"STATUS_FINAL", "home_score":80, "away_score":70}
        merged = merge_schedule_history([ncaa], [espn])
        self.assertEqual(len(merged), 1)
        self.assertEqual(merged[0]["game_id"], "6654202")
        self.assertEqual(merged[0]["alternate_game_ids"], "espn:401922056")
        self.assertEqual(merged[0]["home_score"], 80)

    def test_reversed_source_home_away_scores_are_reoriented(self):
        ncaa = {"game_id":"1", "date":"12/03/2026", "home_team":"Radford",
                "away_team":"Virginia-Lynchburg", "status":"STATUS_SCHEDULED"}
        espn = {"game_id":"espn:2", "date":"2026-12-03", "home_team":"VA Lynchburg",
                "away_team":"Radford", "status":"STATUS_FINAL",
                "home_score":70, "away_score":80}
        merged = merge_schedule_history([ncaa], [espn])
        self.assertEqual(len(merged), 1)
        self.assertEqual(merged[0]["home_score"], 80)
        self.assertEqual(merged[0]["away_score"], 70)

    def test_ncaa_final_score_wins_when_sources_conflict(self):
        ncaa = {"game_id":"10", "date":"12/03/2026", "home_team":"Radford",
                "away_team":"Virginia-Lynchburg", "status":"STATUS_FINAL",
                "home_score":80, "away_score":70}
        espn = {"game_id":"espn:10", "date":"2026-12-03", "home_team":"Radford",
                "away_team":"VA Lynchburg", "status":"STATUS_FINAL",
                "home_score":75, "away_score":70}
        merged = merge_schedule_history([ncaa], [espn])
        self.assertEqual(len(merged), 1)
        self.assertEqual(merged[0]["home_score"], 80)
        self.assertEqual(merged[0]["away_score"], 70)

    def test_zero_zero_final_is_unverified_and_cannot_overwrite_real_final(self):
        real_final = {
            "game_id": "zero-game", "date": "12/03/2026", "home_team": "Home U",
            "away_team": "Away U", "status": "STATUS_FINAL",
            "home_score": 81, "away_score": 75,
        }
        false_final = {
            **real_final, "home_score": 0, "away_score": 0,
        }
        merged = merge_schedule_history([real_final], [false_final])
        self.assertEqual(merged[0]["status"], "STATUS_FINAL")
        self.assertEqual(merged[0]["home_score"], 81)
        self.assertEqual(merged[0]["away_score"], 75)

        only_placeholder = merge_schedule_history([false_final])
        self.assertEqual(only_placeholder[0]["status"], "RESULT_UNVERIFIED_SCORE")
        from datetime import datetime, timezone
        self.assertFalse(is_pregame_game(
            only_placeholder[0], datetime(2026, 12, 4, 12, 0, tzinfo=timezone.utc)
        ))

        later_real = merge_schedule_history([false_final], [real_final])
        self.assertEqual(later_real[0]["status"], "STATUS_FINAL")
        self.assertEqual(later_real[0]["home_score"], 81)

    def test_final_result_cannot_be_overwritten_by_live_snapshot(self):
        final = {"game_id": "123", "date":"12/03/2026", "home_team":"Home U", "away_team":"Away U", "status": "STATUS_FINAL", "home_score": 81, "away_score": 75}
        live = {"game_id": "123.0", "date":"12/03/2026", "home_team":"Home U", "away_team":"Away U", "status": "STATUS_IN_PROGRESS", "home_score": 40, "away_score": 38}
        merged = merge_schedule_history([final], [live])
        self.assertEqual(len(merged), 1)
        self.assertEqual(merged[0]["home_score"], 81)
        self.assertEqual(merged[0]["status"], "STATUS_FINAL")

    def test_later_final_result_replaces_earlier_snapshot(self):
        old = {"game_id": "456", "date":"12/03/2026", "home_team":"Home U", "away_team":"Away U", "status": "STATUS_IN_PROGRESS", "home_score": 40, "away_score": 38}
        final = {"game_id": "456", "date":"12/03/2026", "home_team":"Home U", "away_team":"Away U", "status": "STATUS_FINAL", "home_score": 78, "away_score": 70}
        merged = merge_schedule_history([old], [final])
        self.assertEqual(merged[0]["home_score"], 78)
        self.assertEqual(merged[0]["status"], "STATUS_FINAL")

    def test_enrich_schedule_context_adds_venue_without_changing_canonical_matchup(self):
        ncaa = [{"game_id": "n1", "home_team": "UConn", "away_team": "Villanova",
                 "venue": "", "neutral_site": None}]
        espn = [{"espn_event_id": "e1", "home_team": "Connecticut", "away_team": "Villanova",
                 "home_team_espn_id": "41", "away_team_espn_id": "222",
                 "venue_id": "999", "venue": "Neutral Arena", "venue_city": "New York",
                 "venue_state": "NY", "venue_country": "USA", "neutral_site": True}]
        rows = enrich_schedule_context(ncaa, espn)
        self.assertEqual(rows[0]["game_id"], "n1")
        self.assertEqual(rows[0]["home_team"], "UConn")
        self.assertEqual(rows[0]["venue"], "Neutral Arena")
        self.assertEqual(rows[0]["venue_city"], "New York")
        self.assertTrue(rows[0]["neutral_site"])
        self.assertEqual(rows[0]["venue_id"], "999")
        self.assertEqual(rows[0]["home_team_espn_id"], "41")
        self.assertEqual(rows[0]["away_team_espn_id"], "222")



    def test_enrich_schedule_context_swaps_espn_ids_for_reversed_orientation(self):
        ncaa = [{"game_id": "n2", "home_team": "Villanova", "away_team": "UConn"}]
        espn = [{
            "home_team": "Connecticut", "away_team": "Villanova",
            "home_team_espn_id": "41", "away_team_espn_id": "222",
            "venue_id": "999", "venue_city": "New York", "venue_state": "NY",
            "neutral_site": True,
        }]
        row = enrich_schedule_context(ncaa, espn)[0]
        self.assertEqual(row["home_team_espn_id"], "222")
        self.assertEqual(row["away_team_espn_id"], "41")
        self.assertEqual(row["venue_id"], "999")

class PlayerStatsCacheTests(unittest.TestCase):
    def _cache(self, directory, fetched_at, season=2027):
        meta = Path(directory) / "player_stats_meta.json"
        data = Path(directory) / "player_stats.csv"
        meta.write_text(json.dumps({"season": season, "fetched_at_utc": fetched_at}), encoding="utf-8")
        pd.DataFrame([{
            "player_name": f"Player {i}", "team": "Example U", "games": 8,
            "min_pct": 72.5, "usage": 24.0, "o_rtg": 118.0, "bpm": 5.2,
        } for i in range(500)]).to_csv(data, index=False)
        return meta, data

    def test_cached_profile_keeps_original_fetch_timestamp(self):
        now = datetime(2026, 12, 4, 12, 0, tzinfo=timezone.utc)
        with tempfile.TemporaryDirectory() as directory:
            meta, data = self._cache(directory, "2026-12-04T00:00:00+00:00")
            frame, status, detail, fetched_at = load_player_stats_cache(meta, data, 2027, now)
        self.assertEqual(status, "CACHED")
        self.assertEqual(len(frame), 500)
        self.assertEqual(fetched_at, "2026-12-04T00:00:00+00:00")
        self.assertIn("12.0 hours", detail)

    def test_old_but_allowed_cache_is_labeled_stale_and_not_refreshed(self):
        now = datetime(2026, 12, 4, 12, 0, tzinfo=timezone.utc)
        with tempfile.TemporaryDirectory() as directory:
            meta, data = self._cache(directory, "2026-12-02T12:00:00+00:00")
            frame, status, detail, fetched_at = load_player_stats_cache(meta, data, 2027, now)
        self.assertEqual(status, "STALE_CACHE")
        self.assertEqual(fetched_at, "2026-12-02T12:00:00+00:00")
        self.assertIn("48.0 hours", detail)

    def test_wrong_season_cache_is_rejected(self):
        now = datetime(2026, 12, 4, 12, 0, tzinfo=timezone.utc)
        with tempfile.TemporaryDirectory() as directory:
            meta, data = self._cache(directory, "2026-12-04T00:00:00+00:00", season=2026)
            frame, status, detail, fetched_at = load_player_stats_cache(meta, data, 2027, now)
        self.assertEqual(status, "ERROR")
        self.assertTrue(frame.empty)
        self.assertIsNone(fetched_at)
        self.assertIn("wrong season", detail)





class AlternateCandidateRankingTests(unittest.TestCase):
    def test_alternate_shortlist_includes_research_coverage_without_calling_it_edge(self):
        from app.alternate_candidates import rank_alternate_candidates
        projections = [
            {"home_team": "A", "away_team": "B", "pregame_eligible": True,
             "projected_margin_home": 4.0, "v2_projected_margin_home": 4.0,
             "projected_total": 145.0, "v2_projected_total": 145.0},
            {"home_team": "C", "away_team": "D", "pregame_eligible": True,
             "projected_margin_home": 4.0, "v2_projected_margin_home": 4.0,
             "projected_total": 145.0, "v2_projected_total": 145.0},
        ]
        research = [
            {"home_team": "C", "away_team": "D",
             "availability_alert_count": 1,
             "availability_alert_player_profile_matches": 1,
             "home_vs_opponents_similar_to_away_style_count": 2,
             "away_vs_opponents_similar_to_home_style_count": 1,
             "four_factors_source": "Bart Torvik public season Four Factors CSV"},
        ]
        ranked = rank_alternate_candidates([], projections, research, max_candidates=2)
        self.assertEqual(ranked[0]["home_team"], "C")
        self.assertGreater(ranked[0]["score"], ranked[1]["score"])
        self.assertEqual(len(ranked), 2)

    def test_alternate_shortlist_respects_pregame_and_candidate_limit(self):
        from app.alternate_candidates import rank_alternate_candidates
        projections = [
            {"home_team": "A", "away_team": "B", "pregame_eligible": True},
            {"home_team": "C", "away_team": "D", "pregame_eligible": False},
            {"home_team": "E", "away_team": "F", "pregame_eligible": True},
        ]
        ranked = rank_alternate_candidates([], projections, [], max_candidates=1)
        self.assertEqual(len(ranked), 1)
        self.assertNotEqual((ranked[0]["home_team"], ranked[0]["away_team"]), ("C", "D"))

if __name__ == "__main__":
    unittest.main()


class AnalystReviewQueueTests(unittest.TestCase):
    def test_creates_one_explicitly_unreviewed_row_per_game(self):
        from app.analyst_review import build_analyst_review_queue
        rows = [
            {"game_id": "g1", "date": "2026-12-05", "home_team": "A",
             "away_team": "B", "tip_time": "7:00 PM", "venue": "Arena"},
            {"game_id": "g1", "date": "2026-12-05", "home_team": "A",
             "away_team": "B"},
            {"game_id": "g2", "date": "2026-12-05", "home_team": "C",
             "away_team": "D"},
        ]
        queue = build_analyst_review_queue(rows)
        self.assertEqual(len(queue), 2)
        self.assertEqual(queue[0]["review_status"], "NOT_REVIEWED")
        self.assertEqual(queue[0]["venue"], "Arena")
        self.assertEqual(queue[0]["offensive_matchup_thesis"], "")
        self.assertEqual(queue[1]["game_id"], "g2")

    def test_missing_game_id_deduplicates_by_date_and_matchup(self):
        from app.analyst_review import build_analyst_review_queue
        rows = [
            {"date": "2026-12-05", "home_team": "Home", "away_team": "Away"},
            {"date": "2026-12-05", "home_team": "HOME", "away_team": "AWAY"},
        ]
        self.assertEqual(len(build_analyst_review_queue(rows)), 1)
