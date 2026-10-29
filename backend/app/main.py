"""이음노트 API 진입점.

실행: backend 폴더에서  uvicorn app.main:app --reload
확인: http://127.0.0.1:8000/api/health  (서버 생존 확인)
      http://127.0.0.1:8000/docs    (FastAPI가 자동으로 만들어주는 API 문서)
"""
import asyncio
import logging
import mimetypes
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import ResponseValidationError
from fastapi.responses import FileResponse, JSONResponse

from .check_encryption import startup_check
from .core import backups
from .core.config import DOCS_ENABLED, FRONTEND_DIST
from .core.crypto import DecryptError
from .database import engine
from .routers import alerts, assessments, auth, backup, cases, dashboard, health, memos, notes, runs, schedule, students
from .core.request_context import ClientIPMiddleware

log = logging.getLogger("uvicorn.error")  # uvicorn이 터미널(시연 서버는 journald)에 찍는 기록


@asynccontextmanager
async def lifespan(_app: FastAPI):
    """서버가 켜질 때 한 번 (F5-1b): DB가 칸 암호화 이행을 마쳤는지 · DATA_KEY가 이 DB의 키인지 본다 — 아니면 화면을 열기 전에 서버가 서지 않는다
    (일지를 다 쓰고 저장할 때가 아니라). 문장대로 하면 고쳐진다(check_encryption.startup_check). 테스트(TestClient를 with 없이)에선 돌지 않는다.
    그다음 날마다 백업(F5-2a)을 뒤에서 건다 — 서버 시작은 백업을 기다리지 않고, 시작 검사에서 멈춘 DB는 백업하지 않는다."""
    with engine.connect() as connection:
        startup_check(connection)
        db_file = backups.database_file(connection)
    daily = None
    if db_file is not None:
        backups.mark_pending(db_file)
        daily = asyncio.create_task(backups.daily(db_file))   # 참조를 붙들어 둔다 — 버린 작업은 중간에 사라질 수 있다
    try:
        yield
    finally:
        if daily is not None:
            daily.cancel()


# API 문서(/docs · /openapi.json)는 개발 PC(APP_ENV=dev)에서만 — 시연 · 설치형에선 주소 구조를 내보내지 않는다 (P5 점검 2)
app = FastAPI(title="이음노트 API", version="0.1.0", lifespan=lifespan,
              docs_url="/docs" if DOCS_ENABLED else None, redoc_url=None, openapi_url="/openapi.json" if DOCS_ENABLED else None)

app.add_middleware(ClientIPMiddleware)  # 요청마다 접속지(IP)를 기억 — 모든 접속기록(AuditLog)에 붙는다 (P5-4)

# CORS 설정 없음 : 화면은 Vite 프록시(/api)를 거쳐 같은 출처로 요청하므로 필요 없음.


def unreadable_response(request: Request, what) -> JSONResponse:
    """저장된 값 하나를 풀 수 없을 때(손상 · 다른 키로 쓴 값, F5-1b) — 화면엔 할 일 한 줄('(500)' 대신), 서버 기록엔 어느 칸 · 어느 주소인지(값은 없음)."""
    log.error("기록을 열 수 없음 — %s %s: %s (진단: python -m app.check_encryption)", request.method, request.url.path, what)
    return JSONResponse(status_code=500, content={"detail": "저장된 기록 일부를 열 수 없습니다. 이음노트 담당자에게 알려 주세요."})


@app.exception_handler(DecryptError)
async def unreadable_record(request: Request, exc: DecryptError):
    return unreadable_response(request, exc)


