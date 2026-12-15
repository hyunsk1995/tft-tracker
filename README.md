# TFT 4대4 트래커

친구 8명이 두 팀으로 나뉘어 TFT 솔로 랭크 목표 달성을 겨루는 대회를 추적합니다.
매시간 랭크를 조회해 웹페이지를 갱신하고, 눈에 띄는 변화는 Discord로 알립니다.

- 웹페이지: https://hyunsk1995.github.io/tft-tracker/
- 데이터 출처: Riot Games API (키가 만료된 동안은 lolchess.gg, 그것도 안 되면 마지막 확인 값)

## 동작 방식

| 언제 | 무엇을 | 워크플로 |
|---|---|---|
| 매시 17분 | 랭크·전적 조회 → 페이지 생성 → 커밋·푸시 → 실시간 알림 | `refresh.yml` → `main.py` |
| 매일 00:00 KST | 데일리 리포트를 Discord로 전송 | `notify.yml` → `discord_notify.py` |
| Python 파일 변경 시 | 테스트 실행 | `test.yml` |

아무도 게임을 하지 않아 값이 그대로면 기록과 커밋을 건너뜁니다. 그래도 6시간에 한 번은 갱신합니다.
페이지 디자인만 바꿨을 때처럼 바로 다시 발행하려면 `python3 trigger_refresh.py --force`를 실행하거나,
Actions 탭에서 "Refresh TFT data"를 수동 실행하며 force를 켭니다.

GitHub의 스케줄 실행이 이 저장소에서 잘 발화하지 않아, PC의 cron에서 `trigger_refresh.py`로
워크플로를 직접 실행시키고 있습니다. 사용법은 그 파일 맨 위 주석에 있습니다.

## Discord 알림

- 🔄 팀 역전 (남은 LP 합이 더 적은 팀이 바뀜)
- 🏆 목표 달성, 📈 승급 / 📉 강등, 🎯 랭크 진입
- 🚀 / 😭 한 시간 새 ±100 LP 이상 변동
- 🔥 2연속 이상 1등, 🧊 4연속 이상 하위권(5위 이하)
- ✏️ 닉네임 변경 감지
- 🔑 Riot API 키 만료 / ✅ 복구 (상태가 바뀔 때 한 번씩만)

## 설정

### 시크릿 (Settings → Secrets and variables → Actions)

| 이름 | 용도 |
|---|---|
| `RIOT_API_KEY` | Riot API 키 |
| `DISCORD_WEBHOOK_URL` | 알림을 보낼 Discord 웹훅 주소 |

### Riot API 키 갱신

개발용 키는 24시간마다 만료됩니다. 만료되면 Discord로 알림이 오고 페이지 위에 빨간 경고가 뜹니다.
그동안 최근 10판과 시즌 통계는 멈추고, 랭크와 판수는 lolchess.gg에서 가져옵니다.
lolchess.gg가 자동 접근을 막고 있으면(403) 마지막으로 확인한 값을 `⏸ 기준 시각`과 함께 그대로 보여 줍니다.
[개발자 포털](https://developer.riotgames.com)에서 새 키를 발급받아 시크릿을 바꿔 주세요.

```bash
gh secret set RIOT_API_KEY --repo hyunsk1995/tft-tracker
```

Personal API Key가 승인되면 만료 없이 쓸 수 있습니다. 키의 종류가 바뀌면 Riot이 주는 PUUID도
달라지는데, 다음 실행에서 자동으로 다시 조회하고 경기 기록을 새로 훑습니다 (몇 시간 걸릴 수 있습니다).

### 플레이어·목표 바꾸기

`config.py`의 `PLAYERS`를 고칩니다.

```python
{"name": "홍길동", "riot_id": "닉네임#KR1", "team": "A팀", "goal": "E4 0"},
```

목표 표기는 `티어약자+디비전 LP` 형식입니다: `P4 0`, `E4 50`, `D4 0`, `M 0`, `M 200`.
닉네임이 바뀌면 자동으로 따라가며 Discord로 알려 주지만, `riot_id`도 새 이름으로 고쳐 두는 게 좋습니다.

### 달성 시각 고치기

목표 달성 시각은 처음 확인된 갱신 시각으로 자동 기록됩니다 (`tft_achievements.json`).
갱신이 한 시간 간격이라 순서가 실제와 다르면 `leaderboard.json`에 직접 적어 주세요. 이 값이 우선합니다.

```json
{"홍길동": "2026-12-15 21:40"}
```

## 로컬에서 실행

Python 3.12 이상이면 되고, 설치할 패키지는 없습니다.

```bash
python -m unittest discover -s tests -t .
```

```bash
RIOT_API_KEY=RGAPI-... python main.py
```

`main.py`는 결과를 커밋하고 푸시까지 합니다. `DISCORD_WEBHOOK_URL`이 없으면 알림은 화면에만 출력됩니다.

## 파일 구성

| 파일 | 역할 |
|---|---|
| `main.py` | 전체 흐름 |
| `config.py` | 플레이어, 목표, 각종 기준값 |
| `riot_api.py` | Riot API 조회와 캐시 (`puuid_cache.json`, `match_cache.json`) |
| `scraper.py`, `parser.py` | lolchess.gg 대체 조회 |
| `tiers.py` | 티어 ↔ 누적점수 환산, 표시용 문자열 |
| `history.py` | 시간별 기록 (`tft_history.json`)과 오래된 기록 솎아내기 |
| `events.py`, `key_status.py` | 실시간 알림 판단 |
| `achievements.py` | 달성 시각 기록 |
| `report.py`, `publish.py` | 웹페이지 생성, 커밋·푸시 |
| `discord_notify.py` | 데일리 리포트 |
