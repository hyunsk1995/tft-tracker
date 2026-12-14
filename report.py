import html
import random
import re
import shutil
import subprocess
from datetime import datetime, timedelta
from pathlib import Path

from config import (
    ACHIEVE_FILE,
    HISTORY_FILE,
    LATEST_CSV,
    PAGES_DIR,
    POINTS,
    TAUNT_BEHIND,
    TAUNT_TIE,
    TIE_THRESHOLD,
)
from history import load_history
from riot_api import MATCH_CACHE_FILE, PUUID_CACHE_FILE
from scraper import build_profile_url
from tiers import APEX, DIV_OFFSET, GOAL_RE, SHORT_TO_TIER, TIER_BASE, TIER_SHORT

TEAMS = ["A팀", "B팀"]

TREND_COLORS = [
    "#4f8ef7", "#f75f5f", "#59c96f", "#f7b34f",
    "#b45ff7", "#4fd7f7", "#f74fb4", "#a8c74f",
]

PUSH_ATTEMPTS = 3

ICON_SRC = Path("tier_icons")
ICON_DST = PAGES_DIR / "tier_icons"

CSS = """
:root {
  --bg: #0f1115; --card: #181b22; --line: #2a2f3a;
  --text: #e8eaf0; --muted: #8b93a7;
  --up: #3ddc97; --down: #ff6b6b; --done: #ffd166;
}
@media (prefers-color-scheme: light) {
  :root {
    --bg: #f5f6fa; --card: #ffffff; --line: #e2e5ee;
    --text: #1d2230; --muted: #6b7280;
    --up: #0f9d58; --down: #d93025; --done: #e0a100;
  }
}
* { box-sizing: border-box; }
body {
  margin: 0; background: var(--bg); color: var(--text);
  font-family: -apple-system, "Malgun Gothic", "Apple SD Gothic Neo", sans-serif;
}
.wrap { max-width: 1100px; margin: 0 auto; padding: 24px 16px 48px; }
header h1 { margin: 0 0 4px; font-size: 1.6rem; }
header p { margin: 0; color: var(--muted); font-size: .9rem; }

.layout { display: grid; grid-template-columns: 1fr 300px; gap: 20px; align-items: start; margin-top: 20px; }
.side { position: sticky; top: 16px; }

.summary {
  display: grid; grid-template-columns: 1fr auto 1fr; gap: 12px;
  margin-bottom: 16px; align-items: stretch;
}
.team-box {
  background: var(--card); border: 1px solid var(--line);
  border-radius: 12px; padding: 14px 16px;
}
.team-box h2 { margin: 0 0 6px; font-size: 1rem; }
.team-box .num { font-size: 1.6rem; font-weight: 700; }
.team-box .sub { color: var(--muted); font-size: .85rem; margin-top: 2px; }
.vs { align-self: center; color: var(--muted); font-weight: 700; }

.verdict {
  text-align: center; background: var(--card); border: 1px dashed var(--line);
  border-radius: 12px; padding: 12px 16px; margin-bottom: 24px;
}

section.team, section.lb-box {
  background: var(--card); border: 1px solid var(--line);
  border-radius: 12px; padding: 8px 0 4px; margin-bottom: 20px; overflow: hidden;
}
section.team h2, section.lb-box h2 { margin: 8px 16px 4px; font-size: 1.05rem; }

table { width: 100%; border-collapse: collapse; font-size: .92rem; }
th, td {
  padding: 10px 12px; text-align: center; white-space: nowrap;
  border-top: 1px solid var(--line);
}
th { color: var(--muted); font-weight: 600; font-size: .8rem; }
td.name { text-align: left; font-weight: 600; }
.nick { color: var(--muted); font-size: .8rem; font-weight: 400; text-decoration: none; }
a.nick:hover { color: var(--text); text-decoration: underline; }

table.lb { font-size: .84rem; }
table.lb th, table.lb td { padding: 8px 6px; white-space: normal; }
table.lb tr.pending td { color: var(--muted); }

.pts { display: grid; grid-template-columns: 1fr 1fr; gap: 8px; margin-top: 12px; }
.pts .team-box { padding: 10px 12px; }
.pts .team-box .num { font-size: 1.3rem; }

.icon { width: 22px; height: 22px; vertical-align: middle; margin-right: 4px; }
.up { color: var(--up); font-weight: 600; }
.down { color: var(--down); font-weight: 600; }
.flat { color: var(--muted); }
.done { color: var(--done); font-weight: 700; }
.err td { color: var(--muted); font-style: italic; }

section.trend { background: var(--card); border: 1px solid var(--line);
  border-radius: 12px; padding: 8px 0 12px; margin-bottom: 20px; }
section.trend h2 { margin: 8px 16px 4px; font-size: 1.05rem; }
section.trend svg { width: 100%; height: auto; display: block; }
section.trend text { fill: var(--muted); font-size: 12px; font-family: inherit; }
section.trend .grid { stroke: var(--line); stroke-width: 1; }
section.trend polyline { fill: none; stroke-width: 2; stroke-linejoin: round; }
.trend-legend { display: flex; flex-wrap: wrap; gap: 6px 14px; padding: 6px 16px 2px; }
.legend-item {
  display: flex; align-items: center; font: inherit; font-size: .78rem;
  color: var(--text); background: none; cursor: pointer;
  border: 1px solid transparent; border-radius: 999px; padding: 2px 8px;
}
.legend-item:hover { border-color: var(--line); }
.legend-item.active { border-color: currentColor; font-weight: 700; }
.legend-item .dot { width: 10px; height: 10px; border-radius: 50%; margin-right: 5px; }
section.trend g.series { transition: opacity .2s; }
section.trend.focus g.series { opacity: .15; }
section.trend.focus g.series.active { opacity: 1; }
.trend-hint { color: var(--muted); font-size: .75rem; padding: 0 16px; margin: 2px 0 0; }
.eta { margin-left: 12px; color: var(--muted); }

tr.recent-row td {
  border-top: none; padding-top: 0; padding-bottom: 10px;
  text-align: left; white-space: normal; font-size: .8rem;
}
.recent-label { color: var(--muted); font-size: .72rem; margin-right: 6px; }
.pl {
  display: inline-block; min-width: 26px; margin: 1px 3px 1px 0;
  padding: 1px 6px; border-radius: 6px;
  font-size: .75rem; font-weight: 700; text-align: center; color: #fff;
}
.pl-1 { background: #f5c518; color: #201a00; }   /* 금 */
.pl-2 { background: #c9ced6; color: #23272e; }   /* 은 */
.pl-3 { background: #b0713a; }                   /* 동 */
.pl-4 { background: #4a90d9; }                   /* 4위 */
.pl-low { background: #6b7280; }                 /* 5~8위 */
.pl-empty {
  background: transparent; border: 1px solid var(--line);
  color: var(--muted); font-weight: 400;
}

footer { color: var(--muted); font-size: .8rem; text-align: center; margin-top: 24px; }

@media (max-width: 820px) {
  .layout { grid-template-columns: 1fr; }
  .side { position: static; }
  .wrap { max-width: 640px; }
  th, td { padding: 8px 6px; font-size: .85rem; }
  .icon { width: 18px; height: 18px; }
}
"""

