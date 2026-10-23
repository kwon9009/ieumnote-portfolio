"""로그인 실패 제한 (P5 점검 2) — 같은 이메일로 짧은 시간에 여러 번 틀리면 잠시 막는다.

메모리에만 둔다: 설치형 · 시연 서버는 프로세스 하나(uvicorn --workers 없이)라 충분하고, 서버를 다시 켜면 풀린다.
이메일 기준이라 남이 일부러 틀려 상담사를 잠글 수는 있다(15분) — 학교 상담실 PC에선 받아들일 만한 수준. IP 기준은 학교망이 NAT라 모두 같은 IP로 보여 쓰지 않는다.
키는 이메일의 해시(길이 64 고정) — 긴 이메일로 메모리를 채우지 못하게. 항목은 실패가 남아 있을 때만 두고, 1000개가 넘으면 만료된 것을 한꺼번에 치운다.
"""
import hashlib
import math
import time

from .config import LOGIN_LOCK_MINUTES, LOGIN_MAX_FAILURES

LOGIN_MAX_TRACKED = 1000  # 이 이상 쌓이면 만료 항목을 한꺼번에 치운다 (인터넷에 열린 시연 서버에서 다른 이메일로 계속 틀려도 메모리가 줄지 않던 문제)

_failures: dict[str, list[float]] = {}  # 이메일 해시 → 잠금 시간 안의 실패 시각들 (단조 시계 초, 오름차순)


def _now() -> float:
    return time.monotonic()  # 시험에서 바꿔 끼운다


def _key(email: str) -> str:
    return hashlib.sha256(email.strip().lower().encode()).hexdigest()


def _cutoff() -> float:
    return _now() - LOGIN_LOCK_MINUTES * 60


def _recent(email: str) -> list[float]:
    """잠금 시간 안의 실패만. 하나도 없으면 항목 자체를 지운다 — 읽기만으로 항목이 생기지 않게."""
    key = _key(email)
    cutoff = _cutoff()
    kept = [when for when in _failures.get(key, []) if when > cutoff]
    if kept:
        _failures[key] = kept
    else:
        _failures.pop(key, None)
    return kept


def _sweep() -> None:
    """만료된 항목을 전부 치운다."""
    cutoff = _cutoff()
    for key in list(_failures):
        if not any(when > cutoff for when in _failures[key]):
            del _failures[key]


def is_locked(email: str) -> bool:
    return len(_recent(email)) >= LOGIN_MAX_FAILURES


def retry_after(email: str) -> int:
    """잠겨 있을 때 몇 초 뒤에 풀리나 (429의 Retry-After · 안내 문구용). 잠기지 않았으면 0."""
    recent = _recent(email)
    if len(recent) < LOGIN_MAX_FAILURES:
        return 0
    return max(1, math.ceil(recent[-LOGIN_MAX_FAILURES] + LOGIN_LOCK_MINUTES * 60 - _now()))


def record_failure(email: str) -> None:
    if len(_failures) >= LOGIN_MAX_TRACKED:
        _sweep()
    kept = _recent(email)
    kept.append(_now())
    _failures[_key(email)] = kept  # _recent가 빈 항목을 지우므로 여기서 꼭 다시 둔다


def clear(email: str) -> None:
    """로그인에 성공하면 그 이메일의 실패 기록을 지운다."""
    _failures.pop(_key(email), None)
