"""이음노트 API 진입점.

실행: backend 폴더에서  uvicorn app.main:app --reload
확인: http://127.0.0.1:8000/api/health  (서버 생존 확인)
      http://127.0.0.1:8000/docs    (FastAPI가 자동으로 만들어주는 API 문서)
"""
import asyncio
import logging
import mimetypes
import os
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import ResponseValidationError
from fastapi.responses import FileResponse, JSONResponse
from sqlalchemy.orm import Session

from .backup import running_as_root
from .check_encryption import startup_check
from .core import backups, restore_mark, restores, server_lock
from .core.config import DOCS_ENABLED, FRONTEND_DIST, TRIAL
from .core.crypto import DecryptError
from .database import engine
from .services import engine as ai_engine
from .routers import accounts, alerts, assessments, assistant, auth, backup, cases, classroom, dashboard, drawings, exports, external, health, memos, notes, paper, registry, remote, runs, schedule, settings, students, system, transcripts
from .core.request_context import ClientIPMiddleware
from .core.trial import TrialMiddleware
from .services import stt   # 축어록 변환 작업 스레드 (F12)
from .services.builtin_assessments import sync_builtin_assessments

log = logging.getLogger("uvicorn.error")  # uvicorn이 터미널(시연 서버는 journald)에 찍는 기록


@asynccontextmanager
async def lifespan(_app: FastAPI):
    """서버가 켜질 때 한 번 (F5-1b): DB가 칸 암호화 이행을 마쳤는지 · DATA_KEY가 이 DB의 키인지 본다 — 아니면 화면을 열기 전에 서버가 서지 않는다
    (일지를 다 쓰고 저장할 때가 아니라). 문장대로 하면 고쳐진다(check_encryption.startup_check). 테스트(TestClient를 with 없이)에선 돌지 않는다.
    그보다 먼저, DB에 붙기 전에 서버 잠금(F5-2c)을 잡는다 — 같은 DB로 켠 서버가 이미 있거나 복구 중이면 서지 않는다
    (복구가 잠금을 쥔 동안 DB 파일을 열지도 만들지도 않게). 꺼질 때(시작 검사에서 멈출 때도) 놓는다.
    시작 검사 뒤에 마지막 복구 시각을 읽어 둔다(restore_mark) — 복구 전에 연 화면의 요청을 거절하는 기준.
    그다음 날마다 백업(F5-2a)을 뒤에서 건다 — 서버 시작은 백업을 기다리지 않고, 시작 검사에서 멈춘 DB는 백업하지 않는다.
    리눅스에서 root로는 서지 않는다(명령과 같은 규칙) — root가 만든 잠금 파일 · 백업은 서비스 계정이 다루지 못한다."""
    if running_as_root() and not TRIAL:   # 체험판은 파일을 남기지 않는다(임시 폴더의 가상 자료뿐): 서버리스 회사가 정한 계정으로 돈다
        raise RuntimeError("root로는 서버를 켜지 않습니다(만든 파일이 root 소유가 되면 서비스가 다루지 못합니다). systemctl start ieumnote로 켜세요.")
    planned = backups.url_file(engine.url)   # 연결하기 전에 주소로 — 엔진이 연결하면 없는 DB 파일을 만든다
    lock = hold_server_lock(planned)
    try:
        with engine.connect() as connection:
            db_file = backups.database_file(connection)
            if planned is not None and db_file is not None and not same_file(planned, db_file):
                raise RuntimeError(f"서버가 연 DB({db_file})가 잠근 DB({planned})와 다릅니다. 이음노트 담당자에게 알려 주세요.")
            startup_check(connection)
            restore_mark.load(connection)
            stt.start_worker()   # 축어록 변환은 뒤에서 하나씩 (F12) — 서버가 꺼져 멈췄던 변환은 다시 줄에(음성이 남아 있을 때만)
            with Session(bind=connection) as session:   # 시작 검사와 같은 연결로 — 모듈 세션(SessionLocal)은 시험이 바꿔 끼운 엔진을 모른다(개발 DB로 간다)
                stt.requeue_pending(session)
                sync_builtin_assessments(session)   # 기본 제공 검사(data/assessments/*.json)를 DB에 맞춘다 (F18-b) — 설치형 · 시연 서버가 코드만 갱신돼도 새 검사 · 고친 문항이 보이게. 전엔 seed만 했다
                session.commit()
            connection.commit()   # 연결에 묶인 세션은 연결의 트랜잭션에 올라탄다 — 여기서 확정하지 않으면 with를 나가며 되돌아간다(2026-11-09 부팅 시험에서 0건으로 확인)
    except BaseException:
        server_lock.release(lock)
        raise
    daily = None
    if db_file is not None and not TRIAL:   # 체험판의 DB는 서버가 꺼지면 사라지는 가상 자료라 백업하지 않는다
        for item in restores.leftovers(db_file):   # 죽은 복구가 남긴 평문 DB 사본 — 서버 기록에 한 줄씩
            log.warning("지난 복구가 남긴 임시 DB 사본(평문)이 있습니다: %s. 복구 미리 보기가 돌고 있지 않으면 지우세요", item)
        backups.mark_pending(db_file)
        daily = asyncio.create_task(backups.daily(db_file))   # 참조를 붙들어 둔다 — 버린 작업은 중간에 사라질 수 있다
    ai_engine.autostart()   # 내장 AI 엔진(F16-d) — 고른 모델이 있고 켜 두기로 했으면 뒤에서 켠다
    try:
        yield
    finally:
        ai_engine.stop()
        if daily is not None:
            daily.cancel()
        server_lock.release(lock)


