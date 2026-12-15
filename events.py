"""시간별 갱신에서 눈에 띄는 변화를 감지해 Discord 알림 문장을 만든다."""

from tiers import goal_text, rank_order, rank_text

BIG_LP_MOVE = 100   # 1시간 새 이만큼 누적점수가 변하면 등락 알림
WIN_STREAK = 2      # 연속 1등이 이만큼 이상이면 알림
LOW_STREAK = 4      # 연속 하위권(5~8위)이 이만큼 이상이면 알림


def _streak(recent: list, hit) -> int:
    """최신순 등수 목록의 맨 앞에서부터 조건을 만족하는 연속 판 수."""
    n = 0
    for p in recent or []:
        if not isinstance(p, int) or not hit(p):
            break
        n += 1
    return n


def _streak_events(name: str, recent: list, prev_recent: list) -> list[str]:
    """연속 기록이 기준 이상이고, 직전 갱신보다 길어졌을 때만 알린다."""
    if not recent or recent == prev_recent:
        return []
    out = []
    wins, prev_wins = _streak(recent, lambda p: p == 1), _streak(prev_recent, lambda p: p == 1)
    if wins >= WIN_STREAK and wins > prev_wins:
        out.append(f"🔥 **{name}** {wins}연속 1등!")
    lows, prev_lows = _streak(recent, lambda p: p >= 5), _streak(prev_recent, lambda p: p >= 5)
    if lows >= LOW_STREAK and lows > prev_lows:
        out.append(f"🧊 **{name}** {lows}연속 하위권... (5위 이하)")
    return out


def _team_remaining(rows: list[dict]) -> dict[str, int] | None:
    """팀별 남은 LP 합. 조회 실패한 플레이어가 있으면 비교할 수 없으므로 None."""
    totals: dict[str, int] = {}
    for r in rows:
        if r.get("오류") or r.get("남은LP") is None:
            return None
        totals[r["팀"]] = totals.get(r["팀"], 0) + r["남은LP"]
    return totals if len(totals) == 2 else None


def _leader(totals: dict[str, int]) -> str | None:
    """남은 LP 합이 더 적은 팀. 동점이면 None."""
    (team_a, a), (team_b, b) = totals.items()
    if a == b:
        return None
    return team_a if a < b else team_b


def _lead_change_event(rows: list[dict], prev: dict[str, dict]) -> str | None:
    """앞서는 팀이 직전 갱신과 달라졌으면 역전 알림 문장을 돌려준다."""
    if any(r["이름"] not in prev for r in rows):
        return None
    now = _team_remaining(rows)
    before = _team_remaining([prev[r["이름"]] for r in rows])
    if not now or not before or set(now) != set(before):
        return None
    leader, prev_leader = _leader(now), _leader(before)
    if leader is None or prev_leader is None or leader == prev_leader:
        return None
    behind = next(t for t in now if t != leader)
    return (
        f"🔄 **역전!** {leader}이 앞서갑니다 "
        f"(남은 합 {leader} {now[leader]:,} LP vs {behind} {now[behind]:,} LP)"
    )


def detect_events(rows: list[dict], prev_rows: list[dict]) -> list[str]:
    """직전 갱신(prev_rows) 대비 눈에 띄는 변화 문장을 최신순으로 돌려준다.

    prev_rows가 비어 있으면(시즌 첫 갱신 등) 아무것도 알리지 않는다.
    """
    prev = {r["이름"]: r for r in prev_rows if r.get("이름")}
    events: list[str] = []
    if not prev:
        return events

    lead_change = _lead_change_event(rows, prev)
    if lead_change:
        events.append(lead_change)

    for r in rows:
        name = r["이름"]
        p = prev.get(name)
        if p is None or r.get("오류") or p.get("오류"):
            continue

        nick, prev_nick = r.get("닉네임"), p.get("닉네임")
        if nick and prev_nick and nick != prev_nick:
            events.append(f"✏️ **{name}** 닉네임 변경: {prev_nick} → {nick}")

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

        events.extend(_streak_events(name, r.get("최근10판") or [], p.get("최근10판") or []))

    return events