"""PC cron에서 GitHub Actions 새로고침 워크플로를 트리거한다.

GitHub 스케줄러가 이 저장소에서 발화하지 않아 cron + workflow_dispatch로 대체한다.
토큰은 git push에 쓰는 것과 동일한 github.com 자격증명(git credential store)을
재사용하므로 별도 파일로 저장하지 않는다.

페이지 디자인만 바꿔서 값 변화가 없어도 바로 다시 발행하려면:
  python3 trigger_refresh.py --force

cron 예시:
  17 * * * * cd /home/hk416an/dev/tft-tracker && /usr/bin/python3 trigger_refresh.py >> /home/hk416an/tft-trigger-refresh.log 2>&1
  2 0 * * * cd /home/hk416an/dev/tft-tracker && /usr/bin/python3 trigger_refresh.py notify.yml >> /home/hk416an/tft-trigger-refresh.log 2>&1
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


def dispatch(workflow: str, token: str, force: bool = False) -> int:
    body: dict = {"ref": "main"}
    if force:
        body["inputs"] = {"force": "true"}   # 변화가 없어도 페이지를 다시 발행
    req = urllib.request.Request(
        f"https://api.github.com/repos/{REPO}/actions/workflows/{workflow}/dispatches",
        data=json.dumps(body).encode(),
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

    args = [a for a in sys.argv[1:] if a != "--force"]
    force = "--force" in sys.argv[1:]
    workflow = args[0] if args else "refresh.yml"
    now = datetime.now(KST)
    status = dispatch(workflow, token, force)
    print(f"{now:%Y-%m-%d %H:%M:%S KST} {workflow} dispatch -> HTTP {status}")


if __name__ == "__main__":
    main()