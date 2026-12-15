"""목표 달성 시각 기록 (리더보드 순위·점수의 기준).

달성을 처음 확인한 시각을 tft_achievements.json에 자동으로 남긴다. 갱신이 한 시간
간격이라 실제 달성 시각과 차이가 날 수 있으므로, leaderboard.json에 손으로 적은
값이 있으면 그 값을 우선한다. 한 번 기록된 달성은 이후 강등돼도 지우지 않는다.
"""

import json
from datetime import datetime
from pathlib import Path

from config import ACHIEVE_FILE, MANUAL_FILE

TIME_FORMAT = "%Y-%m-%d %H:%M"


def _load(path: Path) -> dict[str, str]:
    """{이름: 'YYYY-MM-DD HH:MM'}. 파일이 없거나 깨졌으면 빈 dict."""
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {}
    if not isinstance(data, dict):
        return {}
    return {k: v for k, v in data.items() if isinstance(v, str) and v.strip()}


def update_achievements(rows: list[dict], now: datetime | None = None) -> dict[str, str]:
    """새로 달성한 사람을 자동 기록하고, 수동 입력을 덮어쓴 최종 달성 시각을 돌려준다."""
    auto = _load(ACHIEVE_FILE)
    stamp = (now or datetime.now()).strftime(TIME_FORMAT)
    added = False
    for r in rows:
        if r.get("남은LP") == 0 and not r.get("오류") and r["이름"] not in auto:
            auto[r["이름"]] = stamp
            added = True
    if added:
        ACHIEVE_FILE.write_text(
            json.dumps(auto, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
    return {**auto, **_load(MANUAL_FILE)}
