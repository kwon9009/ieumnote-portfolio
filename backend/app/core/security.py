"""비밀번호와 로그인 토큰 규칙을 정하는 곳. seed와 로그인 API가 모두 여기 함수를 쓴다."""
from datetime import datetime, timedelta, timezone  # 날짜와 시간을 다루는 데 사용

import jwt  # JWT 토큰을 생성하고 검증하는 데 사용
from pwdlib import PasswordHash

from .config import ACCESS_TOKEN_EXPIRE_MINUTES, JWT_SECRET  # 환경변수에서 읽은 설정값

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

def create_access_token(counselor_id: int, expires_delta: timedelta | None = None) -> str:
    """상담사 번호와 만료 시각을 담고, 비밀키로 토큰을 찍은 로그인 토큰을 만듦"""
    if expires_delta is None:
        expires_delta = timedelta(minutes=ACCESS_TOKEN_EXPIRE_MINUTES)  # timedelta는 시각 차이를 나타내는 객체. minutes=480이면 8시간 뒤를 의미
    payload = {
        "sub": str(counselor_id),   # 누구의 토큰인지. PyJWT 규칙상 문자열로 넣어야 함. 숫자 그대로 넣으면 해독할 때 거부됨
        "exp": datetime.now(timezone.utc) + expires_delta,  # 언제까지 유효한지 (UTC 기준)
    }
    return jwt.encode(payload, JWT_SECRET, algorithm=ALGORITHM) # payload : 토큰에 담을 정보, JWT_SECRET : 비밀키, algorithm : 토큰 찍는 방식

def decode_access_token(token: str) -> int | None:  # token: str : 로그인 토큰 문자열, 반환값 : 상담사 번호(int) 또는 None
    """토큰의 도장과 만료를 확인하고 상담사 번호를 꺼낸다. 위조,만료,형식 오류면 None을 반환"""
    try:
        payload = jwt.decode(
            token, JWT_SECRET,
            algorithms=[ALGORITHM],  # 이 방식으로 찍힌 토큰만 허용. 다른 방식으로 찍힌 토큰은 거부
            options={"require": ["exp", "sub"]},  # exp와 sub가 없으면 거부. exp는 만료 시각, sub는 상담사 번호
        )
    except jwt.InvalidTokenError:  # 위조, 만료, 형식 오류 등 토큰이 유효하지 않으면 여기로 들어옴
        return None
    try:
        return int(payload["sub"])  # 상담사 번호를 꺼내서 반환. str → int로 변환
    except (TypeError, ValueError):  # 번호가 아닌 sub — 우리 비밀키로 찍혔더라도 이상한 토큰. 500 대신 '로그인 안 됨'으로 (2026-10-22 재검토)
        return None

# 없는 이메일로 로그인할 때도 같은 시간이 걸리게, 비교용으로 쓰는 가짜 해시 (로그인 API에서 사용)
DUMMY_HASH = hash_password("dummy-password-for-timing")
