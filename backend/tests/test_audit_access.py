from datetime import datetime

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from app import audit_report
from app.audit_report import main, month_range, report, valid_month
from app.core import login_guard
from app.core.config import LOGIN_MAX_FAILURES
from app.main import app
from app.models import AuditLog, Counselor, Student


@pytest.fixture
def ipclient(client):
    """접속지 IP가 있는 TestClient."""
    return TestClient(app, client=("10.0.0.7", 40000))


def login(client, email="test@school.kr", password="test-pass-1234"):
    response = client.post("/api/auth/login", data={"username": email, "password": password})
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def logs(db, action):
    return db.query(AuditLog).filter_by(action=action).order_by(AuditLog.id).all()


def test_login_success_is_recorded_with_ip(ipclient, db):
    login(ipclient)
    me = db.query(Counselor).filter_by(email="test@school.kr").one()

    (row,) = logs(db, "login")

    assert (row.counselor_id, row.target_type, row.target_id, row.ip, row.detail) == (
        me.id,
        "counselor",
        me.id,
        "10.0.0.7",
        None,
    )


def test_a_client_without_an_ip_leaves_the_place_blank(client, login_as, db):
    login_as("test@school.kr")

    (row,) = logs(db, "login")

    assert row.ip is None


def test_failed_logins_keep_the_tried_email_only_when_it_looks_like_one(ipclient, db):
    for email in ("test@school.kr", "nobody@school.kr", "my-secret-pw", "p@ssw0rd", " a@b.c "):
        assert ipclient.post("/api/auth/login", data={"username": email, "password": "wrong"}).status_code == 401
    me = db.query(Counselor).filter_by(email="test@school.kr").one()

    rows = logs(db, "login_failed")

    assert [(row.counselor_id, row.target_id, row.detail, row.ip) for row in rows] == [
        (me.id, me.id, None, "10.0.0.7"),
        (None, None, "nobody@school.kr", "10.0.0.7"),
        (None, None, "(이메일 꼴 아님)", "10.0.0.7"),
        (None, None, "(이메일 꼴 아님)", "10.0.0.7"),
        (None, None, "a@b.c", "10.0.0.7"),
    ]
    assert logs(db, "login") == []


def test_attempts_while_locked_are_not_written(client, db):
    for _ in range(LOGIN_MAX_FAILURES):
        assert (
            client.post("/api/auth/login", data={"username": "nobody@school.kr", "password": "wrong"}).status_code
            == 401
        )
    assert client.post("/api/auth/login", data={"username": "nobody@school.kr", "password": "wrong"}).status_code == 429

    assert len(logs(db, "login_failed")) == LOGIN_MAX_FAILURES


def test_failure_records_are_capped_per_ip(ipclient, db, monkeypatch):
    monkeypatch.setattr(login_guard, "FAILURE_RECORDS_PER_IP", 3)
    for i in range(5):
        assert (
            ipclient.post("/api/auth/login", data={"username": f"u{i}@school.kr", "password": "wrong"}).status_code
            == 401
        )
    other = TestClient(app, client=("10.0.0.8", 40000))
    assert other.post("/api/auth/login", data={"username": "u9@school.kr", "password": "wrong"}).status_code == 401

    assert [(row.detail, row.ip) for row in logs(db, "login_failed")] == [
        ("u0@school.kr", "10.0.0.7"),
        ("u1@school.kr", "10.0.0.7"),
        ("u2@school.kr", "10.0.0.7"),
        ("u9@school.kr", "10.0.0.8"),
    ]


def test_logout_is_recorded_with_reason(ipclient, db):
    me = login(ipclient)

    assert ipclient.post("/api/auth/logout", headers=me).status_code == 204
    assert ipclient.post("/api/auth/logout", json={"reason": "idle"}, headers=me).status_code == 204
    assert ipclient.post("/api/auth/logout", json={"reason": "lock"}, headers=me).status_code == 204
    assert ipclient.post("/api/auth/logout", json={"reason": "other"}, headers=me).status_code == 422
    assert ipclient.post("/api/auth/logout").status_code == 401

    assert [(row.detail, row.ip, row.target_type) for row in logs(db, "logout")] == [
        (None, "10.0.0.7", "counselor"),
        ("idle", "10.0.0.7", "counselor"),
        ("lock", "10.0.0.7", "counselor"),
    ]
    assert ipclient.get("/api/auth/me", headers=me).status_code == 200


def test_viewing_a_student_leaves_a_record(ipclient, db):
    me = login(ipclient)
    a07 = db.query(Student).filter_by(name="강하루").one()
    other = db.query(Student).filter_by(name="문소율").one()

    assert ipclient.get(f"/api/students/{a07.id}", headers=me).status_code == 200
    assert ipclient.get(f"/api/students/{other.id}", headers=me).status_code == 404

    (row,) = logs(db, "view_student")
    assert (row.counselor_id, row.target_type, row.target_id, row.ip) == (
        db.query(Counselor).filter_by(email="test@school.kr").one().id,
        "student",
        a07.id,
        "10.0.0.7",
    )


