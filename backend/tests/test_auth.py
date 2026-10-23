# test_auth.py : 로그인 관련 테스트. 로그인 성공, 실패, 토큰 검증 등 

from datetime import timedelta

import pytest

from app.core import login_guard
from app.core.config import LOGIN_LOCK_MINUTES, LOGIN_MAX_FAILURES
from app.core.security import create_access_token ,decode_access_token


@pytest.fixture(autouse=True)
def fresh_login_guard():
    """로그인 실패 기록은 프로세스 메모리에 남으므로 시험마다 비운다."""
    login_guard._failures.clear()
    yield
    login_guard._failures.clear()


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
    assert set(body) == {"id", "email", "name", "role"}  # 스키마에 적은 칸만 나간다 (password_hash는 없음)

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
