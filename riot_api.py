"""Riot API 클라이언트: Riot ID -> TFT 솔로 랭크 조회."""

import json
import os
import time
from datetime import datetime
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import quote
from urllib.request import Request, urlopen

KEY_FILE = Path("docs/riot.txt")
PUUID_CACHE_FILE = Path("puuid_cache.json")
MATCH_CACHE_FILE = Path("match_cache.json")
ASIA_BASE = "https://asia.api.riotgames.com"   # 계정(account) 라우팅
KR_BASE = "https://kr.api.riotgames.com"       # 리그(league) 라우팅
REQUEST_TIMEOUT = 15
TFT_SOLO_QUEUE_ID = 1100    # RANKED_TFT (솔로)
MATCH_SLEEP = 1.3           # 경기 상세 조회 간 딜레이 (레이트 리밋 보호)
PAGE_SIZE = 100             # 경기 목록 페이지 크기
MAX_DETAIL_FETCHES = 80     # 실행 1회당 새로 조회할 경기 상세 한도 (캐시 제외)
MAX_SCAN_GAMES = 500        # 1회 실행에서 훑을 최대 경기 수
# match_cache.json 최상위의 메타데이터 키 (그 외 키는 전부 PUUID).
# PUUID도 '_'로 시작할 수 있으므로 접두사가 아니라 정확한 이름으로 구분한다.
CACHE_META_KEYS = {"_updated", "_current_set", "_current_set_date"}
OLD_SET = -1                # placements 값: 이전 시즌 경기(현 시즌 경계)


def load_api_key() -> str | None:
    """RIOT_API_KEY 환경변수 우선, 없으면 docs/riot.txt 파일에서 읽는다."""
    env_key = os.getenv("RIOT_API_KEY", "").strip()
    if env_key:
        return env_key
    if KEY_FILE.exists():
        return KEY_FILE.read_text(encoding="utf-8").strip() or None
    return None


API_KEY = load_api_key()

key_invalid = False   # 이번 실행에서 401/403을 받았는지 (개발용 키는 24시간마다 만료)
key_worked = False    # 이번 실행에서 성공 응답을 한 번이라도 받았는지

cache_changed = False  # 이번 실행에서 match_cache.json 내용이 실제로 바뀌었는지
_renamed: dict[str, str] = {}          # 설정의 Riot ID -> 현재 Riot ID (닉네임이 바뀐 경우만)

_session_puuids: dict[str, str] = {}   # 프로세스 동안 1회만 조회 (계정 API 절약)
_session_set_date: str | None = None
_session_current_set: int | None = None


def _parse_retry_after(headers) -> int | None:
    if not headers:
        return None
    raw = headers.get("Retry-After")
    if raw is None:
        return None
    try:
        return max(0, int(float(str(raw).strip())))
    except ValueError:
        return None


def _request_json(url: str) -> tuple[int, dict | list | None, int | None]:
    request = Request(
        url,
        headers={"X-Riot-Token": API_KEY or "", "User-Agent": "Mozilla/5.0"},
    )
    try:
        with urlopen(request, timeout=REQUEST_TIMEOUT) as response:
            return response.status, json.loads(response.read().decode("utf-8")), None
    except HTTPError as e:
        return e.code, None, _parse_retry_after(e.headers)
    except (URLError, TimeoutError, OSError):
        return -1, None, None


def _get_json(url: str, max_retries: int = 3) -> tuple[int, dict | list | None]:
    """GET JSON 요청을 보내고, 429 응답 시 Retry-After에 맞춰 재시도한다.

    키가 만료된 것을 한 번 확인하면 남은 실행 동안은 요청을 보내지 않고 바로 403을
    돌려준다. 호출하는 쪽은 평소의 실패 처리(캐시·lolchess 폴백)를 그대로 탄다.
    """
    global key_invalid, key_worked
    if key_invalid:
        return 403, None
    for attempt in range(max_retries + 1):
        status, body, retry_after = _request_json(url)
        if status in (401, 403):
            key_invalid = True
        elif status == 200:
            key_worked = True
        if status != 429 or attempt >= max_retries:
            return status, body
        wait = (retry_after + 1) if retry_after is not None else 15 * (attempt + 1)
        time.sleep(min(max(wait, 5), 130))
    return 429, None


