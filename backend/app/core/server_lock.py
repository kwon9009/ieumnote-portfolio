"""같은 DB로 서버를 두 개 켜지 못하게 하는 파일 잠금.

서버가 켜져 있는 동안 쥐고 있고, 복원 명령은 이 잠금을 얻어야 DB를 바꾼다. 프로세스가 끝나면 OS가 푼다.
잠금 파일은 지우지 않는다. 지우면 두 프로세스가 서로 다른 파일을 잠글 수 있다.
"""
import multiprocessing
import os
import time
from pathlib import Path

from .clock import now_kst

SERVER_WAIT = 5.0  # 초. Windows는 끝난 프로세스의 잠금이 늦게 풀리기도 한다


class Held(Exception):
    """다른 프로세스가 잠금을 쥐고 있다."""

    def __init__(self, who: str = ""):
        self.who = who
        super().__init__(who)


def lock_file(db_file: Path) -> Path:
    """DB 옆의 잠금 파일. 링크를 풀어 늘 같은 경로를 쓴다."""
    real = Path(os.path.realpath(db_file))
    return real.with_name(real.name + ".server-lock")


def hold(db_file: Path, wait: float = 0.0, role: str = "서버") -> int | None:
    """잠금을 얻는다. 잠금 파일을 만들 권한이 없으면 None."""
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
        os.close(fd)


def holder(db_file: Path) -> str:
    """잠금을 쥔 프로세스가 적어 둔 내용."""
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
            os.lseek(fd, 0, os.SEEK_SET)  # 파일이 비어 있어도 첫 바이트는 잠글 수 있다
            msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        return False
    return True


def _note(fd: int, role: str) -> None:
    """잠근 프로세스의 이름, PID, 시각을 적는다. 0번 바이트는 잠금 자리로 비워 둔다."""
    try:
        parent = multiprocessing.parent_process()  # --reload로 켜면 감시 프로세스가 따로 있다
        watcher = f"(감시 PID {parent.pid})" if parent is not None else ""
        text = f"{role} PID {os.getpid()}{watcher}, {now_kst():%m-%d %H:%M}부터".encode("utf-8")
        os.lseek(fd, 1, os.SEEK_SET)
        os.write(fd, text)
        os.ftruncate(fd, 1 + len(text))
    except OSError:
        pass