@app.exception_handler(ResponseValidationError)
async def unreadable_while_answering(request: Request, exc: ResponseValidationError):
    """응답을 만들며 관계(예: 케이스의 일지)를 늦게 읽다가 못 푼 값은 FastAPI가 '응답 검증 오류'로 감싼다 — 그 안의 복호화 실패도 같은 한 줄로."""
    causes = [str(error.get("ctx", {}).get("error", "")) for error in exc.errors()]
    unreadable = [cause for cause in causes if cause.startswith("DecryptError")]
    if not unreadable:
        raise exc  # 다른 응답 오류는 그대로 — 서버 오류(500)와 traceback
    return unreadable_response(request, unreadable[0])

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
app.include_router(alerts.router, prefix="/api")     # /api/alerts/{id}/ack (확인 처리) · /api/alerts/pending (새 알림 폴링, P4 4-2) · /api/alerts (머리말 알림 창, F2)
app.include_router(schedule.router, prefix="/api")   # /api/schedule (잡기 · 완료 · 취소) · /api/students/{id}/schedule (다음 일정, 4-6)
app.include_router(backup.router, prefix="/api")     # /api/backup (백업 상태 · 지금 백업, F5-2a)


mimetypes.add_type("font/woff2", ".woff2")  # 윈도우의 mimetypes 표엔 woff2가 없어 글꼴이 octet-stream으로 나간다 — 브라우저는 받지만 바로잡아 둔다


def mount_frontend(target: FastAPI, dist: str | Path | None) -> None:
    """빌드한 화면(frontend/dist)을 API 뒤에 붙인다 — 라우터를 다 등록한 뒤 **맨 마지막에** (P5 남은 일 ①: 순서가 바뀌면 화면이 API 주소를 가로챈다).

    있는 파일(assets · fonts · favicon)은 그대로, 나머지 주소(/students 같은 화면 주소)는 index.html — 주소창에 바로 쳐도 화면이 열린다(남은 일 ②).
    /api/… 는 여기서 받지 않는다(없는 API 주소는 그대로 404). dist 밖의 파일은 어떤 주소로도 내보내지 않는다.
    비우면 화면은 내보내지 않는다 — 개발 PC에선 Vite 개발 서버가 화면을 맡는다.
    """
    if not dist:
        return
    root = Path(dist)
    if not root.is_absolute():
        root = Path(__file__).resolve().parents[1] / root  # 상대 경로는 backend/ 기준 — .env를 찾는 기준과 같게 (실행 폴더와 무관)
    root = root.resolve()
    index = root / "index.html"
    if not index.is_file() or not (root / "assets").is_dir():
        raise RuntimeError(f"FRONTEND_DIST가 빌드 결과가 아닙니다(index.html · assets/ 필요): {root} — frontend에서 npm run build 먼저")

    @target.get("/{full_path:path}", include_in_schema=False)
    def frontend(full_path: str):
        if full_path == "api" or full_path.startswith("api/"):
            raise HTTPException(status_code=404, detail="Not Found")
        if full_path:
            try:
                candidate = (root / full_path).resolve()
                is_file = root in candidate.parents and candidate.is_file()
            except (ValueError, OSError):  # NUL 글자 같은 이상한 주소 — 서버 오류(500)가 아니라 없는 주소
                raise HTTPException(status_code=404, detail="Not Found")
            if is_file:
                # assets/는 Vite가 이름에 해시를 붙여 바뀌면 이름도 바뀐다 → 오래 캐시. fonts/ · favicon은 이름이 고정이라 하루
                cache = "public, max-age=31536000, immutable" if full_path.startswith("assets/") else "public, max-age=86400"
                return FileResponse(candidate, headers={"Cache-Control": cache})
            if "." in full_path.rsplit("/", 1)[-1]:
                # 파일처럼 보이는데 dist에 없다(예: 옛 빌드의 assets/index-abc.js) → 404. index.html로 답하면 브라우저가 스크립트 대신 HTML을 받아 빈 화면이 된다
                raise HTTPException(status_code=404, detail="Not Found")
        return FileResponse(index, headers={"Cache-Control": "no-cache"})  # 화면 주소는 매번 재검증 — 새 빌드가 바로 보이게


mount_frontend(app, FRONTEND_DIST)