TREND_SCRIPT = """
<script>
(function () {
  var section = document.querySelector('section.trend');
  if (!section) return;
  var buttons = section.querySelectorAll('.legend-item');
  var groups = section.querySelectorAll('g.series');

  function setFocus(name) {
    var current = section.dataset.focus || '';
    var next = (name && name !== current) ? name : '';
    section.dataset.focus = next;
    section.classList.toggle('focus', next !== '');
    buttons.forEach(function (b) { b.classList.toggle('active', b.dataset.name === next); });
    groups.forEach(function (g) { g.classList.toggle('active', g.dataset.name === next); });
  }

  buttons.forEach(function (b) {
    b.addEventListener('click', function () { setFocus(b.dataset.name); });
  });
})();
</script>
"""


def esc(s) -> str:
    return html.escape(str(s))


def _sync_icons() -> dict[str, str]:
    """tier_icons 폴더의 webp를 docs/tier_icons로 복사하고, 티어 키 -> 웹 경로 맵을 돌려준다."""
    icons: dict[str, str] = {}
    if not ICON_SRC.exists():
        print(f"⚠ 아이콘 폴더가 없습니다: {ICON_SRC}")
        return icons
    ICON_DST.mkdir(parents=True, exist_ok=True)
    for f in ICON_SRC.iterdir():
        if f.is_file() and f.suffix.lower() == ".webp":
            shutil.copy2(f, ICON_DST / f.name)
            icons[f.stem.lower()] = f"tier_icons/{f.name}"
    return icons


