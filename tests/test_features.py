"""역전·연속 기록 알림, 시즌 통계, 달성 자동 기록, 팀 추이, 닉네임 변경, 커밋 생략 테스트."""

import json
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest import mock

import achievements
import main
import report
import riot_api
from events import detect_events
from tests.helpers import in_temp_dir, make_row


def teams(a_total: int, b_total: int, **extra) -> list[dict]:
    """목표 2000점인 두 팀(각 1명). 남은 LP = 2000 - total."""
    return [make_row("가", "A팀", "G4 0", a_total, "E4 0", 2000, **extra),
            make_row("나", "B팀", "G4 0", b_total, "E4 0", 2000, **extra)]


class LeadChangeTest(unittest.TestCase):
    def test_alert_when_leader_flips(self):
        out = detect_events(teams(1250, 1300), teams(1250, 1240))
        flips = [e for e in out if "역전" in e]
        self.assertEqual(len(flips), 1)
        self.assertIn("B팀이 앞서갑니다", flips[0])
        self.assertIn("B팀 700 LP vs A팀 750 LP", flips[0])

    def test_no_alert_when_leader_stays(self):
        out = detect_events(teams(1250, 1230), teams(1250, 1200))
        self.assertFalse(any("역전" in e for e in out))

    def test_no_alert_with_failed_lookup_or_missing_history(self):
        now = teams(1250, 1300)
        now[0].update({"오류": "네트워크 오류", "남은LP": None, "누적점수": None})
        self.assertFalse(any("역전" in e for e in detect_events(now, teams(1250, 1240))))
        self.assertEqual(detect_events(teams(1250, 1300), teams(1250, 1240)[:1])[:0], [])
        self.assertFalse(any("역전" in e for e in
                             detect_events(teams(1250, 1300), teams(1250, 1240)[:1])))

    def test_tie_is_not_a_flip(self):
        out = detect_events(teams(1250, 1250), teams(1250, 1240))
        self.assertFalse(any("역전" in e for e in out))


class StreakTest(unittest.TestCase):
    def events(self, prev_recent, recent) -> list[str]:
        return detect_events([make_row(recent=recent)], [make_row(recent=prev_recent)])

    def test_win_streak_announced_when_it_grows(self):
        self.assertEqual(self.events([1, 5, 3], [1, 1, 5, 3]), ["🔥 **홍길동** 2연속 1등!"])
        self.assertEqual(self.events([1, 1, 5], [1, 1, 1, 5]), ["🔥 **홍길동** 3연속 1등!"])

    def test_single_win_or_unchanged_games_are_quiet(self):
        self.assertEqual(self.events([5, 3], [1, 5, 3]), [])
        self.assertEqual(self.events([1, 1, 5], [1, 1, 5]), [])

    def test_low_streak(self):
        out = self.events([6, 7, 5, 1], [8, 6, 7, 5, 1])
        self.assertEqual(out, ["🧊 **홍길동** 4연속 하위권... (5위 이하)"])
        self.assertEqual(self.events([7, 5, 1], [6, 7, 5, 1]), [])     # 3연속은 조용히

    def test_broken_streak_is_quiet(self):
        self.assertEqual(self.events([1, 1, 1], [4, 1, 1, 1]), [])


