"""체험판의 방문자마다 DB를 따로 둔다.

Vercel은 인스턴스를 여러 개 띄우고, 인스턴스끼리는 저장소를 나눠 쓰지 못한다.
그래서 방문자의 DB를 통째로 압축하고 암호화해 브라우저가 들고 다니게 한다.
1. 처음 온 방문자에게 번호를 주고 가상 데이터가 든 DB를 복사해 준다.
2. 내용이 바뀌면 새 버전 이름을 붙이고, DB를 응답에 함께 담아 브라우저에 맡긴다(frontend/src/visitor.ts).
3. 브라우저는 요청마다 '번호.버전'을 보낸다. 모르는 버전이면 DB를 달라고 답하고, 브라우저가 붙여서 다시 보낸다.
4. 코드를 입력한 휴대폰은 그 코드를 만든 상담사의 DB를 함께 쓴다.
5. 두 기기가 서로 다른 인스턴스에서 고쳤으면 합친다(merging.py).
버전은 숫자가 아니라 무작위 이름이다. 숫자로 세면 내용이 다른 두 DB가 같은 버전이 될 수 있다.
DB가 압축해서 120KB쯤이라 가능한 방법이다. 데이터가 크거나 함께 고치는 서비스라면 공용 DB가 필요하다.
"""

import json
import os
import re
import secrets
import sqlite3
import struct
import threading
import time
import zlib
from collections import OrderedDict
from collections.abc import Callable
from contextlib import closing, suppress
from contextvars import ContextVar
from pathlib import Path
from urllib.parse import unquote, urlsplit

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from sqlalchemy import event, text
from sqlalchemy.orm import sessionmaker
from starlette.concurrency import run_in_threadpool
from starlette.responses import JSONResponse, Response

from ..database import SessionLocal, make_engine
from .clock import now_kst
from .config import DATA_KEY
from .crypto import derive_key
from .merging import merge, number_new_rows, watch_rows
from .trial import READS

HEADER = "x-ieumnote-visitor"  # '번호.버전'. 처음이면 'new'
NEW = "new"
MARK = re.compile(r"[0-9a-f]{16}\.[0-9a-f]{8}")
ENVELOPE = "application/x-ieumnote-envelope"  # [헤더 길이 4바이트][헤더 JSON][본문][방문자의 DB]
RESEND = "/api/trial/resend"  # DB를 붙여 다시 보내는 주소
ENTER = "/api/auth/trial"
# 응답, DB 요청, 새로 시작, 코드를 만든 방문자가 이 인스턴스에 없음
ANSWER, ASK, RESTART, AWAY = "answer", "ask", "restart", "away"
CARRIED = ("authorization", "content-type", "x-ieumnote-restored", HEADER)  # 다시 보낸 요청에서 살리는 헤더

MAX_VISITORS = 30  # 넘으면 가장 오래 쓰지 않은 방문자부터 내보낸다. DB는 브라우저에 있다
MAX_KEEP = 2_500_000  # localStorage(5MB)와 Vercel의 요청 한도(4.5MB) 안에 들도록
MAX_EDITIONS = 200  # DB에 함께 담는 이전 버전의 수. 휴대폰으로 검사 하나를 마치면 30개쯤 쌓인다
KEEP_SECONDS = 12 * 3600  # 가상 데이터의 날짜가 오늘 기준이라 오래된 DB는 받지 않는다
KEY = derive_key(DATA_KEY, b"ieumnote/visitor/v1")
AAD = b"ieumnote:visitor:v3"  # 담는 내용의 모양이 바뀌면 올린다

VisitorSession = sessionmaker(autoflush=False)
event.listen(VisitorSession, "before_flush", number_new_rows)

_current: ContextVar["Visitor | None"] = ContextVar("visitor", default=None)


def visitor_db():
    """get_db 대신 쓴다. 요청을 보낸 방문자의 DB로 세션을 연다."""
    visitor = _current.get()
    db = VisitorSession(bind=visitor.engine) if visitor else SessionLocal()
    try:
        yield db
    finally:
        db.close()


