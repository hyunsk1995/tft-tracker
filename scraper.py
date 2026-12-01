"""플레이어 랭크 조회: Riot API 우선, 실패 시 lolchess.gg HTTP 파싱 폴백."""

from html.parser import HTMLParser
from urllib.parse import quote
from urllib.request import Request, urlopen

from config import DEBUG_DIR
from parser import find_solo_rank
from riot_api import fetch_rank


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


def scrape_player_http(player: dict) -> tuple[tuple | None, str | None]:
    try:
        request = Request(
            build_profile_url(player["riot_id"]),
            headers={
                "User-Agent": "Mozilla/5.0",
                "Accept-Language": "ko-KR,ko;q=0.9",
            },
        )
        with urlopen(request, timeout=45) as response:
            raw_html = response.read().decode("utf-8", "replace")
        parser = BodyTextParser()
        parser.feed(raw_html)
        body = "\n".join(parser.parts)
    except Exception as e:
        return None, f"HTTP 조회 오류: {e}"

    found = find_solo_rank(body)
    if found is None:
        DEBUG_DIR.mkdir(exist_ok=True)
        (DEBUG_DIR / f"{player['name']}.txt").write_text(body, encoding="utf-8")
        return None, "솔로 랭크 파싱 실패 (tft_debug 폴더 확인)"
    return found, None