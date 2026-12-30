"""비밀번호와 로그인 토큰 규칙을 정하는 곳. seed와 로그인 API가 모두 여기 함수를 쓴다."""
import secrets  # 잠금 표마다 다른 값(jti, F20-b)
from datetime import datetime, timedelta, timezone  # 날짜와 시간을 다루는 데 사용

import jwt  # JWT 토큰을 생성하고 검증하는 데 사용
from pwdlib import PasswordHash

from .config import ACCESS_TOKEN_EXPIRE_MINUTES, JWT_SECRET, SESSION_MAX_MINUTES  # 환경변수에서 읽은 설정값

# Argon2: FastAPI 공식 문서에서 권장되는 비밀번호 해시 방식
password_hash = PasswordHash.recommended()

# 토큰 방식 : 비밀키 하나로 찍고, 같은 비밀키로 확인
ALGORITHM = "HS256"  # 토큰을 찍고 확인할 때 쓸 알고리즘. HS256은 대칭키 방식. 공개키/개인키 방식은 RS256

def hash_password(password: str) -> str:
    """비밀번호 → 해시. 같은 비밀번호라도 매번 다른 해시가 나온다."""
    return password_hash.hash(password)


def verify_password(password: str, hashed: str) -> bool:
    """입력한 비밀번호가 저장된 해시와 맞는지 확인한다."""
    return password_hash.verify(password, hashed)

def create_access_token(counselor_id: int, expires_delta: timedelta | None = None, auth_time: datetime | None = None) -> str:
    """상담사 번호와 만료 시각을 담고, 비밀키로 토큰을 찍은 로그인 토큰을 만듦.
    auth_time: 비밀번호로 처음 로그인한 시각 — 갱신(refresh)이 이어받는다. 없으면 지금(= 비밀번호 로그인).
    만료는 '지금 + 수명'과 '처음 로그인 + SESSION_MAX_MINUTES' 중 이른 쪽 — 갱신을 아무리 해도 그 상한을 넘기지 못한다 (P5-3 검토)."""
    if expires_delta is None:
        expires_delta = timedelta(minutes=ACCESS_TOKEN_EXPIRE_MINUTES)  # timedelta는 시각 차이를 나타내는 객체. minutes=480이면 8시간 뒤를 의미
    now = datetime.now(timezone.utc)
    started = auth_time or now
    payload = {
        "sub": str(counselor_id),   # 누구의 토큰인지. PyJWT 규칙상 문자열로 넣어야 함. 숫자 그대로 넣으면 해독할 때 거부됨
        "iat": now,                 # 언제 찍었는지 — 화면이 '절반이 지났으면 새 토큰을 받자'를 판단하는 기준 (P5-3)
        "auth_time": int(started.timestamp()),  # 등록 항목(iat · exp)이 아니라 PyJWT가 바꿔 주지 않으니 초 단위 숫자로 직접
        "exp": min(now + expires_delta, started + timedelta(minutes=SESSION_MAX_MINUTES)),  # 언제까지 유효한지 (UTC 기준)
    }
    return jwt.encode(payload, JWT_SECRET, algorithm=ALGORITHM) # payload : 토큰에 담을 정보, JWT_SECRET : 비밀키, algorithm : 토큰 찍는 방식


def decode_access_token_payload(token: str) -> dict | None:
    """토큰의 도장과 만료를 확인하고 담긴 내용을 돌려준다. 위조 · 만료 · 형식 오류면 None."""
    try:
        return jwt.decode(
            token, JWT_SECRET,
            algorithms=[ALGORITHM],  # 이 방식으로 찍힌 토큰만 허용. 다른 방식으로 찍힌 토큰은 거부
            options={
                "require": ["exp", "sub"],  # exp와 sub가 없으면 거부. exp는 만료 시각, sub는 상담사 번호
                "verify_iat": False,  # 찍은 시각(iat)이 앞날이어도 받는다. 컴퓨터가 인터넷 시각에 맞춰 시계를 1, 2초 뒤로 돌리면 방금 찍은 토큰이 그렇게 된다
            },
        )
    except jwt.InvalidTokenError:  # 위조, 만료, 형식 오류 등 토큰이 유효하지 않으면 여기로 들어옴
        return None


