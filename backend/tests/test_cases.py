from app.core.clock import now_kst
from app.models import AuditLog, Counselor

def case_id_of(client, headers, code):
    """그 상담사의 학생 목록에서, 학생 코드로 가장 최근 케이스 번호를 찾는다."""
    rows = client.get("/api/students", headers=headers).json()
    return next(row["latest_case"]["id"] for row in rows if row["display_code"] == code)


def test_case_requires_login(client):
    """로그인하지 않고 케이스 상세를 요청하면 401 Unauthorized."""
    response = client.get("/api/cases/1")

    assert response.status_code == 401


def test_my_case_detail(client, login_as):
    """내 상담사 학생(중2-A-07)의 케이스 상세를 요청하면, 학생 코드와 상담일지 목록이 나온다."""
    me = login_as("test@school.kr")
    case_id = case_id_of(client, me, "중2-A-07")

    response = client.get(f"/api/cases/{case_id}", headers=me)

    assert response.status_code == 200
    body = response.json()
    assert body["student"]["display_code"] == "중2-A-07"
    held = [note["held_at"] for note in body["notes"]]
    assert held == ["2026-08-12T14:00:00", "2026-06-30T14:00:00", "2026-05-12T14:00:00"]  # 최신순


def test_other_counselors_case_is_404(client, login_as):
    """다른 상담사 학생의 케이스를 요청하면 404 Not Found."""
    # 다른 상담사 학생(중1-A-02)의 케이스 번호를 알아낸 뒤, 내 토큰으로 그 번호를 직접 요청해 본다
    others_case_id = case_id_of(client, login_as("other@school.kr"), "중1-A-02")

    response = client.get(f"/api/cases/{others_case_id}", headers=login_as("test@school.kr"))

    assert response.status_code == 404  # 403이 아니라 404 — 그런 케이스가 있다는 것조차 알려 주지 않는다


def test_missing_and_others_case_look_the_same(client, login_as):
    """없는 케이스와 남의 케이스를 요청하면, 똑같이 404 Not Found가 나온다."""
    others_case_id = case_id_of(client, login_as("other@school.kr"), "중1-A-02")
    my_headers = login_as("test@school.kr")

    others = client.get(f"/api/cases/{others_case_id}", headers=my_headers)
    missing = client.get("/api/cases/9999", headers=my_headers)

    assert missing.status_code == 404
    assert others.json() == missing.json()  # 남의 케이스와 없는 케이스의 답이 글자까지 같다

def test_opening_my_case_leaves_one_audit_row(client, login_as, db):
    """내 케이스르를 열면 열람 기록이 한 줄 남는다 - 누가, 무엇을, 어느 케이스에, 언제"""
    me = login_as("test@school.kr")
    case_id = case_id_of(client, me, "중2-A-07")

    client.get(f"/api/cases/{case_id}", headers=me)
    
    # 감사 로그 확인
    logs = db.query(AuditLog).filter(AuditLog.action == "view_case").all()  # 학생 목록(list_students) 기록은 따로
    my_id = db.query(Counselor).filter_by(email="test@school.kr").one().id
    assert len(logs) == 1
    assert (logs[0].counselor_id, logs[0].action, logs[0].target_type, logs[0].target_id) == (my_id, "view_case", "case", case_id)
    assert logs[0].created_at is not None  # 언제 열었는지 기록이 남는다

def test_denied_case_leaves_no_audit_row(client, login_as, db):
    """남의 케이스는 404로 열리지 않았으니 열람 기록도 남지 않는다."""
    others_case_id = case_id_of(client, login_as("other@school.kr"), "중1-A-02")

    client.get(f"/api/cases/{others_case_id}", headers=login_as("test@school.kr"))

    assert db.query(AuditLog).filter(AuditLog.action == "view_case").count() == 0  # 케이스 열람 기록이 남지 않는다


# ── 접수 · 위험도 · 종결 (4-5) ─────────────────────────────
def student_id_of(client, headers, code):
    """그 상담사의 학생 목록에서, 학생 코드로 학생 번호를 찾는다."""
    rows = client.get("/api/students", headers=headers).json()
    return next(row["id"] for row in rows if row["display_code"] == code)