def _api_error_message(status: int) -> str:
    if status == 401 or status == 403:
        return "Riot API 키 만료 또는 무효 (403)"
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


def _load_match_cache() -> dict:
    """{puuid: {set, placements: {match_id: 등수(0=비솔로, -1=이전 시즌)}, solo_ids, scan_complete}}"""
    if MATCH_CACHE_FILE.exists():
        try:
            return json.loads(MATCH_CACHE_FILE.read_text(encoding="utf-8"))
        except Exception:
            return {}
    return {}


def _save_match_cache(cache: dict) -> None:
    """내용이 실제로 바뀌었을 때만 쓴다 (_updated 시각만 달라지는 쓰기는 생략)."""
    global cache_changed
    body = {k: v for k, v in cache.items() if k != "_updated"}
    old = {k: v for k, v in _load_match_cache().items() if k != "_updated"}
    if body == old:
        return
    cache_changed = True
    cache["_updated"] = datetime.now().isoformat(timespec="seconds")
    MATCH_CACHE_FILE.write_text(
        json.dumps(cache, ensure_ascii=False, indent=2), encoding="utf-8"
    )


def ensure_current_set() -> int | None:
    """캐시된 플레이어들의 최신 매치를 훑어 '현재 진행 중인 TFT 세트 번호'를 찾는다.

    하루에 한 번만 갱신하고, 결과는 match_cache.json에 함께 저장한다.
    """
    global _session_set_date, _session_current_set

    today = datetime.now().date().isoformat()
    if _session_set_date == today and _session_current_set is not None:
        return _session_current_set

    cache = _load_match_cache()
    cached = cache.get("_current_set")
    if cached is not None and cache.get("_current_set_date") == today:
        _session_set_date = today
        _session_current_set = cached
        return cached

    latest_set: int | None = None
    puuids = [k for k in cache if k not in CACHE_META_KEYS]
    for puuid in puuids:
        status, match_ids = _get_json(
            f"{ASIA_BASE}/tft/match/v1/matches/by-puuid/{puuid}/ids?start=0&count=1"
        )
        time.sleep(0.15)
        if status != 200 or not match_ids:
            continue
        status, match = _get_json(
            f"{ASIA_BASE}/tft/match/v1/matches/{match_ids[0]}"
        )
        time.sleep(0.15)
        if status != 200 or not match:
            continue
        set_num = match.get("info", {}).get("tft_set_number")
        if isinstance(set_num, int) and (latest_set is None or set_num > latest_set):
            latest_set = set_num

    if latest_set is not None:
        # 새 시즌 시작 직후 감지가 늦을 수 있으므로, 기존 값보다 낮아지지는 않는다
        keep = max(latest_set, cached) if isinstance(cached, int) else latest_set
        cache["_current_set"] = keep
        cache["_current_set_date"] = today
        _save_match_cache(cache)
        _session_set_date = today
        _session_current_set = keep
        return keep
    _session_set_date = today
    _session_current_set = cached
    return cached


