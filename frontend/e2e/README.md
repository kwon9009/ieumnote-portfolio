# 화면 검사

브라우저를 사람처럼 눌러 보는 스크립트입니다. 테스트 라이브러리 없이 Node(22 이상)에 들어 있는 `fetch`와 `WebSocket`으로 Edge의 원격 디버깅 프로토콜(CDP)에 직접 붙습니다.
브라우저 창을 띄우지 않고 돌고, 기준에 못 미치면 `FAIL` 줄과 그때의 값을 찍고 종료 코드 1로 끝납니다.

## 무엇을 보나

| 스크립트 | 보는 것 |
|---|---|
| `scenario.mjs` | 상담사의 하루: 로그인, 위기 알림 확인, 케이스, 상담일지, 종이로 본 검사의 채점과 결과까지 클릭만으로 끝까지 갑니다 |
| `take.mjs` | 상담실 PC로 실시하는 검사: 안내, 문항, 건너뛰기, 검사 모드의 잠금과 이어서 하기, 상담사 비밀번호로 종료 |
| `remote.mjs` | 다른 기기와 학급으로 실시하는 검사: 상담사 창과 학생 창을 함께 띄워 6자리 코드부터 제출까지 |
| `sheet.mjs` | 종이 검사지: 인쇄된 표식과 동그라미의 자리를 재고, 표시한 그림을 사진처럼 비틀어 올려 바르게 읽히는지 봅니다 |
| `trouble.mjs` | 서버가 뜻밖의 모양으로 답해도 화면이 비지 않고 안내가 나오는지 |
| `inplace.mjs` | 일정 줄의 '상담일지 작성'이 화면을 옮기지 않고 그 자리의 창으로 열리는지 |
| `past.mjs`, `promote.mjs`, `years.mjs` | 졸업하거나 전출한 학생, 새 학년도 명단으로 잇기, 학년도별 학적 이력 |
| `seal.mjs` | 서류의 직인 그림: 등록, 자르기, 인쇄할 때의 크기와 자리 |
| `print.mjs` | 인쇄: 화면 대신 서류 양식이 찍히는지, 겹치거나 잘린 글이 없는지 |
| `icons.mjs` | 아이콘과 이름표, 알림 배지, 달력의 공휴일, 학생을 부르는 글의 순서 |
| `tiers.mjs` | 버튼의 세 단계 모양(채움, 테두리, 글자만). TypeScript 파서로 소스의 모든 버튼을 봅니다 |
| `wide.mjs` | 창 폭 1280px부터 3440px까지 열 가지에서 화면이 남는 곳 없이 차는지 |
| `audit.mjs` | 화면 46개(휴대폰 크기에서는 47개)를 돌며 가로 넘침, 제 상자 밖으로 나간 입력창과 버튼, 맞닿은 상자, 글자 대비 4.5:1, 어색하게 꺾인 글, 누르는 곳의 크기를 잽니다 |
| `trial.mjs` | 체험판: 비밀번호 없이 들어와 써 보는 길. 요청이 여러 서버로 흩어져도 적은 것이 남는지, 다른 방문자에게 보이지 않는지, 휴대폰처럼 다른 브라우저에서 코드로 연 검사가 상담사 화면까지 이어지는지, 학급 검사에 휴대폰 두 대가 함께 답해도 둘의 답이 모두 남는지 |
| `heavy.mjs` | 대량 데이터 넣기(상담일지 60건, 일정 189건, 긴 글 등). 넣은 뒤 `audit.mjs`와 `print.mjs`를 돌립니다 |
| `density.mjs` | 학생 600명일 때의 화면 높이, 응답 시간, 입력 지연을 잽니다 |
| `screens.mjs` | 모든 화면의 글을 받아 적고 그림을 남깁니다 |

## 실행

1. 서버 둘을 켭니다. 검사가 상담일지와 검사 결과를 남기므로 가상 데이터를 막 채운 DB에서 돌립니다.
   - `backend` 폴더: `alembic upgrade head`, `python -m app.seed`, `uvicorn app.main:app --port 8000`
   - `frontend` 폴더: `npm run dev`
2. `frontend` 폴더에서 돌립니다.

```
node e2e/scenario.mjs
node e2e/take.mjs
```

- `icons.mjs`, `print.mjs`, `scenario.mjs`는 확인하지 않은 위기 알림이 있어야 하므로 가상 데이터를 막 채웠을 때 이 순서로 먼저 돌립니다. 나머지는 여러 번 돌려도 됩니다.
- `audit.mjs`는 태블릿과 휴대폰 크기로도 돌립니다. PowerShell에서 태블릿은 `$env:WIDTH="820"; $env:HEIGHT="1180"; $env:TOUCH="1"; node e2e/audit.mjs`, 휴대폰은 `$env:WIDTH="390"; $env:HEIGHT="844"; $env:TOUCH="1"; node e2e/audit.mjs`
- `trial.mjs`는 체험판 화면과 서버가 따로 있어야 합니다. 서버를 셋 켜고 `BASES`에 세 주소를 적으면 요청을 번갈아 보냅니다. 켜는 법은 파일 첫머리에 적었습니다.

환경변수

| 이름 | 뜻 |
|---|---|
| `BASE` | 볼 주소. 기본은 `http://localhost:5173` |
| `EDGE` | `msedge.exe`의 경로 |
| `OUT`, `PROFILE` | 그림을 남길 폴더, 브라우저 프로필 폴더 |
| `DEMO_PASSWORD` | 가상 계정의 비밀번호 |
| `WIDTH`, `HEIGHT`, `TOUCH`, `MIN` | `audit.mjs`의 화면 크기, 손가락 환경, 누르는 곳의 최소 높이 |
| `AXE` | `audit.mjs`에서 접근성 규칙까지 보려면 axe-core의 `axe.min.js` 경로. 저장소에는 넣지 않았습니다(MPL-2.0, https://cdnjs.cloudflare.com/ajax/libs/axe-core/4.14.0/axe.min.js) |

## 대량 데이터 확인

자료가 많이 쌓이므로 따로 만든 DB에서만 합니다.

1. `backend` 폴더에서 `python -m app.seed --bulk 600` (전교생 규모)
2. 서버 둘을 켜고 `frontend` 폴더에서 `$env:HEAVY_OK="1"; node e2e/heavy.mjs`
3. `audit.mjs`를 PC, 태블릿, 휴대폰 크기로, 이어서 `print.mjs`를 돌립니다.
4. 끝나면 `python -m app.seed`로 되돌립니다.

`BASE`가 이 PC의 주소가 아니거나 `HEAVY_OK=1`이 없으면 넣지 않습니다.
