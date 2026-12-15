"""Riot API 키 만료 감지, 1회 알림, lolchess 대체 경로 테스트."""

import json
import unittest
from pathlib import Path
from unittest import mock

import key_status
import riot_api
import scraper
from tests.helpers import in_temp_dir


def profile_html(leagues, summoner=True) -> str:
    data = {"summoner": {"gameName": "x"} if summoner else None, "summonerLeagues": leagues}
    payload = {"props": {"pageProps": {"dehydratedState": {"queries": [
        {"state": {"data": data}, "queryKey": ["profile"]}]}}}}
    return ('<html><body><script id="__NEXT_DATA__" type="application/json">'
            + json.dumps(payload) + "</script></body></html>")


def league(tier="PLATINUM", rank="III", lp=59, plays=80, queue="RANKED_TFT") -> dict:
    return {"queue": queue, "tier": tier, "rank": rank, "leaguePoints": lp, "plays": plays}


class ParseProfileDataTest(unittest.TestCase):
    def test_solo_rank_and_plays(self):
        html = profile_html([league(queue="RANKED_TFT_DOUBLE_UP", tier="GOLD"), league()])
        self.assertEqual(scraper.parse_profile_data(html), (("PLATINUM", "III", 59), 80))

    def test_apex_has_no_division(self):
        html = profile_html([league(tier="MASTER", rank="I", lp=120, plays=300)])
        self.assertEqual(scraper.parse_profile_data(html), (("MASTER", None, 120), 300))

    def test_no_solo_entry_is_unranked(self):
        self.assertEqual(scraper.parse_profile_data(profile_html([])), (("UNRANKED", None, 0), 0))

    def test_unreadable_pages(self):
        for html in ["<html>no data</html>",
                     '<script id="__NEXT_DATA__">{broken</script>',
                     '<script id="__NEXT_DATA__">{"props": {}}</script>',
                     profile_html([], summoner=False),
                     profile_html([league(tier="WOOD")]),
                     profile_html([league(rank="V")])]:
            self.assertEqual(scraper.parse_profile_data(html), (None, None), html[:60])


