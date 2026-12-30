"""PIN 실패 제한. PIN_MAX_FAILURES번 틀리면 그 key는 만료될 때까지 막힌다.

- 잠금 해제: key는 잠금 토큰의 jti. 막히면 비밀번호로만 풀 수 있다.
- PIN 변경: key는 'change:<상담사 번호>'. 열린 화면에서 PIN을 하나씩 맞혀 보는 것을 막는다.
"""

import time

from .config import PIN_MAX_FAILURES

MAX_TRACKED = 1000

_entries: dict[str, tuple[int, float]] = {}  # key별 (틀린 횟수, 만료 시각)


def now() -> float:
    return _now()


def _now() -> float:
    return time.time()


def _sweep() -> None:
    """만료된 항목을 지운다."""
    current = _now()
    for key in [key for key, (_, exp) in _entries.items() if exp <= current]:
        del _entries[key]


def failures(key: str) -> int:
    """지금까지 틀린 횟수."""
    entry = _entries.get(key)
    if entry is None:
        return 0
    if entry[1] <= _now():
        del _entries[key]
        return 0
    return entry[0]


def is_burned(key: str) -> bool:
    """더 시도할 수 없는가."""
    return failures(key) >= PIN_MAX_FAILURES


def record_failure(key: str, exp: float) -> int:
    """틀린 횟수를 하나 올린다."""
    if len(_entries) >= MAX_TRACKED:
        _sweep()
    count = failures(key) + 1
    _entries[key] = (count, float(exp))
    return count


def burn(key: str, exp: float) -> None:
    """이미 쓴 잠금 토큰을 다시 쓰지 못하게 막는다."""
    if len(_entries) >= MAX_TRACKED:
        _sweep()
    _entries[key] = (PIN_MAX_FAILURES, float(exp))


def clear(key: str) -> None:
    """맞게 입력하면 실패 기록을 지운다."""
    _entries.pop(key, None)


def reset() -> None:
    """테스트용."""
    _entries.clear()
