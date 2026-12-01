"""PC cron에서 GitHub Actions 새로고침 워크플로를 트리거한다.

GitHub 스케줄러가 이 저장소에서 발화하지 않아 cron + workflow_dispatch로 대체한다.
토큰은 git push에 쓰는 것과 동일한 github.com 자격증명(git credential store)을
재사용하므로 별도 파일로 저장하지 않는다.

cron 예시 (매시 17분):
  17 * * * * cd /home/hk416an/dev/tft-tracker && /usr/bin/python3 trigger_refresh.py >> /home/hk416an/tft-trigger-refresh.log 2>&1
"""

import json
import subprocess
import sys
import urllib.request
from datetime import datetime, timezone, timedelta

REPO = "hyunsk1995/tft-tracker"
KST = timezone(timedelta(hours=9))


def git_token() -> str | None:
    """git credential store에서 github.com 토큰을 조회한다."""
    proc = subprocess.run(
        ["git", "credential", "fill"],
        input="protocol=https\nhost=github.com\n\n",
        capture_output=True,
        text=True,
    )
    for line in proc.stdout.splitlines():
        if line.startswith("password="):
            return line.split("=", 1)[1].strip()
    return None


def dispatch(workflow: str, token: str) -> int:
    req = urllib.request.Request(
        f"https://api.github.com/repos/{REPO}/actions/workflows/{workflow}/dispatches",
        data=json.dumps({"ref": "main"}).encode(),
        headers={
            "Authorization": f"token {token}",
            "Accept": "application/vnd.github+json",
            "User-Agent": "tft-tracker-cron-trigger",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=30) as response:
        return response.status


def main() -> None:
    if sys.stdout.encoding and sys.stdout.encoding.lower() != "utf-8":
        sys.stdout.reconfigure(encoding="utf-8")
    token = git_token()
    if not token:
        print("github.com 자격증명을 찾을 수 없습니다 (git credential store 확인)")
        sys.exit(1)

    now = datetime.now(KST)
    status = dispatch("refresh.yml", token)
    print(f"{now:%Y-%m-%d %H:%M:%S KST} refresh.yml dispatch -> HTTP {status}")

    # 자정 시간대에는 Discord 데일리 알림 워크플로도 함께 트리거한다
    if now.hour == 0:
        status = dispatch("notify.yml", token)
        print(f"{now:%Y-%m-%d %H:%M:%S KST} notify.yml dispatch -> HTTP {status}")


if __name__ == "__main__":
    main()