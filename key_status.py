"""Riot API 키 만료 상태를 실행 사이에 기억하고, 상태가 바뀔 때만 알림 문장을 만든다.

개발용 키는 24시간마다 만료된다. 만료된 동안 매시간 같은 알림이 반복되지 않도록
'만료를 이미 알렸는지'를 api_status.json에 저장한다(다른 데이터 파일과 함께 커밋된다).
"""

import json
from datetime import datetime

from config import API_STATUS_FILE

EXPIRED_MESSAGE = (
    "🔑 **Riot API 키가 만료됐어요.** 새 키를 발급해 `RIOT_API_KEY` 시크릿을 갱신해 주세요.\n"
    "그때까지 최근 10판과 시즌 통계는 멈추고, 랭크는 lolchess.gg에서 가져옵니다. "
    "lolchess.gg도 막혀 있으면 마지막으로 확인한 값을 그대로 보여 줍니다."
)
RECOVERED_MESSAGE = "✅ **Riot API 키가 다시 동작합니다.** 갱신을 재개합니다."


def load_status() -> dict:
    if API_STATUS_FILE.exists():
        try:
            data = json.loads(API_STATUS_FILE.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                return data
        except Exception:
            pass
    return {}


def save_status(status: dict) -> None:
    API_STATUS_FILE.write_text(
        json.dumps(status, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )


def expired_since() -> str | None:
    """키가 만료된 상태면 만료를 처음 확인한 시각(ISO), 아니면 None."""
    return load_status().get("key_expired_since") or None


def check_key_status(key_invalid: bool, key_worked: bool, send) -> str | None:
    """이번 실행 결과로 상태를 갱신하고, 상태가 바뀌었으면 알림을 보낸다.

    send(message) -> bool 은 알림 전송 함수. 전송에 실패하면 상태를 바꾸지 않아
    다음 실행에서 다시 시도한다. 보낸 메시지를 돌려주고, 보낼 게 없으면 None.
    """
    status = load_status()
    was_expired = bool(status.get("key_expired_since"))

    if key_invalid and not was_expired:
        if not send(EXPIRED_MESSAGE):
            return None
        save_status({"key_expired_since": datetime.now().isoformat(timespec="seconds")})
        return EXPIRED_MESSAGE

    # 성공 응답을 실제로 받았을 때만 복구로 본다 (키가 아예 없는 실행은 제외)
    if was_expired and key_worked and not key_invalid:
        if not send(RECOVERED_MESSAGE):
            return None
        save_status({"key_expired_since": None})
        return RECOVERED_MESSAGE
    return None
