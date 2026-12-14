import json
import unittest
from pathlib import Path
from unittest import mock

import riot_api
from tests.helpers import in_temp_dir

PUUID = "_starts-with-underscore"   # 실제 PUUID도 '_'로 시작할 수 있다
RIOT_ID = "길동#KR1"
SOLO, OTHER_QUEUE = riot_api.TFT_SOLO_QUEUE_ID, 1090


class FakeRiot:
    """경기 번호가 클수록 최신. old_until 이하 번호는 이전 시즌 경기."""

    def __init__(self, newest: int, old_until: int = 0, fail_detail: bool = False):
        self.ids = [f"M{i}" for i in range(newest, 0, -1)]
        self.old_until = old_until
        self.fail_detail = fail_detail
        self.id_calls = 0
        self.detail_calls = 0

    @staticmethod
    def is_solo(n: int) -> bool:
        return n % 7 != 0

    @staticmethod
    def placement(n: int) -> int:
        return n % 8 + 1

    def solo_count(self) -> int:
        return sum(1 for m in self.ids if int(m[1:]) > self.old_until and self.is_solo(int(m[1:])))

    def __call__(self, url: str, max_retries: int = 3):
        if "/ids" in url:
            self.id_calls += 1
            start = int(url.split("start=")[1].split("&")[0])
            count = int(url.split("count=")[1])
            return 200, self.ids[start:start + count]
        self.detail_calls += 1
        if self.fail_detail:
            return 429, None
        n = int(url.rsplit("M", 1)[1])
        return 200, {"info": {
            "tft_set_number": 19 if n > self.old_until else 18,
            "queue_id": SOLO if self.is_solo(n) else OTHER_QUEUE,
            "participants": [{"puuid": "someone-else", "placement": 8},
                             {"puuid": PUUID, "placement": self.placement(n)}],
        }}