def _icon_html(key: str | None, icons: dict[str, str]) -> str:
    src = icons.get(key) if key else None
    if not src:
        return ""
    return f'<img class="icon" src="{esc(src)}" alt="{esc(key)}">'


def _rank_key(short_rank: str) -> str | None:
    """'M 120' -> 'master', 'UR 0' -> 'unranked', '조회실패' -> None"""
    m = re.match(r"([A-Z]+)", short_rank)
    if not m:
        return None
    code = m.group(1)
    if code == "UR":
        return "unranked"
    tier = SHORT_TO_TIER.get(code)
    return tier.lower() if tier else None


def _goal_key(goal: str) -> str:
    """'E4 0' -> 'emerald'"""
    m = GOAL_RE.match(goal)
    return SHORT_TO_TIER[m.group(1).upper()].lower()


def _fmt(tier: str, div: str | None, lp: str) -> str:
    """('EMERALD', '4', '80') -> 'Emerald 4 80 LP', ('MASTER', None, '0') -> 'Master 0 LP'"""
    name = tier.title()
    if tier in APEX or not div:
        return f"{name} {lp} LP"
    return f"{name} {div} {lp} LP"


def _rank_text(short_rank: str) -> str:
    """'E4 80' -> 'Emerald 4 80 LP', 'UR 0' -> 'Unranked'"""
    m = re.match(r"^(UR|[A-Z]+)(\d)?\s+(\d+)$", short_rank)
    if not m:
        return short_rank
    code, div, lp = m.groups()
    if code == "UR":
        return "Unranked"
    tier = SHORT_TO_TIER.get(code)
    if tier is None:
        return short_rank
    return _fmt(tier, div, lp)


def _goal_text(goal: str) -> str:
    """'E4 0' -> 'Emerald 4', 'E4 50' -> 'Emerald 4 50 LP', 'M 0' -> 'Master'"""
    m = GOAL_RE.match(goal)
    tier = SHORT_TO_TIER[m.group(1).upper()]
    nums = re.findall(r"\d+", m.group(2))
    if tier in APEX:
        lp = nums[0] if nums else "0"
        base = tier.title()
        return base if lp == "0" else f"{base} {lp} LP"
    div = nums[0] if nums else None
    lp = nums[1] if len(nums) > 1 else "0"
    base = f"{tier.title()} {div}" if div else tier.title()
    return base if lp == "0" else f"{base} {lp} LP"


def _team_stats(rows: list[dict], team: str) -> dict:
    team_rows = [r for r in rows if r["팀"] == team]
    return {
        "rows": team_rows,
        "rem": sum(r["남은LP"] for r in team_rows if r["남은LP"] is not None),
        "chg": sum(0 if r["변화LP"] is None else r["변화LP"] for r in team_rows),
        "done": sum(1 for r in team_rows if r["남은LP"] == 0),
        "total": len(team_rows),
    }


def _change_html(chg: int) -> str:
    cls = "up" if chg > 0 else "down" if chg < 0 else "flat"
    return f'<span class="{cls}">{chg:+d} LP</span>'


