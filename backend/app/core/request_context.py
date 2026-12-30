"""요청마다 접속지(IP)를 기억해 접속기록에 남긴다."""

import ipaddress
from contextvars import ContextVar

client_ip: ContextVar[str | None] = ContextVar("client_ip", default=None)


def current_client_ip() -> str | None:
    return client_ip.get()


def clean_ip(value: object) -> str | None:
    """올바른 IP가 아니면 None."""
    try:
        return str(ipaddress.ip_address(value))
    except ValueError:
        return None


class ClientIPMiddleware:
    """요청을 처리하는 동안 접속지를 ContextVar에 담아 둔다."""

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