class KeyExpiryFlowTest(unittest.TestCase):
    def setUp(self):
        for name, value in {"API_KEY": "k", "key_invalid": False, "key_worked": False,
                            "_session_puuids": {"길동#KR1": "puuid-1"}}.items():
            patcher = mock.patch.object(riot_api, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        patcher = mock.patch.object(scraper, "_scraped_plays", {})
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_403_marks_key_invalid_and_stops_further_requests(self):
        calls = []

        def expired(url):
            calls.append(url)
            return 403, None, None

        with mock.patch.object(riot_api, "_request_json", expired):
            self.assertEqual(riot_api._get_json("https://x/1"), (403, None))
            self.assertTrue(riot_api.key_invalid)
            self.assertEqual(riot_api._get_json("https://x/2"), (403, None))
        self.assertEqual(len(calls), 1)   # 두 번째부터는 네트워크 호출 없음
        self.assertFalse(riot_api.key_worked)

    def test_success_marks_key_worked(self):
        with mock.patch.object(riot_api, "_request_json", lambda url: (200, {}, None)):
            riot_api._get_json("https://x/1")
        self.assertTrue(riot_api.key_worked)
        self.assertFalse(riot_api.key_invalid)

    def test_other_errors_do_not_mark_key_invalid(self):
        for status in (404, 500, -1):
            with mock.patch.object(riot_api, "_request_json", lambda url: (status, None, None)):
                riot_api._get_json("https://x/1")
            self.assertFalse(riot_api.key_invalid, status)

    def test_expired_key_falls_back_to_lolchess(self):
        player = {"name": "홍길동", "riot_id": "길동#KR1"}
        page = profile_html([league(tier="EMERALD", rank="IV", lp=20, plays=42)]).encode()

        class Response:
            def __enter__(self): return self
            def __exit__(self, *a): return False
            def read(self): return page

        with mock.patch.object(riot_api, "_request_json", lambda url: (403, None, None)), \
                mock.patch.object(scraper, "urlopen", lambda request, timeout=0: Response()):
            found, error = scraper.scrape_player(player)
        self.assertEqual(found, ("EMERALD", "IV", 20))
        self.assertIsNone(error)
        self.assertEqual(scraper.scraped_game_count("길동#KR1"), 42)
        self.assertTrue(riot_api.key_invalid)

    def test_expired_key_keeps_cached_recent_games(self):
        with in_temp_dir(), \
                mock.patch.object(riot_api, "MATCH_CACHE_FILE", Path("match_cache.json")), \
                mock.patch.object(riot_api, "PUUID_CACHE_FILE", Path("puuid_cache.json")):
            Path("match_cache.json").write_text(json.dumps({
                "_current_set": 19, "_current_set_date": "2000-01-01",
                "puuid-1": {"set": 19, "scan_complete": True, "solo_ids": ["A", "B"],
                            "placements": {"A": 3, "B": 7}},
            }), encoding="utf-8")
            with mock.patch.object(riot_api, "_request_json", lambda url: (403, None, None)), \
                    mock.patch.object(riot_api.time, "sleep"):
                recent, error = riot_api.get_recent_placements("길동#KR1")
            self.assertEqual(recent, [3, 7])
            self.assertIn("403", error)
            self.assertEqual(riot_api.get_solo_game_count("길동#KR1"), 2)


class KeyStatusNotificationTest(unittest.TestCase):
    def setUp(self):
        tmp = in_temp_dir()
        tmp.__enter__()
        self.addCleanup(tmp.__exit__, None, None, None)
        patcher = mock.patch.object(key_status, "API_STATUS_FILE", Path("api_status.json"))
        patcher.start()
        self.addCleanup(patcher.stop)
        self.sent: list[str] = []

    def send(self, message: str) -> bool:
        self.sent.append(message)
        return True

    def run_once(self, invalid: bool, worked: bool) -> str | None:
        return key_status.check_key_status(invalid, worked, self.send)

    def test_healthy_runs_are_silent(self):
        self.assertIsNone(self.run_once(False, True))
        self.assertEqual(self.sent, [])
        self.assertIsNone(key_status.expired_since())

    def test_expiry_is_announced_only_once(self):
        self.assertEqual(self.run_once(True, False), key_status.EXPIRED_MESSAGE)
        for _ in range(5):                      # 만료된 채로 매시간 실행
            self.assertIsNone(self.run_once(True, False))
        self.assertEqual(self.sent, [key_status.EXPIRED_MESSAGE])
        self.assertIsNotNone(key_status.expired_since())

    def test_recovery_then_next_expiry_alerts_again(self):
        self.run_once(True, False)
        self.assertEqual(self.run_once(False, True), key_status.RECOVERED_MESSAGE)
        self.assertIsNone(key_status.expired_since())
        self.assertIsNone(self.run_once(False, True))
        self.run_once(True, False)              # 다음 날 다시 만료
        self.assertEqual(self.sent, [key_status.EXPIRED_MESSAGE, key_status.RECOVERED_MESSAGE,
                                     key_status.EXPIRED_MESSAGE])

    def test_no_recovery_without_a_real_success(self):
        self.run_once(True, False)
        self.assertIsNone(self.run_once(False, False))   # 키 없음·네트워크 장애 등
        self.assertIsNotNone(key_status.expired_since())

    def test_failed_send_is_retried_next_run(self):
        self.assertIsNone(key_status.check_key_status(True, False, lambda m: False))
        self.assertIsNone(key_status.expired_since())
        self.assertEqual(self.run_once(True, False), key_status.EXPIRED_MESSAGE)

    def test_corrupt_status_file_is_treated_as_healthy(self):
        Path("api_status.json").write_text("{broken", encoding="utf-8")
        self.assertIsNone(key_status.expired_since())


class PageAlertTest(unittest.TestCase):
    def test_red_alert_only_while_expired(self):
        import history
        import report
        from tests.helpers import make_row
        with in_temp_dir(), mock.patch.object(history, "HISTORY_FILE", Path("h.json")):
            report.build_html([make_row()], {})
            healthy = (report.PAGES_DIR / "index.html").read_text(encoding="utf-8")
            report.build_html([make_row()], {}, "2026-12-15T14:17:05")
            expired = (report.PAGES_DIR / "index.html").read_text(encoding="utf-8")
        self.assertNotIn('class="alert"', healthy)
        self.assertIn('<div class="alert" role="alert">', expired)
        self.assertIn("Riot API 키가 만료됐습니다 (12-15 14:17부터)", expired)
        self.assertIn("background: #d93025", expired)
        self.assertLess(expired.index('class="alert"'), expired.index('class="layout"'))

    def test_alert_survives_odd_timestamp(self):
        import report
        self.assertIn("만료됐습니다<small>", report._key_alert("언젠가"))
        self.assertEqual(report._key_alert(None), "")

    def test_expired_state_for_page(self):
        import main
        since = "2026-12-15T14:17:05"
        with in_temp_dir(), mock.patch.object(key_status, "API_STATUS_FILE", Path("s.json")):
            self.assertIsNone(main._key_expired_since(False, True, None))       # 정상
            self.assertIsNotNone(main._key_expired_since(True, False, None))    # 방금 만료 확인
            self.assertEqual(main._key_expired_since(True, False, since), since)
            self.assertEqual(main._key_expired_since(False, False, since), since)  # 복구 미확인
            self.assertIsNone(main._key_expired_since(False, True, since))      # 복구


class KeepLastKnownValuesTest(unittest.TestCase):
    """Riot API도 lolchess도 안 될 때 '조회 실패' 대신 마지막 확인 값을 유지한다."""

    PLAYER = {"name": "홍길동", "riot_id": "길동#KR1", "team": "A팀", "goal": "P4 0"}

    def history(self):
        from tests.helpers import make_row
        good = make_row(rank="G4 50", total=1250, recent=[1, 2], games=30)
        failed = make_row(rank="조회실패", total=None, error="403")
        return [
            {"timestamp": "2026-12-15T13:17:00", "players": [make_row(total=1200)]},
            {"timestamp": "2026-12-15T14:17:00", "players": [good]},
            {"timestamp": "2026-12-15T15:17:00", "players": [failed]},
        ]

    def test_last_good_row_skips_failed_snapshots(self):
        import history
        row, as_of = history.last_good_rows(self.history())["홍길동"]
        self.assertEqual((row["누적점수"], as_of), (1250, "2026-12-15T14:17:00"))
        self.assertEqual(history.last_good_rows([]), {})

    def test_stale_row_keeps_values_and_marks_time(self):
        import history
        last, as_of = history.last_good_rows(self.history())["홍길동"]
        row = history.build_stale_row(self.PLAYER, last, as_of, {"누적점수": 1200}, "키 만료 (403)")
        self.assertEqual(row["현재랭크"], "G4 50")
        self.assertEqual(row["남은LP"], 350)
        self.assertEqual(row["변화LP"], 50)
        self.assertEqual(row["최근10판"], [1, 2])
        self.assertEqual(row["판수"], 30)
        self.assertIsNone(row["오류"])
        self.assertEqual(row["기준시각"], "2026-12-15T14:17:00")
        self.assertEqual(row["조회오류"], "키 만료 (403)")
        # 다음 시간에도 실패하면 원래 확인 시각을 유지한다
        again = history.build_stale_row(self.PLAYER, row, "2026-12-15T16:17:00", None, "403")
        self.assertEqual(again["기준시각"], "2026-12-15T14:17:00")

    def test_stale_row_follows_current_goal(self):
        import history
        last, as_of = history.last_good_rows(self.history())["홍길동"]
        harder = dict(self.PLAYER, goal="E4 0", team="B팀")
        row = history.build_stale_row(harder, last, as_of, None)
        self.assertEqual((row["팀"], row["목표점수"], row["남은LP"]), ("B팀", 2000, 750))

    def test_fresh_rows_have_no_stale_mark(self):
        import history
        row = history.build_row(self.PLAYER, ("GOLD", "IV", 50), None, None)
        self.assertIsNone(row["기준시각"])
        self.assertIsNone(row["조회오류"])

    def test_page_marks_stale_rows_and_explains_in_alert(self):
        import history
        import report
        last, as_of = history.last_good_rows(self.history())["홍길동"]
        row = history.build_stale_row(self.PLAYER, last, as_of, None, "키 만료 (403)")
        row.update({"평균등수": None, "순방률": None, "1등": None})
        with in_temp_dir(), mock.patch.object(history, "HISTORY_FILE", Path("h.json")):
            report.build_html([row], {}, "2026-12-15T15:17:22")
            page = (report.PAGES_DIR / "index.html").read_text(encoding="utf-8")
        self.assertNotIn("조회 실패 ·", page)
        self.assertIn("Gold 4 50 LP", page)
        self.assertIn('<span class="stale" title="키 만료 (403)">⏸ 12-15 14:17 기준</span>', page)
        self.assertIn("마지막으로 확인한 값", page)
        self.assertEqual(report._stale_html({"기준시각": None}), "")

    def test_no_events_from_stale_rows(self):
        import history
        from events import detect_events
        last, as_of = history.last_good_rows(self.history())["홍길동"]
        row = history.build_stale_row(self.PLAYER, last, as_of, None, "403")
        self.assertEqual(detect_events([row], [last]), [])


if __name__ == "__main__":
    unittest.main()
