# 화면 검사

브라우저를 실제로 눌러 보며 화면을 확인하는 스크립트입니다.
테스트 라이브러리 없이 Node에 내장된 `fetch`와 `WebSocket`으로 Edge의 원격 디버깅 프로토콜(CDP)에 붙습니다.
브라우저를 띄우고 다루는 코드는 [`browser.mjs`](browser.mjs)에 모여 있습니다.

기준에 못 미치면 `FAIL`과 그때의 값을 출력하고 종료 코드 1로 끝납니다.

| 스크립트                               | 확인하는 것                                                                      |
| -------------------------------------- | -------------------------------------------------------------------------------- |
| `scenario.mjs`                         | 상담사의 하루. 로그인부터 위기 알림, 상담일지, 종이 검사 채점까지 클릭만으로     |
| `take.mjs`                             | 상담실 PC로 하는 검사. 건너뛰기, 이어서 하기, 비밀번호로 종료                    |
| `remote.mjs`                           | 다른 기기로 하는 검사와 학급 검사. 상담사 창과 학생 창을 함께 띄웁니다           |
| `sheet.mjs`                            | 종이 검사지의 인쇄 위치와 사진 판독                                              |
| `trouble.mjs`                          | 서버 응답이 잘못돼도 화면이 비지 않는지                                          |
| `inplace.mjs`                          | 일정에서 바로 쓰는 상담일지                                                      |
| `past.mjs`, `promote.mjs`, `years.mjs` | 졸업과 전출, 새 학년도 명단, 학적 이력                                           |
| `seal.mjs`                             | 서류에 찍히는 직인의 크기와 위치                                                 |
| `print.mjs`                            | 인쇄하면 서류 양식이 나오는지                                                    |
| `icons.mjs`, `tiers.mjs`               | 아이콘과 이름표, 버튼 모양의 규칙                                                |
| `wide.mjs`                             | 창 폭 1280px부터 3440px까지의 배치                                               |
| `audit.mjs`                            | 화면 40여 개의 가로 넘침, 글자 대비, 줄바꿈, 누르는 영역의 크기                  |
| `trial.mjs`                            | 체험판. 요청이 여러 서버로 흩어지거나 휴대폰 여러 대가 함께 답해도 기록이 남는지 |

`heavy.mjs`는 검사가 아니라 데이터를 많이 넣는 스크립트입니다.

## 실행

검사가 기록을 남기므로 가상 데이터를 막 채운 DB에서 돌립니다.

```bash
# backend
alembic upgrade head
python -m app.seed
uvicorn app.main:app --port 8000

# frontend
npm run dev
node e2e/scenario.mjs
```

- `icons.mjs`, `print.mjs`, `scenario.mjs`는 확인하지 않은 위기 알림이 있어야 해서 이 순서로 먼저 돌립니다.
- `trial.mjs`는 체험판 빌드(`npm run build:trial`)와 `vercel_app:app`으로 띄운 서버가 필요합니다. 서버를 세 대 띄우고 `BASES`에 주소를 쉼표로 적으면 요청을 번갈아 보냅니다.

| 환경 변수                  | 뜻                                                               |
| -------------------------- | ---------------------------------------------------------------- |
| `BASE`                     | 검사할 주소. 기본값 `http://localhost:5173`                      |
| `EDGE`                     | `msedge.exe`의 경로                                              |
| `OUT`                      | 스크린샷을 저장할 폴더. 기본값 `e2e/out`                         |
| `DEMO_PASSWORD`            | seed 계정의 비밀번호                                             |
| `WIDTH`, `HEIGHT`, `TOUCH` | `audit.mjs`의 화면 크기와 터치 여부. 휴대폰은 `390`, `844`, `1`  |
| `AXE`                      | `audit.mjs`에서 접근성 규칙도 볼 때 axe-core의 `axe.min.js` 경로 |

## 데이터가 많을 때

데이터가 많이 쌓이므로 따로 만든 DB에서만 돌립니다. `HEAVY_OK=1`이 없거나 `BASE`가 이 PC의 주소가 아니면 넣지 않습니다.

```bash
python -m app.seed --bulk 600           # backend
HEAVY_OK=1 node e2e/heavy.mjs           # frontend
node e2e/audit.mjs
```
