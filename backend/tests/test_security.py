from datetime import datetime, timedelta, timezone

import jwt

from app.core import security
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

def test_token_holds_only_number_issued_and_expiry():
    """토큰에 상담사 번호 · 찍은 시각 · 만료 시각만 들어 있는지 확인 (iat는 P5-3 — 화면이 절반이 지났는지 보는 기준)"""
    token = create_access_token(7)
    payload = jwt.decode(token, options={"verify_signature": False})  # 토큰의 도장은 확인하지 않고, 내용만 확인

    assert set(payload) == {"sub", "iat", "auth_time", "exp"}  # 이름 · 이메일 같은 것은 넣지 않는다 — 토큰은 누구나 열어 볼 수 있다


def test_expiry_is_capped_by_session_start():
    """처음 로그인한 시각 + 상한을 넘기는 만료는 그 상한으로 잘린다 — 갱신을 거듭해도 그 너머로 못 간다."""
    from datetime import datetime, timezone

    from app.core.config import SESSION_MAX_MINUTES

    started = datetime.now(timezone.utc) - timedelta(minutes=SESSION_MAX_MINUTES - 5)
    token = create_access_token(7, timedelta(minutes=600), auth_time=started)
    payload = jwt.decode(token, options={"verify_signature": False})

    assert payload["exp"] == int((started + timedelta(minutes=SESSION_MAX_MINUTES)).timestamp())


def test_expired_token_is_rejected():
    """만료된 토큰은 None을 반환하는지 확인"""
    token = create_access_token(7, expires_delta=timedelta(minutes=-1))  # 1분 전으로 만료된 토큰을 만듦
    
    assert decode_access_token(token) is None

def test_a_new_token_survives_the_clock_moving_back(monkeypatch):
    """컴퓨터가 인터넷 시각에 맞춰 시계를 뒤로 돌리면, 방금 찍은 토큰의 찍은 시각(iat)이 앞날이 된다. 그래도 로그인은 이어진다. 만료는 그대로 본다"""
    class Ahead(datetime):
        @classmethod
        def now(cls, tz=None):
            return datetime.now(tz) + timedelta(seconds=2)  # 맞추기 전의 시계는 2초 빨랐다

    monkeypatch.setattr(security, "datetime", Ahead)
    fresh, stale = create_access_token(7), create_access_token(7, expires_delta=timedelta(minutes=-1))
    monkeypatch.undo()

    assert decode_access_token(fresh) == 7
    assert decode_access_token(stale) is None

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
