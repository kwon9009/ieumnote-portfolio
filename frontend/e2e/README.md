# 화면 시험 (헤드리스 Edge, CDP)

브라우저를 사람처럼 눌러 보는 스크립트. 라이브러리 없이 Edge의 원격 디버깅(CDP)만 쓴다 — Node 22+ 의 내장 `fetch` · `WebSocket`.
개발 중 작업 노트에 두고 쓰던 것을 P5에서 옮겼다(배포 전 점검 8).

| 스크립트 | 하는 일 |
|---|---|
| `scenario.mjs` | **1단계 완료 기준의 하루 시나리오**를 클릭만으로 끝까지: 로그인 → 홈 띠의 위기 알림 확인 → 케이스 → 상담일지 → 다른 학생 종이 PHQ-A 채점 → 결과 → 케이스 → 로그아웃. 단계마다 누른 횟수를 센다 |
| `screens.mjs` | 모든 화면(로그인 · 홈 · 학생 목록 · 케이스 · 학생 · 검사 시작 · 종이 입력 · 결과 · 학생 검사 화면)을 열어 **보이는 글을 받아 적고** 스크린숏을 남긴다 — 글 정리 · 용어 점검용 |
| `tiers.mjs` | **단추 3층 지킴이**(F4-3): 소스의 모든 `<button>`이 계층 클래스(채움 `.fill-button` · 테두리 `.line-button` · 글자만 `.link-button` · 칩 `.chip`)를 달았는지(TypeScript 파서로 className 낱말을 맞춰 본다 — 달력 칸 `.calendar-cell` · 학생 검사 화면 `.take-*`는 자기 클래스, 로그인 · 잠금 창의 제출 단추만 예외), `index.css`에 원소 선택자로 단추 모양을 주는 규칙이 없는지(`.login form button`만 예외), 화면 21가지 상태(칸을 하나씩 열며 — 칸이 안 열리면 실패)에서 계층 없는 단추 0 · 채움이 둘인 폼 0인지, **학생 검사 화면 · 로그인 · 잠금 창의 모양이 그대로인지**(계산 스타일을 `LABEL`로 JSON에 남기고 `COMPARE`로 앞의 JSON과 비교) |
| `icons.mjs` | **아이콘 · 알림 이름 지킴이**(F4-4): 소스의 `<svg>`는 `Icon.tsx`(위험도 게이지) · 추이 그래프 · 검사 모드 자물쇠에만, 일정 종류 이모지는 소스에 없고(`index.css`에서 CSS로 그린다), `Icon.tsx`의 그림(svg · 이모지 칸)은 모두 `aria-hidden`이고 `<title>` · 색 값이 없는지, 알림 단계 글자('위기 응답' · '확인 권장')가 `labels.ts`에만 있고 위험도 이름과 겹치지 않는지(TypeScript 파서 — 주석은 빼고), 화면에서 그림이 늘 글자와 같이 있는지 · 게이지 칸 수 = 위험도(종결 줄엔 없음) · 달력 칸 이름의 '지난 일정 N건' = 서버 일정으로 센 지난 일정(날짜엔 표시 없음) · 칸 줄마다 종류 이모지(이모지 칸은 글자 내용이 비고 아는 종류엔 그려진 이모지, 기타엔 빈자리) · 머리말 '알림' 단추(위기 응답이면 수 배지 점토색 · 이름에 수, 글자 뱃지 없음) · 결과 화면과 검사 이력의 단계 글자 · 추이 그래프의 위기 고리 |
| `density.mjs` | **화면 밀도 측정**(F4): 전교생 규모(`seed --bulk 600`)에서 화면 크기 셋(1280×900 · 1366×650 · 1920×960)마다 홈 · 학생 목록의 페이지 높이 · 첫 화면에 다 보이는 줄 · 줄 높이 · '오늘' · 메모 칸 위치 · 응답 시간과 크기 · 입력 지연을 JSON 한 줄씩 — 화면 손질 전후 비교용(아래 '밀도 측정') |

## 실행

1. 서버 둘을 켠다 — 시연 데이터(seed)가 든 DB로. **개발 DB에 돌리면 시나리오가 상담일지 · 검사 실시를 남긴다**(가상 데이터이므로 지장은 없지만, 깨끗이 두려면 따로 만든 DB에 `alembic upgrade head` + `python -m app.seed`).
   - `backend`: `uvicorn app.main:app --port 8000`
   - `frontend`: `npm run dev` (5173, `/api`는 8000으로 프록시)
2. `frontend` 폴더에서:

```
mkdir e2e\out
node e2e\scenario.mjs
node e2e\screens.mjs
```

환경변수: `BASE`(기본 http://localhost:5173) · `EDGE`(msedge.exe 경로) · `OUT`(스크린숏 폴더, 기본 e2e/out) · `PROFILE`(브라우저 프로필 폴더, 기본 e2e/profiles/default — 다시 돌릴 땐 지우고. 실행한 폴더 기준 절대 경로로 바꿔 넘긴다 — Edge는 상대 경로 프로필로는 뜨자마자 꺼진다) · `DEMO_PASSWORD`(seed 계정 비밀번호, 기본 maum1234!).
시나리오는 **seed 직후 1회**를 기준으로 쓴다(띠의 미확인 위기 알림을 확인하는 단계가 있다) — 다시 돌리려면 `python -m app.seed`부터. 실패하면 오류를 찍고 종료 코드 1.
`icons.mjs`도 seed 직후에(미확인 위기 응답이 있어야 머리말 단추의 점토색 수 배지를 본다) — 시나리오보다 먼저 돌린다.

## 밀도 측정 (density.mjs)

**빌드본에서만 잰다** — 개발 서버(`npm run dev`)는 StrictMode라 요청 · 그리기가 두 번 돌고 압축 전 코드라 숫자가 흔들린다(스크립트가 개발 서버를 알아보면 멈춘다). 손질 전과 뒤를 **그날 seed한 같은 수의 DB**로 잰다 — seed의 일정 · 검사 날짜는 그날 기준이라, 지난날 채운 DB는 홈의 지난 일정 · '오늘' · '내일 N건'이 달라져 위치가 밀린다.

1. 측정용 DB를 따로 만들어 서버를 켠다(개발 DB `ieumnote.db`는 그대로). 8000에 개발용 서버가 떠 있으면 먼저 끈다 — 안 끄면 이 서버가 뜨지 못하고 측정은 개발 DB를 잰다(스크립트는 담당 학생이 100명보다 적으면 멈춘다). `backend` 폴더, PowerShell 한 창에서:

```
$env:DATABASE_URL="sqlite:///./bulk.db"
.venv\Scripts\python.exe -m alembic upgrade head
.venv\Scripts\python.exe -m app.seed --bulk 600
.venv\Scripts\python.exe -m uvicorn app.main:app --port 8000
```

   `--bulk`는 `APP_ENV=dev`(개발 PC)에서만 돈다. 같은 수면 같은 학생이 들어간다(데모 학생은 그대로, 빈 자리에만). `bulk.db`는 `*.db`라 커밋되지 않는다.
2. `frontend` 폴더에서 `npm run build` → `npx vite preview` (4173 — `/api`는 개발 서버와 같은 8000으로 간다: `preview.proxy`의 기본값이 `server.proxy`)
3. 다른 창, `frontend` 폴더에서: `$env:LABEL="before"; node e2e\density.mjs` (손질 뒤에는 그날 1번 seed · 2번 빌드부터 다시 하고 `after`)

결과는 크기 × 화면마다 JSON 한 줄과, 마지막에 F4 목표(손질 뒤 기준)에 닿았는지 ○ · ×(종료 코드와 무관). 칸의 뜻:
`pages` 홈 담당 학생 표의 쪽 수(10쪽보다 적으면 측정용 DB가 아니라며 멈춘다) · `page` 페이지 전체 높이 · `rows` 표 줄 수 · `inView` 첫 화면(학생 상자가 생기면 그 안)에 다 보이는 줄 · `rowH` 줄 높이 ·
`todayTop` · `aheadTop` · `memoTop` · `alertsTop` 페이지 맨 위에서 '오늘' · '내일 N건' · 메모 칸 · 알림 내역까지(px, 없으면 -1) · `bandBottom` · `bandLines` 표 위 관심군 수 줄의 아래 끝(px, 없으면 -1)과 줄 수(F4-3) ·
`others` 학생 목록 표 아래 명단 줄(F4-2-b부터 찾을 때만 — 기본 화면은 0) · `apiMs` · `apiKB` 화면 응답의 시간과 크기(학생 목록은 담당 표 응답, `rosterMs` · `rosterKB`는 전교생 명단 응답, `countsMs`는 '담당 없음' 칩의 수 응답) ·
`noteTypingMs`(홈 '일정 추가'의 메모 칸) · `searchMs`(학생 찾기 칸) 값을 하나 넣고 다시 그려지기까지(ms, 10번 평균을 세 번 재서 가운데 값 — 시간 값은 실행마다 흔들린다).