class ScanTestCase(unittest.TestCase):
    def setUp(self):
        tmp = in_temp_dir()
        tmp.__enter__()
        self.addCleanup(tmp.__exit__, None, None, None)
        for name, value in {
            "API_KEY": "test-key", "MATCH_SLEEP": 0,
            "MATCH_CACHE_FILE": Path("match_cache.json"),
            "PUUID_CACHE_FILE": Path("puuid_cache.json"),
            "_session_puuids": {RIOT_ID: PUUID},
            "ensure_current_set": lambda: 19,
        }.items():
            patcher = mock.patch.object(riot_api, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def use(self, fake: FakeRiot) -> FakeRiot:
        patcher = mock.patch.object(riot_api, "_get_json", fake)
        patcher.start()
        self.addCleanup(patcher.stop)
        return fake

    def entry(self) -> dict:
        return json.loads(Path("match_cache.json").read_text(encoding="utf-8"))[PUUID]


class RecentPlacementsTest(ScanTestCase):
    def test_counts_whole_season_not_just_recent_ten(self):
        fake = self.use(FakeRiot(newest=40, old_until=5))
        recent, error = riot_api.get_recent_placements(RIOT_ID)
        self.assertIsNone(error)
        expected = [fake.placement(n) for n in range(40, 5, -1) if fake.is_solo(n)]
        self.assertEqual(recent, expected[:10])
        self.assertEqual(riot_api.get_solo_game_count(RIOT_ID), fake.solo_count())
        self.assertTrue(self.entry()["scan_complete"])

    def test_second_run_only_fetches_new_matches(self):
        fake = self.use(FakeRiot(newest=40, old_until=5))
        first, _ = riot_api.get_recent_placements(RIOT_ID)
        fake.ids.insert(0, "M41")
        fake.id_calls = fake.detail_calls = 0
        second, _ = riot_api.get_recent_placements(RIOT_ID)
        self.assertEqual((fake.id_calls, fake.detail_calls), (1, 1))
        self.assertEqual(second, [fake.placement(41)] + first[:9])
        self.assertEqual(riot_api.get_solo_game_count(RIOT_ID), fake.solo_count())

    def test_scan_resumes_across_runs_when_limit_hit(self):
        fake = self.use(FakeRiot(newest=40, old_until=5))
        with mock.patch.object(riot_api, "MAX_DETAIL_FETCHES", 6):
            riot_api.get_recent_placements(RIOT_ID)
            self.assertFalse(self.entry()["scan_complete"])
            for _ in range(10):
                riot_api.get_recent_placements(RIOT_ID)
            self.assertTrue(self.entry()["scan_complete"])
        self.assertEqual(riot_api.get_solo_game_count(RIOT_ID), fake.solo_count())

    def test_legacy_cache_without_scan_complete_is_rescanned(self):
        fake = self.use(FakeRiot(newest=40, old_until=5))
        newest = fake.ids[:3]
        Path("match_cache.json").write_text(json.dumps({PUUID: {
            "set": 19, "season_done": True, "solo_ids": newest,
            "placements": {m: fake.placement(int(m[1:])) for m in newest},
        }}), encoding="utf-8")
        riot_api.get_recent_placements(RIOT_ID)
        self.assertEqual(riot_api.get_solo_game_count(RIOT_ID), fake.solo_count())

    def test_more_than_one_page(self):
        fake = self.use(FakeRiot(newest=130))
        with mock.patch.object(riot_api, "MAX_DETAIL_FETCHES", 1000):
            riot_api.get_recent_placements(RIOT_ID)
        self.assertEqual(fake.id_calls, 2)
        self.assertEqual(riot_api.get_solo_game_count(RIOT_ID), fake.solo_count())
        self.assertTrue(self.entry()["scan_complete"])

    def test_new_set_resets_previous_season_cache(self):
        Path("match_cache.json").write_text(json.dumps({PUUID: {
            "set": 18, "scan_complete": True, "solo_ids": ["OLD1"], "placements": {"OLD1": 1},
        }}), encoding="utf-8")
        fake = self.use(FakeRiot(newest=3))
        recent, _ = riot_api.get_recent_placements(RIOT_ID)
        self.assertEqual(len(recent), fake.solo_count())
        self.assertNotIn("OLD1", self.entry()["placements"])
        self.assertEqual(self.entry()["set"], 19)

    def test_api_failure_reports_error_and_keeps_cache(self):
        good = self.use(FakeRiot(newest=20))
        first, _ = riot_api.get_recent_placements(RIOT_ID)
        bad = FakeRiot(newest=22, fail_detail=True)
        with mock.patch.object(riot_api, "_get_json", bad):
            recent, error = riot_api.get_recent_placements(RIOT_ID)
        self.assertIn("429", error)
        self.assertEqual(recent, first)
        self.assertEqual(riot_api.get_solo_game_count(RIOT_ID), good.solo_count())

    def test_missing_api_key(self):
        with mock.patch.object(riot_api, "API_KEY", None):
            recent, error = riot_api.get_recent_placements(RIOT_ID)
            self.assertIsNone(recent)
            self.assertIn("API 키", error)
            self.assertIn("API 키", riot_api.fetch_rank(RIOT_ID)[1])


class RankAndSetTest(ScanTestCase):
    def test_fetch_rank_picks_solo_queue(self):
        entries = [
            {"queueType": "RANKED_TFT_DOUBLE_UP", "tier": "GOLD", "rank": "I", "leaguePoints": 1},
            {"queueType": "RANKED_TFT", "tier": "EMERALD", "rank": "IV", "leaguePoints": 80},
        ]
        with mock.patch.object(riot_api, "_get_json", lambda url, max_retries=3: (200, entries)):
            self.assertEqual(riot_api.fetch_rank(RIOT_ID), (("EMERALD", "IV", 80), None))
        with mock.patch.object(riot_api, "_get_json", lambda url, max_retries=3: (200, entries[:1])):
            self.assertEqual(riot_api.fetch_rank(RIOT_ID), (("UNRANKED", None, 0), None))
        with mock.patch.object(riot_api, "_get_json", lambda url, max_retries=3: (403, None)):
            found, error = riot_api.fetch_rank(RIOT_ID)
            self.assertIsNone(found)
            self.assertIn("403", error)

    def test_set_detection_includes_underscore_puuids(self):
        Path("match_cache.json").write_text(json.dumps({
            PUUID: {"set": 18}, "_updated": "x", "_current_set": 18, "_current_set_date": "2000-01-01",
        }), encoding="utf-8")
        asked = []

        def fake(url, max_retries=3):
            asked.append(url)
            if "/ids" in url:
                return 200, ["M1"]
            return 200, {"info": {"tft_set_number": 19}}

        mock.patch.stopall()      # setUp의 가짜 대신 진짜 ensure_current_set으로 검증한다
        with mock.patch.multiple(
            riot_api, _get_json=fake, MATCH_CACHE_FILE=Path("match_cache.json"),
            _session_set_date=None, _session_current_set=None,
        ), mock.patch.object(riot_api.time, "sleep"):
            self.assertEqual(riot_api.ensure_current_set(), 19)
        self.assertTrue(any(PUUID in url for url in asked))
        self.assertFalse(any("_updated" in url or "_current_set" in url for url in asked))

    def test_retry_after_parsing(self):
        self.assertEqual(riot_api._parse_retry_after({"Retry-After": "7"}), 7)
        self.assertEqual(riot_api._parse_retry_after({"Retry-After": "2.5"}), 2)
        self.assertIsNone(riot_api._parse_retry_after({"Retry-After": "soon"}))
        self.assertIsNone(riot_api._parse_retry_after({}))
        self.assertIsNone(riot_api._parse_retry_after(None))


if __name__ == "__main__":
    unittest.main()
