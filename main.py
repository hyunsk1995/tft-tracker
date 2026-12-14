import csv
import os
import subprocess
import sys
import time

from achievements import update_achievements
from config import LATEST_CSV, PLAYERS
from discord_notify import send_to_discord
from events import detect_events
from history import build_row, load_history, load_yesterday_snapshot, save_history
import riot_api
from key_status import check_key_status
from riot_api import get_recent_placements, get_solo_game_count
from publish import publish_to_pages
from report import build_html
from scraper import scrape_player, scraped_game_count
from tiers import format_short_rank

sys.stdout.reconfigure(encoding="utf-8")


def _notify(message: str) -> bool:
    """Discord로 보낸다. 웹훅이 없으면(로컬 실행) 출력만 하고 보낸 것으로 친다."""
    if not os.getenv("DISCORD_WEBHOOK_URL", "").strip():
        print(message)
        return True
    try:
        return send_to_discord(message)
    except Exception as e:
        print(f"⚠ Discord 전송 실패: {e}", file=sys.stderr)
        return False


def main() -> None:
    history = load_history()
    prev_map = load_yesterday_snapshot(history)
    rows: list[dict] = []

    for i, player in enumerate(PLAYERS, start=1):
        print(f"[{i}/{len(PLAYERS)}] {player['team']} {player['name']} 조회 중...")
        found, error = scrape_player(player)
        recent = None
        if error:
            print(f"   ⚠ {error}")
        else:
            recent, recent_err = get_recent_placements(player["riot_id"])
            if recent_err:
                print(f"   ⚠ 최근 전적 조회 일부 실패: {recent_err}")
            recent_txt = " ".join(f"{p}위" for p in recent) if recent else "기록 없음"
            print(f"   ✓ {format_short_rank(*found)} · 최근 10판 {recent_txt}")
        row = build_row(player, found, error, prev_map.get(player["name"]), recent)
        if error:
            row["판수"] = None
        else:
            # lolchess로 조회했으면(API 실패 시) 그쪽 판수가 캐시보다 최신이다
            scraped = scraped_game_count(player["riot_id"])
            row["판수"] = scraped if scraped is not None else get_solo_game_count(player["riot_id"])
        rows.append(row)
        time.sleep(1.5)

    prev_by_name: dict[str, dict] = {}
    for snap in history:
        for p in snap.get("players", []):
            if p.get("이름") and not p.get("오류"):
                prev_by_name[p["이름"]] = p
    prev_rows = list(prev_by_name.values())
    save_history(history, rows)
    with open(LATEST_CSV, "w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)

    # 키 만료/복구는 상태가 바뀔 때 한 번만 알린다 (상태 파일은 아래에서 함께 발행)
    notice = check_key_status(riot_api.key_invalid, riot_api.key_worked, _notify)
    if notice:
        print(f"Riot API 키 상태 알림: {notice.splitlines()[0]}")

    achievements = update_achievements(rows)
    build_html(rows, achievements)
    publish_failed = False
    try:
        publish_to_pages()
    except subprocess.CalledProcessError as e:
        publish_failed = True
        print(f"웹페이지 업로드 실패: {e}", file=sys.stderr)

    events = detect_events(rows, prev_rows)
    if events:
        message = "⚡ **실시간 소식**\n" + "\n".join(f"- {e}" for e in events)
        if os.getenv("DISCORD_WEBHOOK_URL", "").strip():
            try:
                if send_to_discord(message):
                    print("Discord 이벤트 알림 전송 완료")
                else:
                    print("⚠ Discord 이벤트 알림 전송 실패")
            except Exception as e:
                print(f"⚠ Discord 이벤트 전송 실패: {e}")
        else:
            print(message)

    print(f"저장 완료: {LATEST_CSV}, docs/index.html")
    if publish_failed:
        # 조용히 넘어가면 이번 갱신분이 러너와 함께 사라지므로 실행을 실패로 표시한다
        sys.exit(1)


if __name__ == "__main__":
    main()