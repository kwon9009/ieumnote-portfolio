"""요청마다 접속지(IP)를 기억해 두는 곳 (P5-4, 안전성 확보조치 기준 제8조 — 접속기록에는 접속지 정보가 있어야 한다).

ASGI 미들웨어가 요청이 들어올 때 ContextVar에 넣고, AuditLog의 ip 칸 기본값(current_client_ip)이 INSERT 때 꺼내 쓴다 —
라우터 열두 곳의 db.add(AuditLog(...))를 한 줄도 고치지 않고 모든 접속기록에 접속지가 붙는다.
서버에선 uvicorn의 --proxy-headers --forwarded-allow-ips=127.0.0.1(deploy/ieumnote.service)이 Caddy의 X-Forwarded-For를 풀어 scope["client"]에 실제 IP를 넣는다.
IP 꼴이 아닌 값(믿지 않는 곳에서 꾸민 머리글 · 시험 클라이언트의 'testclient')은 비워 둔다. 설치형(한 PC)에선 127.0.0.1 — 그래도 남긴다. 요청 밖(seed · 시험 · 명령)에서는 None.
"""
import ipaddress
from contextvars import ContextVar

client_ip: ContextVar[str | None] = ContextVar("client_ip", default=None)


def current_client_ip() -> str | None:
    """지금 처리 중인 요청의 접속지 — AuditLog.ip 의 기본값."""
    return client_ip.get()


def clean_ip(value: object) -> str | None:
    """IP(v4 · v6) 꼴일 때만 그 글자로, 아니면 None — 표에 아무 글자나 들어가지 않게."""
    try:
        return str(ipaddress.ip_address(value))
    except ValueError:
        return None


class ClientIPMiddleware:
    """순수 ASGI 미들웨어: 요청 하나가 끝날 때까지 client_ip 를 그 요청의 IP로 둔다(동기 라우터가 도는 작업 스레드에도 ContextVar가 복사된다 — anyio)."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        client = scope.get("client")
        token = client_ip.set(clean_ip(client[0]) if client else None)
        try:
            await self.app(scope, receive, send)
        finally:
            client_ip.reset(token)