def read_database(file: Path) -> bytes:
    """SQLite 백업 API로 사본을 만들어 읽는다. 쓰는 중인 파일을 직접 읽으면 일부만 담길 수 있다."""
    file.stat()  # SQLite는 없는 파일을 새로 만들므로 먼저 확인한다
    copy = file.with_name(f"{file.stem}-{secrets.token_hex(4)}.copy")
    try:
        with closing(sqlite3.connect(file)) as source, closing(sqlite3.connect(copy)) as target:
            target.execute("PRAGMA synchronous = OFF")
            source.backup(target)
        return copy.read_bytes()
    finally:
        copy.unlink(missing_ok=True)


class Visitor:
    """방문자 한 명의 DB와, 그 DB가 거쳐 온 버전들."""

    def __init__(self, folder: Path, content: bytes, number: str, editions: list[str], born: int):
        self.number, self.editions, self.born = number, editions, born
        # 처리 중인 이전 요청의 파일을 덮지 않도록 매번 새 파일을 쓴다
        self.file = folder / f"{number}-{secrets.token_hex(4)}.db"
        self.file.write_bytes(content)
        self.engine = make_engine(f"sqlite:///{self.file.as_posix()}")
        self.busy, self.gone = 0, False

    @property
    def mark(self) -> str:
        return f"{self.number}.{self.editions[-1]}"

    def changed(self) -> None:
        self.editions = [*self.editions[1 - MAX_EDITIONS :], new_edition()]

    def absorb(self, content: bytes, editions: list[str]) -> None:
        """다른 인스턴스를 거쳐 온 DB를 합친다."""
        other = self.file.with_suffix(".other")
        other.write_bytes(content)
        try:
            merge(self.file, other)
        finally:
            other.unlink()
        if self.editions[-1] in editions:  # 내 버전에서 이어진 DB였다
            self.editions = editions
        else:  # 갈라졌던 DB라 합친 결과는 새 버전이 된다
            self.editions = [*(edition for edition in editions if edition not in self.editions), *self.editions]
            self.changed()

    def has_code(self, code: str) -> bool:
        """이 방문자가 만든 코드인가. 유효한지는 라우터에서 확인한다."""
        with self.engine.connect() as connection:
            found = connection.execute(
                text(
                    "SELECT 1 FROM run_codes WHERE code = :code UNION SELECT 1 FROM class_sessions WHERE code = :code"
                ),
                {"code": code},
            )
            return found.first() is not None

    def close(self) -> None:
        """처리 중인 요청이 끝나면 파일을 지운다."""
        self.gone = True
        if self.busy == 0:
            self.engine.dispose()
            with suppress(OSError):
                self.file.unlink()


