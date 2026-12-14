"""시간별 갱신에서 눈에 띄는 변화를 감지해 Discord 알림 문장을 만든다."""

from tiers import goal_text, rank_order, rank_text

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
            events.append(f"🏆 **{name}** 목표 달성! ({goal_text(r['목표'])})")

        if prev_rank.startswith("UR") and not rank.startswith("UR"):
            events.append(f"🎯 **{name}** 랭크 진입: {rank_text(rank)}")
        elif (
            rank_order(rank) != rank_order(prev_rank)
            and not prev_rank.startswith("UR")
            and not rank.startswith("UR")
        ):
            move = "📈 승급!" if rank_order(rank) > rank_order(prev_rank) else "📉 강등..."
            events.append(f"{move} **{name}** {rank_text(prev_rank)} → {rank_text(rank)}")

        if not achieved and total is not None and prev_total is not None:
            delta = total - prev_total
            if delta >= BIG_LP_MOVE:
                events.append(f"🚀 **{name}** +{delta} LP (1시간 새)")
            elif delta <= -BIG_LP_MOVE:
                events.append(f"😭 **{name}** {delta} LP (1시간 새)")

    return events