def fetch_puuid(riot_id: str) -> tuple[str | None, str | None]:
    """Riot ID(#태그 포함)로 PUUID를 조회한다.

    매 실행마다 계정 API로 새로 조회한다(닉네임 변경/재할당 대응).
    실행 중에는 메모리에 캐싱하고, API 실패 시 기존 파일 캐시로 폴백한다.
    """
    if riot_id in _session_puuids:
        return _session_puuids[riot_id], None

    cache = _load_puuid_cache()
    if "#" not in riot_id:
        return None, f"라이엇 ID 형식 오류: {riot_id!r} (예: '닉네임#KR1')"
    game, tag = riot_id.rsplit("#", 1)
    url = (
        f"{ASIA_BASE}/riot/account/v1/accounts/by-riot-id/"
        f"{quote(game.strip())}/{quote(tag.strip())}"
    )
    status, body = _get_json(url)
    if status != 200:
        if cache.get(riot_id):
            puuid = cache[riot_id]
            if status == 404:
                # 설정의 Riot ID가 사라짐 = 닉네임 변경. 같은 계정의 현재 이름을 찾아 둔다.
                _resolve_rename(riot_id, puuid)
                _session_puuids[riot_id] = puuid
            return puuid, None
        return None, f"계정 조회 실패: {_api_error_message(status)}"

    puuid = body["puuid"]
    _session_puuids[riot_id] = puuid
    if cache.get(riot_id) != puuid:
        cache[riot_id] = puuid
        _save_puuid_cache(cache)
    return puuid, None


def _resolve_rename(riot_id: str, puuid: str) -> None:
    status, body = _get_json(f"{ASIA_BASE}/riot/account/v1/accounts/by-puuid/{puuid}")
    if status != 200 or not isinstance(body, dict):
        return
    game, tag = body.get("gameName"), body.get("tagLine")
    if game and tag and f"{game}#{tag}".casefold() != riot_id.casefold():
        _renamed[riot_id] = f"{game}#{tag}"


def current_riot_id(riot_id: str) -> str:
    """닉네임 변경이 감지됐으면 현재 Riot ID, 아니면 설정값 그대로."""
    return _renamed.get(riot_id, riot_id)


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
    """현 시즌 솔로 랭크 경기 등수를 최신순 최대 wanted개 돌려준다.

    경기 상세 결과는 match_cache.json에 캐싱해서 반복 호출 비용을 줄인다.
    판수 집계를 위해 최근 wanted판을 채운 뒤에도 시즌 시작까지 계속 훑는다
    (실행 1회당 조회 한도가 있어 여러 번에 걸쳐 채워질 수 있다).
    시즌이 바뀌면(set 번호) 캐시를 초기화한다.
    """
    if not API_KEY:
        return None, "Riot API 키 없음 (RIOT_API_KEY 환경변수 또는 docs/riot.txt 설정)"

    puuid, error = fetch_puuid(riot_id)
    if error:
        return None, error

    # ensure_current_set()이 match_cache.json을 갱신할 수 있으므로 반드시 그 뒤에 캐시를 읽는다
    global_set = ensure_current_set()
    cache = _load_match_cache()
    entry = cache.get(puuid) if isinstance(cache.get(puuid), dict) else {}
    placements_map: dict = entry.get("placements", {})     # match_id -> 등수(0=비솔로)
    solo_ids: list = list(entry.get("solo_ids", []))       # 솔로 경기 id, 최신순
    # 시즌 시작까지 빠짐없이 훑었는지. (예전 season_done은 10판만 채우고도
    # 참이 될 수 있었으므로 믿지 않고, 키가 없으면 다시 훑는다.)
    season_done = bool(entry.get("scan_complete"))
    current_set = entry.get("set")

    if global_set is not None and current_set != global_set:
        # 이 플레이어의 기록이 이전 시즌 것: 현재 시즌 데이터가 없는 것으로 본다.
        placements_map = {}
        solo_ids = []
        season_done = False
        current_set = global_set

    recent: list[int] = []            # 솔로 등수, 최신순
    recent_ids: list = []             # recent에 들어간 경기 id
    api_error: str | None = None
    details = 0
    scanned = 0
    start = 0
    stop = False

    while not stop:
        # 시즌 끝까지 스캔해본 적 있으면 새 경기가 생길 첫 페이지만 다시 본다
        if season_done and start > 0:
            break
        if details >= MAX_DETAIL_FETCHES or scanned >= MAX_SCAN_GAMES:
            break

        ids_url = (
            f"{ASIA_BASE}/tft/match/v1/matches/by-puuid/{puuid}/ids"
            f"?start={start}&count={PAGE_SIZE}"
        )
        status, match_ids = _get_json(ids_url)
        if status != 200:
            api_error = _api_error_message(status)
            break
        if not match_ids:                              # 더 볼 경기 없음 = 전체 스캔 완료
            season_done = True
            break

        for match_id in match_ids:
            placement = placements_map.get(match_id)
            if placement == OLD_SET:                   # 캐시된 시즌 경계
                season_done = True
                stop = True
                break
            if placement is None:                      # 캐시에 없는 경기만 상세 조회
                if details >= MAX_DETAIL_FETCHES:
                    stop = True
                    break
                detail_url = f"{ASIA_BASE}/tft/match/v1/matches/{match_id}"
                status, match = _get_json(detail_url)
                if status != 200 or not match:
                    if status != 200:
                        api_error = _api_error_message(status)
                    stop = True
                    break
                details += 1
                time.sleep(MATCH_SLEEP)

                info = match.get("info", {})
                set_num = info.get("tft_set_number")
                if current_set is not None and set_num != current_set:
                    # 현재 시즌이 아닌 기록: 여기까지만 보고 중단
                    placements_map[match_id] = OLD_SET
                    season_done = True
                    stop = True
                    break
                elif current_set is None:
                    current_set = set_num
                if info.get("queue_id") != TFT_SOLO_QUEUE_ID:
                    placement = 0                      # 비솔로 기록
                else:
                    placement = next(
                        (
                            pt.get("placement")
                            for pt in info.get("participants", [])
                            if pt.get("puuid") == puuid
                        ),
                        0,
                    )
                placements_map[match_id] = placement

            if isinstance(placement, int) and placement > 0:
                if match_id not in recent_ids:         # 최신순 유지
                    recent_ids.append(match_id)
                    recent.append(placement)

        scanned += len(match_ids)
        if stop:                                       # 한도/오류/시즌 경계로 중단
            break
        if len(match_ids) < PAGE_SIZE:                 # 마지막 페이지까지 다 봄 = 전체 스캔 완료
            season_done = True
            break
        start += PAGE_SIZE

    # 조회 한도로 이번 실행에서 못 훑은 오래된 솔로 기록은 캐시에서 채운다
    for mid in solo_ids:
        if len(recent) >= wanted:
            break
        if mid in recent_ids:
            continue
        p = placements_map.get(mid, 0)
        if isinstance(p, int) and p > 0:
            recent_ids.append(mid)
            recent.append(p)

    cache[puuid] = {
        "set": current_set,
        "placements": placements_map,
        "solo_ids": recent_ids + [m for m in solo_ids if m not in recent_ids],
        "scan_complete": season_done,
    }
    _save_match_cache(cache)
    return recent[:wanted], api_error

