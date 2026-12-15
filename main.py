import csv
import json
import os
import subprocess
import sys
import time
from datetime import datetime, timedelta

from achievements import update_achievements
from config import HEARTBEAT_HOURS, LATEST_CSV, PLAYERS
from discord_notify import send_to_discord
from events import detect_events
from history import (
    build_row, build_stale_row, last_good_rows, load_history, load_yesterday_snapshot,
    save_history,
)
import riot_api
from key_status import check_key_status, expired_since
from riot_api import (
    current_riot_id, get_recent_placements, get_season_stats, get_solo_game_count,
)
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


def _nothing_new(history: list[dict], rows: list[dict], now: datetime | None = None) -> bool:
    """직전 기록과 모든 값이 같고, 그 기록이 HEARTBEAT_HOURS보다 최근이면 True.

    아무도 게임을 하지 않은 시간에 똑같은 커밋이 쌓이는 것을 막는다.
    """
    if not history:
        return False
    last = history[-1]
    try:
        age = (now or datetime.now()) - datetime.fromisoformat(last["timestamp"])
    except (KeyError, TypeError, ValueError):
        return False
    if not timedelta(0) <= age < timedelta(hours=HEARTBEAT_HOURS):
        return False
    same = lambda data: json.dumps(data, ensure_ascii=False, sort_keys=True)
    return same(last.get("players")) == same(rows)


def _key_expired_since(key_invalid: bool, key_worked: bool, was_expired: str | None) -> str | None:
    """페이지 경고에 쓸 만료 시각. 키가 정상이면 None."""
    if key_invalid:
        return expired_since() or was_expired or datetime.now().isoformat(timespec="seconds")
    if was_expired and not key_worked:
        return was_expired      # 성공 응답을 받기 전까지는 만료로 본다
    return None


def main() -> None:
    history = load_history()
    prev_map = load_yesterday_snapshot(history)
    last_good = last_good_rows(history)
    rows: list[dict] = []

    for i, player in enumerate(PLAYERS, start=1):
        print(f"[{i}/{len(PLAYERS)}] {player['team']} {player['name']} 조회 중...")
        found, error = scrape_player(player)
        recent = None
        stale = error and player["name"] in last_good
        if stale:
            last_row, as_of = last_good[player["name"]]
            print(f"   ⏸ 조회 실패, {last_row.get('기준시각') or as_of} 기준 값을 유지합니다: {error}")
        elif error:
            print(f"   ⚠ {error}")
        else:
            recent, recent_err = get_recent_placements(player["riot_id"])
            if recent_err:
                print(f"   ⚠ 최근 전적 조회 일부 실패: {recent_err}")
            recent_txt = " ".join(f"{p}위" for p in recent) if recent else "기록 없음"
            print(f"   ✓ {format_short_rank(*found)} · 최근 10판 {recent_txt}")
        if stale:
            row = build_stale_row(player, last_row, as_of, prev_map.get(player["name"]), error)
            row.setdefault("판수", None)
        else:
            row = build_row(player, found, error, prev_map.get(player["name"]), recent)
        if stale:
            pass                      # 판수도 마지막으로 확인한 값 그대로
        elif error:
            row["판수"] = None
        else:
            # lolchess로 조회했으면(API 실패 시) 그쪽 판수가 캐시보다 최신이다
            scraped = scraped_game_count(player["riot_id"])
            row["판수"] = scraped if scraped is not None else get_solo_game_count(player["riot_id"])
        row.update(get_season_stats(player["riot_id"]) or {"평균등수": None, "순방률": None, "1등": None})
        renamed = current_riot_id(player["riot_id"])
        if renamed != player["riot_id"]:
            print(f"   ✏ 닉네임 변경 감지: {player['riot_id']} → {renamed} (config.py를 고쳐 주세요)")
            row["닉네임"] = renamed
        rows.append(row)
        time.sleep(1.5)

    prev_rows = [row for row, _ in last_good.values()]

    # 키 만료/복구는 상태가 바뀔 때 한 번만 알린다 (상태 파일은 아래에서 함께 발행)
    was_expired = expired_since()
    notice = check_key_status(riot_api.key_invalid, riot_api.key_worked, _notify)
    if notice:
        print(f"Riot API 키 상태 알림: {notice.splitlines()[0]}")
    # 페이지의 빨간 경고: 이번 실행에서 만료를 확인했거나, 만료 상태에서 아직 복구를 확인하지 못함
    key_expired = _key_expired_since(riot_api.key_invalid, riot_api.key_worked, was_expired)
    banner_changed = bool(key_expired) != bool(was_expired)

    # 페이지 디자인만 바꿨을 때처럼 값이 그대로여도 다시 발행해야 하면 FORCE_REFRESH=true
    forced = os.getenv("FORCE_REFRESH", "").strip().lower() in {"1", "true", "yes"}
    if (
        not forced and not notice and not banner_changed and not riot_api.cache_changed
        and _nothing_new(history, rows)
    ):
        print(f"변화 없음: 기록·발행을 건너뜁니다 (최대 {HEARTBEAT_HOURS}시간 간격으로는 갱신)")
        return

    save_history(history, rows)
    with open(LATEST_CSV, "w", encoding="utf-8-sig", newline="") as f:
        # 예전 값을 이어 쓰는 행은 열 구성이 다를 수 있으므로 모든 행의 열을 합친다
        fields = list(dict.fromkeys(key for row in rows for key in row))
        writer = csv.DictWriter(f, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)

    achievements = update_achievements(rows)
    build_html(rows, achievements, key_expired)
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