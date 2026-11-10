# test_auth.py : 로그인 관련 테스트. 로그인 성공, 실패, 토큰 검증 등 

from datetime import datetime, timedelta, timezone

import jwt
import pytest

from app.core import login_guard
from app.core.config import LOGIN_LOCK_MINUTES, LOGIN_MAX_FAILURES, PIN_MAX_FAILURES, SESSION_MAX_MINUTES
from app.core.security import create_access_token, create_lock_token, decode_access_token
from app.models import AuditLog
from app.routers import auth as auth_router


def login(client, email, password):
    """로그인 폼(username, password)을 보낸다. 이메일은 username 칸에 넣는다"""
    return client.post("/api/auth/login", data={"username": email, "password": password})

def test_login_success(client):
    """이메일과 비밀번호가 맞으면 로그인 성공"""
    response = login(client, "test@school.kr", "test-pass-1234")

    assert response.status_code == 200
    body = response.json()
    assert body["token_type"] == "bearer"   # 로그인 성공하면 토큰 타입이 bearer여야 함
    assert decode_access_token(body["access_token"]) is not None  # 로그인 성공하면 토큰이 만들어져야 함

def test_login_wrong_password(client):
    """비밀번호가 틀리면 로그인 실패"""
    response = login(client, "test@school.kr", "wrong-password")

    assert response.status_code == 401

def test_unknown_email_gets_same_answer(client):
    """없는 이메일로 로그인 시도해도, 틀린 비밀번호와 같은 응답이 나와야 함 -> 메시지가 같아야 가입여부가 새지 않음"""
    wrong_password = login(client, "test@school.kr", "wrong-password")
    unknown_email = login(client, "nobody@school.kr", "wrong-password")

    assert unknown_email.status_code == 401
    assert unknown_email.json() == wrong_password.json()  # 없는 이메일로 로그인 시도해도, 틀린 비밀번호와 같은 응답이 나와야 함 -> 메시지가 같아야 가입여부가 새지 않음

# ── 내 정보 ───────────────────────────────────────
def auth_header(token):
    """토큰을 Authorization 헤더에 넣어주는 도구. 토큰이 없으면 로그인 안 한 상태"""
    return {"Authorization": f"Bearer {token}"}

def test_too_many_failures_lock_the_email_for_a_while(client, monkeypatch):
    """같은 이메일로 LOGIN_MAX_FAILURES번 틀리면 맞는 비밀번호도 429 — 잠금 시간이 지나면 다시 된다 (P5 점검 2)."""
    clock = [1000.0]
    monkeypatch.setattr(login_guard, "_now", lambda: clock[0])
    for _ in range(LOGIN_MAX_FAILURES):
        assert login(client, "test@school.kr", "wrong-password").status_code == 401

    locked = login(client, "test@school.kr", "test-pass-1234")
    assert (locked.status_code, locked.json()["detail"]) == (429, f"로그인 시도가 너무 많습니다. {LOGIN_LOCK_MINUTES}분 뒤에 다시 시도하세요.")
    assert locked.headers["retry-after"] == str(LOGIN_LOCK_MINUTES * 60)  # 잠긴 뒤 바로라 꽉 찬 시간
    assert login(client, "other@school.kr", "test-pass-1234").status_code == 200  # 다른 이메일은 영향 없다

    clock[0] += LOGIN_LOCK_MINUTES * 60 + 1  # 잠금 시간이 지나면
    assert login(client, "test@school.kr", "test-pass-1234").status_code == 200


def test_the_guard_does_not_grow_without_bound(client, monkeypatch):
    """읽기만으론 항목이 안 생기고, 만료된 항목은 상한에서 치워지며, 긴 이메일도 고정 길이 키로 남는다 (시연 서버는 인터넷에 열려 있다)."""
    clock = [1000.0]
    monkeypatch.setattr(login_guard, "_now", lambda: clock[0])
    monkeypatch.setattr(login_guard, "LOGIN_MAX_TRACKED", 50)

    assert login_guard.is_locked("never@school.kr") is False
    assert login_guard._failures == {}  # 물어보기만 한 이메일은 남지 않는다

    for i in range(50):
        login_guard.record_failure(f"who{i}@school.kr")
    clock[0] += LOGIN_LOCK_MINUTES * 60 + 1
    login_guard.record_failure("late@school.kr")  # 상한에 닿은 뒤의 실패 → 만료된 50개를 치운다
    assert set(login_guard._failures) == {login_guard._key("late@school.kr")}

    assert login(client, "x" * 100_000 + "@school.kr", "nope").status_code == 401
    assert max(len(key) for key in login_guard._failures) == 64  # 해시 키 — 1MB짜리 이메일을 보내도 64자


