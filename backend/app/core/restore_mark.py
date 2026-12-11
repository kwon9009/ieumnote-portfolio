"""복구 표시 (F5-2c): 복구하기 전에 열어 둔 화면이 복구 뒤에 저장하지 못하게.

복구하면 케이스 · 일지 · 학생 번호가 다시 쓰인다 — 백업 뒤에 생긴 케이스 #9가 사라지고, 복구 뒤의 새 접수가 #9를 다시 받는다.
그 전에 열어 둔 탭이 #9에 일지를 저장하면 다른 학생의 케이스에 들어간다. 다시 로그인해도(잠금을 풀어도) 화면은 옛 번호를 들고 있다.
그래서 서버는 응답마다 마지막 복구 시각(접속기록의 restore_db)을 머리글로 붙이고, 화면은 처음 받은 값을 기억해 요청마다 같이 보낸다
(frontend/src/api.ts). 값이 다르면 그 화면은 복구 전에 연 것 — 라우터에 닿기 전에 409로 거절한다(아무것도 쓰지 않는다).
값은 서버가 켜질 때 한 번 읽는다(main.lifespan). 복구는 서버를 끈 채로만 하므로(서버 잠금) 켜져 있는 동안 바뀌지 않는다.
"""
import logging

from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from starlette.datastructures import MutableHeaders
from starlette.responses import JSONResponse

HEADER = "x-ieumnote-restored"   # 응답 · 요청 머리글 이름
NEVER = "-"                       # 한 번도 복구하지 않은 DB
STALE = "이음노트를 백업 시점으로 복원해 이 화면에서는 저장할 수 없습니다. 처음 화면부터 다시 여세요."

log = logging.getLogger("uvicorn.error")

current: str | None = None   # 마지막 복구 시각(UTC 글자) · NEVER. None = 아직 읽지 않음(테스트) — 그때는 보지 않는다


def load(connection) -> None:
    """서버가 켜질 때: 접속기록에서 가장 새 restore_db 시각을 읽어 둔다. 읽지 못하면 경고 한 줄 뒤 보지 않는다(서버는 선다)"""
    global current
    try:
        last = connection.execute(text("SELECT max(created_at) FROM audit_logs WHERE action = 'restore_db'")).scalar()
    except DBAPIError:
        log.warning("접속기록에서 마지막 복구 시각을 읽지 못했습니다. 복구 전에 연 화면의 저장을 막지 못합니다")
        current = None
        return
    current = NEVER if last is None else str(last)


class RestoreMarkMiddleware:
    """/api 요청마다: 화면이 보낸 값이 지금 값과 다르면 409. 응답에는 늘 지금 값을 붙인다(화면이 처음 받은 값을 기억한다)"""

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
