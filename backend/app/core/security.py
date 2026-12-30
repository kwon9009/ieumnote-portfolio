"""비밀번호 해시와 로그인 토큰."""

import secrets
from datetime import UTC, datetime, timedelta

import jwt
from pwdlib import PasswordHash

from .config import ACCESS_TOKEN_EXPIRE_MINUTES, JWT_SECRET, SESSION_MAX_MINUTES

# Argon2. FastAPI 문서에서 권장하는 방식
password_hash = PasswordHash.recommended()

ALGORITHM = "HS256"


def hash_password(password: str) -> str:
    return password_hash.hash(password)


def verify_password(password: str, hashed: str) -> bool:
    return password_hash.verify(password, hashed)


def create_access_token(
    counselor_id: int, expires_delta: timedelta | None = None, auth_time: datetime | None = None
) -> str:
    """로그인 토큰을 만든다.

    auth_time은 비밀번호로 로그인한 시각이고 갱신해도 바뀌지 않는다.
    """
    if expires_delta is None:
        expires_delta = timedelta(minutes=ACCESS_TOKEN_EXPIRE_MINUTES)
    now = datetime.now(UTC)
    started = auth_time or now
    payload = {
        "sub": str(counselor_id),  # PyJWT는 문자열만 받는다
        "iat": now,
        "auth_time": int(started.timestamp()),  # 등록된 클레임이 아니라서 PyJWT가 숫자로 바꿔 주지 않는다
        "exp": min(now + expires_delta, started + timedelta(minutes=SESSION_MAX_MINUTES)),
    }
    return jwt.encode(payload, JWT_SECRET, algorithm=ALGORITHM)


def decode_access_token_payload(token: str) -> dict | None:
    """서명과 만료를 확인하고 내용을 돌려준다. 유효하지 않으면 None."""
    try:
        return jwt.decode(
            token,
            JWT_SECRET,
            algorithms=[ALGORITHM],
            options={
                "require": ["exp", "sub"],
                # PC 시계가 인터넷 시각에 맞춰 조금 뒤로 돌아가면 방금 만든 토큰이 거절될 수 있다
                "verify_iat": False,
            },
        )
    except jwt.InvalidTokenError:
        return None


def session_started_at(payload: dict) -> datetime:
    """비밀번호로 로그인한 시각. auth_time이 없는 옛 토큰은 발급 시각을 쓴다."""
    seconds = payload.get("auth_time") or payload.get("iat")
    if isinstance(seconds, (int, float)):
        return datetime.fromtimestamp(seconds, tz=UTC)
    return datetime.now(UTC)


def decode_access_token(token: str) -> int | None:
    """토큰을 확인하고 상담사 번호를 꺼낸다."""
    payload = decode_access_token_payload(token)
    if payload is None or payload.get("scope") is not None:  # 학생 기기용 토큰은 받지 않는다
        return None
    try:
        return int(payload["sub"])
    except (TypeError, ValueError):
        return None


# 없는 이메일로 로그인해도 걸리는 시간이 같도록 비교에 쓰는 해시
DUMMY_HASH = hash_password("dummy-password-for-timing")


def create_take_token(run_id: int, key: str, expires_at: datetime) -> str:
    """학생 기기용 토큰. 검사 하나에만 쓸 수 있고 상담사 API에서는 통하지 않는다."""
    payload = {"sub": str(run_id), "scope": "take", "key": key, "iat": datetime.now(UTC), "exp": expires_at}
    return jwt.encode(payload, JWT_SECRET, algorithm=ALGORITHM)


def decode_take_token(token: str) -> tuple[int, str] | None:
    """(실시 번호, 코드의 무작위 값). 유효하지 않으면 None."""
    payload = decode_access_token_payload(token)
    if payload is None or payload.get("scope") != "take":
        return None
    try:
        return int(payload["sub"]), str(payload["key"])
    except (KeyError, TypeError, ValueError):
        return None


def create_lock_token(counselor_id: int, auth_time: datetime, expires_at: datetime) -> str:
    """화면을 잠글 때 주는 토큰. PIN으로 풀 때 확인한다."""
    payload = {
        "sub": str(counselor_id),
        "scope": "lock",
        "jti": secrets.token_urlsafe(16),
        "auth_time": int(auth_time.timestamp()),
        "iat": datetime.now(UTC),
        "exp": expires_at,
    }
    return jwt.encode(payload, JWT_SECRET, algorithm=ALGORITHM)


def decode_lock_token(token: str) -> dict | None:
    """잠금 토큰의 내용. 유효하지 않으면 None."""
    payload = decode_access_token_payload(token)
    if payload is None or payload.get("scope") != "lock" or not isinstance(payload.get("jti"), str):
        return None
    try:
        int(payload["sub"])
    except (TypeError, ValueError):
        return None
    return payload
