"""매일 자정(00:00 KST) Discord 웹훅으로 데일리 현황을 보낸다.

GitHub Actions 스케줄로 실행되며, 최신 데이터(tft_4v4_latest.csv)를 읽어
DISCORD_WEBHOOK_URL 시크릿으로 POST한다. 웹훅 환경변수가 없으면
메시지를 출력만 하고 종료한다(스케줄 실행이 빨간 X로 실패하지 않도록).
"""

import ast
import csv
import json
import os
import re
import sys
from urllib.error import HTTPError
import urllib.request
from datetime import datetime, timezone, timedelta

from tiers import APEX, SHORT_TO_TIER

LATEST_CSV = "tft_4v4_latest.csv"
TEAMS = ["A팀", "B팀"]
KST = timezone(timedelta(hours=9))


def _rank_text(short: str) -> str:
    """'E4 80' -> 'Emerald 4 80 LP', 'UR 0' -> 'Unranked', 'M 120' -> 'Master 120 LP'"""
    m = re.match(r"^(UR|[A-Z]+)(\d)?\s+(\d+)$", short)
    if not m:
        return short
    code, div, lp = m.groups()
    if code == "UR":
        return "Unranked"
    tier = SHORT_TO_TIER.get(code)
    if tier is None:
        return short
    name = tier.title()
    if tier in APEX or not div:
        return f"{name} {lp} LP"
    return f"{name} {div} {lp} LP"


def _to_int(value) -> int | None:
    if value in (None, ""):
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _parse_recent(value) -> list[int]:
    if isinstance(value, list):
        return [v for v in value if isinstance(v, int)]
    if isinstance(value, str) and value.startswith("["):
        try:
            parsed = ast.literal_eval(value)
            if isinstance(parsed, list):
                return [v for v in parsed if isinstance(v, int)]
        except (ValueError, SyntaxError):
            pass
    return []


def load_rows() -> list[dict]:
    with open(LATEST_CSV, encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
    for r in rows:
        r["남은LP"] = _to_int(r.get("남은LP"))
        r["변화LP"] = _to_int(r.get("변화LP"))
        r["최근10판"] = _parse_recent(r.get("최근10판", ""))
    return rows


def build_message(
    rows: list[dict],
    title: str = "🏆 **TFT 4대4 시간별 리포트**",
    changes: dict[str, int] | None = None,
    change_label: str = "1시간 전 대비",
) -> str:
    now = datetime.now(KST)
    lines = [f"{title} ({now:%m-%d %H:%M} KST 기준)", ""]

    def _chg(row: dict) -> int:
        if changes is not None:
            return changes.get(row["이름"], 0)
        return 0 if row.get("변화LP") is None else row["변화LP"]

    for team in TEAMS:
        team_rows = [r for r in rows if r["팀"] == team]
        rem = sum(r["남은LP"] for r in team_rows if r["남은LP"] is not None)
        chg = sum(_chg(r) for r in team_rows)
        lines.append(f"**{team}** · 남은 합 {rem:,} LP ({change_label} {chg:+,})")

    lines.append("")
    for team in TEAMS:
        lines.append(f"**{team}**")
        for r in (r for r in rows if r["팀"] == team):
            recent = r["최근10판"]
            recent_txt = " ".join(str(p) for p in recent[:5]) if recent else "-"
            if r.get("오류"):
                lines.append(f"• {r['이름']} — 조회 실패 ({r['오류']})")
            elif r["남은LP"] == 0:
                lines.append(f"• {r['이름']} — 달성 완료 🏆")
            else:
                chg = _chg(r)
                lines.append(
                    f"• {r['이름']} — {_rank_text(r['현재랭크'])}"
                    f" · 남은 {r['남은LP']:,} LP ({chg:+d})"
                    f" · 최근 {recent_txt}"
                )
        lines.append("")

    done = [r["이름"] for r in rows if r.get("남은LP") == 0]
    lines.append("🎉 달성자: " + (", ".join(done) if done else "아직 없음"))
    return "\n".join(lines)


def send_to_discord(message: str) -> bool:
    webhook = os.getenv("DISCORD_WEBHOOK_URL", "").strip()
    if not webhook:
        return False
    request = urllib.request.Request(
        webhook,
        data=json.dumps({"content": message}).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "User-Agent": "tft-tracker-daily-notify (GitHub Actions)",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            return response.status in (200, 204)
    except HTTPError as e:
        body = e.read().decode("utf-8", "replace")[:500]
        print(f"Discord 응답 오류: HTTP {e.code} {e.reason}\n{body}", file=sys.stderr)
        return False


def main() -> None:
    if sys.stdout.encoding and sys.stdout.encoding.lower() != "utf-8":
        sys.stdout.reconfigure(encoding="utf-8")
    rows = load_rows()
    message = build_message(rows)

    if not os.getenv("DISCORD_WEBHOOK_URL", "").strip():
        print("⚠ DISCORD_WEBHOOK_URL 미설정 — 전송 대신 메시지 미리보기만 출력합니다.\n")
        print(message)
        return

    if send_to_discord(message):
        print("Discord 전송 완료")
    else:
        print("Discord 전송 실패", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()