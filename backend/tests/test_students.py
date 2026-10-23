def codes_of(response):
    """응답에서 학생 코드만 순서대로 뽑는다."""
    return [row["display_code"] for row in response.json()]     # 학생 목록 응답에서 display_code만 뽑아서 리스트로 돌려준다

def test_students_requires_login(client):
    """학생 목록은 로그인해야 볼 수 있다."""
    response = client.get("/api/students")  # 로그인하지 않고 학생 목록을 요청하면

    assert response.status_code == 401

def test_only_my_students(client, login_as):
    """학생 목록은 로그인한 상담사의 학생만 나온다."""
    response = client.get("/api/students", headers=login_as("test@school.kr"))   # 로그인한 상담사(테스트@school.kr)가 자신의 학생들만 볼 수 있다

    assert response.status_code == 200
    assert "중1-A-02" not in codes_of(response)  # 다른 상담사(다른@school.kr)의 학생은 안 보인다
    assert len(codes_of(response)) == 5  # 테스트 상담사(테스트@school.kr)의 학생은 5명이다

def test_sorted_by_risk(client, login_as):
    """학생 목록은 위험도 순서대로 나온다."""
    response = client.get("/api/students", headers=login_as("test@school.kr"))

    # 위기 -> 주의 -> 관찰 -> 정상 -> 케이스 없음
    assert codes_of(response) == ["중2-A-07", "중3-B-12", "중1-B-09", "중3-C-21", "중2-C-11"]  # 위험도 순서대로 정렬되어야 한다

def test_sorted_by_risk_not_by_insertion_order(client, login_as, db):
    """위험도순은 저장된 순서와 무관하다 — 나중에 등록된 '위기' 학생이 맨 앞으로 (같은 위험도면 학생 코드순)."""
    from datetime import datetime

    from app.models import Case, Counselor, Student

    me_id = db.query(Counselor).filter(Counselor.email == "test@school.kr").one().id
    late = Student(display_code="중1-Z-99", grade=1, counselor_id=me_id)
    db.add(late)
    db.flush()
    db.add(Case(student_id=late.id, risk_level="crisis", status="open", opened_at=datetime(2026, 10, 1)))
    db.commit()

    response = client.get("/api/students", headers=login_as("test@school.kr"))

    assert codes_of(response) == ["중1-Z-99", "중2-A-07", "중3-B-12", "중1-B-09", "중3-C-21", "중2-C-11"]


def test_latest_case_is_shown(client, login_as):
    """학생 목록에서 각 학생의 가장 최근 케이스가 붙어 나온다."""
    response = client.get("/api/students", headers=login_as("test@school.kr"))
    rows = {row["display_code"]: row for row in response.json()}    # 학생 코드별로 딕셔너리로 만들어서 돌려준다

    assert rows["중3-C-21"]["latest_case"]["risk_level"] == "none"  # 최근 케이스가 '정상'인 학생은 latest_case에 그 케이스가 붙어 나온다
    assert rows["중2-C-11"]["latest_case"] is None  # 케이스가 없던 학생은 latest_case가 None

def test_rows_carry_latest_run_note_and_schedule_like_the_dashboard(client, login_as, db):
    """학생 목록의 줄은 홈의 담당 학생 표와 같은 칸(4-4): 최근 검사 · 최근 상담 · 다음 일정. 보는 것도 열람 기록(list_students)에 남는다."""
    from app.models import AuditLog

    me = login_as("test@school.kr")
    rows = {row["display_code"]: row for row in client.get("/api/students", headers=me).json()}

    assert rows["중2-A-07"]["last_note_at"] == "2026-08-12T14:00:00"  # conftest의 일지 셋 중 가장 늦은 상담 일시
    assert (rows["중2-A-07"]["latest_run"], rows["중2-A-07"]["next_schedule_at"]) == (None, None)
    assert set(rows["중2-C-11"]) == {"id", "display_code", "grade", "latest_case", "latest_run", "last_note_at", "next_schedule_at"}
    db.expire_all()
    assert [(log.action, log.target_type) for log in db.query(AuditLog).filter(AuditLog.action == "list_students").all()] == [("list_students", "counselor")]


def test_other_counselor_sees_only_theirs(client, login_as):
    """다른 상담사로 로그인하면, 그 상담사의 학생만 나온다."""
    response = client.get("/api/students", headers=login_as("other@school.kr"))

    assert codes_of(response) == ["중1-A-02"]  # 다른 상담사(다른@school.kr)의 학생은 1명뿐이다
