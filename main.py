import os
import subprocess
import sys
import time

import pandas as pd

from achievements import update_achievements
from config import LATEST_CSV, PLAYERS
from discord_notify import build_message, send_to_discord
from events import detect_events
from history import build_row, load_history, load_yesterday_snapshot, save_history
from riot_api import get_recent_placements, get_solo_game_count
from report import build_html, publish_to_pages
from scraper import scrape_player
from tiers import format_short_rank

sys.stdout.reconfigure(encoding="utf-8")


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
        row["판수"] = None if error else get_solo_game_count(player["riot_id"])
        rows.append(row)
        time.sleep(1.5)

    prev_by_name: dict[str, dict] = {}
    for snap in history:
        for p in snap.get("players", []):
            if p.get("이름") and not p.get("오류"):
                prev_by_name[p["이름"]] = p
    prev_rows = list(prev_by_name.values())
    save_history(history, rows)
    pd.DataFrame(rows).to_csv(LATEST_CSV, index=False, encoding="utf-8-sig")

    achievements = update_achievements(rows)
    build_html(rows, achievements)
    try:
        publish_to_pages()
    except subprocess.CalledProcessError as e:
        print(f"웹페이지 업로드 실패: {e}")

    events = detect_events(rows, prev_rows)
    hourly_changes = {
        r["이름"]: r["누적점수"] - prev_by_name[r["이름"]]["누적점수"]
        for r in rows
        if not r.get("오류")
        and r.get("누적점수") is not None
        and r["이름"] in prev_by_name
        and prev_by_name[r["이름"]].get("누적점수") is not None
    }
    message = build_message(
        rows,
        title="🏆 **TFT 4대4 시간별 리포트**",
        changes=hourly_changes,
        change_label="1시간 전 대비",
    )
    if events:
        message += "\n\n⚡ **실시간 소식**\n" + "\n".join(f"- {e}" for e in events)

    if os.getenv("DISCORD_WEBHOOK_URL", "").strip():
        try:
            if send_to_discord(message):
                print("Discord 시간별 알림 전송 완료")
            else:
                print("⚠ Discord 시간별 알림 전송 실패")
        except Exception as e:
            print(f"⚠ Discord 알림 전송 실패: {e}")
    else:
        print(message)

    print(f"저장 완료: {LATEST_CSV}, docs/index.html")


if __name__ == "__main__":
    main()