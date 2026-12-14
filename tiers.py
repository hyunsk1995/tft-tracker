import re

from config import UNRANKED_POINTS

# 아이언 0점 시작, 티어당 400점, 디비전당 100점, 마스터 이상은 2800 기준 + LP
TIER_BASE = {
    "IRON": 0, "BRONZE": 400, "SILVER": 800, "GOLD": 1200,
    "PLATINUM": 1600, "EMERALD": 2000, "DIAMOND": 2400,
    "MASTER": 2800, "GRANDMASTER": 2800, "CHALLENGER": 2800,
}
APEX = {"MASTER", "GRANDMASTER", "CHALLENGER"}

TIER_SHORT = {
    "IRON": "I", "BRONZE": "B", "SILVER": "S", "GOLD": "G",
    "PLATINUM": "P", "EMERALD": "E", "DIAMOND": "D",
    "MASTER": "M", "GRANDMASTER": "GM", "CHALLENGER": "C",
}
SHORT_TO_TIER = {v: k for k, v in TIER_SHORT.items()}

KO_TIER = {
    "아이언": "IRON", "브론즈": "BRONZE", "실버": "SILVER", "골드": "GOLD",
    "플래티넘": "PLATINUM", "플레티넘": "PLATINUM", "에메랄드": "EMERALD",
    "다이아": "DIAMOND", "다이아몬드": "DIAMOND", "마스터": "MASTER",
    "그랜드마스터": "GRANDMASTER", "챌린저": "CHALLENGER",
}

ROMAN_TO_DIV = {"IV": "4", "III": "3", "II": "2", "I": "1"}
DIV_OFFSET = {"4": 0, "3": 100, "2": 200, "1": 300}

GOAL_RE = re.compile(r"^\s*(GM|[IBSGPEDMC])\s*(.*?)\s*$", re.IGNORECASE)


def to_total_lp(tier: str, div: str | None, lp: int | None) -> int | None:
    if lp is None:
        return None
    if tier == "UNRANKED":
        return UNRANKED_POINTS
    if tier not in TIER_BASE:
        return None
    base = TIER_BASE[tier]
    if tier in APEX:
        return base + lp
    if div is None:
        return None
    d = ROMAN_TO_DIV.get(div.upper(), div)
    if d not in DIV_OFFSET:
        return None
    return base + DIV_OFFSET[d] + lp


def format_short_rank(tier: str, div: str | None, lp: int | None) -> str:
    lp_txt = "?" if lp is None else str(lp)
    if tier == "UNRANKED":
        return f"UR {lp_txt}"
    short = TIER_SHORT.get(tier, "UR")
    if tier in APEX:
        return f"{short} {lp_txt}"
    d = ROMAN_TO_DIV.get(div.upper(), div) if div else "?"
    return f"{short}{d} {lp_txt}"


def parse_goal(goal: str) -> int:
    """'M 0', 'M 200', 'D4 0', 'E4 50' 형태를 누적 점수로 변환"""
    m = GOAL_RE.match(goal)
    if not m:
        raise ValueError(f"목표 형식 오류: {goal!r}")
    tier = SHORT_TO_TIER[m.group(1).upper()]
    rest = m.group(2).strip()

    if tier in APEX:
        lp = int(rest) if rest.isdigit() else 0
        return TIER_BASE[tier] + lp

    dm = re.fullmatch(r"([1-4])\s*(\d+)?", rest)
    if not dm:
        raise ValueError(f"목표 형식 오류: {goal!r} (예: 'D4 0')")
    div = dm.group(1)
    lp = int(dm.group(2) or 0)
    return TIER_BASE[tier] + DIV_OFFSET[div] + lp


# ── 짧은 랭크 표기('E4 80')를 다루는 공용 함수 (웹페이지·Discord 알림 공용) ──

SHORT_RANK_RE = re.compile(r"^(UR|[A-Z]+)(\d)?\s+(\d+)$")
TIER_ORDER = list(TIER_BASE)   # IRON → ... → CHALLENGER


def _fmt(tier: str, div: str | None, lp: str) -> str:
    """('EMERALD', '4', '80') -> 'Emerald 4 80 LP', ('MASTER', None, '0') -> 'Master 0 LP'"""
    name = tier.title()
    if tier in APEX or not div:
        return f"{name} {lp} LP"
    return f"{name} {div} {lp} LP"


def rank_text(short_rank: str) -> str:
    """'E4 80' -> 'Emerald 4 80 LP', 'UR 0' -> 'Unranked'. 모르는 형식은 그대로 돌려준다."""
    m = SHORT_RANK_RE.match(short_rank)
    if not m:
        return short_rank
    code, div, lp = m.groups()
    if code == "UR":
        return "Unranked"
    tier = SHORT_TO_TIER.get(code)
    if tier is None:
        return short_rank
    return _fmt(tier, div, lp)


def goal_text(goal: str) -> str:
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


def rank_order(short_rank: str) -> tuple[int, int]:
    """'E4 80' → (티어 순서, -디비전). 디비전은 1이 가장 높으므로 부호를 뒤집는다.

    언랭크나 모르는 형식은 (-1, 0).
    """
    m = SHORT_RANK_RE.match(short_rank)
    if not m or m.group(1) == "UR":
        return (-1, 0)
    tier = SHORT_TO_TIER.get(m.group(1))
    if tier is None:
        return (-1, 0)
    div = int(m.group(2)) if m.group(2) else 0
    return (TIER_ORDER.index(tier), -div)