class NicknameTest(unittest.TestCase):
    def test_event_on_nickname_change(self):
        new = make_row()
        new["닉네임"] = "새이름#KR1"
        out = detect_events([new], [make_row()])
        self.assertEqual(out, ["✏️ **홍길동** 닉네임 변경: 홍길동#KR1 → 새이름#KR1"])

    def test_rename_resolved_from_cached_puuid(self):
        asked = []

        def fake(url, max_retries=3):
            asked.append(url)
            if "by-riot-id" in url:
                return 404, None
            if "by-puuid/puuid-1" in url:
                return 200, {"puuid": "puuid-1", "gameName": "새이름", "tagLine": "KR1"}
            return 500, None

        with in_temp_dir(), \
                mock.patch.multiple(riot_api, _get_json=fake, _session_puuids={}, _renamed={},
                                    PUUID_CACHE_FILE=Path("puuid_cache.json")):
            Path("puuid_cache.json").write_text(json.dumps({"옛이름#KR1": "puuid-1"}), "utf-8")
            self.assertEqual(riot_api.fetch_puuid("옛이름#KR1"), ("puuid-1", None))
            self.assertEqual(riot_api.current_riot_id("옛이름#KR1"), "새이름#KR1")
            self.assertEqual(riot_api.current_riot_id("다른사람#KR1"), "다른사람#KR1")
            riot_api.fetch_puuid("옛이름#KR1")          # 같은 실행에서는 다시 묻지 않는다
            self.assertEqual(len(asked), 2)

    def test_unknown_player_still_fails(self):
        with in_temp_dir(), \
                mock.patch.multiple(riot_api, _get_json=lambda url, max_retries=3: (404, None),
                                    _session_puuids={}, _renamed={},
                                    PUUID_CACHE_FILE=Path("puuid_cache.json")):
            puuid, error = riot_api.fetch_puuid("없는사람#KR1")
            self.assertIsNone(puuid)
            self.assertIn("404", error)


class SeasonStatsTest(unittest.TestCase):
    def test_stats_from_cache(self):
        with in_temp_dir(), \
                mock.patch.multiple(riot_api, _session_puuids={"길동#KR1": "p"},
                                    MATCH_CACHE_FILE=Path("match_cache.json"),
                                    PUUID_CACHE_FILE=Path("puuid_cache.json")):
            self.assertIsNone(riot_api.get_season_stats("길동#KR1"))
            Path("match_cache.json").write_text(json.dumps({"p": {
                "set": 19, "solo_ids": ["a", "b", "c", "d"],
                "placements": {"a": 1, "b": 4, "c": 8, "d": 2, "x": 0, "old": -1},
            }}), "utf-8")
            self.assertEqual(riot_api.get_season_stats("길동#KR1"),
                             {"평균등수": 3.75, "순방률": 75, "1등": 1})
            self.assertIsNone(riot_api.get_season_stats("모르는사람#KR1"))

    def test_cache_write_skipped_when_nothing_changed(self):
        with in_temp_dir(), \
                mock.patch.multiple(riot_api, cache_changed=False,
                                    MATCH_CACHE_FILE=Path("match_cache.json")):
            riot_api._save_match_cache({"p": {"set": 19}})
            self.assertTrue(riot_api.cache_changed)
            first = Path("match_cache.json").read_text("utf-8")
            riot_api.cache_changed = False
            riot_api._save_match_cache({"p": {"set": 19}, "_updated": "나중 시각"})
            self.assertFalse(riot_api.cache_changed)
            self.assertEqual(Path("match_cache.json").read_text("utf-8"), first)

    def test_stats_shown_on_page(self):
        row = make_row()
        row.update({"평균등수": 4.2, "순방률": 57, "1등": 9})
        html = report._stats_html(row)
        for text in ("4.20", "57%", "9"):
            self.assertIn(text, html)
        self.assertEqual(report._stats_html(make_row()), "")


class AchievementsTest(unittest.TestCase):
    def setUp(self):
        tmp = in_temp_dir()
        tmp.__enter__()
        self.addCleanup(tmp.__exit__, None, None, None)
        patcher = mock.patch.multiple(achievements, ACHIEVE_FILE=Path("auto.json"),
                                      MANUAL_FILE=Path("manual.json"))
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_records_first_time_only(self):
        done = make_row("가", total=1600)          # 목표 1600 달성
        not_yet = make_row("나", total=1500)
        first = achievements.update_achievements([done, not_yet], datetime(2026, 12, 15, 21, 17))
        self.assertEqual(first, {"가": "2026-12-15 21:17"})
        later = achievements.update_achievements([done, not_yet], datetime(2026, 12, 16, 9, 17))
        self.assertEqual(later, first)

    def test_kept_after_demotion_and_ordered_by_time(self):
        achievements.update_achievements([make_row("가", total=1600)], datetime(2026, 12, 15, 21, 17))
        out = achievements.update_achievements(
            [make_row("가", total=1550), make_row("나", total=1700)], datetime(2026, 12, 16, 1, 17))
        self.assertEqual(out, {"가": "2026-12-15 21:17", "나": "2026-12-16 01:17"})

    def test_manual_entry_wins(self):
        Path("manual.json").write_text(json.dumps({"가": "2026-12-15 20:40", "다": " "}), "utf-8")
        out = achievements.update_achievements([make_row("가", total=1600)],
                                               datetime(2026, 12, 15, 21, 17))
        self.assertEqual(out, {"가": "2026-12-15 20:40"})

    def test_failed_lookup_is_not_an_achievement(self):
        bad = make_row("가", total=None, error="네트워크 오류")
        self.assertEqual(achievements.update_achievements([bad]), {})
        self.assertFalse(Path("auto.json").exists())


