# 화면 시험 (헤드리스 Edge, CDP)

브라우저를 사람처럼 눌러 보는 스크립트. 라이브러리 없이 Edge의 원격 디버깅(CDP)만 쓴다 — Node 22+ 의 내장 `fetch` · `WebSocket`.
개발 중 작업 노트에 두고 쓰던 것을 P5에서 옮겼다(배포 전 점검 8).

| 스크립트 | 하는 일 |
|---|---|
| `scenario.mjs` | **1단계 완료 기준의 하루 시나리오**를 클릭만으로 끝까지: 로그인 → 홈 띠의 위기 알림 확인 → 케이스 → 상담일지 → 다른 학생 종이 PHQ-A 채점 → 결과 → 케이스 → 로그아웃. 단계마다 누른 횟수를 센다 |
| `screens.mjs` | 모든 화면(로그인 · 홈 · 학생 목록 · 케이스 · 학생 · 검사 시작 · 종이 입력 · 결과 · 학생 검사 화면)을 열어 **보이는 글을 받아 적고** 스크린숏을 남긴다 — 글 정리 · 용어 점검용 |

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

환경변수: `BASE`(기본 http://localhost:5173) · `EDGE`(msedge.exe 경로) · `OUT`(스크린숏 폴더, 기본 e2e/out) · `PROFILE`(브라우저 프로필 폴더, 기본 e2e/profiles/default — 다시 돌릴 땐 지우고) · `DEMO_PASSWORD`(seed 계정 비밀번호, 기본 maum1234!).
시나리오는 **seed 직후 1회**를 기준으로 쓴다(띠의 미확인 위기 알림을 확인하는 단계가 있다) — 다시 돌리려면 `python -m app.seed`부터. 실패하면 오류를 찍고 종료 코드 1.
