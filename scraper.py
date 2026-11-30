import re
from html.parser import HTMLParser
from urllib.parse import quote
from urllib.request import Request, urlopen

from playwright.sync_api import TimeoutError as PlaywrightTimeoutError

from config import DEBUG_DIR
from parser import RANK_RE, find_solo_rank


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


def click_refresh(page) -> None:
    """갱신 버튼이 있으면 눌러서 최신 데이터를 받는다. 없으면 무시."""
    btn = page.get_by_role("button", name=re.compile(r"갱신|새로고침|refresh|update", re.IGNORECASE))
    if btn.count() == 0:
        return
    target = btn.first
    try:
        if not (target.is_visible() and target.is_enabled()):
            return
        target.click()
        page.wait_for_timeout(2000)
    except PlaywrightTimeoutError:
        pass


def wait_for_rank(page, timeout_ms: int = 15000) -> str:
    """랭크 정보가 본문에 나타날 때까지 기다리고 본문 텍스트를 돌려준다."""
    waited = 0
    body = ""
    while waited < timeout_ms:
        body = page.inner_text("body")
        if RANK_RE.search(body):
            return body
        page.wait_for_timeout(1000)
        waited += 1000
    return body


def scrape_player(page, player: dict) -> tuple[tuple | None, str | None]:
    url = build_profile_url(player["riot_id"])
    browser_error = None
    try:
        page.goto(url, wait_until="domcontentloaded", timeout=45000)
        page.wait_for_timeout(2000)
        click_refresh(page)
        body = wait_for_rank(page)
    except PlaywrightTimeoutError:
        browser_error = "페이지 로딩 시간 초과"
    except Exception as e:
        browser_error = f"브라우저 오류: {e}"

    found = find_solo_rank(body) if browser_error is None else None
    if found is not None:
        return found, None

    found, http_error = scrape_player_http(player)
    if found is not None:
        return found, None
    if browser_error:
        return None, f"{browser_error}; {http_error}"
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