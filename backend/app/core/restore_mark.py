"""복원하기 전에 연 화면이 복원한 뒤에 저장하지 못하게 한다.

복원하면 케이스와 일지의 번호가 다시 쓰인다. 전에 열어 둔 탭이 옛 번호로 저장하면 다른 학생의 기록에 들어갈 수 있다.
응답마다 마지막 복원 시각을 헤더로 보내고, 화면이 돌려준 값이 다르면 409로 거절한다(frontend/src/api.ts).
"""

import logging

from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from starlette.datastructures import MutableHeaders
from starlette.responses import JSONResponse

HEADER = "x-ieumnote-restored"
NEVER = "-"  # 한 번도 복원하지 않은 DB
STALE = "이음노트를 백업 시점으로 복원해 이 화면에서는 저장할 수 없습니다. 처음 화면부터 다시 여세요."

log = logging.getLogger("uvicorn.error")

current: str | None = None  # 마지막 복원 시각(UTC). None이면 아직 읽지 않은 것이라 확인하지 않는다


def load(connection) -> None:
    """서버가 켜질 때 마지막 복원 시각을 읽어 둔다."""
    global current
    try:
        last = connection.execute(text("SELECT max(created_at) FROM audit_logs WHERE action = 'restore_db'")).scalar()
    except DBAPIError:
        log.warning("접속기록에서 마지막 복구 시각을 읽지 못했습니다. 복구 전에 연 화면의 저장을 막지 못합니다")
        current = None
        return
    current = NEVER if last is None else str(last)


class RestoreMarkMiddleware:
    """요청에 담긴 복원 시각이 다르면 409로 답하고, 모든 응답에 지금 값을 붙인다."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        mark = current
        if scope["type"] != "http" or mark is None or not scope["path"].startswith("/api/"):
            await self.app(scope, receive, send)
            return
        sent = dict(scope["headers"]).get(HEADER.encode())
        if sent is not None and sent.decode("latin-1") != mark:
            await JSONResponse(status_code=409, content={"detail": STALE}, headers={HEADER: mark})(scope, receive, send)
            return

        async def send_with_mark(message):
            if message["type"] == "http.response.start":
                MutableHeaders(scope=message).append(HEADER, mark)
            await send(message)

        await self.app(scope, receive, send_with_mark)