def test_a_successful_login_clears_the_failures(client):
    """몇 번 틀렸다가 맞게 들어오면 실패 기록이 지워진다 — 다음에 또 틀려도 처음부터 센다."""
    for _ in range(LOGIN_MAX_FAILURES - 1):
        login(client, "test@school.kr", "wrong-password")
    assert login(client, "test@school.kr", "test-pass-1234").status_code == 200
    assert login(client, "test@school.kr", "wrong-password").status_code == 401  # 잠기지 않는다 (지워졌으니 1회째)
    assert login(client, "test@school.kr", "test-pass-1234").status_code == 200


def test_me_with_real_token(client):
    """로그인 토큰으로 내 정보 조회"""
    token = login(client, "test@school.kr", "test-pass-1234").json()["access_token"]

    response = client.get("/api/auth/me", headers=auth_header(token))

    assert response.status_code == 200
    body = response.json()
    assert body["email"] == "test@school.kr"
    assert set(body) == {"id", "email", "name", "role", "has_pin"}  # 스키마에 적은 칸만 나간다 (password_hash · pin_hash는 없음)

def test_me_without_token(client):
    """로그인 토큰 없이 내 정보 조회 시도하면 401"""
    response = client.get("/api/auth/me")

    assert response.status_code == 401

def test_me_with_fake_token(client):
    """없는 토큰으로 내 정보 조회 시도하면 401"""
    response = client.get("/api/auth/me", headers=auth_header("not-a-real-token"))

    assert response.status_code == 401

def test_me_with_expired_token(client):
    """만료된 토큰으로 내 정보 조회 시도하면 401"""
    token = create_access_token(1, expires_delta=timedelta(seconds=-1))  # 이미 만료된 토큰

    response = client.get("/api/auth/me", headers=auth_header(token))

    assert response.status_code == 401

def test_me_for_missing_counselor(client):
    """토큰은 진짜인데, 그사이 계정이 삭제된 경우 -> 401"""
    token = create_access_token(999)  # 없는 상담사 번호로 토큰 생성

    response = client.get("/api/auth/me", headers=auth_header(token))

    assert response.status_code == 401


# ── 토큰 갱신 (P5-3) ───────────────────────────────────────
def test_refresh_gives_a_new_token_for_the_same_counselor(client):
    """유효한 토큰으로 /auth/refresh를 부르면 같은 상담사의 새 토큰이 온다 — 그 토큰으로 /auth/me가 된다."""
    token = login(client, "test@school.kr", "test-pass-1234").json()["access_token"]

    response = client.post("/api/auth/refresh", headers=auth_header(token))

    assert response.status_code == 200
    new_token = response.json()["access_token"]
    assert decode_access_token(new_token) == decode_access_token(token)
    assert client.get("/api/auth/me", headers=auth_header(new_token)).status_code == 200


def test_refresh_rejects_expired_or_missing_token(client):
    """만료된 토큰이나 토큰 없이 부르면 401 — 만료 뒤에는 비밀번호를 다시 받아야 한다."""
    expired = create_access_token(1, expires_delta=timedelta(minutes=-1))

    assert client.post("/api/auth/refresh", headers=auth_header(expired)).status_code == 401
    assert client.post("/api/auth/refresh").status_code == 401


def test_token_carries_issued_at():
    """토큰에 찍은 시각(iat)이 들어 있다 — 화면이 절반이 지났는지 판단하는 기준."""
    token = create_access_token(1)
    payload = jwt.decode(token, options={"verify_signature": False})
    assert "iat" in payload and payload["exp"] > payload["iat"]


def test_refresh_keeps_session_start_and_never_passes_the_cap(client):
    """갱신한 토큰은 처음 로그인한 시각(auth_time)을 그대로 이어받고, 만료가 '처음 로그인 + 상한'을 넘지 않는다."""
    token = login(client, "test@school.kr", "test-pass-1234").json()["access_token"]
    old = jwt.decode(token, options={"verify_signature": False})

    new_token = client.post("/api/auth/refresh", headers=auth_header(token)).json()["access_token"]
    new = jwt.decode(new_token, options={"verify_signature": False})

    assert new["auth_time"] == old["auth_time"]
    assert new["exp"] <= old["auth_time"] + SESSION_MAX_MINUTES * 60


def test_refresh_refused_after_session_cap_even_if_token_still_valid(client, monkeypatch):
    """비밀번호로 로그인한 지 상한이 지난 토큰은 아직 유효해도 갱신하지 않는다(401) — 그 토큰으로 /auth/me는 그대로 된다."""
    counselor_id = decode_access_token(login(client, "test@school.kr", "test-pass-1234").json()["access_token"])
    monkeypatch.setattr(auth_router, "SESSION_MAX_MINUTES", 1)  # 갱신 상한만 1분으로 — 토큰 자체(수명 10분)는 유효한 채로
    token = create_access_token(counselor_id, timedelta(minutes=10), auth_time=datetime.now(timezone.utc) - timedelta(minutes=2))

    assert client.get("/api/auth/me", headers=auth_header(token)).status_code == 200
    assert client.post("/api/auth/refresh", headers=auth_header(token)).status_code == 401


