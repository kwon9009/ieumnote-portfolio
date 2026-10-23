"""이음노트 API 진입점.

실행: backend 폴더에서  uvicorn app.main:app --reload
확인: http://127.0.0.1:8000/api/health  (서버 생존 확인)
      http://127.0.0.1:8000/docs    (FastAPI가 자동으로 만들어주는 API 문서)
"""
from fastapi import FastAPI
from .routers import alerts, assessments, auth, cases, dashboard, health, memos, notes, runs, students

app = FastAPI(title="이음노트 API", version="0.1.0")

# CORS 설정 없음 : 화면은 Vite 프록시(/api)를 거쳐 같은 출처로 요청하므로 필요 없음.

# 라우터 등록
app.include_router(health.router, prefix="/api")    # /api/health 로 접근 가능
app.include_router(auth.router, prefix="/api")      # /api/auth/login 로 접근 가능
app.include_router(students.router, prefix="/api")   # /api/students 로 접근 가능
app.include_router(cases.router, prefix="/api")      # /api/cases/{case_id} 로 접근 가능
app.include_router(notes.router, prefix="/api")      # /api/cases/{case_id}/notes 로 접근 가능
app.include_router(assessments.router, prefix="/api")  # /api/assessments (쓸 수 있는 검사 목록)
app.include_router(runs.router, prefix="/api")       # /api/runs (시작) · /form (문항) · /answers/{no} (저장) · /submit (제출) · /{run_id} (결과) · /students/{id}/runs (이력)
app.include_router(dashboard.router, prefix="/api")  # /api/dashboard (오늘 먼저 볼 것, P4 4-1)
app.include_router(memos.router, prefix="/api")      # /api/memos (대시보드 체크 목록)
app.include_router(alerts.router, prefix="/api")     # /api/alerts/{id}/ack (확인 처리) · /api/alerts/pending (새 알림 폴링, P4 4-2)
