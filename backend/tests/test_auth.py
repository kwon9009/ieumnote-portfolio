# test.auth.py : 로그인 관련 테스트. 로그인 성공, 실패, 토큰 검증 등 

from app.core.security import decode_access_token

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
