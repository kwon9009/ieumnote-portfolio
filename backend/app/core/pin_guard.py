"""잠금 해제 PIN 실패 제한 (F20-b, 결정 96) — 같은 잠금 표(jti)로 PIN_MAX_FAILURES번 틀리면 그 표는 끝이고 비밀번호로만 푼다. 푼 표도 끝이다(한 번만 쓴다).

메모리에만 둔다(login_guard와 같은 까닭: 프로세스 하나, 서버를 다시 켜면 풀린다 — 그래도 표는 비밀번호로 로그인한 지 SESSION_MAX_MINUTES면 만료된다).
항목은 표의 만료(exp, epoch 초)까지만 뜻이 있어 1000개가 넘으면 만료된 것을 한꺼번에 치운다. 표는 로그인한 상담사만 받으니 바깥에서 항목을 불릴 수는 없다.
"""
import time

from .config import PIN_MAX_FAILURES

MAX_TRACKED = 1000

_entries: dict[str, tuple[int, float]] = {}  # 표의 jti → (틀린 횟수, 표 만료 epoch 초). 끝난 표는 횟수가 PIN_MAX_FAILURES 이상


def _now() -> float:
    return time.time()  # 시험에서 바꿔 끼운다


def _sweep() -> None:
    """만료된 표의 항목을 전부 치운다."""
    now = _now()
    for key in [key for key, (_, exp) in _entries.items() if exp <= now]:
        del _entries[key]


def failures(jti: str) -> int:
    entry = _entries.get(jti)
    return entry[0] if entry else 0


def is_burned(jti: str) -> bool:
    """이 표로는 더 풀 수 없나 — 너무 많이 틀렸거나 이미 한 번 썼다."""
    return failures(jti) >= PIN_MAX_FAILURES


def record_failure(jti: str, exp: float) -> int:
    """틀린 횟수를 하나 올리고 돌려준다."""
    if len(_entries) >= MAX_TRACKED:
        _sweep()
    count = failures(jti) + 1
    _entries[jti] = (count, float(exp))
    return count


def burn(jti: str, exp: float) -> None:
    """표를 끝낸다 — 푼 뒤(한 번만 쓴다) 또는 너무 많이 틀린 뒤."""
    if len(_entries) >= MAX_TRACKED:
        _sweep()
    _entries[jti] = (PIN_MAX_FAILURES, float(exp))


def reset() -> None:
    """시험용 — 전부 지운다."""
    _entries.clear()
