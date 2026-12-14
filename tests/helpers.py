"""테스트 공용 도우미."""

import contextlib
import os
import tempfile


def make_row(name="홍길동", team="A팀", rank="G4 50", total=1250, goal="P4 0",
             goal_total=1600, change=0, recent=None, error=None, games=10) -> dict:
    """main.py가 만드는 한 플레이어 행과 같은 모양의 dict."""
    return {
        "팀": team, "이름": name, "닉네임": f"{name}#KR1", "현재랭크": rank,
        "누적점수": total, "목표": goal, "목표점수": goal_total,
        "남은LP": None if total is None else max(0, goal_total - total),
        "변화LP": change, "최근10판": recent or [], "오류": error, "판수": games,
    }


@contextlib.contextmanager
def in_temp_dir():
    """상대 경로로 파일을 쓰는 코드를 임시 폴더 안에서 실행한다."""
    old = os.getcwd()
    with tempfile.TemporaryDirectory() as tmp:
        os.chdir(tmp)
        try:
            yield tmp
        finally:
            os.chdir(old)
