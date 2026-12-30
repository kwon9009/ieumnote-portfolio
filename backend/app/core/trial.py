"""체험판에서 받지 않는 요청 (config.TRIAL).

체험판은 주소를 아는 누구나 같은 계정으로 들어온다. 학생 등록, 검사, 상담일지처럼 앱을 써 보는 일은 모두 열어 둔다(방문자마다 DB가 따로다, core/visitors.py).
체험판에 없는 비밀번호를 다루는 일과, 방문자들이 함께 쓰는 서버를 건드리는 일만 라우터에 닿기 전에 403으로 답한다.
- /api/counselors : 계정 추가, 비밀번호와 PIN 변경
- /api/system, /api/backup : 모델 다운로드, 백업, 학교 바꾸기처럼 서버의 파일과 설정을 건드리는 일
라우터마다 조건을 넣지 않고 여기 모은 까닭: 무엇을 막는지 이 파일 하나로 보이고, 체험판이 아닌 서버에는 이 미들웨어가 아예 없다(main.py).
"""
from starlette.responses import JSONResponse

MESSAGE = "체험판에서는 할 수 없는 작업입니다."
CLOSED = ("/api/counselors", "/api/system", "/api/backup")   # 이 주소와 그 아래 주소의 바꾸는 요청
EXPORT = "/api/system/backup/export"                           # 읽는 요청이지만 DB를 통째로 파일로 내보낸다
READS = ("GET", "HEAD", "OPTIONS")


def is_closed(method: str, path: str) -> bool:
    if path == EXPORT:
        return True
    return method not in READS and any(path == one or path.startswith(one + "/") for one in CLOSED)


class TrialMiddleware:
    """순수 ASGI 미들웨어: 막는 요청이면 403으로 답하고, 아니면 그대로 넘긴다"""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http" and is_closed(scope["method"], scope["path"]):
            await JSONResponse(status_code=403, content={"detail": MESSAGE})(scope, receive, send)
            return
        await self.app(scope, receive, send)
