# Project Theme — GitHub Actions 자동 실행 패키지

실시간 테마 수급 수집기를 GitHub 서버에서 평일 장중 자동으로 돌립니다.
PC가 꺼져 있어도 동작하고, AI 토큰은 쓰지 않습니다(순수 프로그램 실행).

- 실행 시간: 평일 08:50 시작 → 장중 약 50초 주기로 `realtime_theme_supply.html`,
  `postit_widget.html` 갱신·푸시 → 15:40 자동 종료
- 예약 실행은 몇 분 늦게 시작될 수 있습니다(GitHub 사정).

## 설치 순서

### 1. 파일 올리기

이 패키지의 파일들을 `theme_viewer` 저장소 **맨 위(루트)**에 올립니다.

```
main.py
leader_report.py
postit_widget.py
login.py          ← 비밀값 출력 제거 버전으로 교체 (중요)
requirements.txt
.gitignore
.github/workflows/theme-collector.yml
README.md
```

- 기존 `all_theme_map.json`이 저장소에 있으면 그대로 두세요(없으면 시작할 때 API로 만듭니다).
- **`config.py`와 `token.dat`는 올리지 마세요.** `.gitignore`가 막아 주지만, 이미 올라간 적이 있으면 저장소에서 지워야 합니다.

### 2. Secrets 등록 (직접 하셔야 합니다)

저장소 → **Settings → Secrets and variables → Actions → New repository secret** 에서 아래 5개를 등록합니다.
값은 채팅이나 파일에 적지 말고 이 화면에만 입력하세요.

| 이름 | 값 |
|---|---|
| `KIWOOM_APP_KEY` | 키움 앱키 |
| `KIWOOM_APP_SECRET` | 키움 앱 시크릿 |
| `HOST_URL` | 모의투자면 `https://mockapi.kiwoom.com`, 실전이면 `https://api.kiwoom.com` |
| `NAVER_CLIENT_ID` | 네이버 클라이언트 ID (뉴스용) |
| `NAVER_CLIENT_SECRET` | 네이버 클라이언트 시크릿 |

### 3. 수동 실행으로 테스트

저장소 → **Actions 탭 → "Theme Collector" → Run workflow** 버튼으로 한 번 돌려 봅니다.

- 장중이면 바로 갱신이 시작되고, 장외·휴일이면 마감 데이터 1회 반영 후 종료 시각까지 대기합니다.
  (테스트는 장중에 하는 게 확인이 빠릅니다. 장외 테스트 후에는 Actions에서 실행을 취소해도 됩니다.)
- 로그에 앱키·시크릿·토큰 값이 찍히지 않는지 확인하세요.
- 페이지(`realtime_theme_supply.html`)가 갱신되는지 확인하세요.

### 4. PC 로컬 실행 끄기

Actions가 정상 동작하는 것을 확인한 뒤에는 PC에서 `Theme_START.bat`로 수집기를 켜지 마세요.
같은 키로 두 곳에서 동시에 호출하면 429(호출 제한)에 걸립니다.
포스트잇 위젯 창만 보고 싶으면 수집기 없이 페이지 주소만 여시면 됩니다.

## 고친 오류

1. **git commit 오류 128 반복** — 워크플로에서 git 사용자 정보와 `safe.directory`를 설정했습니다.
   로컬 실행 시에도 이제 커밋 실패 원인이 로그에 그대로 보입니다(전에는 숨겨졌음).
2. **비밀값 로그 노출** — `login.py`를 교체해 토큰 발급 요청/응답 본문을 찍지 않습니다.
   성공/실패와 사유만 출력합니다. 예전 로그에 찍힌 키는 재발급을 권합니다.
3. **"The system cannot find the path specified"** — 배치파일의 고정 경로 문제였습니다.
   Actions에서는 경로를 현재 폴더 기준으로 잡아 해당 없습니다.
4. **장 초반 종목이 3~14개만 잡힘** — 거래대금 하한을 시간대별로 낮췄습니다.
   09:30 전 50억 → 10:00 전 100억 → 11:00 전 200억 → 이후 300억(기존값).
   환경변수 `THEME_MIN_VALUE_0930` 등으로 조정할 수 있습니다(단위: 백만원).

## 주의

- 예약 실행은 기본 브랜치(main)에 워크플로 파일이 있어야 동작합니다.
- 저장소에 60일 동안 아무 활동이 없으면 GitHub가 예약 실행을 끌 수 있습니다.
  그때는 Actions 탭에서 다시 켜면 됩니다. (이 수집기는 매일 커밋하므로 보통 해당 없습니다.)
- 공휴일에도 예약은 실행되지만, 마감 데이터 1회 반영 후 대기하다 종료합니다.
