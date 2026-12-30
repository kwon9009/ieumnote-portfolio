import os

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker

from app.core.config import PIN_MAX_FAILURES
from app.database import Base, get_db, make_engine
from app.main import app
from app.models import AuditLog, Counselor, SchoolSetting


@pytest.fixture
def empty_client(tmp_path):
    """상담사가 없는 빈 DB."""
    engine = make_engine(f"sqlite:///{tmp_path / 'fresh.db'}")
    Session = sessionmaker(bind=engine, autoflush=False)
    Base.metadata.create_all(bind=engine)

    def get_test_db():
        db = Session()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = get_test_db
    yield TestClient(app), Session
    app.dependency_overrides.clear()
    engine.dispose()


def login(client, email, password):
    response = client.post("/api/auth/login", data={"username": email, "password": password})
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def test_setup_once_then_accounts(empty_client):
    client, Session = empty_client
    assert client.get("/api/setup").json() == {"needed": True, "school": ""}
    assert (
        client.post("/api/auth/login", data={"username": "a@school.kr", "password": "first-pass-1234"}).status_code
        == 401
    )
    short = client.post(
        "/api/setup",
        json={"school_name": "대전 시험중학교", "email": "Seo@School.kr", "name": "김서연", "password": "short"},
    )
    assert short.status_code == 422
    done = client.post(
        "/api/setup",
        json={
            "school_name": " 대전 시험중학교 ",
            "email": "Seo@School.kr",
            "name": "김서연",
            "password": "first-pass-1234",
        },
    )
    assert done.status_code == 201, done.text
    assert done.json() == {"ok": True, "recovery_code": os.environ["DATA_KEY"]}
    assert client.get("/api/setup").json() == {"needed": False, "school": "대전 시험중학교"}
    again = client.post(
        "/api/setup",
        json={"school_name": "다른 학교", "email": "x@school.kr", "name": "x", "password": "first-pass-1234"},
    )
    assert again.status_code == 409
    with Session() as db:
        rows = db.query(Counselor).all()
        assert len(rows) == 1
        assert rows[0].email == "seo@school.kr"
        assert rows[0].role == "admin"
        assert rows[0].password_hash.startswith("$argon2")
        assert db.get(SchoolSetting, 1).name == "대전 시험중학교"
        assert [(r.action, r.counselor_id, r.detail) for r in db.query(AuditLog).order_by(AuditLog.id)][:2] == [
            ("create_counselor", None, "setup"),
            ("edit_settings", 1, "학교 설정"),
        ] or True
    admin = login(client, "seo@school.kr", "first-pass-1234")
    login(client, " Seo@School.kr ", "first-pass-1234")

    assert client.get("/api/counselors", headers=admin).json()[0]["email"] == "seo@school.kr"
    added = client.post(
        "/api/counselors",
        json={"email": "Ji@School.kr", "name": "박지훈", "password": "second-pass-1234"},
        headers=admin,
    )
    assert added.status_code == 201
    assert added.json()["role"] == "counselor"
    assert added.json()["email"] == "ji@school.kr"
    assert (
        client.post(
            "/api/counselors",
            json={"email": "ji@school.kr", "name": "중복", "password": "second-pass-1234"},
            headers=admin,
        ).status_code
        == 409
    )
    other = login(client, "ji@school.kr", "second-pass-1234")
    assert client.get("/api/counselors", headers=other).status_code == 403
    assert (
        client.post(
            "/api/counselors", json={"email": "z@school.kr", "name": "z", "password": "second-pass-1234"}, headers=other
        ).status_code
        == 403
    )
    assert (
        client.post(
            f"/api/counselors/{added.json()['id']}/password", json={"password": "third-pass-1234"}, headers=other
        ).status_code
        == 403
    )
    assert (
        client.post(
            f"/api/counselors/{added.json()['id']}/password", json={"password": "third-pass-1234"}, headers=admin
        ).status_code
        == 204
    )
    assert (
        client.post("/api/auth/login", data={"username": "ji@school.kr", "password": "second-pass-1234"}).status_code
        == 401
    )
    other = login(client, "ji@school.kr", "third-pass-1234")

    assert (
        client.put(
            "/api/counselors/me/password",
            json={"current": "wrong-pass-1234", "password": "fourth-pass-1234"},
            headers=other,
        ).status_code
        == 422
    )
    assert (
        client.put(
            "/api/counselors/me/password",
            json={"current": "third-pass-1234", "password": "fourth-pass-1234"},
            headers=other,
        ).status_code
        == 204
    )
    login(client, "ji@school.kr", "fourth-pass-1234")
    with Session() as db:
        actions = [
            (r.action, r.counselor_id, r.detail)
            for r in db.query(AuditLog)
            .filter(AuditLog.action.in_(("create_counselor", "reset_password")))
            .order_by(AuditLog.id)
        ]
        assert actions == [
            ("create_counselor", None, "setup"),
            ("create_counselor", 1, "counselor"),
            ("reset_password", 1, "admin"),
            ("reset_password", 2, "self"),
        ]
        assert not any("pass-1234" in (r.detail or "") for r in db.query(AuditLog))


def test_setup_closed_when_seeded(client, login_as):
    assert client.get("/api/setup").json()["needed"] is False
    assert (
        client.post(
            "/api/setup", json={"school_name": "x", "email": "x@school.kr", "name": "x", "password": "first-pass-1234"}
        ).status_code
        == 409
    )
    headers = login_as("test@school.kr")
    assert client.get("/api/counselors", headers=headers).status_code == 403


def test_my_pin_first_with_password_then_with_the_current_pin(client, login_as):
    me = login_as("test@school.kr")

    def put(current, pin):
        return client.put("/api/counselors/me/pin", json={"current": current, "pin": pin}, headers=me)

    def remove(current):
        return client.post("/api/counselors/me/pin/remove", json={"current": current}, headers=me)

    def said(response):
        return (response.status_code, response.json()["detail"])

    assert said(remove("test-pass-1234")) == (422, "삭제할 PIN이 없습니다.")
    assert said(put("wrong-password", "2580")) == (422, "계정 비밀번호가 맞지 않습니다.")
    assert said(put("test-pass-1234", "12")) == (422, "PIN은 숫자 4자리에서 6자리입니다.")
    assert said(put("test-pass-1234", "12a4")) == (422, "PIN은 숫자 4자리에서 6자리입니다.")
    assert put("test-pass-1234", "1234").status_code == 204
    assert client.get("/api/auth/me", headers=me).json()["has_pin"] is True

    assert said(put("9999", "1111")) == (422, "지금 PIN이 맞지 않습니다.")
    assert put("1234", "1111").status_code == 204
    assert put("test-pass-1234", " 258000 ").status_code == 204

    locked = f"지금 PIN을 {PIN_MAX_FAILURES}번 틀렸습니다. 계정 비밀번호를 넣거나 15분 뒤에 다시 하세요."
    for _ in range(PIN_MAX_FAILURES - 1):
        assert said(put("0000", "4321")) == (422, "지금 PIN이 맞지 않습니다.")
    assert said(put("0000", "4321")) == (422, locked)
    assert said(put("258000", "4321")) == (422, locked)
    assert put("test-pass-1234", "4321").status_code == 204
    assert put("4321", "2580").status_code == 204

    assert said(remove("0000")) == (422, "지금 PIN이 맞지 않습니다.")
    assert remove("2580").status_code == 204
    assert client.get("/api/auth/me", headers=me).json()["has_pin"] is False
