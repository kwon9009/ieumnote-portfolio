"""잠금 해제 PIN 실패 제한 (F20-b · F20-c, 결정 96).

두 군데서 쓴다. 열쇠(key)만 다르고 세는 방식은 같다 — PIN_MAX_FAILURES번 틀리면 그 열쇠는 만료(exp)까지 막힌다.
  - 잠금 풀기(routers/auth.unlock): 열쇠 = 잠금 표의 jti, 만료 = 표의 만료. 막힌 표는 비밀번호로만 푼다. 푼 표도 끝낸다(burn, 한 번만 쓴다).
  - PIN 바꾸기 · 없애기(routers/accounts): 열쇠 = "change:<상담사 번호>", 만료 = 지금 + LOGIN_LOCK_MINUTES. 막힌 동안은 계정 비밀번호만 받는다 —
    열어 둔 화면에서 네 자리 숫자를 차례로 넣어 지금 PIN을 알아내지 못하게.

메모리에만 둔다(login_guard와 같은 까닭: 프로세스 하나, 서버를 다시 켜면 풀린다 — 그래도 잠금 표는 비밀번호로 로그인한 지 SESSION_MAX_MINUTES면 만료된다).
항목은 만료까지만 뜻이 있다: 읽을 때 만료된 것은 지우고, 1000개가 넘으면 만료된 것을 한꺼번에 치운다. 열쇠는 로그인한 상담사만 만들 수 있으니 바깥에서 항목을 불릴 수는 없다.
"""
import time

from .config import PIN_MAX_FAILURES

MAX_TRACKED = 1000

_entries: dict[str, tuple[int, float]] = {}  # 열쇠 → (틀린 횟수, 만료 epoch 초). 막힌 열쇠는 횟수가 PIN_MAX_FAILURES 이상


def now() -> float:
    return _now()


def _now() -> float:
    return time.time()  # 시험에서 바꿔 끼운다


def _sweep() -> None:
    """만료된 항목을 전부 치운다."""
    current = _now()
    for key in [key for key, (_, exp) in _entries.items() if exp <= current]:
        del _entries[key]


def failures(key: str) -> int:
    """지금까지 틀린 횟수 — 만료된 항목은 지우고 0."""
    entry = _entries.get(key)
    if entry is None:
        return 0
    if entry[1] <= _now():
        del _entries[key]
        return 0
    return entry[0]


def is_burned(key: str) -> bool:
    """이 열쇠로는 더 시도할 수 없나 — 너무 많이 틀렸거나(만료 전까지) 이미 한 번 쓴 표다."""
    return failures(key) >= PIN_MAX_FAILURES


def record_failure(key: str, exp: float) -> int:
    """틀린 횟수를 하나 올리고 돌려준다."""
    if len(_entries) >= MAX_TRACKED:
        _sweep()
    count = failures(key) + 1
    _entries[key] = (count, float(exp))
    return count


def burn(key: str, exp: float) -> None:
    """열쇠를 끝낸다 — 푼 잠금 표(한 번만 쓴다)."""
    if len(_entries) >= MAX_TRACKED:
        _sweep()
    _entries[key] = (PIN_MAX_FAILURES, float(exp))


def clear(key: str) -> None:
    """맞게 넣었으면 그 열쇠의 실패 기록을 지운다."""
    _entries.pop(key, None)


def reset() -> None:
    """시험용 — 전부 지운다."""
    _entries.clear()