def _recent_html(recent: list, eta: str = "") -> str:
    """lolchess 스타일 고정 10칸. 왼쪽부터 최신순, 기록 없는 칸은 '-'.
    1~4위는 금/은/동/파랑, 5~8위는 회색."""
    boxes = []
    for i in range(10):
        p = recent[i] if i < len(recent) else None
        if isinstance(p, int) and p > 0:
            boxes.append(f'<span class="pl pl-{"low" if p > 4 else p}">{esc(p)}</span>')
        else:
            boxes.append('<span class="pl pl-empty">-</span>')
    eta_html = f'<span class="eta">{esc(eta)}</span>' if eta else ""
    return f'<span class="recent-label">최근 10</span>{"".join(boxes)}{eta_html}'


def _fmt_eta(hours: float) -> str:
    h = int(round(hours))
    if h < 1:
        return "1시간 이내"
    d, hh = divmod(h, 24)
    return f"{d}일 {hh}시간" if d else f"{hh}시간"


def _compute_etas(history: list[dict], rows: list[dict], window_hours: int = 24) -> dict[str, str]:
    """최근 window_hours 동안의 누적점수 상승 속도로 목표 달성 예상 문구를 만든다.

    속도가 0 이하이거나 데이터가 부족한 플레이어는 건너뛴다.
    """
    if len(history) < 2:
        return {}
    try:
        latest_ts = datetime.fromisoformat(history[-1]["timestamp"])
    except (KeyError, ValueError):
        return {}
    cutoff = latest_ts - timedelta(hours=window_hours)
    window = [h for h in history if datetime.fromisoformat(h["timestamp"]) >= cutoff]
    if len(window) < 2:
        return {}

    etas: dict[str, str] = {}
    for r in rows:
        name, rem = r["이름"], r.get("남은LP")
        if r.get("오류") or rem is None or rem <= 0:
            continue
        pts = [
            (h["timestamp"], p["누적점수"])
            for h in window
            for p in h["players"]
            if p["이름"] == name and p.get("누적점수") is not None and not p.get("오류")
        ]
        if len(pts) < 2:
            continue
        hours = (datetime.fromisoformat(pts[-1][0]) - datetime.fromisoformat(pts[0][0])).total_seconds() / 3600
        if hours <= 0:
            continue
        rate = (pts[-1][1] - pts[0][1]) / hours
        if rate <= 0:
            continue
        rate_txt = f"{rate:.0f}" if rate >= 10 else f"{rate:.1f}"
        etas[name] = f"⏱ 예상 {_fmt_eta(rem / rate)} · 시속 {rate_txt} LP"
    return etas


TIER_ORDER = ["IRON", "BRONZE", "SILVER", "GOLD", "PLATINUM", "EMERALD", "DIAMOND", "MASTER"]
TIER_LINE_COLORS = {
    "IRON": "#8c8c8c", "BRONZE": "#b07445", "SILVER": "#aab4bf", "GOLD": "#e0b23a",
    "PLATINUM": "#3fb8a6", "EMERALD": "#2fbf71", "DIAMOND": "#5b8def", "MASTER": "#b058e6",
}
TIER_LABEL_KO = {
    "IRON": "아이언", "BRONZE": "브론즈", "SILVER": "실버", "GOLD": "골드",
    "PLATINUM": "플래티넘", "EMERALD": "에메랄드", "DIAMOND": "다이아몬드", "MASTER": "마스터",
}


def _division_ticks(ymin: float, ymax: float) -> list[tuple[float, str]]:
    """디비전 눈금 (점수, 'B4' 같은 라벨). 마스터 이상은 'M' 한 칸."""
    ticks = []
    for tier in TIER_ORDER:
        base = TIER_BASE[tier]
        if tier == "MASTER":
            ticks.append((base, "M"))
            continue
        for d in ("4", "3", "2", "1"):
            ticks.append((base + DIV_OFFSET[d], f"{TIER_SHORT[tier]}{d}"))
    return [(s, lbl) for s, lbl in ticks if ymin <= s <= ymax]


