# 종목 조회 앱 (액티브)

매일 리포트(`main.py`)는 정해진 시각에 결과를 받아 보는 **패시브**용입니다. 이 앱은 종목을 검색해 누르거나 앱을 열 때마다
그 종목의 리포트를 새로 만들어 보여 주는 **액티브**용입니다. 서버나 PC를 켜 둘 필요가 없습니다.

- **검색:** 티커나 영문 회사명으로 찾아 누르면 바로 분석합니다(`BE, NVDA`처럼 여러 개를 넣으면 함께 분석).
- **♥ 즐겨찾기:** 처음에는 매일 리포트의 관심 종목(`watchlist.json`)이 들어 있습니다. 검색 결과의 ♡로 추가, 즐겨찾기의 ♥로 해제(최대 10개).
- **앱을 열면 즐겨찾기를 바로 분석:** 즐겨찾기 결과가 5분이 안 됐으면 다시 분석하지 않고 그대로 보여 줍니다.

## 설치 (안드로이드·윈도우)

| 방법 | 안드로이드 | 윈도우 | 회사명 검색 |
|---|---|---|---|
| 웹 앱 설치(PWA) | Chrome으로 `https://doyeon88.github.io/daily-stock-report/lookup/` 열기 → 메뉴 → **앱 설치**(홈 화면에 추가) | Edge·Chrome으로 같은 주소 열기 → 주소창의 **앱 설치** 아이콘 | 안 됨(종목코드로 검색) |
| 설치 파일 | [Releases의 `lookup-app`](https://github.com/Doyeon88/daily-stock-report/releases/tag/lookup-app)에서 폰으로 `stock-lookup.apk`를 받아 설치(출처를 알 수 없는 앱 설치 허용 필요) | 같은 곳에서 `stock-lookup-setup.exe`(설치) 또는 `stock-lookup-portable.exe`(설치 없이 실행) | 됨 |

웹 앱은 브라우저 보안(CORS) 때문에 Yahoo 회사명 검색을 쓸 수 없어 종목코드로 찾습니다. 나머지 기능은 같습니다.
설치 파일은 `lookup_app/`의 안드로이드(Capacitor)·윈도우(Electron) 프로젝트를 GitHub Actions가 빌드해 만듭니다(아래 '설치 파일 만들기').

## 매일 리포트와의 관계

용도가 달라 서로 섞이지 않게 나눴습니다. 이 앱은 매일 리포트의 파일을 하나도 고치지 않습니다.

| | 매일 리포트 | 종목 조회 앱 |
|---|---|---|
| 실행 | `main.py`, `daily_report.yml`(스케줄) | `stock_lookup/`(`python -m stock_lookup`), `stock_lookup.yml`(앱이 요청할 때) |
| 종목 | `watchlist.json` | 검색한 종목·즐겨찾기(최대 10개, 처음엔 `watchlist.json` 종목) |
| 결과 저장 | `report-data` 브랜치 `reports/` | `lookup-data` 브랜치 `results/`(처음 저장할 때 자동으로 만듦) |
| 화면 | 알림 → `docs/report.html` | `docs/lookup/`(웹·안드로이드·윈도우 앱 공통) → 결과는 `docs/report.html`로 표시 |
| 알림·포트폴리오 | 보냄·넣음 | 안 보냄·안 넣음 |

가져다 쓰기만 하는 것: 수집기(`scrapers/`), 처리기(`processors/`), 리포트 화면(`docs/report.html`), `config.py`의 설정값.
`watchlist.json`에 있는 종목은 거기 적힌 회사명·경쟁사·이벤트·체크리스트를 쓰고, 없는 종목은 Yahoo 회사명으로 뉴스를 찾고 경쟁사는 비워 둡니다.

## 처음 설정

1. `.github/workflows/stock_lookup.yml`과 `docs/lookup/`이 `main`에 올라가 있어야 합니다(Pages 배포 후 열림).
2. [Fine-grained 토큰](https://github.com/settings/personal-access-tokens/new)을 만듭니다.
   - Repository access: **Only select repositories** → `daily-stock-report`
   - Permissions: **Actions: Read and write**, **Contents: Read-only**
   - 만료 기간을 두세요. 토큰은 그 기기(localStorage)에만 저장되고 GitHub API로만 보냅니다. 공용 기기에서는 쓰지 마세요.
   - 웹(github.io)에서는 같은 주소 `doyeon88.github.io`의 다른 Pages 페이지도 읽을 수 있는 곳에 저장됩니다. 그래서 위처럼 이 저장소만 고르고 권한을 최소로 둔 토큰을 쓰세요. 안드로이드·윈도우 앱은 앱 안에만 저장합니다.
3. 앱의 **설정**에 토큰을 넣고 저장하면 즐겨찾기 분석이 바로 시작됩니다. 토큰은 웹·안드로이드·윈도우 앱마다 따로 넣습니다.

## 동작

- 분석: 앱이 GitHub API로 `Stock Lookup` 워크플로를 실행하고, 진행 단계를 보여 주다가 끝나면 결과를 아래에 띄웁니다(보통 2~4분).
- 앱을 열면 마지막 결과를 먼저 보여 주고 즐겨찾기를 새로 분석합니다. 즐겨찾기 결과가 5분이 안 됐으면 그대로 두고,
  진행 중인 실행이 있으면 이어서 확인합니다. 웹 주소에 `?t=BE,NVDA`를 붙이면 그 종목이 검색창에 채워지고, 결과를 눌러야 분석합니다
  (링크만 열어서는 분석이 시작되지 않고, 이때는 즐겨찾기 자동 분석도 하지 않습니다).
- 검색창에 종목코드를 정확히 넣고 Enter(또는 **분석**)를 누르면 그 종목코드가 분석됩니다. 없는 종목코드면 "실행 실패"로 끝납니다.
- 즐겨찾기 칩의 종목코드를 누르면 그 종목만, **즐겨찾기 분석**을 누르면 즐겨찾기 전체를 다시 분석합니다.
- AI 요약·의견은 GitHub Models(Actions 자동 토큰)를 씁니다. `ANTHROPIC_API_KEY`는 넘기지 않습니다.
  무료 한도를 매일 리포트와 같이 쓰므로 너무 자주 새로고침하면 AI 대신 기사 발췌문이 나올 수 있습니다.
- 결과 파일은 공개 저장소(`lookup-data` 브랜치)에 남습니다.
- Actions 탭의 `Stock Lookup` → Run workflow로 직접 실행해도 됩니다(요청 ID는 영문·숫자·`-` 8~64자).

## 파일

| 경로 | 역할 |
|---|---|
| `stock_lookup/__main__.py` | 실행: 입력 검사 → 종목 설정 → 리포트 생성 → 저장. 실패하면 종료 코드 1 |
| `stock_lookup/tickers.py` | 종목 입력 검사, Yahoo 회사명 조회, 수집기용 종목 설정 |
| `stock_lookup/builder.py` | 수집기·처리기를 불러 리포트를 만듦(알림 없음) |
| `stock_lookup/publisher.py` | `lookup-data` 브랜치에 결과 커밋 |
| `stock_lookup/tests/` | 테스트 (`pytest stock_lookup`) |
| `docs/lookup/` | 앱 화면(`index.html`, `app.js`), 웹 앱 설치 정보(`manifest.webmanifest`), 아이콘 |
| `lookup_app/build_web.py` | 설치 파일에 넣을 화면 파일(`docs/lookup/`, `docs/report.*`)을 `www/`로 모음 |
| `lookup_app/mobile/` | 안드로이드 앱(Capacitor). 네이티브 HTTP(`CapacitorHttp`)로 회사명 검색 |
| `lookup_app/desktop/` | 윈도우 앱(Electron). `main.js`가 회사명 검색을 대신 요청, 외부 링크는 기본 브라우저로 |
| `lookup_app/make_icons.py` | 앱 아이콘(`docs/lookup/icon-*.png`)을 다시 그림 |
| `.github/workflows/lookup_app.yml` | 안드로이드 APK·윈도우 설치 파일 빌드 → Artifacts와 Releases(`lookup-app`) |
| `.github/workflows/stock_lookup.yml` | 앱이 실행하는 워크플로 |

## 설치 파일 만들기

`.github/workflows/lookup_app.yml`이 만듭니다.

- **언제:** 앱 파일(`docs/lookup/`, `docs/report.*`, `lookup_app/`, 이 워크플로)이 바뀐 채로 `main`에 푸시될 때, 또는 Actions 탭 → `Stock Lookup App` → **Run workflow**.
- **어디에:** 각 실행의 **Artifacts**(`android`, `windows`, GitHub 로그인 필요)와 **Releases의 `lookup-app`**(최신 빌드로 교체, 폰에서 바로 받기 편함).
- 안드로이드 APK는 디버그 키로 서명되고, 업데이트가 거절되지 않도록 같은 키를 캐시로 이어 씁니다. 7일 넘게 빌드가 없으면 캐시가 지워져 키가 바뀌므로, 그때는 앱을 지우고 새로 설치하세요.

직접 만들려면:

**안드로이드 APK** (Node 24 이상, JDK 21, Android SDK 필요. Android Studio를 설치하면 함께 설치됨)

```bash
python lookup_app/build_web.py lookup_app/mobile/www
cd lookup_app/mobile
npm install
npx cap add android
npx cap sync android
cd android && ./gradlew assembleDebug     # -> app/build/outputs/apk/debug/app-debug.apk
```

**윈도우 설치 파일** (Node 24 이상)

```bash
python lookup_app/build_web.py lookup_app/desktop/www
cd lookup_app/desktop
npm install
npm start          # 설치 없이 바로 실행해 보기
npm run dist       # -> dist/stock-lookup-setup.exe, dist/stock-lookup-portable.exe
```

- 화면(`docs/lookup/`)을 고친 뒤에는 `build_web.py`부터 다시 실행해야 앱에 반영됩니다.
- 코드 서명이 없어 윈도우는 처음 실행할 때 SmartScreen 경고가 뜹니다(추가 정보 → 실행).
- 디버그 APK는 만든 PC의 디버그 키로 서명됩니다. 다른 PC에서 만든 APK로 업데이트하려면 앱을 지우고 새로 설치해야 합니다.