class Visitors:
    """이 인스턴스가 들고 있는 방문자들."""

    def __init__(self, base: Path, folder: Path, shape: str, refill: Callable[[], None]):
        """base는 가상 데이터가 든 DB, shape는 마이그레이션 번호, refill은 가상 데이터를 오늘 날짜로 다시 채우는 함수."""
        self.base, self.folder, self.shape, self.refill = base, folder, shape, refill
        self.here: OrderedDict[str, Visitor] = OrderedDict()  # 최근에 온 방문자가 뒤에 온다
        self.lock = threading.RLock()
        folder.mkdir(parents=True, exist_ok=True)
        self.make_sample()

    def make_sample(self) -> None:
        """방문자에게 복사해 줄 DB를 만든다."""
        file = self.folder / "sample.db"
        file.write_bytes(read_database(self.base))
        watch_rows(file)
        self.filled_on, self.sample = now_kst().date(), file.read_bytes()
        file.unlink()

    def take(self, path: str, body: bytes, mark: str, kept: bytes | None) -> "Visitor | str":
        """요청을 처리할 방문자를 찾는다. 이 인스턴스가 처리할 수 없으면 ASK, RESTART, AWAY 가운데 하나."""
        with self.lock:
            visitor = self._choose(path, body, mark, kept)
            if isinstance(visitor, Visitor):
                self.here.move_to_end(visitor.number)
                visitor.busy += 1
            return visitor

    def leave(self, visitor: Visitor) -> None:
        with self.lock:
            visitor.busy -= 1
            if visitor.gone:
                visitor.close()

    def _choose(self, path: str, body: bytes, mark: str, kept: bytes | None) -> "Visitor | str":
        if mark != NEW and not MARK.fullmatch(mark):
            return RESTART
        number, _, edition = mark.partition(".")
        mine = self.here.get(number)
        if mine is not None and edition not in mine.editions:
            mine = None  # 다른 인스턴스에서 더 진행된 버전이다
        if mine is None and kept is not None:
            mine = self.revive(kept)
            if mine is None:
                return RESTART
        code = code_in(path, body)
        foreign = code is not None and (mine is None or not mine.has_code(code))
        if foreign:
            # 코드를 입력한 휴대폰은 코드를 만든 상담사의 DB를 쓴다
            other = next(
                (one for one in reversed(self.here.values()) if one.number != number and one.has_code(code)), None
            )
            if other is not None:
                return other
        if mine is None and mark != NEW:
            return ASK
        if foreign:
            return AWAY  # 틀린 코드인지 다른 인스턴스의 코드인지 알 수 없다
        if mine is None or (path == ENTER and time.time() - mine.born > KEEP_SECONDS):
            return self.enter()
        return mine

    def enter(self) -> Visitor:
        """새 방문자를 만든다. 날짜가 바뀌었으면 가상 데이터부터 다시 채운다."""
        if now_kst().date() != self.filled_on:
            self.refill()
            self.make_sample()
        return self._settle(Visitor(self.folder, self.sample, secrets.token_hex(8), [new_edition()], int(time.time())))

    def revive(self, kept: bytes) -> Visitor | None:
        """브라우저가 맡아 둔 DB로 방문자를 되살린다. 열 수 없으면 None."""
        try:
            head, _, content = zlib.decompress(AESGCM(KEY).decrypt(kept[:12], kept[12:], AAD)).partition(b"\n")
        except (InvalidTag, ValueError):
            return None
        about = json.loads(head)
        if about["shape"] != self.shape:
            return None
        known = self.here.get(about["number"])
        if known is None:
            return self._settle(Visitor(self.folder, content, about["number"], about["editions"], about["born"]))
        if about["editions"][-1] not in known.editions:  # 이미 들어 있는 버전이면 더할 것이 없다
            known.absorb(content, about["editions"])
        return known

    def pack(self, visitor: Visitor) -> tuple[str, bytes | None]:
        """브라우저에 맡길 (번호.버전, 암호화한 DB). 너무 크면 DB는 None."""
        editions = visitor.editions
        about = {"number": visitor.number, "editions": editions, "born": visitor.born, "shape": self.shape}
        nonce = os.urandom(12)
        sealed = nonce + AESGCM(KEY).encrypt(
            nonce, zlib.compress(json.dumps(about).encode() + b"\n" + read_database(visitor.file)), AAD
        )
        return f"{visitor.number}.{editions[-1]}", sealed if len(sealed) <= MAX_KEEP else None

    def _settle(self, visitor: Visitor) -> Visitor:
        self.here[visitor.number] = visitor
        while len(self.here) > MAX_VISITORS:
            self.here.popitem(last=False)[1].close()
        return visitor


def new_edition() -> str:
    return secrets.token_hex(4)


def code_in(path: str, body: bytes) -> str | None:
    """요청에 담긴 6자리 코드 (POST /api/go, POST /api/class/{code}/join). 없으면 None."""
    code = None
    if path == "/api/go":
        with suppress(ValueError, KeyError, TypeError):
            code = str(json.loads(body)["code"])
    elif path.startswith("/api/class/") and path.endswith("/join"):
        code = path.split("/")[3]
    digits = "".join(letter for letter in code or "" if letter.isdigit())
    return digits if len(digits) == 6 else None


def wrap(head: dict, body: bytes = b"", data: bytes = b"") -> bytes:
    """봉투를 만든다."""
    top = json.dumps({**head, "size": len(body)}).encode()
    return struct.pack(">I", len(top)) + top + body + data


def unwrap(raw: bytes) -> tuple[dict, bytes, bytes]:
    start = 4 + struct.unpack_from(">I", raw)[0]
    head = json.loads(raw[4:start])
    end = start + head["size"]
    return head, raw[start:end], raw[end:]