def test_open_case_for_student_without_case(client, login_as, db):
    """케이스 없는 학생(중2-C-11)을 접수하면 새 케이스(진행 중 · 일반)가 생기고, 목록의 최근 케이스가 그것이 된다. 기록 한 줄."""
    me = login_as("test@school.kr")
    student_id = student_id_of(client, me, "중2-C-11")

    response = client.post(f"/api/students/{student_id}/cases", json={"summary": "  담임 의뢰 — 수업 중 눈물 "}, headers=me)

    assert response.status_code == 201
    body = response.json()
    assert (body["status"], body["risk_level"], body["summary"], body["closed_at"], body["notes"]) == ("open", "none", "담임 의뢰 — 수업 중 눈물", None, [])
    assert body["student"]["display_code"] == "중2-C-11"
    assert body["opened_at"][:10] == str(now_kst().date())  # 접수 시각은 서버가, 한국 날짜로
    row = next(r for r in client.get("/api/students", headers=me).json() if r["display_code"] == "중2-C-11")
    assert row["latest_case"]["id"] == body["id"]
    assert db.query(AuditLog).filter_by(action="open_case", target_type="case", target_id=body["id"]).count() == 1


def test_open_case_refused_while_one_is_active(client, login_as):
    """진행 중(open) · 모니터링(monitoring) 케이스가 있으면 접수할 수 없다(409) — 케이스는 한 번에 하나."""
    me = login_as("test@school.kr")
    for code in ("중2-A-07", "중1-B-09"):
        response = client.post(f"/api/students/{student_id_of(client, me, code)}/cases", json={}, headers=me)
        assert (response.status_code, response.json()["detail"]) == (409, "진행 중인 케이스가 있습니다.")


def test_returning_student_gets_a_new_case(client, login_as):
    """종결한 케이스만 있는 학생(중3-C-21)은 새로 접수할 수 있다 — 옛 케이스는 종결인 채 그대로, 목록의 최근 케이스는 새것."""
    me = login_as("test@school.kr")
    old_case_id = case_id_of(client, me, "중3-C-21")

    response = client.post(f"/api/students/{student_id_of(client, me, '중3-C-21')}/cases", json={}, headers=me)

    assert response.status_code == 201
    assert response.json()["id"] != old_case_id
    assert client.get(f"/api/cases/{old_case_id}", headers=me).json()["status"] == "closed"
    assert case_id_of(client, me, "중3-C-21") == response.json()["id"]


def test_open_case_for_others_student_is_404(client, login_as):
    """남의 학생은 접수할 수 없다 — 없는 학생과 똑같이 404."""
    others_student_id = student_id_of(client, login_as("other@school.kr"), "중1-A-02")

    response = client.post(f"/api/students/{others_student_id}/cases", json={}, headers=login_as("test@school.kr"))

    assert response.status_code == 404


def test_update_risk_status_summary(client, login_as, db):
    """위험도 · 상태 · 요약은 보낸 칸만 바뀐다. 요약은 ""로 비운다. 위험도가 오르면 목록 순서도 바뀐다. 기록은 update_case."""
    me = login_as("test@school.kr")
    case_id = case_id_of(client, me, "중3-B-12")  # 주의 · 진행 중

    response = client.patch(f"/api/cases/{case_id}", json={"risk_level": "crisis", "status": "monitoring", "summary": "보호자 상담 뒤 관찰"}, headers=me)

    assert response.status_code == 200
    body = response.json()
    assert (body["risk_level"], body["status"], body["summary"], body["closed_at"]) == ("crisis", "monitoring", "보호자 상담 뒤 관찰", None)
    body = client.patch(f"/api/cases/{case_id}", json={"summary": ""}, headers=me).json()
    assert (body["risk_level"], body["status"], body["summary"]) == ("crisis", "monitoring", None)
    rows = client.get("/api/students", headers=me).json()
    assert [row["display_code"] for row in rows[:2]] == ["중2-A-07", "중3-B-12"]  # 위기 둘이 맨 위 (같은 위험도는 코드순)
    assert db.query(AuditLog).filter_by(action="update_case", target_id=case_id).count() == 2


