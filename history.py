import json
from datetime import datetime, timedelta

from config import HISTORY_DETAIL_DAYS, HISTORY_FILE, HISTORY_FULL_DAYS
from tiers import format_short_rank, parse_goal, to_total_lp


def load_history() -> list[dict]:
    if not HISTORY_FILE.exists():
        return []
    try:
        return json.loads(HISTORY_FILE.read_text(encoding="utf-8"))
    except Exception:
        return []


def load_yesterday_snapshot(history: list[dict]) -> dict[str, dict]:
    """어제 날짜의 마지막 기록을 기준으로 삼는다. 없으면 빈 dict."""
    yesterday = (datetime.now().date() - timedelta(days=1)).isoformat()
    for record in reversed(history):
        if record.get("timestamp", "")[:10] == yesterday:
            return {r["이름"]: r for r in record.get("players", [])}
    return {}


def _score_key(snap: dict) -> list[tuple]:
    """추이 그래프에 영향을 주는 값만 뽑는다 (플레이어별 누적점수, 오류 여부)."""
    return [
        (p.get("이름"), p.get("누적점수"), bool(p.get("오류")))
        for p in snap.get("players", [])
    ]


def compact_history(history: list[dict]) -> list[dict]:
    """파일이 끝없이 커지지 않도록 오래된 스냅샷을 솎아낸다.

    - 최근 HISTORY_FULL_DAYS일: 전부 유지 (예상 도달시간·전일 대비 계산에 필요)
    - HISTORY_DETAIL_DAYS일까지: 점수 변화가 없는 구간의 중간 스냅샷만 제거
      (구간의 양 끝은 남기므로 추이 그래프 모양은 그대로다)
    - 그보다 오래된 것: 하루의 마지막 스냅샷만 유지
    각 날짜의 마지막 스냅샷은 항상 남긴다.
    """
    if not history:
        return history
    try:
        times = [datetime.fromisoformat(h["timestamp"]) for h in history]
    except (KeyError, TypeError, ValueError):
        return history   # 형식을 모르는 기록이 섞여 있으면 건드리지 않는다
    newest = times[-1]
    full_cutoff = newest - timedelta(days=HISTORY_FULL_DAYS)
    detail_cutoff = newest - timedelta(days=HISTORY_DETAIL_DAYS)
    keys = [_score_key(h) for h in history]
    last = len(history) - 1

    kept = []
    for i, snap in enumerate(history):
        last_of_day = i == last or times[i + 1].date() != times[i].date()
        if last_of_day or times[i] >= full_cutoff:
            kept.append(snap)
        elif times[i] >= detail_cutoff:
            flat = i > 0 and keys[i - 1] == keys[i] == keys[i + 1]
            if not flat:
                kept.append(snap)
    return kept


def save_history(history: list[dict], rows: list[dict]) -> None:
    history.append({"timestamp": datetime.now().isoformat(timespec="seconds"), "players": rows})
    history[:] = compact_history(history)
    # 스냅샷 하나를 한 줄로 쓴다: 파일이 작아지고, 매시간 커밋의 diff도 한 줄이 된다
    lines = [json.dumps(snap, ensure_ascii=False, separators=(",", ":")) for snap in history]
    HISTORY_FILE.write_text("[\n" + ",\n".join(lines) + "\n]\n", encoding="utf-8")


def build_row(
    player: dict, found: tuple | None, error: str | None, prev: dict | None,
    recent: list | None = None,
) -> dict:
    goal_total = parse_goal(player["goal"])
    if found:
        tier, div, lp = found
        short = format_short_rank(tier, div, lp)
        total = to_total_lp(tier, div, lp)
    else:
        short, total = "조회실패", None

    remaining = max(0, goal_total - total) if total is not None else None
    prev_total = prev.get("누적점수") if prev else None
    change = total - prev_total if (total is not None and prev_total is not None) else None

    return {
        "팀": player["team"],
        "이름": player["name"],
        "닉네임": player["riot_id"],
        "현재랭크": short,
        "누적점수": total,
        "목표": player["goal"],
        "목표점수": goal_total,
        "남은LP": remaining,
        "변화LP": change,
        "최근10판": recent or [],
        "오류": error,
        "기준시각": None,   # 조회에 실패해 예전 값을 유지 중이면 그 값을 확인한 시각
        "조회오류": None,   # 예전 값을 유지 중일 때, 이번 조회가 실패한 이유
    }


def last_good_rows(history: list[dict]) -> dict[str, tuple[dict, str]]:
    """플레이어별로 마지막으로 조회에 성공한 행과 그 기록 시각을 돌려준다."""
    found: dict[str, tuple[dict, str]] = {}
    for snap in history:
        for p in snap.get("players", []):
            if p.get("이름") and not p.get("오류"):
                found[p["이름"]] = (p, snap.get("timestamp", ""))
    return found


def build_stale_row(
    player: dict, last_row: dict, as_of: str, prev: dict | None, error: str | None = None,
) -> dict:
    """조회에 실패했을 때 '조회 실패' 대신 마지막으로 확인한 값을 이어 쓰는 행을 만든다.

    팀·목표는 현재 설정을 따르고, 기준시각에 그 값을 실제로 확인한 시각을 남긴다
    (이미 이어 쓰던 행이면 원래 시각을 유지한다).
    """
    goal_total = parse_goal(player["goal"])
    total = last_row.get("누적점수")
    prev_total = prev.get("누적점수") if prev else None
    row = dict(last_row)
    row.update({
        "팀": player["team"],
        "이름": player["name"],
        "목표": player["goal"],
        "목표점수": goal_total,
        "남은LP": max(0, goal_total - total) if total is not None else None,
        "변화LP": total - prev_total if (total is not None and prev_total is not None) else None,
        "오류": None,
        "기준시각": last_row.get("기준시각") or as_of,
        "조회오류": error,
    })
    return row