import json
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest import mock

import history
from tests.helpers import in_temp_dir, make_row

PLAYER = {"name": "홍길동", "riot_id": "길동#KR1", "team": "A팀", "goal": "P4 0"}


def snap(ts: datetime, total: int, error=None) -> dict:
    return {"timestamp": ts.isoformat(timespec="seconds"),
            "players": [make_row(total=total, error=error)]}


class BuildRowTest(unittest.TestCase):
    def test_normal_row(self):
        row = history.build_row(PLAYER, ("GOLD", "IV", 50), None, {"누적점수": 1200}, [1, 2])
        self.assertEqual(row["현재랭크"], "G4 50")
        self.assertEqual(row["누적점수"], 1250)
        self.assertEqual(row["남은LP"], 350)
        self.assertEqual(row["변화LP"], 50)
        self.assertEqual(row["최근10판"], [1, 2])

    def test_goal_reached_never_negative(self):
        row = history.build_row(PLAYER, ("EMERALD", "IV", 0), None, None)
        self.assertEqual(row["남은LP"], 0)
        self.assertIsNone(row["변화LP"])

    def test_lookup_failure(self):
        row = history.build_row(PLAYER, None, "네트워크 오류", {"누적점수": 1200})
        self.assertEqual(row["현재랭크"], "조회실패")
        self.assertIsNone(row["누적점수"])
        self.assertIsNone(row["남은LP"])
        self.assertEqual(row["오류"], "네트워크 오류")


class YesterdaySnapshotTest(unittest.TestCase):
    def test_uses_last_snapshot_of_yesterday(self):
        today = datetime.now().replace(hour=12, minute=0, second=0, microsecond=0)
        y = today - timedelta(days=1)
        hist = [snap(y.replace(hour=3), 100), snap(y.replace(hour=23), 200), snap(today, 300)]
        self.assertEqual(history.load_yesterday_snapshot(hist)["홍길동"]["누적점수"], 200)

    def test_empty_when_no_snapshot_yesterday(self):
        self.assertEqual(history.load_yesterday_snapshot([snap(datetime.now(), 1)]), {})


class CompactHistoryTest(unittest.TestCase):
    def hourly(self, days: int, score) -> list[dict]:
        start = datetime(2026, 1, 1)
        return [snap(start + timedelta(hours=h), score(h)) for h in range(days * 24)]

    def test_recent_days_are_untouched(self):
        hist = self.hourly(2, lambda h: 1000)   # 변화가 전혀 없어도
        self.assertEqual(history.compact_history(hist), hist)

    def test_flat_middles_removed_but_change_points_kept(self):
        # 6시간마다 한 번씩만 점수가 오른다
        hist = self.hourly(10, lambda h: 1000 + (h // 6) * 10)
        out = history.compact_history(hist)
        self.assertLess(len(out), len(hist))
        kept = {s["timestamp"] for s in out}
        newest = datetime.fromisoformat(hist[-1]["timestamp"])
        for i in range(1, len(hist)):
            ts = datetime.fromisoformat(hist[i]["timestamp"])
            if ts < newest - timedelta(days=history.HISTORY_FULL_DAYS):
                changed = hist[i]["players"][0]["누적점수"] != hist[i - 1]["players"][0]["누적점수"]
                if changed:   # 변화 직전·직후 스냅샷은 남아 있어야 한다
                    self.assertIn(hist[i]["timestamp"], kept)
                    self.assertIn(hist[i - 1]["timestamp"], kept)

    def test_old_days_keep_only_last_snapshot(self):
        hist = self.hourly(30, lambda h: 1000 + h)   # 매시간 변해도
        out = history.compact_history(hist)
        first_day = [s for s in out if s["timestamp"].startswith("2026-01-01")]
        self.assertEqual([s["timestamp"] for s in first_day], ["2026-01-01T23:00:00"])

    def test_every_day_keeps_its_last_snapshot(self):
        hist = self.hourly(30, lambda h: 1000)
        kept = {s["timestamp"] for s in history.compact_history(hist)}
        for day in range(30):
            last = datetime(2026, 1, 1) + timedelta(days=day, hours=23)
            self.assertIn(last.isoformat(timespec="seconds"), kept)

    def test_idempotent_and_ordered(self):
        hist = self.hourly(30, lambda h: 1000 + (h // 5) * 7)
        once = history.compact_history(hist)
        self.assertEqual(history.compact_history(once), once)
        stamps = [s["timestamp"] for s in once]
        self.assertEqual(stamps, sorted(stamps))
        self.assertEqual(once[-1], hist[-1])

    def test_unknown_format_is_left_alone(self):
        hist = [{"players": []}, {"timestamp": "not a date", "players": []}]
        self.assertEqual(history.compact_history(hist), hist)
        self.assertEqual(history.compact_history([]), [])


class SaveLoadTest(unittest.TestCase):
    def test_round_trip_one_snapshot_per_line(self):
        with in_temp_dir(), mock.patch.object(history, "HISTORY_FILE", Path("h.json")):
            self.assertEqual(history.load_history(), [])
            hist = []
            history.save_history(hist, [make_row(total=1)])
            history.save_history(hist, [make_row(total=2)])
            text = Path("h.json").read_text(encoding="utf-8")
            self.assertEqual(json.loads(text), hist)
            self.assertEqual(history.load_history(), hist)
            self.assertEqual(len(text.strip().splitlines()), len(hist) + 2)   # '[' + 줄들 + ']'

    def test_corrupt_file_yields_empty_history(self):
        with in_temp_dir(), mock.patch.object(history, "HISTORY_FILE", Path("h.json")):
            Path("h.json").write_text("{broken", encoding="utf-8")
            self.assertEqual(history.load_history(), [])


if __name__ == "__main__":
    unittest.main()
