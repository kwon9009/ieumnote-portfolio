from datetime import UTC, datetime, timedelta

import jwt

from app.core import login_guard
from app.core.config import LOGIN_LOCK_MINUTES, LOGIN_MAX_FAILURES, PIN_MAX_FAILURES, SESSION_MAX_MINUTES
from app.core.security import create_access_token, create_lock_token, decode_access_token
from app.models import AuditLog
from app.routers import auth as auth_router


def login(client, email, password):
    return client.post("/api/auth/login", data={"username": email, "password": password})


def test_login_success(client):
    response = login(client, "test@school.kr", "test-pass-1234")

    assert response.status_code == 200
    body = response.json()
    assert body["token_type"] == "bearer"
    assert decode_access_token(body["access_token"]) is not None


def test_login_wrong_password(client):
    response = login(client, "test@school.kr", "wrong-password")

    assert response.status_code == 401


def test_unknown_email_gets_same_answer(client):
    """가입된 이메일인지 알 수 없게 같은 문구로 답한다."""
    wrong_password = login(client, "test@school.kr", "wrong-password")
    unknown_email = login(client, "nobody@school.kr", "wrong-password")

    assert unknown_email.status_code == 401
    assert unknown_email.json() == wrong_password.json()


def auth_header(token):
    return {"Authorization": f"Bearer {token}"}


def test_too_many_failures_lock_the_email_for_a_while(client, monkeypatch):
    clock = [1000.0]
    monkeypatch.setattr(login_guard, "_now", lambda: clock[0])
    for _ in range(LOGIN_MAX_FAILURES):
        assert login(client, "test@school.kr", "wrong-password").status_code == 401

    locked = login(client, "test@school.kr", "test-pass-1234")
    assert (locked.status_code, locked.json()["detail"]) == (
        429,
        f"로그인 시도가 너무 많습니다. {LOGIN_LOCK_MINUTES}분 뒤에 다시 시도하세요.",
    )
    assert locked.headers["retry-after"] == str(LOGIN_LOCK_MINUTES * 60)
    assert login(client, "other@school.kr", "test-pass-1234").status_code == 200

    clock[0] += LOGIN_LOCK_MINUTES * 60 + 1
    assert login(client, "test@school.kr", "test-pass-1234").status_code == 200


def test_the_guard_does_not_grow_without_bound(client, monkeypatch):
    clock = [1000.0]
    monkeypatch.setattr(login_guard, "_now", lambda: clock[0])
    monkeypatch.setattr(login_guard, "LOGIN_MAX_TRACKED", 50)

    assert login_guard.is_locked("never@school.kr") is False
    assert login_guard._failures == {}

    for i in range(50):
        login_guard.record_failure(f"who{i}@school.kr")
    clock[0] += LOGIN_LOCK_MINUTES * 60 + 1
    login_guard.record_failure("late@school.kr")
    assert set(login_guard._failures) == {login_guard._key("late@school.kr")}

    assert login(client, "x" * 100_000 + "@school.kr", "nope").status_code == 401
    assert max(len(key) for key in login_guard._failures) == 64


def test_a_successful_login_clears_the_failures(client):
    for _ in range(LOGIN_MAX_FAILURES - 1):
        login(client, "test@school.kr", "wrong-password")
    assert login(client, "test@school.kr", "test-pass-1234").status_code == 200
    assert login(client, "test@school.kr", "wrong-password").status_code == 401
    assert login(client, "test@school.kr", "test-pass-1234").status_code == 200


def test_me_with_real_token(client):
    token = login(client, "test@school.kr", "test-pass-1234").json()["access_token"]

    response = client.get("/api/auth/me", headers=auth_header(token))

    assert response.status_code == 200
    body = response.json()
    assert body["email"] == "test@school.kr"
    assert set(body) == {"id", "email", "name", "role", "has_pin"}


def test_me_without_token(client):
    response = client.get("/api/auth/me")

    assert response.status_code == 401


def test_me_with_fake_token(client):
    response = client.get("/api/auth/me", headers=auth_header("not-a-real-token"))

    assert response.status_code == 401


def test_me_with_expired_token(client):
    token = create_access_token(1, expires_delta=timedelta(seconds=-1))

    response = client.get("/api/auth/me", headers=auth_header(token))

    assert response.status_code == 401


def test_me_for_missing_counselor(client):
    token = create_access_token(999)

    response = client.get("/api/auth/me", headers=auth_header(token))

    assert response.status_code == 401


def test_refresh_gives_a_new_token_for_the_same_counselor(client):
    token = login(client, "test@school.kr", "test-pass-1234").json()["access_token"]

    response = client.post("/api/auth/refresh", headers=auth_header(token))

    assert response.status_code == 200
    new_token = response.json()["access_token"]
    assert decode_access_token(new_token) == decode_access_token(token)
    assert client.get("/api/auth/me", headers=auth_header(new_token)).status_code == 200


def test_refresh_rejects_expired_or_missing_token(client):
    expired = create_access_token(1, expires_delta=timedelta(minutes=-1))

    assert client.post("/api/auth/refresh", headers=auth_header(expired)).status_code == 401
    assert client.post("/api/auth/refresh").status_code == 401


