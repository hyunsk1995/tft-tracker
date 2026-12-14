import unittest

from parser import find_solo_rank


class FindSoloRankTest(unittest.TestCase):
    def test_korean_and_english_formats(self):
        self.assertEqual(find_solo_rank("다이아몬드 I 81 LP"), ("DIAMOND", "1", 81))
        self.assertEqual(find_solo_rank("EMERALD IV 20 LP"), ("EMERALD", "4", 20))
        self.assertEqual(find_solo_rank("Master0 LP"), ("MASTER", None, 0))
        self.assertEqual(find_solo_rank("Unranked0 LP"), ("UNRANKED", None, 0))

    def test_no_rank_in_text(self):
        self.assertIsNone(find_solo_rank("전적이 없습니다"))

    def test_skips_double_up(self):
        filler = "최근 20게임 평균 등수 4.2 · 승률 55% · 순방률 60%\n" * 2
        body = f"더블 업\n골드 II 40 LP\n{filler}랭크 게임\n{filler}실버 I 10 LP"
        self.assertEqual(find_solo_rank(body), ("SILVER", "1", 10))
        self.assertIsNone(find_solo_rank("더블 업\n골드 II 40 LP"))

    def test_apex_lp_is_not_mistaken_for_division(self):
        self.assertEqual(find_solo_rank("Master 120 LP"), ("MASTER", None, 120))
        self.assertEqual(find_solo_rank("마스터 40 LP"), ("MASTER", None, 40))
        self.assertEqual(find_solo_rank("챌린저 1024 LP"), ("CHALLENGER", None, 1024))
        self.assertEqual(find_solo_rank("골드 4 40 LP"), ("GOLD", "4", 40))
        self.assertEqual(find_solo_rank("골드 2 3 LP"), ("GOLD", "2", 3))

    def test_prefers_section_after_anchor(self):
        body = "플래티넘 IV 5 LP\n랭크 게임\n골드 III 77 LP"
        self.assertEqual(find_solo_rank(body), ("GOLD", "3", 77))

    def test_division_required_below_master(self):
        self.assertIsNone(find_solo_rank("골드 40 LP"))


if __name__ == "__main__":
    unittest.main()