def hold_server_lock(db_file: Path | None) -> int | None:
    """같은 DB로 켠 서버는 하나만 (F5-2c) — 이미 켜진 서버가 있거나 복구 중이면 RuntimeError(서지 않는다).
    잠금 파일을 만들 수 없으면(권한) 경고 한 줄 뒤 선다 — 잠금이 없다고 앱을 못 쓰게 하지는 않는다"""
    if db_file is None:
        return None
    try:
        lock = server_lock.hold(db_file, wait=server_lock.SERVER_WAIT)
    except server_lock.Held as held:
        who = f"({held.who})" if held.who else ""
        raise RuntimeError(f"이 DB로 켜진 서버가 이미 있거나 복구 중입니다{who}. 대상 DB: {db_file}\n"
                           "다른 서버 창을 끄거나 복구가 끝난 뒤 다시 켜세요.") from None
    if lock is None:
        log.warning("서버 잠금 파일을 열지 못했습니다(권한, 읽기 전용, 다른 계정의 파일): %s. 같은 DB로 서버를 둘 켜도 막지 못하고 복구 명령도 돌지 않습니다. "
                    "서버를 끈 채 이 파일을 지우세요", server_lock.lock_file(db_file))
    return lock


def same_file(first: Path, second: Path) -> bool:
    try:
        return os.path.samefile(first, second)
    except OSError:
        return os.path.normcase(os.path.realpath(first)) == os.path.normcase(os.path.realpath(second))


# API 문서(/docs · /openapi.json)는 개발 PC(APP_ENV=dev)에서만 — 시연 · 설치형에선 주소 구조를 내보내지 않는다 (P5 점검 2)
app = FastAPI(title="이음노트 API", version="0.1.0", lifespan=lifespan,
              docs_url="/docs" if DOCS_ENABLED else None, redoc_url=None, openapi_url="/openapi.json" if DOCS_ENABLED else None)

app.add_middleware(ClientIPMiddleware)  # 요청마다 접속지(IP)를 기억 — 모든 접속기록(AuditLog)에 붙는다 (P5-4)
app.add_middleware(restore_mark.RestoreMarkMiddleware)  # 복구 전에 연 화면의 요청은 409 — 응답마다 마지막 복구 시각을 붙인다 (F5-2c)

if TRIAL:
    app.add_middleware(TrialMiddleware)  # 다음 방문자에게까지 영향을 주는 요청(계정, 서버 설정)은 받지 않는다

# CORS 설정 없음 : 화면은 Vite 프록시(/api)를 거쳐 같은 출처로 요청하므로 필요 없음.


def unreadable_response(request: Request, what) -> JSONResponse:
    """저장된 값 하나를 풀 수 없을 때(손상 · 다른 키로 쓴 값, F5-1b) — 화면엔 할 일 한 줄('(500)' 대신), 서버 기록엔 어느 칸 · 어느 주소인지(값은 없음)."""
    log.error("기록을 열 수 없음: %s %s: %s (진단: python -m app.check_encryption)", request.method, request.url.path, what)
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
app.include_router(paper.router, prefix="/api")      # /api/assessments/{id}/sheet (인쇄 배치표) · /api/runs/{id}/scan (찍은 검사지 읽기, F8)
app.include_router(external.router, prefix="/api")   # /api/students/{id}/external-results (적기) · /api/external-results/{id} (고치기 · 지우기, F10)
app.include_router(remote.router, prefix="/api")     # /api/runs/{id}/code (다른 기기 코드) · /api/go (학생 기기 코드 열기) · /api/take/* (학생 기기 문항 · 저장 · 제출, F6)
app.include_router(classroom.router, prefix="/api")  # /api/class-sessions (학급 세션 열기 · 현황 · 닫기) · /api/class/{code}/join (학생 PC 출석번호, F7)
app.include_router(exports.router, prefix="/api")    # /api/exports/neis (나이스 줄) · /neis/file (엑셀) · /neis/uploaded ('나이스에 올렸음', F9-b)
app.include_router(settings.router, prefix="/api")   # /api/settings (학교 설정 · 내 나이스 값, F14-a)
app.include_router(transcripts.router, prefix="/api")  # /api/notes/{id}/transcript (축어록 올리기 · 화면) · /api/transcripts/{id} (검수 · 확정 · 음성, F12)
app.include_router(registry.router, prefix="/api")   # /api/assessments/registry (검사 등록기) · /api/assessments/import (엑셀 가져오기, F11)
app.include_router(assistant.router, prefix="/api")  # /api/assistant/status · /api/cases/{id}/draft (일지 초안) · /api/transcripts/{id}/summary (축어록 요약, F13)
app.include_router(accounts.router, prefix="/api")   # /api/setup (첫 등록) · /api/counselors (계정 — 관리자, F16)
app.include_router(system.router, prefix="/api")     # /api/system/* (이 PC의 학교 · 모델 받기 · AI 도우미 설치 — 설치형, F16-b)
app.include_router(drawings.router, prefix="/api")   # /api/students/{id}/drawing-records (그림검사 기록 적기) · /api/drawing-records/{id} (고치기 · 지우기 · 그림 붙이기) · /api/drawing-images/{id} (그림 보기 · 떼기, F18-d)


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
        raise RuntimeError(f"FRONTEND_DIST가 빌드 결과가 아닙니다(index.html, assets/ 필요): {root}. frontend에서 npm run build 먼저")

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
