import unittest
from models.projection import american_to_implied, ev_per_unit, project_game, build_team_lookup, _norm_team

class ModelTests(unittest.TestCase):
    def test_implied_probability(self):
        self.assertAlmostEqual(american_to_implied(-110), 110/210, places=6)
    def test_ev_even_money(self):
        self.assertAlmostEqual(ev_per_unit(0.5, 100), 0.0, places=6)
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

if __name__ == "__main__":
    unittest.main()