def resent(scope, raw: bytes):
    """다시 보낸 요청에서 원래 요청과 DB를 꺼낸다. 모양이 틀리면 ValueError."""
    try:
        head, body, kept = unwrap(raw)
        address = urlsplit(head["path"])
        carried = [
            (name.lower().encode("ascii"), value.encode("latin-1"))
            for name, value in head["headers"]
            if name.lower() in CARRIED
        ]
        inner = {
            **scope,
            "method": head["method"].upper(),
            "path": unquote(address.path),
            "raw_path": address.path.encode("ascii"),
            "query_string": address.query.encode("ascii"),
        }
    except (struct.error, KeyError, TypeError, AttributeError) as wrong:
        raise ValueError("봉투의 모양이 다릅니다") from wrong
    if not inner["path"].startswith("/api/") or inner["path"] == RESEND:
        raise ValueError("API 주소가 아닙니다")
    outer = [
        (name, value)
        for name, value in scope["headers"]
        if name not in (b"content-length", b"content-type", b"transfer-encoding")
    ]
    inner["headers"] = outer + carried + [(b"content-length", str(len(body)).encode())]
    return inner, body, kept


class VisitorMiddleware:
    """요청마다 방문자의 DB를 골라 주고, 바뀐 DB를 응답에 담는다."""

    def __init__(self, app, visitors: Visitors):
        self.app, self.visitors = app, visitors

    async def __call__(self, scope, receive, send):
        if (
            scope["type"] != "http"
            or not scope["path"].startswith("/api/")
            or (mark_of(scope) is None and scope["path"] != RESEND)
        ):
            await self.app(scope, receive, send)  # 화면 파일이거나, 봉투를 모르는 클라이언트
            return
        body, kept = await read_body(receive), None
        if scope["path"] == RESEND:
            try:
                scope, body, kept = resent(scope, body)
            except ValueError:
                await JSONResponse(status_code=400, content={"detail": "요청의 모양이 다릅니다."})(scope, receive, send)
                return
        path, mark = scope["path"], mark_of(scope) or NEW
        visitor = await run_in_threadpool(self.visitors.take, path, body, mark, kept)
        if isinstance(visitor, str):
            await envelope({"kind": visitor})(scope, receive, send)
            return
        try:
            await self.answer(visitor, mark, body, scope, receive, send)
        finally:
            self.visitors.leave(visitor)

    async def answer(self, visitor: Visitor, mark: str, body: bytes, scope, receive, send) -> None:
        """방문자의 DB로 요청을 처리한다. 브라우저가 아는 버전과 달라졌으면 DB를 함께 보낸다."""
        start, chunks = {}, []

        async def hold(message):
            if message["type"] == "http.response.start":
                start.update(message)
            elif message["type"] == "http.response.body":
                chunks.append(message.get("body", b""))

        token = _current.set(visitor)
        try:
            await self.app(scope, replay(body, receive), hold)
        finally:
            _current.reset(token)
        if not start:
            return
        if scope["method"] not in READS and start["status"] < 400 and not scope["path"].startswith("/api/auth/"):
            visitor.changed()  # 로그인과 잠금은 접속기록만 남기므로 새 버전으로 치지 않는다
        content = b"".join(chunks)
        if visitor.mark != mark:
            now, data = await run_in_threadpool(self.visitors.pack, visitor)
            if data is not None:
                headers = [
                    (name.decode("latin-1"), value.decode("latin-1"))
                    for name, value in start["headers"]
                    if name != b"content-length"
                ]
                await envelope(
                    {"kind": ANSWER, "status": start["status"], "headers": headers, "mark": now}, content, data
                )(scope, receive, send)
                return
            start["headers"] = [*start["headers"], (HEADER.encode(), now.encode())]
        await send(start)
        await send({"type": "http.response.body", "body": content})


def mark_of(scope) -> str | None:
    return next((value.decode("latin-1") for name, value in scope["headers"] if name == HEADER.encode()), None)


def envelope(head: dict, body: bytes = b"", data: bytes = b"") -> Response:
    return Response(wrap(head, body, data), media_type=ENVELOPE, headers={"Cache-Control": "no-store"})


async def read_body(receive) -> bytes:
    chunks, more = [], True
    while more:
        message = await receive()
        chunks.append(message.get("body", b""))
        more = message["type"] == "http.request" and message.get("more_body", False)
    return b"".join(chunks)


def replay(body: bytes, receive):
    """이미 읽은 본문을 앱에 다시 전달한다."""
    waiting = [{"type": "http.request", "body": body, "more_body": False}]

    async def again():
        return waiting.pop() if waiting else await receive()

    return again
