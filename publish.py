"""생성된 웹페이지와 데이터 파일을 git으로 커밋·푸시한다."""

import subprocess
from datetime import datetime

from config import ACHIEVE_FILE, API_STATUS_FILE, HISTORY_FILE, LATEST_CSV, PAGES_DIR
from riot_api import MATCH_CACHE_FILE, PUUID_CACHE_FILE

PUSH_ATTEMPTS = 3


def publish_to_pages() -> None:
    paths = [
        p
        for p in [PAGES_DIR, HISTORY_FILE, LATEST_CSV, ACHIEVE_FILE, MATCH_CACHE_FILE, PUUID_CACHE_FILE, API_STATUS_FILE]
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