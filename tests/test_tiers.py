import unittest

from tiers import (
    format_short_rank, goal_text, parse_goal, rank_order, rank_text, to_total_lp,
)


class TotalLpTest(unittest.TestCase):
    def test_division_tiers(self):
        self.assertEqual(to_total_lp("IRON", "IV", 0), 0)
        self.assertEqual(to_total_lp("GOLD", "IV", 46), 1246)
        self.assertEqual(to_total_lp("EMERALD", "I", 69), 2369)
        self.assertEqual(to_total_lp("EMERALD", "1", 69), 2369)

    def test_apex_tiers_share_base(self):
        self.assertEqual(to_total_lp("MASTER", None, 0), 2800)
        self.assertEqual(to_total_lp("CHALLENGER", "I", 950), 3750)

    def test_unranked_and_invalid(self):
        self.assertEqual(to_total_lp("UNRANKED", None, 0), 0)
        self.assertIsNone(to_total_lp("GOLD", None, 10))
        self.assertIsNone(to_total_lp("GOLD", "V", 10))
        self.assertIsNone(to_total_lp("WOOD", "IV", 10))
        self.assertIsNone(to_total_lp("GOLD", "IV", None))


class ShortRankTest(unittest.TestCase):
    def test_format_short_rank(self):
        self.assertEqual(format_short_rank("EMERALD", "IV", 80), "E4 80")
        self.assertEqual(format_short_rank("GRANDMASTER", "I", 120), "GM 120")
        self.assertEqual(format_short_rank("UNRANKED", None, 0), "UR 0")

    def test_rank_text(self):
        self.assertEqual(rank_text("E4 80"), "Emerald 4 80 LP")
        self.assertEqual(rank_text("M 120"), "Master 120 LP")
        self.assertEqual(rank_text("GM 5"), "Grandmaster 5 LP")
        self.assertEqual(rank_text("UR 0"), "Unranked")
        self.assertEqual(rank_text("조회실패"), "조회실패")

    def test_rank_order(self):
        ranks = ["UR 0", "I4 0", "S4 99", "S1 0", "G4 0", "D1 99", "M 0"]
        orders = [rank_order(r) for r in ranks]
        self.assertEqual(orders, sorted(orders))
        self.assertEqual(len(set(orders)), len(orders))
        self.assertEqual(rank_order("G4 0"), rank_order("G4 99"))   # LP는 순서에 영향 없음
        self.assertEqual(rank_order("조회실패"), (-1, 0))


class GoalTest(unittest.TestCase):
    def test_parse_goal(self):
        self.assertEqual(parse_goal("M 0"), 2800)
        self.assertEqual(parse_goal("M 200"), 3000)
        self.assertEqual(parse_goal("D4 0"), 2400)
        self.assertEqual(parse_goal("E4 50"), 2050)
        self.assertEqual(parse_goal("p4"), 1600)

    def test_parse_goal_matches_total_lp(self):
        self.assertEqual(parse_goal("E2 30"), to_total_lp("EMERALD", "II", 30))

    def test_parse_goal_rejects_bad_input(self):
        for bad in ["", "X4 0", "D5 0", "D 0"]:
            with self.assertRaises(ValueError, msg=bad):
                parse_goal(bad)

    def test_goal_text(self):
        self.assertEqual(goal_text("E4 0"), "Emerald 4")
        self.assertEqual(goal_text("E4 50"), "Emerald 4 50 LP")
        self.assertEqual(goal_text("M 0"), "Master")
        self.assertEqual(goal_text("M 200"), "Master 200 LP")

    def test_every_configured_goal_is_valid(self):
        from config import PLAYERS
        for p in PLAYERS:
            self.assertGreater(parse_goal(p["goal"]), 0, p["name"])
            self.assertTrue(goal_text(p["goal"]))
            self.assertIn("#", p["riot_id"], p["name"])


if __name__ == "__main__":
    unittest.main()