def _trend_svg(history: list[dict]) -> str:
    """x축은 실행 시각, y축은 디비전 눈금. 티어 기준선은 티어 색 점선으로 그린다."""
    records = [h for h in history if h.get("players")]
    if len(records) < 2:
        return ""

    series: dict[str, list[tuple[datetime, int]]] = {}
    for h in records:
        t = datetime.fromisoformat(h["timestamp"])
        for p in h["players"]:
            v = p.get("누적점수")
            if v is None or p.get("오류"):
                continue
            series.setdefault(p["이름"], []).append((t, v))
    if not series:
        return ""

    all_pts = [pt for pts in series.values() for pt in pts]
    tmin = min(t for t, _ in all_pts)
    tmax = max(t for t, _ in all_pts)
    if tmin == tmax:
        tmax = tmin + timedelta(hours=1)
    span = (tmax - tmin).total_seconds()

    ys = [v for _, v in all_pts]
    ymin, ymax = min(ys), max(ys)
    pad = max((ymax - ymin) * 0.08, 30)
    ymin, ymax = ymin - pad, ymax + pad

    W, H = 1040, 320
    PL, PR, PT, PB = 64, 96, 14, 30

    def X(t: datetime) -> float:
        return PL + (W - PL - PR) * (t - tmin).total_seconds() / span

    def Y(v: float) -> float:
        return PT + (H - PT - PB) * (1 - (v - ymin) / (ymax - ymin))

    parts = [f'<svg viewBox="0 0 {W} {H}" role="img" aria-label="티어별 누적 LP 추이">']

    # 디비전 눈금 (B4, B3, ...)
    for s, lbl in _division_ticks(ymin, ymax):
        y = Y(s)
        parts.append(f'<line class="grid" x1="{PL}" y1="{y:.1f}" x2="{W - PR}" y2="{y:.1f}"/>')
        parts.append(f'<text x="{PL - 8}" y="{y + 4:.1f}" text-anchor="end">{lbl}</text>')

    # 티어 기준선 (색 점선 + 오른쪽 끝에 티어 이름)
    for tier in TIER_ORDER:
        base = TIER_BASE[tier]
        if not (ymin <= base <= ymax):
            continue
        y = Y(base)
        color = TIER_LINE_COLORS[tier]
        parts.append(
            f'<line x1="{PL}" y1="{y:.1f}" x2="{W - PR}" y2="{y:.1f}" '
            f'stroke="{color}" stroke-width="1.2" stroke-dasharray="6 4" opacity=".85"/>'
        )
        parts.append(
            f'<text x="{W - PR + 6}" y="{y + 4:.1f}" text-anchor="start" '
            f'style="fill:{color};font-weight:700">{TIER_LABEL_KO[tier]}</text>'
        )

    # x축: 실행 시각 5등분
    for i in range(5):
        t = tmin + (tmax - tmin) * i / 4
        parts.append(
            f'<text x="{X(t):.1f}" y="{H - 8}" text-anchor="middle">{t:%m-%d %H시}</text>'
        )

    # 플레이어별 라인 (마지막 값 낮은 순으로 색 배정, 범례와 같은 순서)
    for i, (name, pts) in enumerate(sorted(series.items(), key=lambda kv: kv[1][-1][1])):
        color = TREND_COLORS[i % len(TREND_COLORS)]
        points = " ".join(f"{X(t):.1f},{Y(v):.1f}" for t, v in pts)
        lt, lv = pts[-1]
        parts.append(
            f'<g class="series" data-name="{esc(name)}">'
            f'<polyline points="{points}" stroke="{color}"/>'
            f'<circle cx="{X(lt):.1f}" cy="{Y(lv):.1f}" r="3.5" fill="{color}"/>'
            f'</g>'
        )

    parts.append("</svg>")
    return "".join(parts)


def _trend_section(history: list[dict]) -> str:
    svg = _trend_svg(history)
    if not svg:
        return ""
    last = sorted(
        (
            (p["이름"], p["누적점수"])
            for p in history[-1]["players"]
            if p.get("누적점수") is not None
        ),
        key=lambda kv: kv[1],
    )
    legend = "".join(
        f'<button type="button" class="legend-item" data-name="{esc(name)}">'
        f'<span class="dot" style="background:{color}"></span>{esc(name)}</button>'
        for (name, _), color in zip(last, TREND_COLORS)
    )
    return (
        f'<section class="trend"><h2>📈 누적 LP 추이 (시간별)</h2>'
        f'<div class="trend-legend">{legend}</div>'
        f'{svg}</section>'
    )


