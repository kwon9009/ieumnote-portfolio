"""체험판에서 막는 요청."""

from starlette.responses import JSONResponse

MESSAGE = "체험판에서는 할 수 없는 작업입니다."
CLOSED = ("/api/counselors", "/api/system", "/api/backup")
EXPORT = "/api/system/backup/export"  # 읽는 요청이지만 DB를 통째로 내보낸다
READS = ("GET", "HEAD", "OPTIONS")


def is_closed(method: str, path: str) -> bool:
    if path == EXPORT:
        return True
    return method not in READS and any(path == one or path.startswith(one + "/") for one in CLOSED)


class TrialMiddleware:
    """계정과 서버 설정을 바꾸는 요청에 403으로 답한다."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http" and is_closed(scope["method"], scope["path"]):
            await JSONResponse(status_code=403, content={"detail": MESSAGE})(scope, receive, send)
            return
        await self.app(scope, receive, send)
