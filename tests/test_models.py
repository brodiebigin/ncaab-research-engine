import unittest
from models.projection import american_to_implied, ev_per_unit, decimal_to_implied, ev_per_unit_decimal, grade_market_rows, project_game, project_game_v2, project_game_v3, build_team_lookup, build_factor_lookup, _norm_team

class ModelTests(unittest.TestCase):
    def test_implied_probability(self):
        self.assertAlmostEqual(american_to_implied(-110), 110/210, places=6)
    def test_ev_even_money(self):
        self.assertAlmostEqual(ev_per_unit(0.5, 100), 0.0, places=6)

    def test_invalid_american_odds_are_rejected(self):
        for price in (0, -99, 99, float("inf"), float("-inf"), float("nan")):
            with self.subTest(price=price):
                with self.assertRaises(ValueError):
                    american_to_implied(price)
                with self.assertRaises(ValueError):
                    ev_per_unit(0.5, price)

    def test_invalid_decimal_odds_and_probabilities_are_rejected(self):
        for price in (1.0, 0.0, -2.0, float("inf"), float("nan")):
            with self.subTest(price=price):
                with self.assertRaises(ValueError):
                    decimal_to_implied(price)
                with self.assertRaises(ValueError):
                    ev_per_unit_decimal(0.5, price)
        for probability in (-0.01, 1.01, float("nan"), float("inf")):
            with self.subTest(probability=probability):
                with self.assertRaises(ValueError):
                    ev_per_unit(probability, -110)
                with self.assertRaises(ValueError):
                    ev_per_unit_decimal(probability, 1.91)

    def test_market_grader_skips_nonstandard_american_prices(self):
        projection = {"projected_margin_home": 0.0, "projected_total": 145.0}
        rows = [
            {"period": "ft", "market": "moneyline", "side": "home", "odds": -99, "odds_format": "american"},
            {"period": "ft", "market": "moneyline", "side": "home", "odds": 99, "odds_format": "american"},
            {"period": "ft", "market": "moneyline", "side": "home", "odds": -110, "odds_format": "american"},
        ]
        result = grade_market_rows(projection, rows)
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0]["odds"], -110)

    def test_away_spread_uses_selected_team_line_in_output(self):
        projection = {"home_team":"Home U","away_team":"Away U","projected_margin_home":2.0,"projected_total":140.0}
        rows = [{"home_team":"Home U","away_team":"Away U","period":"ft","market":"spread","side":"away","line":-4.5,"odds":1.91,"odds_format":"decimal"}]
        result = grade_market_rows(projection, rows)
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0]["line"], 4.5)
        self.assertEqual(result[0]["line_convention"], "selected_side")
        self.assertEqual(result[0]["home_handicap_line"], -4.5)

    def test_decimal_odds_are_used_in_market_ev(self):
        projection = {"home_team":"Home U","away_team":"Away U","projected_margin_home":0.0,"projected_total":140.0}
        rows = [{"home_team":"Home U","away_team":"Away U","period":"ft","market":"moneyline","side":"home","odds":2.2,"odds_format":"decimal"}]
        result = grade_market_rows(projection, rows)
        self.assertEqual(len(result), 1)
        self.assertAlmostEqual(result[0]["break_even_probability"], 1/2.2, places=4)
        self.assertAlmostEqual(result[0]["expected_value_per_unit"], 0.1, places=6)
        self.assertAlmostEqual(result[0]["minimum_decimal_odds_3pct_ev"], 2.06, places=4)
        self.assertAlmostEqual(result[0]["minimum_american_odds_3pct_ev"], 106.0, places=1)

    def test_decimal_odds_implied_and_ev(self):
        self.assertAlmostEqual(decimal_to_implied(2.0), 0.5, places=6)
        self.assertAlmostEqual(ev_per_unit_decimal(0.5, 2.0), 0.0, places=6)
        self.assertAlmostEqual(ev_per_unit_decimal(0.55, 1.91), 0.0505, places=4)
    def test_decimal_price_math(self):
        self.assertAlmostEqual(decimal_to_implied(1.909), 1/1.909, places=6)
        self.assertAlmostEqual(ev_per_unit_decimal(0.55, 1.909), 0.55*0.909-0.45, places=6)
    def test_team_alias_collision_is_rejected(self):
        import pandas as pd
        frame = pd.DataFrame([
            {"team":"UConn","adjoe":110,"adjde":95,"adjt":68},
            {"team":"Connecticut","adjoe":109,"adjde":96,"adjt":67},
        ])
        with self.assertRaises(ValueError):
            build_team_lookup(frame)

    def test_state_name_variants_normalize_to_ncaa_abbreviations(self):
        self.assertEqual(_norm_team("Tennessee State"), _norm_team("Tennessee St."))
        self.assertEqual(_norm_team("Kansas State"), _norm_team("Kansas St."))
        self.assertEqual(_norm_team("Norfolk State"), _norm_team("Norfolk St."))

    def test_team_aliases(self):
        self.assertEqual(_norm_team('Western Ill.'), _norm_team('Western Illinois'))
        self.assertEqual(_norm_team('CSU Bakersfield'), _norm_team('Cal St. Bakersfield'))
    def test_projection(self):
        rows = [
            {"team":"Home U","adjoe":110,"adjde":95,"adjt":68,"rank":10},
            {"team":"Away U","adjoe":105,"adjde":100,"adjt":66,"rank":20},
        ]
        p = project_game("Home U","Away U",build_team_lookup(__import__("pandas").DataFrame(rows)))
        self.assertIsNotNone(p)
        self.assertGreater(p["projected_home"], p["projected_away"])
        lookup = build_team_lookup(__import__("pandas").DataFrame(rows))
        v2_home = project_game_v2("Home U", "Away U", lookup)
        v2_neutral = project_game_v2("Home U", "Away U", lookup, neutral_site=True)
        self.assertAlmostEqual(v2_home["v2_projected_margin_home"] - v2_neutral["v2_projected_margin_home"], 2.5, places=2)
        self.assertAlmostEqual(v2_home["v2_projected_total"], v2_neutral["v2_projected_total"], places=2)
        self.assertAlmostEqual(v2_home["v2_projected_margin_home"] - v2_neutral["v2_projected_margin_home"], 2.5, places=2)

    def test_v3_removes_home_court_from_total_without_changing_margin(self):
        import pandas as pd
        lookup = build_team_lookup(pd.DataFrame([
            {"team":"Home U","adjoe":110,"adjde":95,"adjt":68},
            {"team":"Away U","adjoe":105,"adjde":100,"adjt":66},
        ]))
        v1 = project_game("Home U", "Away U", lookup)
        v3 = project_game_v3("Home U", "Away U", lookup)
        self.assertAlmostEqual(v3["v3_projected_margin_home"], v1["projected_margin_home"], places=2)
        self.assertAlmostEqual(v3["v3_projected_total"], v1["projected_total"] - 2.5, places=2)
        self.assertAlmostEqual(v3["v3_projected_home"] - v1["projected_home"], -1.25, places=2)
        self.assertAlmostEqual(v3["v3_projected_away"] - v1["projected_away"], -1.25, places=2)
        neutral_v1 = project_game("Home U", "Away U", lookup, neutral_site=True)
        neutral_v3 = project_game_v3("Home U", "Away U", lookup, neutral_site=True)
        self.assertAlmostEqual(neutral_v3["v3_projected_total"], neutral_v1["projected_total"], places=2)

    def test_original_baseline_removes_home_court_at_neutral_site(self):
        import pandas as pd
        lookup = build_team_lookup(pd.DataFrame([
            {"team":"Home U","adjoe":110,"adjde":95,"adjt":68},
            {"team":"Away U","adjoe":105,"adjde":100,"adjt":66},
        ]))
        home = project_game("Home U", "Away U", lookup)
        neutral = project_game("Home U", "Away U", lookup, neutral_site=True)
        self.assertAlmostEqual(home["projected_margin_home"] - neutral["projected_margin_home"], 2.5, places=2)
        self.assertAlmostEqual(home["projected_total"] - neutral["projected_total"], 2.5, places=2)

    def test_malformed_market_rows_are_skipped_without_aborting(self):
        projection = {"projected_margin_home": 4.0, "projected_total": 145.0}
        rows = [
            {"period":"ft", "market":"spread", "side":"home", "line":None, "odds":1.91, "odds_format":"decimal"},
            {"period":"ft", "market":"total", "side":"over", "line":140.5, "odds":1.91, "odds_format":"decimal"},
        ]
        result = grade_market_rows(projection, rows)
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0]["market"], "total")
        self.assertEqual(result[0]["probability_calibration_status"], "UNCALIBRATED")
        self.assertFalse(result[0]["edge_is_verified"])
        self.assertFalse(result[0]["eligible_for_official_card"])

    def test_extreme_model_market_spread_gap_is_review_not_ev_pick(self):
        projection = {"projected_margin_home":13.14, "projected_total":146.0}
        rows = [{
            "period":"ft", "market":"spread", "side":"away",
            "line":-30.5, "odds":1.83, "odds_format":"decimal",
        }]
        result = grade_market_rows(projection, rows)
        self.assertEqual(len(result), 1)
        self.assertGreater(result[0]["expected_value_per_unit"], 0.03)
        self.assertEqual(result[0]["classification"], "REVIEW_MODEL_MARKET_GAP")
        self.assertTrue(result[0]["market_gap_review"])
        self.assertAlmostEqual(result[0]["model_market_gap_points"], 17.36, places=2)

    def test_extreme_moneyline_probability_gap_is_manual_review(self):
        projection = {"projected_margin_home":13.14, "projected_total":146.0}
        rows = [{
            "period":"ft", "market":"moneyline", "side":"away",
            "odds":14.0, "odds_format":"decimal",
        }]
        result = grade_market_rows(projection, rows)
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0]["classification"], "REVIEW_MODEL_MARKET_GAP")
        self.assertGreaterEqual(result[0]["model_market_gap_probability"], 0.10)

    def test_team_total_market_uses_team_points(self):
        projection = {
            "projected_margin_home": 4.0, "projected_total": 145.0,
            "projected_home": 75.0, "projected_away": 70.0,
        }
        rows = [{
            "period":"ft", "market":"team_total_home", "side":"over",
            "line":70.5, "odds":1.91, "odds_format":"decimal",
        }]
        result = grade_market_rows(projection, rows)
        self.assertEqual(len(result), 1)
        self.assertIn("home team over", result[0]["selection"])
        self.assertGreater(result[0]["model_probability"], 0.5)

    def test_away_spread_label_uses_positive_selected_line(self):
        projection = {"projected_margin_home": 0.0, "projected_total": 150.0}
        rows = [{
            "period":"ft", "market":"spread", "side":"away",
            "line":-3.5, "odds":1.91, "odds_format":"decimal",
        }]
        result = grade_market_rows(projection, rows)
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0]["line"], 3.5)
        self.assertEqual(result[0]["line_convention"], "selected_side")
        self.assertEqual(result[0]["home_handicap_line"], -3.5)
        self.assertEqual(result[0]["selection"], "away spread +3.5")

    def test_market_grader_uses_decimal_odds(self):
        projection = {"projected_margin_home": 0.0, "projected_total": 150.0}
        rows = [{
            "period": "ft", "market": "total", "side": "over",
            "line": 140.0, "odds": 1.909, "odds_format": "decimal",
        }]
        result = grade_market_rows(projection, rows)
        self.assertEqual(len(result), 1)
        self.assertAlmostEqual(result[0]["break_even_probability"], 1/1.909, places=4)
        self.assertAlmostEqual(result[0]["expected_value_per_unit"],
                               result[0]["model_probability"]*(1.909-1)-(1-result[0]["model_probability"]),
                               places=4)

    def test_ncaascoreboard_torvik_aliases(self):
        pairs = [
            ("Washington St.", "Washington State"),
            ("Southern Ill.", "Southern Illinois"),
            ("Northern Colo.", "Northern Colorado"),
            ("UTRGV", "UT Rio Grande Valley"),
            ("Nicholls", "Nicholls St."),
            ("Portland St.", "Portland State"),
            ("Eastern Wash.", "Eastern Washington"),
            ("California Baptist", "Cal Baptist"),
            ("Wright St.", "Wright State"),
            ("Weber St.", "Weber State"),
            ("Long Beach St.", "Long Beach State"),
            ("Sacramento St.", "Sacramento State"),
            ("Grambling", "Grambling St."),
            ("W Illinois", "Western Illinois"),
            ("C Arkansas", "Central Arkansas"),
            ("USC", "Southern California"),
            ("Army", "Army West Point"),
            ("MD Eastern", "Maryland Eastern Shore"),
            ("E Michigan", "Eastern Michigan"),
            ("UMass", "Massachusetts"),
            ("PSU York", "Penn State York"),
            ("E Kentucky", "Eastern Kentucky"),
            ("SC State", "South Carolina State"),
            ("FAU", "Florida Atlantic"),
            ("Loyola MD", "Loyola Maryland"),
            ("UNCW", "UNC Wilmington"),
            ("Long Island", "LIU"),
            ("Purdue FW", "Purdue Fort Wayne"),
            ("N Kentucky", "Northern Kentucky"),
            ("W Michigan", "Western Michigan"),
            ("UL Monroe", "ULM"),
            ("C Michigan", "Central Michigan"),
            ("E Illinois", "Eastern Illinois"),
            ("Illinois St", "Illinois State"),
            ("Hou Christian", "Houston Christian"),
            ("AR-Pine Bluff", "Arkansas-Pine Bluff"),
            ("Eastern Ore.", "Eastern Oregon"),
            ("Coastal", "Coastal Carolina"),
            ("SC State", "South Carolina State"),
            ("Fla Atlantic", "Florida Atlantic"),
            ("Queens", "Queens (NC)"),
            ("Kent St.", "Kent State"),
            ("Eastern Ill.", "Eastern Illinois"),
            ("Ark.-Pine Bluff", "Arkansas-Pine Bluff"),
            ("VA Lynchburg", "Virginia-Lynchburg"),
            ("FDU", "Fairleigh Dickinson"),
            ("Sam Houston", "Sam Houston St."),
            ("Sam Houston State", "Sam Houston St."),
            ("LMU (CA)", "Loyola Marymount"),
            ("LMU", "Loyola Marymount"),
            ("UNI", "Northern Iowa"),
            ("Prairie View", "Prairie View A&M"),
            ("Jarvis Chrstn", "Jarvis Christian"),
        ]
        for scoreboard_name, ratings_name in pairs:
            with self.subTest(scoreboard_name=scoreboard_name):
                self.assertEqual(_norm_team(scoreboard_name), _norm_team(ratings_name))



    def test_v2_uses_four_factors_and_reports_missing_data(self):
        import pandas as pd
        ratings = pd.DataFrame([
            {"team": "Home U", "adjoe": 110, "adjde": 95, "adjt": 68},
            {"team": "Away U", "adjoe": 105, "adjde": 100, "adjt": 66},
        ])
        lookup = build_team_lookup(ratings)
        factors = {
            _norm_team("Home U"): {
                "efg_pct": 52.0, "efg_pct_def": 48.0, "ftr": .34,
                "ftr_def": .28, "or_pct": 34.0, "dr_pct": 72.0,
                "to_pct": 15.0, "to_pct_def": 21.0, "games_played": 3,
            },
            _norm_team("Away U"): {
                "efg_pct": 50.0, "efg_pct_def": 50.0, "ftr": .30,
                "ftr_def": .30, "or_pct": 30.0, "dr_pct": 70.0,
                "to_pct": 18.0, "to_pct_def": 18.0, "games_played": 3,
            },
        }
        without = project_game_v2("Home U", "Away U", lookup)
        with_factors = project_game_v2("Home U", "Away U", lookup, factor_lookup=factors)
        self.assertEqual(with_factors["v2_four_factor_status"], "APPLIED")
        self.assertEqual(with_factors["v2_four_factor_source"], "TORVIK")
        self.assertTrue(with_factors["v2_model"].endswith("_torvik"))
        self.assertNotEqual(with_factors["v2_projected_margin_home"], without["v2_projected_margin_home"])
        self.assertNotEqual(with_factors["v2_projected_total"], without["v2_projected_total"])
        self.assertLessEqual(abs(with_factors["v2_home_four_factor_adjustment_per100"]), 4.0)
        self.assertLessEqual(abs(with_factors["v2_away_four_factor_adjustment_per100"]), 4.0)
        early_sample = {
            key: {**value, "games_played": 2}
            for key, value in factors.items()
        }
        shrunk = project_game_v2(
            "Home U", "Away U", lookup, factor_lookup=early_sample
        )
        self.assertAlmostEqual(
            shrunk["v2_home_four_factor_adjustment_per100"],
            with_factors["v2_home_four_factor_adjustment_per100"] * 0.8,
            places=4,
        )

        missing = project_game_v2("Home U", "Away U", lookup, factor_lookup={})
        self.assertEqual(missing["v2_four_factor_status"], "UNAVAILABLE")
        self.assertEqual(missing["v2_projected_margin_home"], without["v2_projected_margin_home"])
        partial = project_game_v2("Home U", "Away U", lookup, factor_lookup={
            _norm_team("Home U"): factors[_norm_team("Home U")]
        })
        self.assertEqual(partial["v2_four_factor_status"], "MISSING_TEAM_FACTORS")
        espn_factors = {
            key: {**value, "source": "ESPN_TEAM_BOX_SPORTSDAVERSE", "games_played": 5}
            for key, value in factors.items()
        }
        espn_projection = project_game_v2(
            "Home U", "Away U", lookup, factor_lookup=espn_factors
        )
        self.assertEqual(espn_projection["v2_four_factor_source"], "ESPN")
        self.assertEqual(espn_projection["v2_home_factor_games"], 5.0)
        self.assertEqual(espn_projection["v2_away_factor_games"], 5.0)
        self.assertTrue(espn_projection["v2_model"].endswith("_espn"))



    def test_espn_factor_rows_are_filtered_to_the_d1_ratings_universe(self):
        from models.projection import filter_factor_rows_to_rated_teams, _norm_team
        self.assertEqual(_norm_team("ULM"), _norm_team("Louisiana Monroe"))
        self.assertEqual(_norm_team("San José State"), _norm_team("San Jose St."))
        rated = {
            _norm_team("Michigan St."): {},
            _norm_team("Queens"): {},
            _norm_team("Texas A&M Corpus Chris"): {},
            _norm_team("San Jose St."): {},
        }
        rows = [
            {"team": "Michigan State", "efg_pct": 55},
            {"team": "Queens University", "efg_pct": 54},
            {"team": "Texas A&M-Corpus Christi", "efg_pct": 53},
            {"team": "San José State", "efg_pct": 52},
            {"team": "Bethesda", "efg_pct": 40},
        ]
        filtered = filter_factor_rows_to_rated_teams(rows, rated)
        self.assertEqual([row["team"] for row in filtered], [
            "Michigan State", "Queens University",
            "Texas A&M-Corpus Christi", "San José State"
        ])

    def test_four_factor_lookup_rejects_alias_collisions_and_implausible_units(self):
        import pandas as pd
        with self.assertRaises(ValueError):
            build_factor_lookup([
                {"team": "Miami", "efg_pct": 50},
                {"team": "Miami FL", "efg_pct": 51},
            ])
        adjustment = __import__("models.projection", fromlist=["_four_factor_efficiency_adjustment"])._four_factor_efficiency_adjustment
        valid = {
            "efg_pct": 52.0, "to_pct": 18.0, "or_pct": 30.0, "ftr": .30,
            "games_played": 3,
        }
        opponent = {
            "efg_pct_def": 50.0, "to_pct_def": 18.0,
            "dr_pct": 70.0, "ftr_def": .30, "games_played": 3,
        }
        self.assertIsNotNone(adjustment(valid, opponent))
        invalid = {**valid, "ftr": 30.0}
        self.assertIsNone(adjustment(invalid, opponent))


    def test_december_market_archive_team_aliases_are_reconciled(self):
        from models.projection import _norm_team
        pairs = [
            ("Detroit", "Detroit Mercy"),
            ("ETSU", "East Tenn State"),
            ("IU Indy", "IU Indianapolis"),
            ("IPFW", "Purdue Fort Wayne"),
            ("MD Eastern Shore", "Maryland Eastern Shore"),
            ("N.C. Central", "North Carolina Central"),
            ("NC Greensboro", "UNC Greensboro"),
            ("UMBC", "MD Baltimore County"),
            ("Western KY", "Western Kentucky"),
            ("Charleston So.", "Charleston Southern"),
            ("SFA", "Stephen F. Austin"),
            ("LSU New Orleans", "New Orleans"),
            ("UNCW", "NC Wilmington"),
            ("FGCU", "Florida Gulf Coast"),
            ("St. Joseph's", "Saint Joseph's"),
            ("Albany NY", "UAlbany"),
            ("MTSU", "Middle Tennessee State"),
            ("Texas A&M Corpus", "Texas A&M Corpus Christi"),
            ("SIUE", "SIU Edwardsville"),
            ("UTSA", "Texas San Antonio"),
            ("Miami Florida", "Miami (FL)"),
            ("UCF", "Central Florida"),
            ("St. Peter's", "Saint Peter's"),
            ("UL Lafayette", "Louisiana"),
            ("Charlotte U", "Charlotte"),
            ("SE Missouri State", "Southeast Mo. St."),
            ("Arkansas Little Rock", "Little Rock"),
            ("UIW", "Incarnate Word"),
            ("Southeastern La.", "Southeastern Louisiana"),
        ]
        for left, right in pairs:
            with self.subTest(left=left, right=right):
                self.assertEqual(_norm_team(left), _norm_team(right))



    def test_st_johns_ny_scoreboard_name_matches_market_name(self):
        from models.projection import _norm_team
        self.assertEqual(_norm_team("St. John's (NY)"), _norm_team("St. John's"))

    def test_final_december_schedule_abbreviations_are_reconciled(self):
        from models.projection import _norm_team
        self.assertEqual(_norm_team("Southern Ind."), _norm_team("Southern Indiana"))
        self.assertEqual(_norm_team("North Ala."), _norm_team("North Alabama"))
        self.assertEqual(_norm_team("A&M-Corpus Christi"), _norm_team("Texas A&M Corpus"))

if __name__ == "__main__":
    unittest.main()
