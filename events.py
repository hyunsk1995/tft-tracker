"""시간별 갱신에서 눈에 띄는 변화를 감지해 Discord 알림 문장을 만든다."""

import re

from report import _goal_text, _rank_text
from tiers import SHORT_TO_TIER, TIER_BASE

TIER_ORDER = list(TIER_BASE)   # IRON → ... → CHALLENGER


def _rank_order(short: str) -> tuple[int, int]:
    """'E4 80' → (티어 순서, -디비전). 디비전은 1이 가장 높으므로 부호를 뒤집는다."""
    m = re.match(r"^(UR|[A-Z]+)(\d)?\s+(\d+)$", short)
    if not m or m.group(1) == "UR":
        return (-1, 0)
    tier = SHORT_TO_TIER.get(m.group(1))
    if tier is None:
        return (-1, 0)
    div = int(m.group(2)) if m.group(2) else 0
    return (TIER_ORDER.index(tier), -div)

BIG_LP_MOVE = 100   # 1시간 새 이만큼 누적점수가 변하면 등락 알림


def detect_events(rows: list[dict], prev_rows: list[dict]) -> list[str]:
    """직전 갱신(prev_rows) 대비 눈에 띄는 변화 문장을 최신순으로 돌려준다.

    prev_rows가 비어 있으면(시즌 첫 갱신 등) 아무것도 알리지 않는다.
    """
    prev = {r["이름"]: r for r in prev_rows if r.get("이름")}
    events: list[str] = []

    for r in rows:
        name = r["이름"]
        p = prev.get(name)
        if p is None or r.get("오류") or p.get("오류"):
            continue

        rem, prev_rem = r.get("남은LP"), p.get("남은LP")
        total, prev_total = r.get("누적점수"), p.get("누적점수")
        rank, prev_rank = r.get("현재랭크", ""), p.get("현재랭크", "")
        achieved = rem == 0 and (prev_rem is None or prev_rem > 0)

        if achieved:
            events.append(f"🏆 **{name}** 목표 달성! ({_goal_text(r['목표'])})")

        if prev_rank.startswith("UR") and not rank.startswith("UR"):
            events.append(f"🎯 **{name}** 랭크 진입: {_rank_text(rank)}")
        elif (
            _rank_order(rank) != _rank_order(prev_rank)
            and not prev_rank.startswith("UR")
            and not rank.startswith("UR")
        ):
            move = "📈 승급!" if _rank_order(rank) > _rank_order(prev_rank) else "📉 강등..."
            events.append(f"{move} **{name}** {_rank_text(prev_rank)} → {_rank_text(rank)}")

        if not achieved and total is not None and prev_total is not None:
            delta = total - prev_total
            if delta >= BIG_LP_MOVE:
                events.append(f"🚀 **{name}** +{delta} LP (1시간 새)")
            elif delta <= -BIG_LP_MOVE:
                events.append(f"😭 **{name}** {delta} LP (1시간 새)")

    return events