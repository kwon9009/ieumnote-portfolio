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


def test_token_roundtrip():
    token = create_access_token(7)

    assert decode_access_token(token) == 7

def test_token_holds_only_number_issued_and_expiry():
    token = create_access_token(7)
    payload = jwt.decode(token, options={"verify_signature": False})

    assert set(payload) == {"sub", "iat", "auth_time", "exp"}


def test_expiry_is_capped_by_session_start():
    from datetime import datetime, timezone

    from app.core.config import SESSION_MAX_MINUTES

    started = datetime.now(timezone.utc) - timedelta(minutes=SESSION_MAX_MINUTES - 5)
    token = create_access_token(7, timedelta(minutes=600), auth_time=started)
    payload = jwt.decode(token, options={"verify_signature": False})

    assert payload["exp"] == int((started + timedelta(minutes=SESSION_MAX_MINUTES)).timestamp())


def test_expired_token_is_rejected():
    token = create_access_token(7, expires_delta=timedelta(minutes=-1))

    assert decode_access_token(token) is None

def test_a_new_token_survives_the_clock_moving_back(monkeypatch):
    class Ahead(datetime):
        @classmethod
        def now(cls, tz=None):
            return datetime.now(tz) + timedelta(seconds=2)

    monkeypatch.setattr(security, "datetime", Ahead)
    fresh, stale = create_access_token(7), create_access_token(7, expires_delta=timedelta(minutes=-1))
    monkeypatch.undo()

    assert decode_access_token(fresh) == 7
    assert decode_access_token(stale) is None

def test_token_signed_with_other_key__is_rejected():
    expire = datetime.now(timezone.utc) + timedelta(minutes=5)
    fake = jwt.encode({"sub": "7", "exp": expire}, "someone-elses-secret-key-that-is-long enough", algorithm="HS256")

    assert decode_access_token(fake) is None

def test_token_without_expiry_is_rejected():
    forever = jwt.encode({"sub": "7"}, JWT_SECRET, algorithm="HS256")

    assert decode_access_token(forever) is None

def test_garbage_is_rejected():
    assert decode_access_token("이건-토큰이-아님") is None


def test_token_with_non_numeric_subject_is_rejected():
    expire = datetime.now(timezone.utc) + timedelta(minutes=5)
    odd = jwt.encode({"sub": "abc", "exp": expire}, JWT_SECRET, algorithm="HS256")

    assert decode_access_token(odd) is None