class TeamTrendTest(unittest.TestCase):
    def history(self) -> list[dict]:
        t0 = datetime(2026, 12, 1)
        return [{"timestamp": (t0 + timedelta(hours=h)).isoformat(timespec="seconds"),
                 "players": teams(1000 + h * 10, 1100 + h * 5)} for h in range(5)]

    def test_series_sums_remaining_per_team(self):
        series = report._team_series(self.history())
        self.assertEqual([v for _, v in series["A팀"]], [1000, 990, 980, 970, 960])
        self.assertEqual([v for _, v in series["B팀"]], [900, 895, 890, 885, 880])

    def test_snapshot_with_failed_member_is_skipped_for_that_team(self):
        hist = self.history()
        hist[2]["players"][0].update({"오류": "x", "남은LP": None})
        series = report._team_series(hist)
        self.assertEqual(len(series["A팀"]), 4)
        self.assertEqual(len(series["B팀"]), 5)

    def test_section_has_two_lines_and_labels(self):
        html = report._team_trend_section(self.history())
        self.assertEqual(html.count("<polyline"), 2)
        self.assertIn("A팀 960", html)
        self.assertIn("B팀 880", html)
        self.assertEqual(report._team_trend_section(self.history()[:1]), "")
        self.assertEqual(report._team_trend_section([]), "")


class EtaBaselineTest(unittest.TestCase):
    def test_sparse_history_does_not_inflate_rate(self):
        """변화 없는 시간대의 기록이 생략돼도 24시간 기준 속도가 유지된다."""
        now = datetime(2026, 12, 15, 22, 0)
        row = make_row(total=1120, goal_total=1600)

        def snap(hours_ago, total):
            return {"timestamp": (now - timedelta(hours=hours_ago)).isoformat(timespec="seconds"),
                    "players": [make_row(total=total, goal_total=1600)]}

        sparse = [snap(30, 1000), snap(2, 1060), snap(0, 1120)]   # 28시간 동안 변화 없음
        eta = report._compute_etas(sparse, [row])["홍길동"]
        self.assertIn("시속 5.0 LP", eta)                        # 120점 / 24시간


class SkipUnchangedTest(unittest.TestCase):
    def setUp(self):
        self.now = datetime(2026, 12, 15, 12, 17)
        self.rows = [make_row(recent=[1, 2])]

    def history(self, hours_ago: float, rows=None) -> list[dict]:
        ts = (self.now - timedelta(hours=hours_ago)).isoformat(timespec="seconds")
        return [{"timestamp": ts, "players": json.loads(json.dumps(rows or self.rows))}]

    def test_identical_recent_snapshot_is_skipped(self):
        self.assertTrue(main._nothing_new(self.history(1), self.rows, self.now))

    def test_any_change_is_recorded(self):
        changed = [make_row(recent=[3, 1, 2], total=1260)]
        self.assertFalse(main._nothing_new(self.history(1, changed), self.rows, self.now))

    def test_heartbeat_forces_a_record(self):
        self.assertFalse(main._nothing_new(self.history(main.HEARTBEAT_HOURS), self.rows, self.now))
        self.assertTrue(main._nothing_new(self.history(main.HEARTBEAT_HOURS - 1), self.rows, self.now))

    def test_empty_or_odd_history_is_recorded(self):
        self.assertFalse(main._nothing_new([], self.rows, self.now))
        self.assertFalse(main._nothing_new([{"players": self.rows}], self.rows, self.now))
        self.assertFalse(main._nothing_new(self.history(-2), self.rows, self.now))   # 미래 시각


if __name__ == "__main__":
    unittest.main()
