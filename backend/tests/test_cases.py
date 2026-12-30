from app.core.clock import now_kst
from app.models import AuditLog, Counselor


def case_id_of(client, headers, code):
    """학생 코드로 가장 최근 케이스의 번호를 찾는다."""
    rows = client.get("/api/students", headers=headers).json()
    return next(row["latest_case"]["id"] for row in rows if row["display_code"] == code)


def test_case_requires_login(client):
    response = client.get("/api/cases/1")

    assert response.status_code == 401


def test_my_case_detail(client, login_as):
    me = login_as("test@school.kr")
    case_id = case_id_of(client, me, "2-1-07")

    response = client.get(f"/api/cases/{case_id}", headers=me)

    assert response.status_code == 200
    body = response.json()
    assert (body["student"]["display_code"], body["student"]["name"]) == ("2-1-07", "강하루")
    held = [note["held_at"] for note in body["notes"]]
    assert held == ["2026-08-12T14:00:00", "2026-06-30T14:00:00", "2026-05-12T14:00:00"]


def test_other_counselors_case_is_404(client, login_as):
    # 다른 상담사의 케이스 번호를 알아낸 뒤 내 토큰으로 요청한다
    others_case_id = case_id_of(client, login_as("other@school.kr"), "1-1-02")

    response = client.get(f"/api/cases/{others_case_id}", headers=login_as("test@school.kr"))

    assert response.status_code == 404


def test_missing_and_others_case_look_the_same(client, login_as):
    others_case_id = case_id_of(client, login_as("other@school.kr"), "1-1-02")
    my_headers = login_as("test@school.kr")

    others = client.get(f"/api/cases/{others_case_id}", headers=my_headers)
    missing = client.get("/api/cases/9999", headers=my_headers)

    assert missing.status_code == 404
    assert others.json() == missing.json()


def test_opening_my_case_leaves_one_audit_row(client, login_as, db):
    me = login_as("test@school.kr")
    case_id = case_id_of(client, me, "2-1-07")

    client.get(f"/api/cases/{case_id}", headers=me)

    logs = db.query(AuditLog).filter(AuditLog.action == "view_case").all()
    my_id = db.query(Counselor).filter_by(email="test@school.kr").one().id
    assert len(logs) == 1
    assert (logs[0].counselor_id, logs[0].action, logs[0].target_type, logs[0].target_id) == (
        my_id,
        "view_case",
        "case",
        case_id,
    )
    assert logs[0].created_at is not None


def test_denied_case_leaves_no_audit_row(client, login_as, db):
    others_case_id = case_id_of(client, login_as("other@school.kr"), "1-1-02")

    client.get(f"/api/cases/{others_case_id}", headers=login_as("test@school.kr"))

    assert db.query(AuditLog).filter(AuditLog.action == "view_case").count() == 0


def student_id_of(client, headers, code):
    """학생 코드로 학생 번호를 찾는다."""
    rows = client.get("/api/students", headers=headers).json()
    return next(row["id"] for row in rows if row["display_code"] == code)


def test_open_case_for_student_without_case(client, login_as, db):
    me = login_as("test@school.kr")
    student_id = student_id_of(client, me, "2-3-11")

    response = client.post(
        f"/api/students/{student_id}/cases", json={"summary": "  담임 의뢰, 수업 중 눈물 "}, headers=me
    )

    assert response.status_code == 201
    body = response.json()
    assert (body["status"], body["risk_level"], body["summary"], body["closed_at"], body["notes"]) == (
        "open",
        "none",
        "담임 의뢰, 수업 중 눈물",
        None,
        [],
    )
    assert body["student"]["display_code"] == "2-3-11"
    assert body["opened_at"][:10] == str(now_kst().date())
    row = next(r for r in client.get("/api/students", headers=me).json() if r["display_code"] == "2-3-11")
    assert row["latest_case"]["id"] == body["id"]
    assert db.query(AuditLog).filter_by(action="open_case", target_type="case", target_id=body["id"]).count() == 1


def test_open_case_refused_while_one_is_active(client, login_as):
    me = login_as("test@school.kr")
    for code in ("2-1-07", "1-2-09"):
        response = client.post(f"/api/students/{student_id_of(client, me, code)}/cases", json={}, headers=me)
        assert (response.status_code, response.json()["detail"]) == (409, "이미 상담이 진행 중입니다.")


def test_returning_student_gets_a_new_case(client, login_as):
    me = login_as("test@school.kr")
    old_case_id = case_id_of(client, me, "3-3-21")

    response = client.post(f"/api/students/{student_id_of(client, me, '3-3-21')}/cases", json={}, headers=me)

    assert response.status_code == 201
    assert response.json()["id"] != old_case_id
    assert client.get(f"/api/cases/{old_case_id}", headers=me).json()["status"] == "closed"
    assert case_id_of(client, me, "3-3-21") == response.json()["id"]


