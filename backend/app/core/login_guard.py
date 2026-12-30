"""로그인 실패 제한. 같은 이메일로 여러 번 틀리면 잠시 막는다.

학교에서는 여러 PC가 같은 IP로 보여(NAT) IP가 아니라 이메일을 기준으로 센다.
서버 프로세스가 하나라서 메모리에만 두고, 서버를 다시 켜면 풀린다.
"""

import hashlib
import math
import time

from .config import LOGIN_LOCK_MINUTES, LOGIN_MAX_FAILURES

LOGIN_MAX_TRACKED = 1000  # 이보다 많아지면 만료된 항목을 한꺼번에 지운다
# IP 하나가 접속기록에 남길 수 있는 실패 수. 이메일을 바꿔 가며 기록을 늘리는 것을 막는다
FAILURE_RECORDS_PER_IP = LOGIN_MAX_FAILURES * 5

_failures: dict[str, list[float]] = {}  # 이메일 해시별 실패 시각들 (time.monotonic)
_records: dict[str, list[float]] = {}  # IP별로 접속기록에 남긴 실패 시각들


def _now() -> float:
    return time.monotonic()


def _key(email: str) -> str:
    return hashlib.sha256(email.strip().lower().encode()).hexdigest()


def _cutoff() -> float:
    return _now() - LOGIN_LOCK_MINUTES * 60


def _recent(email: str) -> list[float]:
    """잠금 시간 안의 실패만 남긴다."""
    key = _key(email)
    cutoff = _cutoff()
    kept = [when for when in _failures.get(key, []) if when > cutoff]
    if kept:
        _failures[key] = kept
    else:
        _failures.pop(key, None)
    return kept


def _sweep(table: dict[str, list[float]] = _failures) -> None:
    """만료된 항목을 지운다."""
    cutoff = _cutoff()
    for key in list(table):
        if not any(when > cutoff for when in table[key]):
            del table[key]


def is_locked(email: str) -> bool:
    return len(_recent(email)) >= LOGIN_MAX_FAILURES


def retry_after(email: str) -> int:
    """몇 초 뒤에 다시 시도할 수 있는가. 막혀 있지 않으면 0."""
    recent = _recent(email)
    if len(recent) < LOGIN_MAX_FAILURES:
        return 0
    return max(1, math.ceil(recent[-LOGIN_MAX_FAILURES] + LOGIN_LOCK_MINUTES * 60 - _now()))


def record_failure(email: str) -> None:
    if len(_failures) >= LOGIN_MAX_TRACKED:
        _sweep()
    kept = _recent(email)
    kept.append(_now())
    _failures[_key(email)] = kept


def clear(email: str) -> None:
    """로그인에 성공하면 실패 기록을 지운다."""
    _failures.pop(_key(email), None)


def may_record_failure(ip: str | None) -> bool:
    """이 IP의 실패를 접속기록에 남겨도 되는가."""
    if len(_records) >= LOGIN_MAX_TRACKED:
        _sweep(_records)
    key = ip or "-"
    cutoff = _cutoff()
    kept = [when for when in _records.get(key, []) if when > cutoff]
    if len(kept) >= FAILURE_RECORDS_PER_IP:
        _records[key] = kept
        return False
    kept.append(_now())
    _records[key] = kept
    return True
