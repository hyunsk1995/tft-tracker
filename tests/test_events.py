import unittest

from events import detect_events
from tests.helpers import make_row


def events(prev: dict, now: dict) -> list[str]:
    return detect_events([now], [prev])


class DetectEventsTest(unittest.TestCase):
    def test_no_previous_data_means_no_events(self):
        self.assertEqual(detect_events([make_row()], []), [])

    def test_small_change_is_quiet(self):
        self.assertEqual(events(make_row(rank="G4 50", total=1250),
                                make_row(rank="G4 90", total=1290)), [])

    def test_promotion_and_demotion(self):
        up = events(make_row(rank="G4 90", total=1290), make_row(rank="G3 10", total=1310))
        self.assertEqual(len(up), 1)
        self.assertIn("승급", up[0])
        self.assertIn("Gold 4 90 LP → Gold 3 10 LP", up[0])
        down = events(make_row(rank="G3 0", total=1300), make_row(rank="G4 70", total=1270))
        self.assertEqual(len(down), 1)
        self.assertIn("강등", down[0])

    def test_placement_from_unranked(self):
        out = events(make_row(rank="UR 0", total=0), make_row(rank="S2 10", total=1010))
        self.assertTrue(any("랭크 진입" in e for e in out))
        self.assertFalse(any("승급" in e for e in out))

    def test_goal_achieved_once(self):
        before = make_row(rank="G1 90", total=1590)
        done = make_row(rank="P4 5", total=1605)
        out = events(before, done)
        self.assertTrue(any("목표 달성" in e and "Platinum 4" in e for e in out))
        # 이미 달성한 상태에서는 다시 알리지 않는다
        again = events(done, make_row(rank="P4 30", total=1630))
        self.assertFalse(any("목표 달성" in e for e in again))

    def test_big_lp_swings(self):
        up = events(make_row(rank="S4 0", total=800, goal_total=2000),
                    make_row(rank="S4 99", total=899, goal_total=2000))
        self.assertEqual(up, [])
        up = events(make_row(rank="E4 0", total=2000, goal_total=2800),
                    make_row(rank="E4 99", total=2099, goal_total=2800))
        self.assertEqual(up, [])
        big = events(make_row(rank="M 0", total=2800, goal_total=3500),
                     make_row(rank="M 150", total=2950, goal_total=3500))
        self.assertEqual(len(big), 1)
        self.assertIn("+150 LP", big[0])
        drop = events(make_row(rank="M 150", total=2950, goal_total=3500),
                      make_row(rank="M 30", total=2830, goal_total=3500))
        self.assertIn("-120 LP", drop[0])

    def test_errors_are_ignored(self):
        ok = make_row(rank="G4 50", total=1250)
        failed = make_row(rank="조회실패", total=None, error="네트워크 오류")
        self.assertEqual(events(ok, failed), [])
        self.assertEqual(events(failed, ok), [])


if __name__ == "__main__":
    unittest.main()