def get_solo_game_count(riot_id: str) -> int | None:
    """캐시에 저장된 현재 세트의 솔로 판 수를 돌려준다. 캐시가 없으면 None."""
    puuid = _session_puuids.get(riot_id) or _load_puuid_cache().get(riot_id)
    if not puuid:
        return None
    entry = _load_match_cache().get(puuid)
    if not isinstance(entry, dict):
        return None
    return len(entry.get("solo_ids", []))


def get_season_stats(riot_id: str) -> dict | None:
    """캐시에 저장된 현재 세트 솔로 경기로 {평균등수, 순방률(%), 1등 횟수}를 계산한다.

    기록이 없으면 None. 추가 API 호출은 하지 않는다.
    """
    puuid = _session_puuids.get(riot_id) or _load_puuid_cache().get(riot_id)
    if not puuid:
        return None
    entry = _load_match_cache().get(puuid)
    if not isinstance(entry, dict):
        return None
    placements = entry.get("placements", {})
    games = [
        placements.get(m) for m in entry.get("solo_ids", [])
        if isinstance(placements.get(m), int) and placements.get(m) > 0
    ]
    if not games:
        return None
    return {
        "평균등수": round(sum(games) / len(games), 2),
        "순방률": round(100 * sum(1 for g in games if g <= 4) / len(games)),
        "1등": sum(1 for g in games if g == 1),
    }