def session_started_at(payload: dict) -> datetime:
    """이 토큰의 세션이 비밀번호로 시작된 시각. 옛 토큰(auth_time 없음)은 찍은 시각으로, 그것도 없으면 지금으로."""
    seconds = payload.get("auth_time") or payload.get("iat")
    if isinstance(seconds, (int, float)):
        return datetime.fromtimestamp(seconds, tz=timezone.utc)
    return datetime.now(timezone.utc)


def decode_access_token(token: str) -> int | None:  # token: str : 로그인 토큰 문자열, 반환값 : 상담사 번호(int) 또는 None
    """토큰의 도장과 만료를 확인하고 상담사 번호를 꺼낸다. 위조,만료,형식 오류면 None을 반환"""
    payload = decode_access_token_payload(token)
    if payload is None or payload.get("scope") is not None:  # 학생 기기의 실시 토큰(scope take, F6)은 상담사 토큰이 아니다
        return None
    try:
        return int(payload["sub"])  # 상담사 번호를 꺼내서 반환. str → int로 변환
    except (TypeError, ValueError):  # 번호가 아닌 sub — 우리 비밀키로 찍혔더라도 이상한 토큰. 500 대신 '로그인 안 됨'으로 (2026-10-22 재검토)
        return None

# 없는 이메일로 로그인할 때도 같은 시간이 걸리게, 비교용으로 쓰는 가짜 해시 (로그인 API에서 사용)
DUMMY_HASH = hash_password("dummy-password-for-timing")


# ── 학생 기기의 실시 토큰 (F6) ──

def create_take_token(run_id: int, key: str, expires_at: datetime) -> str:
    """코드를 연 학생 기기에 주는 토큰: 실시 하나(sub) · 코드 줄의 무작위 값(key) · 만료. scope가 take라 상담사 주소에선 통하지 않는다."""
    payload = {"sub": str(run_id), "scope": "take", "key": key, "iat": datetime.now(timezone.utc), "exp": expires_at}
    return jwt.encode(payload, JWT_SECRET, algorithm=ALGORITHM)


def decode_take_token(token: str) -> tuple[int, str] | None:
    """실시 토큰에서 (실시 번호, 코드 줄의 무작위 값). 상담사 토큰 · 위조 · 만료면 None."""
    payload = decode_access_token_payload(token)
    if payload is None or payload.get("scope") != "take":
        return None
    try:
        return int(payload["sub"]), str(payload["key"])
    except (KeyError, TypeError, ValueError):
        return None


# ── 잠금 표 (F20-b, 결정 96) ──

def create_lock_token(counselor_id: int, auth_time: datetime, expires_at: datetime) -> str:
    """잠글 때 브라우저에 주는 표: 상담사 번호(sub) · 비밀번호로 로그인한 시각(auth_time) · 표마다 다른 값(jti) · 만료(세션 상한).
    scope가 lock이라 상담사 주소에선 통하지 않는다(decode_access_token이 scope 있는 토큰을 거른다). PIN과 함께 내면 새 로그인 토큰을 준다(routers/auth.unlock)."""
    payload = {"sub": str(counselor_id), "scope": "lock", "jti": secrets.token_urlsafe(16), "auth_time": int(auth_time.timestamp()),
               "iat": datetime.now(timezone.utc), "exp": expires_at}
    return jwt.encode(payload, JWT_SECRET, algorithm=ALGORITHM)


def decode_lock_token(token: str) -> dict | None:
    """잠금 표의 내용(sub · jti · auth_time · exp). 상담사 토큰 · 실시 토큰 · 위조 · 만료면 None."""
    payload = decode_access_token_payload(token)
    if payload is None or payload.get("scope") != "lock" or not isinstance(payload.get("jti"), str):
        return None
    try:
        int(payload["sub"])
    except (TypeError, ValueError):
        return None
    return payload