def test_token_carries_issued_at():
    token = create_access_token(1)
    payload = jwt.decode(token, options={"verify_signature": False})
    assert "iat" in payload
    assert payload["exp"] > payload["iat"]


def test_refresh_keeps_session_start_and_never_passes_the_cap(client):
    token = login(client, "test@school.kr", "test-pass-1234").json()["access_token"]
    old = jwt.decode(token, options={"verify_signature": False})

    new_token = client.post("/api/auth/refresh", headers=auth_header(token)).json()["access_token"]
    new = jwt.decode(new_token, options={"verify_signature": False})

    assert new["auth_time"] == old["auth_time"]
    assert new["exp"] <= old["auth_time"] + SESSION_MAX_MINUTES * 60


def test_refresh_refused_after_session_cap_even_if_token_still_valid(client, monkeypatch):
    counselor_id = decode_access_token(login(client, "test@school.kr", "test-pass-1234").json()["access_token"])
    monkeypatch.setattr(auth_router, "SESSION_MAX_MINUTES", 1)
    token = create_access_token(counselor_id, timedelta(minutes=10), auth_time=datetime.now(UTC) - timedelta(minutes=2))

    assert client.get("/api/auth/me", headers=auth_header(token)).status_code == 200
    assert client.post("/api/auth/refresh", headers=auth_header(token)).status_code == 401


def set_pin(client, token, pin="2580", password="test-pass-1234"):
    return client.put("/api/counselors/me/pin", json={"current": password, "pin": pin}, headers=auth_header(token))


def lock(client, token, reason="lock"):
    return client.post("/api/auth/lock", json={"reason": reason}, headers=auth_header(token))


def unlock(client, ticket, pin):
    return client.post("/api/auth/unlock", json={"lock_token": ticket, "pin": pin})


def test_lock_gives_a_ticket_and_the_pin_unlocks_it_once(client, db):
    token = login(client, "test@school.kr", "test-pass-1234").json()["access_token"]
    assert client.get("/api/auth/me", headers=auth_header(token)).json()["has_pin"] is False
    assert set_pin(client, token).status_code == 204
    assert client.get("/api/auth/me", headers=auth_header(token)).json()["has_pin"] is True

    locked = lock(client, token)
    assert locked.status_code == 200
    assert locked.json()["has_pin"] is True
    ticket = locked.json()["lock_token"]
    assert client.get("/api/auth/me", headers=auth_header(ticket)).status_code == 401

    opened = unlock(client, ticket, "2580")
    assert opened.status_code == 200, opened.text
    new_token = opened.json()["access_token"]
    assert decode_access_token(new_token) == decode_access_token(token)
    unsigned = {"options": {"verify_signature": False}}
    assert jwt.decode(new_token, **unsigned)["auth_time"] == jwt.decode(token, **unsigned)["auth_time"]
    assert unlock(client, ticket, "2580").status_code == 423
    actions = [
        (row.action, row.detail)
        for row in db.query(AuditLog).filter(AuditLog.action.in_(["login", "logout", "set_pin"])).order_by(AuditLog.id)
    ]
    assert actions[-3:] == [("set_pin", "self"), ("logout", "lock"), ("login", "pin")]


def test_wrong_pins_burn_the_ticket_after_the_limit(client):
    token = login(client, "test@school.kr", "test-pass-1234").json()["access_token"]
    set_pin(client, token)
    ticket = lock(client, token).json()["lock_token"]
    for n in range(1, PIN_MAX_FAILURES):
        wrong = unlock(client, ticket, "0000")
        assert (wrong.status_code, wrong.json()["detail"]) == (
            401,
            f"PIN이 맞지 않습니다. {PIN_MAX_FAILURES - n}번 더 틀리면 비밀번호로만 풀 수 있습니다.",
        )
    last = unlock(client, ticket, "0000")
    assert (last.status_code, last.json()["detail"]) == (
        423,
        f"PIN을 {PIN_MAX_FAILURES}번 틀렸습니다. 비밀번호로 로그인하세요.",
    )
    assert unlock(client, ticket, "2580").status_code == 423
    assert login(client, "test@school.kr", "test-pass-1234").status_code == 200


def test_ticket_without_pin_expired_or_forged_is_refused(client):
    token = login(client, "test@school.kr", "test-pass-1234").json()["access_token"]
    locked = lock(client, token, reason="idle").json()
    assert locked["has_pin"] is False
    assert unlock(client, locked["lock_token"], "2580").json()["detail"] == "PIN이 없습니다. 비밀번호로 로그인하세요."
    set_pin(client, token)
    past = datetime.now(UTC) - timedelta(minutes=1)
    expired = create_lock_token(decode_access_token(token), past - timedelta(hours=1), past)
    assert (
        unlock(client, expired, "2580").json()["detail"] == "잠금 표가 없거나 만료되었습니다. 비밀번호로 로그인하세요."
    )
    assert unlock(client, token, "2580").status_code == 401
    assert unlock(client, "not-a-token", "2580").status_code == 401