def test_existing_records_get_the_ip_too_and_records_made_outside_requests_do_not(ipclient, db):
    me = login(ipclient)
    me_id = db.query(Counselor).filter_by(email="test@school.kr").one().id
    assert ipclient.get("/api/dashboard", headers=me).status_code == 200
    assert ipclient.get("/api/students", headers=me).status_code == 200
    db.add(AuditLog(counselor_id=me_id, action="view_dashboard", target_type="counselor", target_id=me_id))
    db.commit()

    assert [row.ip for row in logs(db, "view_dashboard")] == ["10.0.0.7", None]
    assert [row.ip for row in logs(db, "list_students")] == ["10.0.0.7"]


def test_month_helpers(monkeypatch):
    assert month_range("2026-10") == (datetime(2026, 9, 30, 15), datetime(2026, 10, 31, 15))
    assert month_range("2026-12") == (datetime(2026, 11, 30, 15), datetime(2026, 12, 31, 15))
    assert valid_month("2026-01")
    assert not valid_month("2026-13")
    assert not valid_month("202610")
    assert not valid_month("abcd-10")
    monkeypatch.setattr(audit_report, "now_kst", lambda: datetime(2027, 1, 15, 9, 0))
    assert audit_report.last_month() == "2026-12"
    assert main(["audit_report", "2026-13"]) == 2


def test_monthly_report_counts_logins_and_flags_failures_and_off_hours(client, db):
    me = db.query(Counselor).filter_by(email="test@school.kr").one()

    def add(action, when, **extra):
        db.add(
            AuditLog(
                counselor_id=extra.pop("counselor_id", me.id),
                action=action,
                target_type="counselor",
                target_id=extra.pop("target_id", me.id),
                created_at=when,
                **extra,
            )
        )

    add("login", datetime(2026, 10, 5, 0, 10), ip="10.0.0.5")
    add("login", datetime(2026, 10, 5, 14, 10), ip="10.0.0.5")
    add("logout", datetime(2026, 10, 5, 15, 0), ip="10.0.0.5", detail="idle")
    add(
        "login_failed",
        datetime(2026, 10, 6, 1, 0),
        ip="10.0.0.9",
        counselor_id=None,
        target_id=None,
        detail="nobody@school.kr",
    )
    add("view_case", datetime(2026, 10, 7, 2, 0), ip="10.0.0.5")
    add("login", datetime(2026, 9, 30, 14, 59), ip="10.0.0.5")
    add("login", datetime(2026, 10, 31, 15, 0), ip="10.0.0.5")
    db.execute(
        text(
            "INSERT INTO audit_logs (counselor_id, action, target_type, target_id, ip, created_at) "
            "VALUES (:me, 'login', 'counselor', :me, '10.0.0.5', '2026-09-30 15:00:00')"
        ),
        {"me": me.id},
    )
    db.commit()

    text_out = report(db, "2026-10")

    assert text_out.startswith("접속기록 점검 2026-10 (한국 시간 1일 0시 ~ 말일 24시), 6건")
    assert f"  {me.name} <{me.email}>: 로그인 3, 로그아웃 1, 실패 0  접속지 10.0.0.5(4)" in text_out
    assert "  (없는 계정): 로그인 0, 로그아웃 0, 실패 1  접속지 10.0.0.9(1)" in text_out
    assert f"  {me.name} <{me.email}>: view_case 1" in text_out
    assert "  업무 시간 밖 로그인 10-01 00:00" in text_out
    assert "  업무 시간 밖 로그인 10-05 23:10" in text_out
    assert "  로그인 실패 10-06 10:00 nobody@school.kr → (없는 계정), 접속지 10.0.0.9" in text_out
    assert report(db, "2026-08").endswith(
        "[로그인, 로그아웃, 실패]\n  없음\n\n[열람, 처리]\n  없음\n\n[눈여겨볼 것]\n  없음"
    )


def test_monthly_report_lists_prints_with_the_seal(client, db):
    me = db.query(Counselor).filter_by(email="test@school.kr").one()
    db.add(
        AuditLog(
            counselor_id=me.id,
            action="print_seal",
            target_type="settings",
            target_id=None,
            detail="상담 사실 확인서",
            created_at=datetime(2026, 10, 7, 5, 2),
        )
    )
    db.add(
        AuditLog(
            counselor_id=me.id,
            action="print_seal",
            target_type="settings",
            target_id=None,
            detail="상담관리대장",
            created_at=datetime(2026, 10, 31, 15, 0),
        )
    )
    db.commit()

    october = report(db, "2026-10")

    assert f"\n\n[직인을 넣은 인쇄]\n  10-07 14:02 {me.name} <{me.email}>: 상담 사실 확인서\n\n[눈여겨볼 것]" in october
    assert f"  {me.name} <{me.email}>: print_seal 1" in october
    assert "상담관리대장" not in october
    assert f"  11-01 00:00 {me.name} <{me.email}>: 상담관리대장" in report(db, "2026-11")
    assert "[직인을 넣은 인쇄]" not in report(db, "2026-08")
