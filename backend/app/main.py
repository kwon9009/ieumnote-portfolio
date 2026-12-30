"""이음노트 API 진입점.

실행: uvicorn app.main:app --reload (backend 폴더에서)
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
from .core.request_context import ClientIPMiddleware
from .core.trial import TrialMiddleware
from .database import engine
from .routers import (
    accounts,
    alerts,
    assessments,
    assistant,
    auth,
    backup,
    cases,
    classroom,
    dashboard,
    drawings,
    exports,
    external,
    health,
    memos,
    notes,
    paper,
    registry,
    remote,
    runs,
    schedule,
    settings,
    students,
    system,
    transcripts,
)
from .services import engine as ai_engine
from .services import stt
from .services.builtin_assessments import sync_builtin_assessments

log = logging.getLogger("uvicorn.error")


@asynccontextmanager
async def lifespan(_app: FastAPI):
    """DB와 DATA_KEY가 맞는지 확인하고, 축어록 변환과 자동 백업을 시작한다."""
    if running_as_root() and not TRIAL:
        raise RuntimeError(
            "root로는 서버를 켜지 않습니다(만든 파일이 root 소유가 되면 서비스가 다루지 못합니다). systemctl start ieumnote로 켜세요."
        )
    planned = backups.url_file(engine.url)  # 연결하면 없는 DB 파일이 생기므로 주소만 보고 먼저 확인한다
    lock = hold_server_lock(planned)
    try:
        with engine.connect() as connection:
            db_file = backups.database_file(connection)
            if planned is not None and db_file is not None and not same_file(planned, db_file):
                raise RuntimeError(
                    f"서버가 연 DB({db_file})가 잠근 DB({planned})와 다릅니다. 이음노트 담당자에게 알려 주세요."
                )
            startup_check(connection)
            restore_mark.load(connection)
            stt.start_worker()
            with Session(bind=connection) as session:
                stt.requeue_pending(session)
                sync_builtin_assessments(session)  # 기본 제공 검사를 DB에 맞춘다
                session.commit()
            connection.commit()  # 여기서 커밋하지 않으면 with를 나가며 롤백된다
    except BaseException:
        server_lock.release(lock)
        raise
    daily = None
    if db_file is not None and not TRIAL:
        for item in restores.leftovers(db_file):
            log.warning(
                "지난 복구가 남긴 임시 DB 사본(평문)이 있습니다: %s. 복구 미리 보기가 돌고 있지 않으면 지우세요", item
            )
        backups.mark_pending(db_file)
        # 참조를 들고 있지 않으면 태스크가 중간에 사라질 수 있다
        daily = asyncio.create_task(backups.daily(db_file))
    ai_engine.autostart()
    try:
        yield
    finally:
        ai_engine.stop()
        if daily is not None:
            daily.cancel()
        server_lock.release(lock)


def hold_server_lock(db_file: Path | None) -> int | None:
    """같은 DB로 서버를 두 개 켜지 못하게 잠근다."""
    if db_file is None:
        return None
    try:
        lock = server_lock.hold(db_file, wait=server_lock.SERVER_WAIT)
    except server_lock.Held as held:
        who = f"({held.who})" if held.who else ""
        raise RuntimeError(
            f"이 DB로 켜진 서버가 이미 있거나 복구 중입니다{who}. 대상 DB: {db_file}\n"
            "다른 서버 창을 끄거나 복구가 끝난 뒤 다시 켜세요."
        ) from None
    if lock is None:
        log.warning(
            "서버 잠금 파일을 열지 못했습니다(권한, 읽기 전용, 다른 계정의 파일): %s. 같은 DB로 서버를 둘 켜도 막지 못하고 복구 명령도 돌지 않습니다. "
            "서버를 끈 채 이 파일을 지우세요",
            server_lock.lock_file(db_file),
        )
    return lock


def same_file(first: Path, second: Path) -> bool:
    try:
        return os.path.samefile(first, second)
    except OSError:
        return os.path.normcase(os.path.realpath(first)) == os.path.normcase(os.path.realpath(second))


# API 문서는 개발 환경에서만 연다
app = FastAPI(
    title="이음노트 API",
    version="0.1.0",
    lifespan=lifespan,
    docs_url="/docs" if DOCS_ENABLED else None,
    redoc_url=None,
    openapi_url="/openapi.json" if DOCS_ENABLED else None,
)

app.add_middleware(ClientIPMiddleware)
# 복원하기 전에 연 화면이 옛 데이터를 덮어쓰지 않게 409로 답한다
app.add_middleware(restore_mark.RestoreMarkMiddleware)

if TRIAL:
    app.add_middleware(TrialMiddleware)


def unreadable_response(request: Request, what) -> JSONResponse:
    """저장된 값을 풀 수 없을 때. 손상되었거나 다른 키로 쓴 값이다."""
    log.error(
        "기록을 열 수 없음: %s %s: %s (진단: python -m app.check_encryption)", request.method, request.url.path, what
    )
    return JSONResponse(
        status_code=500, content={"detail": "저장된 기록 일부를 열 수 없습니다. 이음노트 담당자에게 알려 주세요."}
    )


@app.exception_handler(DecryptError)
async def unreadable_record(request: Request, exc: DecryptError):
    return unreadable_response(request, exc)


@app.exception_handler(ResponseValidationError)
async def unreadable_while_answering(request: Request, exc: ResponseValidationError):
    """응답을 만들다가 값을 풀지 못하면 FastAPI가 ResponseValidationError로 감싼다. 안쪽 원인을 보고 같은 문구로 답한다."""
    causes = [str(error.get("ctx", {}).get("error", "")) for error in exc.errors()]
    unreadable = [cause for cause in causes if cause.startswith("DecryptError")]
    if not unreadable:
        raise exc
    return unreadable_response(request, unreadable[0])


app.include_router(health.router, prefix="/api")
app.include_router(auth.router, prefix="/api")
app.include_router(students.router, prefix="/api")
app.include_router(cases.router, prefix="/api")
app.include_router(notes.router, prefix="/api")
app.include_router(assessments.router, prefix="/api")
app.include_router(runs.router, prefix="/api")
app.include_router(dashboard.router, prefix="/api")
app.include_router(memos.router, prefix="/api")
app.include_router(alerts.router, prefix="/api")
app.include_router(schedule.router, prefix="/api")
app.include_router(backup.router, prefix="/api")
app.include_router(paper.router, prefix="/api")
app.include_router(external.router, prefix="/api")
app.include_router(remote.router, prefix="/api")
app.include_router(classroom.router, prefix="/api")
app.include_router(exports.router, prefix="/api")
app.include_router(settings.router, prefix="/api")
app.include_router(transcripts.router, prefix="/api")
app.include_router(registry.router, prefix="/api")
app.include_router(assistant.router, prefix="/api")
app.include_router(accounts.router, prefix="/api")
app.include_router(system.router, prefix="/api")
app.include_router(drawings.router, prefix="/api")


mimetypes.add_type("font/woff2", ".woff2")  # Windows의 mimetypes에는 woff2가 없다


def mount_frontend(target: FastAPI, dist: str | Path | None) -> None:
    """빌드한 화면(frontend/dist)을 API와 함께 내보낸다."""
    if not dist:
        return
    root = Path(dist)
    if not root.is_absolute():
        root = Path(__file__).resolve().parents[1] / root
    root = root.resolve()
    index = root / "index.html"
    if not index.is_file() or not (root / "assets").is_dir():
        raise RuntimeError(
            f"FRONTEND_DIST가 빌드 결과가 아닙니다(index.html, assets/ 필요): {root}. frontend에서 npm run build 먼저"
        )

    @target.get("/{full_path:path}", include_in_schema=False)
    def frontend(full_path: str):
        if full_path == "api" or full_path.startswith("api/"):
            raise HTTPException(status_code=404, detail="Not Found")
        if full_path:
            try:
                candidate = (root / full_path).resolve()
                is_file = root in candidate.parents and candidate.is_file()
            except (ValueError, OSError):  # NUL 문자가 든 주소
                raise HTTPException(status_code=404, detail="Not Found")
            if is_file:
                # assets는 파일 이름에 해시가 있어 오래 캐시한다
                cache = (
                    "public, max-age=31536000, immutable"
                    if full_path.startswith("assets/")
                    else "public, max-age=86400"
                )
                return FileResponse(candidate, headers={"Cache-Control": cache})
            if "." in full_path.rsplit("/", 1)[-1]:
                # 없는 파일에 index.html로 답하면 브라우저가 스크립트로 읽으려다 실패한다
                raise HTTPException(status_code=404, detail="Not Found")
        # 새로 배포하면 바로 보이도록 매번 확인하게 한다
        return FileResponse(index, headers={"Cache-Control": "no-cache"})


mount_frontend(app, FRONTEND_DIST)