def test_invalid_risk_or_status_is_422(client, login_as):
    me = login_as("test@school.kr")
    case_id = case_id_of(client, me, "중2-A-07")

    assert client.patch(f"/api/cases/{case_id}", json={"risk_level": "red"}, headers=me).status_code == 422
    assert client.patch(f"/api/cases/{case_id}", json={"status": "paused"}, headers=me).status_code == 422


def test_close_case_sets_closed_at_and_locks_it(client, login_as, db):
    """종결하면 종결 시각이 찍히고(한국 날짜) 기록은 close_case. 종결한 케이스는 고칠 수 없고(409), 목록엔 종결로 보인다."""
    me = login_as("test@school.kr")
    case_id = case_id_of(client, me, "중2-A-07")

    response = client.patch(f"/api/cases/{case_id}", json={"status": "closed", "summary": "학기 말 종결"}, headers=me)

    assert response.status_code == 200
    body = response.json()
    assert (body["status"], body["summary"]) == ("closed", "학기 말 종결")
    assert body["closed_at"] is not None and body["closed_at"][:10] == str(now_kst().date())
    assert db.query(AuditLog).filter_by(action="close_case", target_id=case_id).count() == 1
    locked = client.patch(f"/api/cases/{case_id}", json={"risk_level": "none"}, headers=me)
    assert (locked.status_code, locked.json()["detail"]) == (409, "종결한 케이스는 고칠 수 없습니다. 다시 온 학생은 새로 접수하세요.")
    rows = client.get("/api/students", headers=me).json()
    assert next(r for r in rows if r["display_code"] == "중2-A-07")["latest_case"]["status"] == "closed"
    # 종결한 케이스는 진행 중 전부의 아래, 케이스 없는 학생의 위 — 종결한 위기가 맨 위에 '위기'로 남지 않는다
    assert [r["display_code"] for r in rows] == ["중3-B-12", "중1-B-09", "중2-A-07", "중3-C-21", "중2-C-11"]


def test_db_refuses_two_active_cases_for_one_student(db):
    """같은 학생에 진행 중 케이스를 둘 넣으면 DB가 거부한다(부분 유니크 인덱스) — 접수 둘이 같은 순간에 와도 하나만 남는다."""
    from datetime import datetime

    import pytest
    from sqlalchemy.exc import IntegrityError

    from app.models import Case, Student

    student = db.query(Student).filter_by(display_code="중2-C-11").one()
    db.add(Case(student_id=student.id, status="open", risk_level="none", opened_at=datetime(2026, 10, 1)))
    db.commit()
    db.add(Case(student_id=student.id, status="monitoring", risk_level="none", opened_at=datetime(2026, 10, 2)))
    with pytest.raises(IntegrityError):
        db.commit()
    db.rollback()
    db.add(Case(student_id=student.id, status="closed", risk_level="none", opened_at=datetime(2026, 10, 3)))  # 종결은 여럿 가능
    db.commit()


def test_latest_case_tie_breaks_by_id(client, login_as, db):
    """접수 시각이 같은 케이스 둘(종결 → 다시 접수가 같은 초에)이면 나중에 만든 것이 '최근 케이스'다."""
    from datetime import datetime

    from app.models import Case, Student

    me = login_as("test@school.kr")
    student = db.query(Student).filter_by(display_code="중2-C-11").one()
    same = datetime(2026, 10, 24, 9, 0, 0)
    old = Case(student_id=student.id, status="closed", risk_level="crisis", opened_at=same, closed_at=same)
    db.add(old)
    db.commit()
    new = Case(student_id=student.id, status="open", risk_level="none", opened_at=same)
    db.add(new)
    db.commit()

    row = next(r for r in client.get("/api/students", headers=me).json() if r["display_code"] == "중2-C-11")

    assert row["latest_case"]["id"] == new.id


def test_update_others_case_is_404(client, login_as):
    others_case_id = case_id_of(client, login_as("other@school.kr"), "중1-A-02")

    response = client.patch(f"/api/cases/{others_case_id}", json={"risk_level": "none"}, headers=login_as("test@school.kr"))

    assert response.status_code == 404