def _nick_html(riot_id: str) -> str:
    if "#" not in riot_id:
        return f'<span class="nick">{esc(riot_id)}</span>'
    url = build_profile_url(riot_id)
    return (
        f'<a class="nick" href="{esc(url)}" '
        f'target="_blank" rel="noopener noreferrer">{esc(riot_id)}</a>'
    )


def _player_row(r: dict, icons: dict[str, str], etas: dict[str, str]) -> str:
    name_cell = f'{esc(r["이름"])}<br>{_nick_html(r["닉네임"])}'

    if r["오류"]:
        return (
            f'<tr class="err"><td class="name">{name_cell}</td>'
            f'<td colspan="5">조회 실패 · {esc(r["오류"])}</td></tr>'
        )

    chg = 0 if r["변화LP"] is None else r["변화LP"]
    rem = r["남은LP"]
    if rem == 0:
        rem_html = '<span class="done">달성 🏆</span>'
    elif rem is None:
        rem_html = "-"
    else:
        rem_html = f"{rem} LP"

    games = r.get("판수")
    games_html = "-" if games is None else f"{games}"

    rank_cell = _icon_html(_rank_key(r["현재랭크"]), icons) + esc(_rank_text(r["현재랭크"]))
    goal_cell = _icon_html(_goal_key(r["목표"]), icons) + esc(_goal_text(r["목표"]))
    recent_cell = _recent_html(r.get("최근10판") or [], etas.get(r["이름"], ""))

    return (
        f'<tr><td class="name">{name_cell}</td>'
        f'<td>{rank_cell}</td>'
        f'<td>{games_html}</td>'
        f'<td>{_change_html(chg)}</td>'
        f'<td>{goal_cell}</td>'
        f'<td>{rem_html}</td></tr>'
        f'<tr class="recent-row"><td colspan="6">{recent_cell}</td></tr>'
    )


def _team_section(team: str, s: dict, icons: dict[str, str], etas: dict[str, str]) -> str:
    body = "".join(_player_row(r, icons, etas) for r in s["rows"])
    title = f"{esc(team)} · 남은 합 {s['rem']} LP"
    return (
        f'<section class="team"><h2>{title}</h2>'
        f'<table><tr><th>이름</th><th>랭크</th><th>게임 수</th><th>변화</th>'
        f'<th>목표</th><th>남은 LP</th></tr>{body}</table></section>'
    )


def _team_box(team: str, s: dict) -> str:
    sub = f"변화 {s['chg']:+d} LP · 달성 {s['done']}/{s['total']}"
    return (
        f'<div class="team-box"><h2>{esc(team)}</h2>'
        f'<div class="num">{s["rem"]} LP</div>'
        f'<div class="sub">남은 합 · {sub}</div></div>'
    )


def _verdict(a_rem: int, b_rem: int) -> str:
    if abs(a_rem - b_rem) <= TIE_THRESHOLD:
        return esc(TAUNT_TIE)
    behind = "A팀" if a_rem > b_rem else "B팀"
    return esc(random.choice(TAUNT_BEHIND).format(team=behind))


def _lb_row(rank: str, r: dict, when: str, pts: int) -> str:
    cls = ' class="pending"' if when == "미달성" else ""
    return (
        f'<tr{cls}><td>{rank}</td>'
        f'<td class="name">{esc(r["이름"])}<br><span class="nick">{esc(r["팀"])}</span></td>'
        f'<td>{esc(when)}</td><td><b>{pts}</b></td></tr>'
    )


