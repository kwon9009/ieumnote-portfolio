# test_auth.py : 로그인 관련 테스트. 로그인 성공, 실패, 토큰 검증 등 

from datetime import timedelta

from app.core.security import create_access_token ,decode_access_token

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
