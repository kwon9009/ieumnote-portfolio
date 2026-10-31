"""같은 DB로 켠 서버는 하나만 (F5-2c) — DB 옆 '<DB 파일 이름>.server-lock'을 잠근다.

서버(lifespan)는 DB에 붙기 전에 잡아 켜져 있는 동안 쥐고, 복구 명령(python -m app.restore … --yes)은 이것을 잡아야 DB를 바꾼다 —
켜진 서버 밑에서 DB를 바꾸지 않게, 복구하는 동안 서버가 DB 파일을 열지도 만들지도 않게. 잠금은 프로세스가 끝나면 OS가 푼다(죽어도 남지 않는다).
파일은 지우지 않는다 — 지우면 두 프로세스가 서로 다른 파일을 잠글 수 있다. 잠그는 자리는 늘 첫 바이트(잠그기 전에 위치를 0으로),
쥔 쪽은 그 뒤(1번 바이트부터)에 '무엇 · PID · 시각'을 적는다 — 거절된 쪽이 누가 쥐었는지 알려 줄 수 있게(잠근 바이트는 남이 읽지 못한다).
uvicorn --reload면 포트를 쥔 감시 프로세스의 PID도 적는다 — 창 없이 끌 때 감시 쪽부터 끄라고 알려 주게(restore._stop_hint).
윈도는 msvcrt.locking(1바이트), 리눅스는 fcntl.flock — 둘 다 같은 프로세스에서 따로 연 것끼리도 막는다(테스트가 한 프로세스에서 확인한다).
열기 실패(권한)와 잠그기 실패(쥔 곳이 있음)는 다르다: 열기 실패는 None(서버는 경고 뒤 서고, 복구는 멈춘다), 잠그기 실패는 Held —
윈도는 잠금 충돌도 PermissionError라 열기와 잠그기를 따로 잡는다.
"""
import multiprocessing
import os
import time
from pathlib import Path

from .clock import now_kst

SERVER_WAIT = 5.0   # 서버가 켜질 때 기다리는 한도(초) — 윈도는 끝난 프로세스의 잠금이 풀리는 데 시간이 걸릴 수 있다(--reload가 일하는 프로세스를 바꿀 때)


class Held(Exception):
    """다른 곳이 쥐고 있다 — 켜진 서버 또는 복구 중. who: 쥔 쪽이 적어 둔 한 줄(무엇 · PID · 시각), 모르면 빈 글자"""

    def __init__(self, who: str = ""):
        self.who = who
        super().__init__(who)


def lock_file(db_file: Path) -> Path:
    """DB 옆 잠금 파일 — 링크 · 정션을 푼 실제 경로로(서버와 명령이 늘 같은 파일을 보게)"""
    real = Path(os.path.realpath(db_file))
    return real.with_name(real.name + ".server-lock")


def hold(db_file: Path, wait: float = 0.0, role: str = "서버") -> int | None:
    """잠근다 — 놓을 때 release()에 줄 값. 잠금 파일을 만들 수 없으면(권한) None(경고 · 거절은 부르는 쪽이).
    다른 곳이 쥐고 있으면 wait초까지 0.1초마다 다시 보고 Held(쥔 쪽이 적어 둔 한 줄과 함께)"""
    try:
        fd = os.open(lock_file(db_file), os.O_RDWR | os.O_CREAT, 0o600)
    except OSError:
        return None
    deadline = time.monotonic() + wait
    while not _try(fd):
        if time.monotonic() >= deadline:
            os.close(fd)
            raise Held(holder(db_file))
        time.sleep(0.1)
    _note(fd, role)
    return fd


def release(fd: int | None) -> None:
    """놓는다(None이면 할 일 없음)"""
    if fd is None:
        return
    try:
        if os.name == "nt":
            import msvcrt
            os.lseek(fd, 0, os.SEEK_SET)
            msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)
    except OSError:
        pass
    finally:
        os.close(fd)   # 리눅스 flock은 닫으면 풀린다


def holder(db_file: Path) -> str:
    """쥔 쪽이 적어 둔 한 줄(1번 바이트부터) — 못 읽으면 빈 글자"""
    try:
        with open(lock_file(db_file), "rb") as handle:
            handle.seek(1)
            return handle.read(200).decode("utf-8", "replace").strip("\x00 \r\n")
    except OSError:
        return ""


def _try(fd: int) -> bool:
    try:
        if os.name == "nt":
            import msvcrt
            os.lseek(fd, 0, os.SEEK_SET)   # 늘 같은 첫 바이트를 잠근다(파일이 비어 있어도 된다)
            msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:   # 윈도 PermissionError · 리눅스 BlockingIOError — 쥔 곳이 있다
        return False
    return True


def _note(fd: int, role: str) -> None:
    """잠근 뒤 '무엇 · PID · 시각'을 1번 바이트부터 적는다(0번 바이트는 잠금 자리). 못 적어도 잠금은 그대로"""
    try:
        parent = multiprocessing.parent_process()   # --reload · --workers로 띄운 프로세스면 띄운 쪽(감시 프로세스)
        watcher = f"(감시 PID {parent.pid})" if parent is not None else ""
        text = f"{role} PID {os.getpid()}{watcher} · {now_kst():%m-%d %H:%M}부터".encode("utf-8")
        os.lseek(fd, 1, os.SEEK_SET)
        os.write(fd, text)
        os.ftruncate(fd, 1 + len(text))
    except OSError:
        pass
