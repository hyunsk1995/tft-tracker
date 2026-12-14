import json

from config import ACHIEVE_FILE, MANUAL_FILE


def load_achievements() -> dict[str, str]:
    """수동 입력 파일(leaderboard.json)을 읽어 {이름: 'YYYY-MM-DD HH:MM'}을 돌려준다."""
    if not MANUAL_FILE.exists():
        return {}
    try:
        data = json.loads(MANUAL_FILE.read_text(encoding="utf-8"))
    except Exception:
        return {}
    return {k: v for k, v in data.items() if isinstance(v, str) and v.strip()}


def update_achievements(rows: list[dict]) -> dict[str, str]:
    """수동으로 적힌 달성 시각을 리더보드용으로 그대로 돌려준다. 자동 기록은 하지 않는다."""
    ach = load_achievements()
    # 기존 자동 기록 파일이 남아 있으면 지운다
    if ACHIEVE_FILE.exists():
        ACHIEVE_FILE.unlink()
    return ach