def test_open_case_for_others_student_is_404(client, login_as):
    others_student_id = student_id_of(client, login_as("other@school.kr"), "1-1-02")

    response = client.post(f"/api/students/{others_student_id}/cases", json={}, headers=login_as("test@school.kr"))

    assert response.status_code == 404


def test_update_risk_status_summary(client, login_as, db):
    me = login_as("test@school.kr")
    case_id = case_id_of(client, me, "3-2-12")

    response = client.patch(
        f"/api/cases/{case_id}",
        json={"risk_level": "crisis", "status": "monitoring", "summary": "보호자 상담 뒤 관찰"},
        headers=me,
    )

    assert response.status_code == 200
    body = response.json()
    assert (body["risk_level"], body["status"], body["summary"], body["closed_at"]) == (
        "crisis",
        "monitoring",
        "보호자 상담 뒤 관찰",
        None,
    )
    body = client.patch(f"/api/cases/{case_id}", json={"summary": ""}, headers=me).json()
    assert (body["risk_level"], body["status"], body["summary"]) == ("crisis", "monitoring", None)
    rows = client.get("/api/students", headers=me).json()
    assert [row["display_code"] for row in rows[:2]] == ["2-1-07", "3-2-12"]
    assert db.query(AuditLog).filter_by(action="update_case", target_id=case_id).count() == 2


def test_invalid_risk_or_status_is_422(client, login_as):
    me = login_as("test@school.kr")
    case_id = case_id_of(client, me, "2-1-07")

    assert client.patch(f"/api/cases/{case_id}", json={"risk_level": "red"}, headers=me).status_code == 422
    assert client.patch(f"/api/cases/{case_id}", json={"status": "paused"}, headers=me).status_code == 422


def test_close_case_sets_closed_at_and_locks_it(client, login_as, db):
    me = login_as("test@school.kr")
    case_id = case_id_of(client, me, "2-1-07")

    response = client.patch(f"/api/cases/{case_id}", json={"status": "closed", "summary": "학기 말 종결"}, headers=me)

    assert response.status_code == 200
    body = response.json()
    assert (body["status"], body["summary"]) == ("closed", "학기 말 종결")
    assert body["closed_at"] is not None
    assert body["closed_at"][:10] == str(now_kst().date())
    assert db.query(AuditLog).filter_by(action="close_case", target_id=case_id).count() == 1
    locked = client.patch(f"/api/cases/{case_id}", json={"risk_level": "none"}, headers=me)
    assert (locked.status_code, locked.json()["detail"]) == (
        409,
        "종결한 상담은 수정할 수 없습니다. 새 상담일지를 쓰면 새 상담이 시작됩니다.",
    )
    rows = client.get("/api/students", headers=me).json()
    assert next(r for r in rows if r["display_code"] == "2-1-07")["latest_case"]["status"] == "closed"
    # 종결한 케이스는 진행 중인 케이스보다 아래에 나온다
    assert [r["display_code"] for r in rows] == ["3-2-12", "1-2-09", "2-1-07", "3-3-21", "2-3-11"]


def test_db_refuses_two_active_cases_for_one_student(db):
    from datetime import datetime

    import pytest
    from sqlalchemy.exc import IntegrityError

    from app.models import Case, Student

    student = db.query(Student).filter_by(name="정우주").one()
    db.add(Case(student_id=student.id, status="open", risk_level="none", opened_at=datetime(2026, 10, 1)))
    db.commit()
    db.add(Case(student_id=student.id, status="monitoring", risk_level="none", opened_at=datetime(2026, 10, 2)))
    with pytest.raises(IntegrityError):
        db.commit()
    db.rollback()
    db.add(Case(student_id=student.id, status="closed", risk_level="none", opened_at=datetime(2026, 10, 3)))
    db.commit()


def test_latest_case_tie_breaks_by_id(client, login_as, db):
    from datetime import datetime

    from app.models import Case, Student

    me = login_as("test@school.kr")
    student = db.query(Student).filter_by(name="정우주").one()
    same = datetime(2026, 10, 24, 9, 0, 0)
    old = Case(student_id=student.id, status="closed", risk_level="crisis", opened_at=same, closed_at=same)
    db.add(old)
    db.commit()
    new = Case(student_id=student.id, status="open", risk_level="none", opened_at=same)
    db.add(new)
    db.commit()

    row = next(r for r in client.get("/api/students", headers=me).json() if r["display_code"] == "2-3-11")

    assert row["latest_case"]["id"] == new.id


def test_update_others_case_is_404(client, login_as):
    others_case_id = case_id_of(client, login_as("other@school.kr"), "1-1-02")

    response = client.patch(
        f"/api/cases/{others_case_id}", json={"risk_level": "none"}, headers=login_as("test@school.kr")
    )

    assert response.status_code == 404
