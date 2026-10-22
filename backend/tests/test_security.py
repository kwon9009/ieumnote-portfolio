from datetime import datetime, timedelta, timezone

import jwt

from app.core.config import JWT_SECRET
from app.core.security import (
    create_access_token,
    decode_access_token,
    hash_password,
    verify_password,
)

# -- 비밀번호 테스트 --
def test_hash_is_not_the_password():
    hashed = hash_password("maum1234!")

    assert hashed != "maum1234!"
    assert hashed.startswith("$argon2id$")


def test_same_password_gives_different_hash():
    assert hash_password("maum1234!") != hash_password("maum1234!")


def test_verify_password():
    hashed = hash_password("maum1234!")

    assert verify_password("maum1234!", hashed) is True
    assert verify_password("maum1234", hashed) is False


# -- 토큰 테스트 --
def test_token_roundtrip():
    """토큰을 만들고, 그 토큰을 확인해서 상담사 번호를 꺼내는 과정이 잘 되는지 확인"""
    token = create_access_token(7)

    assert decode_access_token(token) == 7

def test_token_holds_only_number_and_expiry():
    """토큰에 상담사 번호와 만료 시각만 들어 있는지 확인"""
    token = create_access_token(7)
    payload = jwt.decode(token, options={"verify_signature": False})  # 토큰의 도장은 확인하지 않고, 내용만 확인

    assert set(payload) == {"sub", "exp"}  # 토큰에 담긴 정보가 상담사 번호와 만료 시각뿐인지 확인


def test_expired_token_is_rejected():
    """만료된 토큰은 None을 반환하는지 확인"""
    token = create_access_token(7, expires_delta=timedelta(minutes=-1))  # 1분 전으로 만료된 토큰을 만듦
    
    assert decode_access_token(token) is None

def test_token_signed_with_other_key__is_rejected():
    """다른 비밀키로 찍힌 토큰은 None을 반환하는지 확인"""
    expire = datetime.now(timezone.utc) + timedelta(minutes=5)
    fake = jwt.encode({"sub": "7", "exp": expire}, "someone-elses-secret-key-that-is-long enough", algorithm="HS256")  # 다른 비밀키로 토큰을 찍음

    assert decode_access_token(fake) is None

def test_token_without_expiry_is_rejected():
    """만료 시각이 없는 토큰은 None을 반환하는지 확인"""
    forever = jwt.encode({"sub": "7"}, JWT_SECRET, algorithm="HS256")  # 만료 시각 없이 토큰을 찍음

    assert decode_access_token(forever) is None

def test_garbage_is_rejected():
    """토큰 형식이 이상하면 None을 반환하는지 확인"""
    assert decode_access_token("이건-토큰이-아님") is None


def test_token_with_non_numeric_subject_is_rejected():
    """번호가 아닌 sub가 든 토큰은 우리 비밀키로 찍혔더라도 None — 500이 아니라 '로그인 안 됨'(401)으로 (2026-10-22 재검토)"""
    expire = datetime.now(timezone.utc) + timedelta(minutes=5)
    odd = jwt.encode({"sub": "abc", "exp": expire}, JWT_SECRET, algorithm="HS256")

    assert decode_access_token(odd) is None
