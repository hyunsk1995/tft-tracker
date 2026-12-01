import subprocess
import sys
import time

import pandas as pd

from achievements import update_achievements
from config import LATEST_CSV, PLAYERS
from history import build_row, load_history, load_yesterday_snapshot, save_history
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
        if error:
            print(f"   ⚠ {error}")
        else:
            print(f"   ✓ {format_short_rank(*found)}")
        rows.append(build_row(player, found, error, prev_map.get(player["name"])))
        time.sleep(1.5)

    save_history(history, rows)
    pd.DataFrame(rows).to_csv(LATEST_CSV, index=False, encoding="utf-8-sig")

    achievements = update_achievements(rows)
    build_html(rows, achievements)
    try:
        publish_to_pages()
    except subprocess.CalledProcessError as e:
        print(f"웹페이지 업로드 실패: {e}")

    print(f"저장 완료: {LATEST_CSV}, docs/index.html")


if __name__ == "__main__":
    main()