def _leaderboard(rows: list[dict], ach: dict[str, str]) -> str:
    # 달성 시각 문자열 오름차순 (형식이 같아서 문자열 정렬로 시간순이 맞는다)
    achieved = sorted(
        (r for r in rows if r["이름"] in ach),
        key=lambda r: ach[r["이름"]],
    )
    pending = [r for r in rows if r["이름"] not in ach]

    points = {t: 0 for t in TEAMS}
    body: list[str] = []
    for i, r in enumerate(achieved, start=1):
        pts = POINTS[i - 1] if i <= len(POINTS) else 0
        points[r["팀"]] = points.get(r["팀"], 0) + pts
        body.append(_lb_row(str(i), r, ach[r["이름"]], pts))
    for r in pending:
        body.append(_lb_row("-", r, "미달성", 0))

    table = (
        f'<table class="lb"><tr><th>순위</th><th>이름</th><th>달성일자</th><th>점수</th></tr>'
        f'{"".join(body)}</table>'
    )
    pts_html = "".join(
        f'<div class="team-box"><h2>{esc(t)}</h2><div class="num">{points[t]}점</div></div>'
        for t in TEAMS
    )
    return (
        f'<section class="lb-box"><h2>달성 순서</h2>{table}</section>'
        f'<div class="pts">{pts_html}</div>'
    )


def build_html(rows: list[dict], achievements: dict[str, str]) -> None:
    now = datetime.now().strftime("%Y-%m-%d %H:%M")
    icons = _sync_icons()
    stats = {t: _team_stats(rows, t) for t in TEAMS}
    a, b = stats["A팀"], stats["B팀"]
    hist = load_history()
    trend = _trend_section(hist)
    etas = _compute_etas(hist, rows)

    summary = (
        f'<div class="summary">{_team_box("A팀", a)}'
        f'<div class="vs">VS</div>{_team_box("B팀", b)}</div>'
    )
    verdict = f'<div class="verdict">{_verdict(a["rem"], b["rem"])}</div>'
    sections = "".join(_team_section(t, stats[t], icons, etas) for t in TEAMS)
    main_html = f"{summary}{verdict}{trend}{sections}"
    side_html = _leaderboard(rows, achievements)

    page = f"""<!doctype html>
<html lang="ko">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>TFT 4대4 현황</title>
<style>{CSS}</style>
</head>
<body>
<div class="wrap">
<header>
<h1>TFT 4대4 현황</h1>
<p>마지막 갱신 {now} · 변화는 어제 기록 기준</p>
</header>
<div class="layout">
<div class="main">{main_html}</div>
<aside class="side">{side_html}</aside>
</div>
<footer>데이터 출처: Riot Games API · 자동 생성</footer>
</div>
{TREND_SCRIPT}
</body>
</html>"""

    PAGES_DIR.mkdir(exist_ok=True)
    (PAGES_DIR / "index.html").write_text(page, encoding="utf-8")


def publish_to_pages() -> None:
    paths = [
        p
        for p in [PAGES_DIR, HISTORY_FILE, LATEST_CSV, ACHIEVE_FILE, MATCH_CACHE_FILE, PUUID_CACHE_FILE]
        if p.exists()
    ]
    if not paths:
        print("발행할 파일 없음")
        return
    path_args = [str(path) for path in paths]
    subprocess.run(["git", "add", "--", *path_args], check=True)
    # returncode 0 = 스테이징된 변경 없음
    no_change = subprocess.run(
        ["git", "diff", "--cached", "--quiet", "--", *path_args]
    ).returncode == 0
    if no_change:
        print("발행할 변경 없음, push 생략")
        return
    subprocess.run(
        ["git", "commit", "-m", f"update {datetime.now():%Y-%m-%d %H:%M}", "--", *path_args],
        check=True,
    )
    # 원격이 앞서 있으면 push가 거부되므로, rebase로 따라잡고 다시 시도한다
    for attempt in range(1, PUSH_ATTEMPTS + 1):
        if subprocess.run(["git", "push"]).returncode == 0:
            print("웹페이지 업로드 완료")
            return
        if attempt == PUSH_ATTEMPTS:
            break
        print(f"push 실패 ({attempt}/{PUSH_ATTEMPTS}), 원격 변경을 가져와 재시도")
        pulled = subprocess.run(["git", "pull", "--rebase", "--autostash"])
        if pulled.returncode != 0:
            subprocess.run(["git", "rebase", "--abort"])
            break
    raise subprocess.CalledProcessError(1, ["git", "push"])