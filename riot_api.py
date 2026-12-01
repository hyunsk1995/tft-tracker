"""Riot API 클라이언트: Riot ID -> TFT 솔로 랭크 조회."""

import json
import os
import time
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import quote
from urllib.request import Request, urlopen

KEY_FILE = Path("docs/riot.txt")
PUUID_CACHE_FILE = Path("puuid_cache.json")
ASIA_BASE = "https://asia.api.riotgames.com"   # 계정(account) 라우팅
KR_BASE = "https://kr.api.riotgames.com"       # 리그(league) 라우팅
REQUEST_TIMEOUT = 15
TFT_SOLO_QUEUE_ID = 1100    # RANKED_TFT (솔로)
RECENT_MATCH_SCAN = 30      # 최근 경기 중 확인할 최대 경기 수
MATCH_SLEEP = 0.8           # 경기 상세 조회 간 딜레이 (레이트 리밋 보호)


def load_api_key() -> str | None:
    """RIOT_API_KEY 환경변수 우선, 없으면 docs/riot.txt 파일에서 읽는다."""
    env_key = os.getenv("RIOT_API_KEY", "").strip()
    if env_key:
        return env_key
    if KEY_FILE.exists():
        return KEY_FILE.read_text(encoding="utf-8").strip() or None
    return None


API_KEY = load_api_key()


def _get_json(url: str) -> tuple[int, dict | list | None]:
    request = Request(
        url,
        headers={"X-Riot-Token": API_KEY or "", "User-Agent": "Mozilla/5.0"},
    )
    try:
        with urlopen(request, timeout=REQUEST_TIMEOUT) as response:
            return response.status, json.loads(response.read().decode("utf-8"))
    except HTTPError as e:
        return e.code, None
    except (URLError, TimeoutError, OSError):
        return -1, None


def _api_error_message(status: int) -> str:
    if status == 401 or status == 403:
        return "Riot API 키가 유효하지 않음 (403)"
    if status == 404:
        return "데이터를 찾을 수 없음 (404)"
    if status == 429:
        return "Riot API 호출 한도 초과 (429)"
    if status == -1:
        return "네트워크 오류"
    return f"HTTP {status}"


def _load_puuid_cache() -> dict:
    if PUUID_CACHE_FILE.exists():
        try:
            return json.loads(PUUID_CACHE_FILE.read_text(encoding="utf-8"))
        except Exception:
            return {}
    return {}


def _save_puuid_cache(cache: dict) -> None:
    PUUID_CACHE_FILE.write_text(
        json.dumps(cache, ensure_ascii=False, indent=2), encoding="utf-8"
    )


def fetch_puuid(riot_id: str) -> tuple[str | None, str | None]:
    """Riot ID(#태그 포함)로 PUUID를 조회한다. 결과는 파일에 캐싱."""
    cache = _load_puuid_cache()
    if riot_id in cache:
        return cache[riot_id], None

    if "#" not in riot_id:
        return None, f"라이엇 ID 형식 오류: {riot_id!r} (예: '닉네임#KR1')"
    game, tag = riot_id.rsplit("#", 1)
    url = (
        f"{ASIA_BASE}/riot/account/v1/accounts/by-riot-id/"
        f"{quote(game.strip())}/{quote(tag.strip())}"
    )
    status, body = _get_json(url)
    if status != 200:
        return None, f"계정 조회 실패: {_api_error_message(status)}"

    puuid = body["puuid"]
    cache[riot_id] = puuid
    _save_puuid_cache(cache)
    return puuid, None


def fetch_rank(riot_id: str) -> tuple[tuple[str, str | None, int] | None, str | None]:
    """Riot ID로 TFT 솔로 랭크 (티어, 디비전, LP)를 조회한다.

    솔로(RANKED_TFT) 기록이 없으면 언랭크로 본다.
    """
    if not API_KEY:
        return None, "Riot API 키 없음 (RIOT_API_KEY 환경변수 또는 docs/riot.txt 설정)"

    puuid, error = fetch_puuid(riot_id)
    if error:
        return None, error

    status, entries = _get_json(f"{KR_BASE}/tft/league/v1/by-puuid/{puuid}")
    if status != 200:
        return None, f"리그 조회 실패: {_api_error_message(status)}"

    entry = next(
        (e for e in entries or [] if e.get("queueType") == "RANKED_TFT"), None
    )
    if entry is None:
        return ("UNRANKED", None, 0), None
    return (entry["tier"], entry["rank"], entry["leaguePoints"]), None


def get_recent_placements(
    riot_id: str, wanted: int = 10
) -> tuple[list[int] | None, str | None]:
    """최근 솔로 랭크 경기 등수를 최신순 최대 wanted개 돌려준다.

    솔로 랭크 경기가 없으면 빈 리스트를 돌려준다.
    """
    if not API_KEY:
        return None, "Riot API 키 없음 (RIOT_API_KEY 환경변수 또는 docs/riot.txt 설정)"

    puuid, error = fetch_puuid(riot_id)
    if error:
        return None, error

    ids_url = (
        f"{ASIA_BASE}/tft/match/v1/matches/by-puuid/{puuid}/ids"
        f"?start=0&count={RECENT_MATCH_SCAN}"
    )
    status, match_ids = _get_json(ids_url)
    if status != 200:
        return None, f"경기 목록 조회 실패: {_api_error_message(status)}"

    placements: list[int] = []
    for match_id in match_ids or []:
        detail_url = f"{ASIA_BASE}/tft/match/v1/matches/{match_id}"
        status, match = _get_json(detail_url)
        if status == 429:
            time.sleep(4)   # 호출 한도 도달 시 한 번만 재시도
            status, match = _get_json(detail_url)
        if status != 200 or not match:
            break

        info = match.get("info", {})
        if info.get("queue_id") != TFT_SOLO_QUEUE_ID:
            continue    # 솔로 랭크 경기만 집계
        for participant in info.get("participants", []):
            if participant.get("puuid") == puuid:
                placement = participant.get("placement")
                if placement is not None:
                    placements.append(placement)
                break
        if len(placements) >= wanted:
            break
        time.sleep(MATCH_SLEEP)

    return placements, None