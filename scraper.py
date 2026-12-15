"""플레이어 랭크 조회: Riot API 우선, 실패 시 lolchess.gg HTTP 파싱 폴백."""

import json
import re
from html.parser import HTMLParser
from urllib.parse import quote
from urllib.request import Request, urlopen

from config import DEBUG_DIR
from parser import find_solo_rank
from riot_api import current_riot_id, fetch_rank
from tiers import APEX, ROMAN_TO_DIV, TIER_BASE

NEXT_DATA_RE = re.compile(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', re.S)
SOLO_QUEUE = "RANKED_TFT"

_scraped_plays: dict[str, int] = {}   # 이번 실행에서 lolchess로 읽은 솔로 판수


class BodyTextParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.skip_depth = 0
        self.parts: list[str] = []

    def handle_starttag(self, tag: str, attrs) -> None:
        if tag in {"script", "style"}:
            self.skip_depth += 1

    def handle_endtag(self, tag: str) -> None:
        if tag in {"script", "style"} and self.skip_depth:
            self.skip_depth -= 1

    def handle_data(self, data: str) -> None:
        if not self.skip_depth and data.strip():
            self.parts.append(data.strip())


def build_profile_url(riot_id: str) -> str:
    game, tag = riot_id.rsplit("#", 1)
    slug = f"{game.strip()}-{tag.strip()}"
    return f"https://lolchess.gg/profile/kr/{quote(slug)}"


def scrape_player_api(player: dict) -> tuple[tuple | None, str | None]:
    try:
        return fetch_rank(player["riot_id"])
    except Exception as e:
        return None, f"Riot API 오류: {e}"


def scrape_player(player: dict) -> tuple[tuple | None, str | None]:
    """Riot API로 조회하고, 실패하면 lolchess.gg HTTP 파싱으로 폴백한다."""
    found, api_error = scrape_player_api(player)
    if found is not None:
        return found, None

    found, http_error = scrape_player_http(player)
    if found is not None:
        return found, None
    if api_error:
        return None, f"{api_error}; {http_error}"
    return None, http_error


def parse_profile_data(raw_html: str) -> tuple[tuple | None, int | None]:
    """lolchess 프로필 페이지에 내장된 JSON에서 (솔로 랭크, 솔로 판수)를 읽는다.

    페이지 구조가 달라 읽지 못하면 (None, None). 솔로 기록이 없으면 언랭크로 본다.
    """
    m = NEXT_DATA_RE.search(raw_html)
    if not m:
        return None, None
    try:
        queries = json.loads(m.group(1))["props"]["pageProps"]["dehydratedState"]["queries"]
        data = next(
            q["state"]["data"] for q in queries
            if isinstance(q.get("state", {}).get("data"), dict)
            and "summonerLeagues" in q["state"]["data"]
        )
        leagues = data["summonerLeagues"]
        if not isinstance(leagues, list) or not data.get("summoner"):
            return None, None
        entry = next((e for e in leagues if e.get("queue") == SOLO_QUEUE), None)
        if entry is None:
            return ("UNRANKED", None, 0), 0
        tier = str(entry["tier"]).upper()
        plays = entry.get("plays")
        plays = plays if isinstance(plays, int) else None
        if tier == "UNRANKED":
            return ("UNRANKED", None, 0), plays
        lp = int(entry["leaguePoints"])
        if tier in APEX:
            return (tier, None, lp), plays
        div = str(entry.get("rank", "")).upper()
        if tier not in TIER_BASE or div not in ROMAN_TO_DIV:
            return None, None
        return (tier, div, lp), plays
    except (KeyError, TypeError, ValueError, StopIteration):
        return None, None


def scraped_game_count(riot_id: str) -> int | None:
    """이번 실행에서 lolchess로 조회한 플레이어의 솔로 판수. 없으면 None."""
    return _scraped_plays.get(riot_id)


def scrape_player_http(player: dict) -> tuple[tuple | None, str | None]:
    try:
        request = Request(
            build_profile_url(current_riot_id(player["riot_id"])),
            headers={
                "User-Agent": "Mozilla/5.0",
                "Accept-Language": "ko-KR,ko;q=0.9",
            },
        )
        with urlopen(request, timeout=45) as response:
            raw_html = response.read().decode("utf-8", "replace")
    except Exception as e:
        return None, f"HTTP 조회 오류: {e}"

    found, plays = parse_profile_data(raw_html)
    if found is not None:
        if plays is not None:
            _scraped_plays[player["riot_id"]] = plays
        return found, None

    # 내장 JSON을 못 읽으면 화면 글자에서 정규식으로 찾는다
    try:
        parser = BodyTextParser()
        parser.feed(raw_html)
        body = "\n".join(parser.parts)
    except Exception as e:
        return None, f"HTML 파싱 오류: {e}"

    found = find_solo_rank(body)
    if found is None:
        DEBUG_DIR.mkdir(exist_ok=True)
        (DEBUG_DIR / f"{player['name']}.txt").write_text(body, encoding="utf-8")
        return None, "솔로 랭크 파싱 실패 (tft_debug 폴더 확인)"
    return found, None