# ── 잠금 표와 PIN 풀기 (F20-b, 결정 96) ───────────────────────

def set_pin(client, token, pin="2580", password="test-pass-1234"):
    return client.put("/api/counselors/me/pin", json={"current": password, "pin": pin}, headers=auth_header(token))   # 처음 정할 때는 계정 비밀번호(F20-c)


def lock(client, token, reason="lock"):
    return client.post("/api/auth/lock", json={"reason": reason}, headers=auth_header(token))


def unlock(client, ticket, pin):
    return client.post("/api/auth/unlock", json={"lock_token": ticket, "pin": pin})


def test_lock_gives_a_ticket_and_the_pin_unlocks_it_once(client, db):
    """잠그면 접속기록에 logout(lock)과 함께 잠금 표 · PIN 유무를 준다. 표 + PIN이면 새 토큰(비밀번호로 로그인한 시각 그대로), 접속기록엔 login(pin).
    표는 로그인 토큰이 아니고(401), 한 번 쓴 표는 다시 못 쓴다(423)."""
    token = login(client, "test@school.kr", "test-pass-1234").json()["access_token"]
    assert client.get("/api/auth/me", headers=auth_header(token)).json()["has_pin"] is False
    assert set_pin(client, token).status_code == 204
    assert client.get("/api/auth/me", headers=auth_header(token)).json()["has_pin"] is True

    locked = lock(client, token)
    assert locked.status_code == 200 and locked.json()["has_pin"] is True
    ticket = locked.json()["lock_token"]
    assert client.get("/api/auth/me", headers=auth_header(ticket)).status_code == 401

    opened = unlock(client, ticket, "2580")
    assert opened.status_code == 200, opened.text
    new_token = opened.json()["access_token"]
    assert decode_access_token(new_token) == decode_access_token(token)
    unsigned = {"options": {"verify_signature": False}}
    assert jwt.decode(new_token, **unsigned)["auth_time"] == jwt.decode(token, **unsigned)["auth_time"]
    assert unlock(client, ticket, "2580").status_code == 423
    actions = [(row.action, row.detail) for row in db.query(AuditLog).filter(AuditLog.action.in_(["login", "logout", "set_pin"])).order_by(AuditLog.id)]
    assert actions[-3:] == [("set_pin", "self"), ("logout", "lock"), ("login", "pin")]


def test_wrong_pins_burn_the_ticket_after_the_limit(client):
    """틀리면 401에 남은 횟수. PIN_MAX_FAILURES번째엔 423이고 그 뒤엔 맞는 PIN도 423 — 비밀번호 로그인은 그대로 된다."""
    token = login(client, "test@school.kr", "test-pass-1234").json()["access_token"]
    set_pin(client, token)
    ticket = lock(client, token).json()["lock_token"]
    for n in range(1, PIN_MAX_FAILURES):
        wrong = unlock(client, ticket, "0000")
        assert (wrong.status_code, wrong.json()["detail"]) == (401, f"PIN이 맞지 않습니다. {PIN_MAX_FAILURES - n}번 더 틀리면 비밀번호로만 풀 수 있습니다.")
    last = unlock(client, ticket, "0000")
    assert (last.status_code, last.json()["detail"]) == (423, f"PIN을 {PIN_MAX_FAILURES}번 틀렸습니다. 비밀번호로 로그인하세요.")
    assert unlock(client, ticket, "2580").status_code == 423
    assert login(client, "test@school.kr", "test-pass-1234").status_code == 200


def test_ticket_without_pin_expired_or_forged_is_refused(client):
    """PIN을 안 정한 상담사의 표는 has_pin 거짓이고 풀기는 401. 만료된 표 · 로그인 토큰 · 아무 글자도 401."""
    token = login(client, "test@school.kr", "test-pass-1234").json()["access_token"]
    locked = lock(client, token, reason="idle").json()
    assert locked["has_pin"] is False
    assert unlock(client, locked["lock_token"], "2580").json()["detail"] == "PIN이 없습니다. 비밀번호로 로그인하세요."
    set_pin(client, token)
    past = datetime.now(timezone.utc) - timedelta(minutes=1)
    expired = create_lock_token(decode_access_token(token), past - timedelta(hours=1), past)
    assert unlock(client, expired, "2580").json()["detail"] == "잠금 표가 없거나 만료되었습니다. 비밀번호로 로그인하세요."
    assert unlock(client, token, "2580").status_code == 401
    assert unlock(client, "not-a-token", "2580").status_code == 401
