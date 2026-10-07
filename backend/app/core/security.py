"""비밀번호와 로그인 토큰 규칙을 정하는 곳. seed와 로그인 API가 모두 여기 함수를 쓴다."""
from pwdlib import PasswordHash

# Argon2: FastAPI 공식 문서에서 권장되는 비밀번호 해시 방식
password_hash = PasswordHash.recommended()


def hash_password(password: str) -> str:
    """비밀번호 → 해시. 같은 비밀번호라도 매번 다른 해시가 나온다."""
    return password_hash.hash(password)


def verify_password(password: str, hashed: str) -> bool:
    """입력한 비밀번호가 저장된 해시와 맞는지 확인한다."""
    return password_hash.verify(password, hashed)
