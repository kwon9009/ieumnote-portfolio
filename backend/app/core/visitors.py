"""체험판의 방문자마다 DB를 따로 둔다 (vercel_app.py가 앱에 끼운다).

서버리스는 바쁘면 서버를 여러 대 켠다. 서버마다 저장소가 따로고, 다음 요청이 어느 서버로 갈지는 정할 수 없다.
그래서 한 서버의 DB에 적기만 하면, 다른 서버로 간 다음 화면에서는 적은 것이 보이지 않는다. 자료를 방문자의 브라우저가 들고 다니게 해서 푼다.
1. 처음 온 방문자에게 번호를 주고, 가상 자료가 든 DB를 복사해 그 사람의 DB로 쓴다. 방문자끼리는 서로 적은 것이 보이지 않는다.
2. 방문자가 무언가를 바꾸면 그 DB는 새 판이 된다. 통째로 압축하고 암호화해 답과 한 봉투에 담고, 브라우저가 보관한다(frontend/src/visitor.ts).
3. 브라우저는 요청마다 '번호.판'을 적어 보낸다. 그 판을 모르는 서버는 자료를 달라고 답하고, 브라우저는 보관한 자료를 붙여 같은 요청을 다시 보낸다.
4. 코드를 넣은 다른 기기(휴대폰)는 코드를 만든 상담사와 같은 DB를 쓴다. 그 방문자를 모르는 서버에 닿으면 휴대폰이 잠시 뒤 다시 보낸다.
   그 뒤로는 두 기기가 같은 자료를 저마다 들고 다니므로, 자료마다 거쳐 온 판들을 함께 담는다. PC가 옛 판을 말해도 그 판에서 이어진 새 자료로 답할 수 있다.
5. 두 기기가 같은 때에 서로 다른 서버에서 고치면 자료가 갈라진다. 갈라진 자료가 한 서버에서 만나면 줄마다 나중에 고친 쪽을 남겨 합친다(merging.py).
판의 이름은 차례를 센 수가 아니라 무작위다. 두 서버가 저마다 고치면 수는 같은데 내용이 다른 판이 생겨, 옛 자료로 답하고도 모른다.

브라우저에 맡기는 자료는 서버의 키로 잠근다: 브라우저는 읽거나 고칠 수 없고 그대로 돌려줄 수만 있다.
DB 하나가 400KB, 압축하면 120KB쯤이라 통째로 실어 나른다. 자료가 크거나 여럿이 함께 고치는 서비스라면 서버들이 같이 쓰는 DB를 두어야 한다.
이 머리글을 보내지 않는 클라이언트(curl 같은 것)는 봉투를 모르므로, 서버가 처음 만든 DB로 평소처럼 답한다.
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

HEADER = "x-ieumnote-visitor"                 # 요청에 적는 '번호.판'. 처음이면 NEW
NEW = "new"
MARK = re.compile(r"[0-9a-f]{16}\.[0-9a-f]{8}")
ENVELOPE = "application/x-ieumnote-envelope"  # 봉투: [머리 길이 4바이트][머리 JSON][본문][방문자의 자료]
RESEND = "/api/trial/resend"                  # 보관한 자료를 붙여 다시 보내는 주소
ENTER = "/api/auth/trial"                     # '체험하기'와 '잠금 해제'
ANSWER, ASK, RESTART, AWAY = "answer", "ask", "restart", "away"  # 봉투의 종류: 답이 들었다, 보관한 자료를 달라, 그 자료로는 이어 갈 수 없으니 새로 시작하라, 그 코드를 만든 방문자가 이 서버에 없다
CARRIED = ("authorization", "content-type", "x-ieumnote-restored", HEADER)  # 다시 보낸 요청에서 살리는 머리글

MAX_VISITORS = 30              # 한 서버가 들고 있을 방문자. 넘으면 가장 오래 조용한 사람부터 내려놓는다(자료는 그 사람의 브라우저에 있다)
MAX_KEEP = 2_500_000           # 맡길 자료의 상한(바이트). 브라우저 저장소(5MB)와 Vercel의 요청 한도(4.5MB) 안에 든다
MAX_EDITIONS = 200             # 자료에 함께 담는, 거쳐 온 판의 수. 휴대폰으로 검사 하나를 마치는 데 서른 판쯤 지난다
KEEP_SECONDS = 12 * 3600       # 이보다 오래된 자료로는 다시 들어올 수 없다. 가상 자료의 '오늘'이 어제가 되어 있다
KEY = derive_key(DATA_KEY, b"ieumnote/visitor/v1")
AAD = b"ieumnote:visitor:v3"   # 자료의 모양이 바뀌면 올린다: 옛 모양의 자료는 열리지 않아 새로 시작한다. v2부터 거쳐 온 판들을, v3부터 줄마다 고친 때를 담는다

VisitorSession = sessionmaker(autoflush=False)   # SessionLocal과 같고, 새 줄에 서버끼리 겹치지 않는 번호를 붙이는 것만 다르다
event.listen(VisitorSession, "before_flush", number_new_rows)

_current: ContextVar["Visitor | None"] = ContextVar("visitor", default=None)


def visitor_db():
    """database.get_db를 대신한다: 지금 요청을 보낸 방문자의 DB로 세션을 연다"""
    visitor = _current.get()
    db = VisitorSession(bind=visitor.engine) if visitor else SessionLocal()
    try:
        yield db
    finally:
        db.close()


def read_database(file: Path) -> bytes:
    """DB 파일을 통째로 읽는다. SQLite에 사본을 만들게 해서 그 사본을 읽는다: 쓰는 중인 파일을 직접 읽으면 반쪽이 담길 수 있고,
    리눅스에서는 파일을 열었다 닫는 것만으로 이 프로세스의 다른 연결이 쥔 잠금이 풀린다(SQLite 문서 How To Corrupt An SQLite Database File 2.2)"""
    file.stat()   # 없는 파일이면 여기서 멈춘다. SQLite는 없는 파일을 빈 DB로 새로 만든다
    copy = file.with_name(f"{file.stem}-{secrets.token_hex(4)}.copy")
    try:
        with closing(sqlite3.connect(file)) as source, closing(sqlite3.connect(copy)) as target:
            target.execute("PRAGMA synchronous = OFF")   # 곧 지울 사본이라 디스크에 닿기를 기다리지 않는다
            source.backup(target)
        return copy.read_bytes()
    finally:
        copy.unlink(missing_ok=True)


class Visitor:
    """방문자 한 명: 번호, 처음 온 때, 그 사람의 DB 파일, 그 DB가 거쳐 온 판들(마지막이 지금 판)"""

    def __init__(self, folder: Path, content: bytes, number: str, editions: list[str], born: int):
        self.number, self.editions, self.born = number, editions, born
        self.file = folder / f"{number}-{secrets.token_hex(4)}.db"   # 되살릴 때마다 새 파일: 아직 처리 중인 앞 요청의 파일을 덮지 않는다
        self.file.write_bytes(content)
        self.engine = make_engine(f"sqlite:///{self.file.as_posix()}")
        self.busy, self.gone = 0, False   # 처리 중인 요청의 수, 이 서버가 내려놓았는가

    @property
    def mark(self) -> str:
        return f"{self.number}.{self.editions[-1]}"

    def changed(self) -> None:
        self.editions = [*self.editions[1 - MAX_EDITIONS:], new_edition()]

    def absorb(self, content: bytes, editions: list[str]) -> None:
        """다른 서버를 거쳐 온 이 방문자의 자료를 내 DB에 합친다"""
        other = self.file.with_suffix(".other")
        other.write_bytes(content)
        try:
            merge(self.file, other)
        finally:
            other.unlink()
        if self.editions[-1] in editions:   # 내 판에서 이어진 자료였다. 합친 것이 그 자료와 같다
            self.editions = editions
        else:                               # 갈라졌던 자료다. 합친 것은 양쪽의 판을 모두 거친 새 판이다
            self.editions = [*(edition for edition in editions if edition not in self.editions), *self.editions]
            self.changed()

    def has_code(self, code: str) -> bool:
        """이 방문자가 만든 실시 코드나 학급 코드인가. 살아 있는 코드인지는 라우터가 본다"""
        with self.engine.connect() as connection:
            found = connection.execute(text("SELECT 1 FROM run_codes WHERE code = :code UNION SELECT 1 FROM class_sessions WHERE code = :code"), {"code": code})
            return found.first() is not None

    def close(self) -> None:
        """내려놓는다. 처리 중인 요청이 있으면 그것이 끝날 때 파일을 지운다"""
        self.gone = True
        if self.busy == 0:
            self.engine.dispose()
            with suppress(OSError):
                self.file.unlink()


class Visitors:
    """이 서버가 지금 들고 있는 방문자들. 여러 요청이 함께 부르므로 잠금을 쥐고 고친다"""

    def __init__(self, base: Path, folder: Path, shape: str, refill: Callable[[], None]):
        """base: 가상 자료가 든 DB, shape: 표 구조의 이행 번호(다르면 옛 자료를 쓸 수 없다), refill: base를 오늘 날짜로 다시 채우는 함수"""
        self.base, self.folder, self.shape, self.refill = base, folder, shape, refill
        self.here: OrderedDict[str, Visitor] = OrderedDict()   # 방금 온 사람이 맨 뒤
        self.lock = threading.RLock()
        folder.mkdir(parents=True, exist_ok=True)
        self.make_sample()

    def make_sample(self) -> None:
        """방문자마다 복사해 줄 DB: 가상 자료가 든 DB에, 줄마다 고친 때를 적는 장치를 단 것"""
        file = self.folder / "sample.db"
        file.write_bytes(read_database(self.base))
        watch_rows(file)
        self.filled_on, self.sample = now_kst().date(), file.read_bytes()
        file.unlink()

    def take(self, path: str, body: bytes, mark: str, kept: bytes | None) -> "Visitor | str":
        """이 요청을 맡을 방문자. 다 쓰면 leave를 부른다. 이 서버가 맡을 수 없으면 봉투의 종류(ASK, RESTART, AWAY)를 돌려준다"""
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
            mine = None   # 이 서버의 자료가 거치지 않은 판이다: 그 뒤의 일은 다른 서버에서 했다
        if mine is None and kept is not None:
            mine = self.revive(kept)
            if mine is None:
                return RESTART
        code = code_in(path, body)
        foreign = code is not None and (mine is None or not mine.has_code(code))   # 내가 만든 코드가 아니다
        if foreign:
            # 코드를 입력한 다른 기기(휴대폰)는 코드를 만든 상담사 쪽 방문자의 DB로 들어간다
            other = next((one for one in reversed(self.here.values()) if one.number != number and one.has_code(code)), None)
            if other is not None:
                return other
        if mine is None and mark != NEW:
            return ASK
        if foreign:
            return AWAY   # 틀린 코드인지, 다른 서버에 있는 코드인지 이 서버는 모른다
        if mine is None or (path == ENTER and time.time() - mine.born > KEEP_SECONDS):
            return self.enter()
        return mine

    def enter(self) -> Visitor:
        """새 방문자. 서버가 켜진 뒤 날짜가 바뀌었으면 가상 자료부터 오늘 날짜로 다시 채운다"""
        if now_kst().date() != self.filled_on:
            self.refill()
            self.make_sample()
        return self._settle(Visitor(self.folder, self.sample, secrets.token_hex(8), [new_edition()], int(time.time())))

    def revive(self, kept: bytes) -> Visitor | None:
        """브라우저가 보관했던 자료로 방문자를 되살린다. 우리가 잠근 것이 아니거나 표 구조가 바뀌었으면 None"""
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
        if about["editions"][-1] not in known.editions:   # 들어 있으면 겹쳐 온 다른 요청이 먼저 가져왔거나, 다른 기기가 그 판에서 더 나아간 것이라 더할 것이 없다
            known.absorb(content, about["editions"])
        return known

    def pack(self, visitor: Visitor) -> tuple[str, bytes | None]:
        """브라우저에 맡길 (번호.판, 잠근 자료). 너무 크면 자료 없이 번호만 준다: 이 서버가 켜져 있는 동안은 이어진다"""
        editions = visitor.editions   # 읽는 사이에 다른 기기가 또 바꾸면 자료가 이 판보다 앞설 수 있다. 다음 요청에서 새 판을 받아 가므로 괜찮다
        about = {"number": visitor.number, "editions": editions, "born": visitor.born, "shape": self.shape}
        nonce = os.urandom(12)
        sealed = nonce + AESGCM(KEY).encrypt(nonce, zlib.compress(json.dumps(about).encode() + b"\n" + read_database(visitor.file)), AAD)
        return f"{visitor.number}.{editions[-1]}", sealed if len(sealed) <= MAX_KEEP else None

    def _settle(self, visitor: Visitor) -> Visitor:
        self.here[visitor.number] = visitor
        while len(self.here) > MAX_VISITORS:
            self.here.popitem(last=False)[1].close()
        return visitor


def new_edition() -> str:
    return secrets.token_hex(4)


def code_in(path: str, body: bytes) -> str | None:
    """학생 기기가 보낸 6자리 코드(POST /api/go, POST /api/class/코드/join). 그런 요청이 아니면 None"""
    code = None
    if path == "/api/go":
        with suppress(ValueError, KeyError, TypeError):
            code = str(json.loads(body)["code"])
    elif path.startswith("/api/class/") and path.endswith("/join"):
        code = path.split("/")[3]
    digits = "".join(letter for letter in code or "" if letter.isdigit())
    return digits if len(digits) == 6 else None


def wrap(head: dict, body: bytes = b"", data: bytes = b"") -> bytes:
    """봉투를 만든다. 머리에 본문의 길이를 적어 본문과 자료를 가른다"""
    top = json.dumps({**head, "size": len(body)}).encode()
    return struct.pack(">I", len(top)) + top + body + data


def unwrap(raw: bytes) -> tuple[dict, bytes, bytes]:
    start = 4 + struct.unpack_from(">I", raw)[0]
    head = json.loads(raw[4:start])
    end = start + head["size"]
    return head, raw[start:end], raw[end:]


def resent(scope, raw: bytes):
    """다시 보낸 요청에서 원래 요청과 보관했던 자료를 꺼낸다. 접속지 같은 나머지는 바깥 요청의 것을 쓴다. 모양이 틀리면 ValueError"""
    try:
        head, body, kept = unwrap(raw)
        address = urlsplit(head["path"])
        carried = [(name.lower().encode("ascii"), value.encode("latin-1")) for name, value in head["headers"] if name.lower() in CARRIED]
        inner = {**scope, "method": head["method"].upper(), "path": unquote(address.path), "raw_path": address.path.encode("ascii"), "query_string": address.query.encode("ascii")}
    except (struct.error, KeyError, TypeError, AttributeError) as wrong:
        raise ValueError("봉투의 모양이 다릅니다") from wrong
    if not inner["path"].startswith("/api/") or inner["path"] == RESEND:
        raise ValueError("API 주소가 아닙니다")
    outer = [(name, value) for name, value in scope["headers"] if name not in (b"content-length", b"content-type", b"transfer-encoding")]
    inner["headers"] = outer + carried + [(b"content-length", str(len(body)).encode())]
    return inner, body, kept


class VisitorMiddleware:
    """순수 ASGI 미들웨어: 요청마다 그 방문자의 DB를 골라 주고, 바뀐 자료를 답에 함께 담는다. 맨 바깥에 끼운다(막는 요청을 고르는 TrialMiddleware보다 먼저 봉투를 연다)"""

    def __init__(self, app, visitors: Visitors):
        self.app, self.visitors = app, visitors

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or not scope["path"].startswith("/api/") or (mark_of(scope) is None and scope["path"] != RESEND):
            await self.app(scope, receive, send)   # 화면 파일, 서버 확인, 봉투를 모르는 클라이언트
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
        """그 방문자의 DB로 요청을 처리한다. 브라우저가 아는 판과 달라졌으면 자료를 함께 담아 답한다"""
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
            return   # 답이 없다: 방문자가 먼저 끊었다
        if scope["method"] not in READS and start["status"] < 400 and not scope["path"].startswith("/api/auth/"):
            visitor.changed()   # 들어오고 나가고 잠그는 일은 접속기록만 남기므로 새 판으로 치지 않는다
        content = b"".join(chunks)
        if visitor.mark != mark:
            now, data = await run_in_threadpool(self.visitors.pack, visitor)
            if data is not None:
                headers = [(name.decode("latin-1"), value.decode("latin-1")) for name, value in start["headers"] if name != b"content-length"]
                await envelope({"kind": ANSWER, "status": start["status"], "headers": headers, "mark": now}, content, data)(scope, receive, send)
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
    """이미 읽은 본문을 앱에 한 번 다시 내준다. 그다음은 원래 통로다(연결이 끊겼는지 듣는다)"""
    waiting = [{"type": "http.request", "body": body, "more_body": False}]

    async def again():
        return waiting.pop() if waiting else await receive()

    return again
