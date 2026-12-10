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
    assert "1-1-02" not in codes_of(response)  # 다른 상담사(다른@school.kr)의 학생은 안 보인다
    assert len(codes_of(response)) == 5  # 테스트 상담사(테스트@school.kr)의 학생은 5명이다

def test_sorted_by_risk(client, login_as):
    """학생 목록은 위험도 순서대로 나온다."""
    response = client.get("/api/students", headers=login_as("test@school.kr"))

    # 위기 -> 주의 -> 관찰 -> 정상 -> 케이스 없음
    assert codes_of(response) == ["2-1-07", "3-2-12", "1-2-09", "3-3-21", "2-3-11"]  # 위험도 순서대로 정렬되어야 한다

def test_sorted_by_risk_not_by_insertion_order(client, login_as, db):
    """위험도순은 저장된 순서와 무관하다 — 나중에 등록된 '위기' 학생이 맨 앞으로 (같은 위험도면 자리순)."""
    from datetime import datetime

    from app.core.clock import current_school_year
    from app.models import Case, Counselor, Student

    me_id = db.query(Counselor).filter(Counselor.email == "test@school.kr").one().id
    late = Student(name="늦은이", school_year=current_school_year(), grade=1, class_no=26, number=99, counselor_id=me_id)
    db.add(late)
    db.flush()
    db.add(Case(student_id=late.id, risk_level="crisis", status="open", opened_at=datetime(2026, 10, 1)))
    db.commit()

    response = client.get("/api/students", headers=login_as("test@school.kr"))

    assert codes_of(response) == ["1-26-99", "2-1-07", "3-2-12", "1-2-09", "3-3-21", "2-3-11"]


def test_latest_case_is_shown(client, login_as):
    """학생 목록에서 각 학생의 가장 최근 케이스가 붙어 나온다."""
    response = client.get("/api/students", headers=login_as("test@school.kr"))
    rows = {row["display_code"]: row for row in response.json()}    # 학생 코드별로 딕셔너리로 만들어서 돌려준다

    assert rows["3-3-21"]["latest_case"]["risk_level"] == "none"  # 최근 케이스가 '정상'인 학생은 latest_case에 그 케이스가 붙어 나온다
    assert rows["2-3-11"]["latest_case"] is None  # 케이스가 없던 학생은 latest_case가 None

def test_rows_carry_latest_run_note_and_schedule_like_the_dashboard(client, login_as, db):
    """학생 목록의 줄은 홈의 담당 학생 표와 같은 칸(4-4): 최근 검사 · 최근 상담 · 다음 일정. 보는 것도 열람 기록(list_students)에 남는다."""
    from app.models import AuditLog

    me = login_as("test@school.kr")
    rows = {row["display_code"]: row for row in client.get("/api/students", headers=me).json()}

    assert rows["2-1-07"]["last_note_at"] == "2026-08-12T14:00:00"  # conftest의 일지 셋 중 가장 늦은 상담 일시
    assert (rows["2-1-07"]["latest_run"], rows["2-1-07"]["next_schedule_at"]) == (None, None)
    assert set(rows["2-3-11"]) == {"id", "display_code", "name", "grade", "school_year", "gender", "concern_group", "suicide_risk", "consent_at", "under_14", "status", "latest_case", "latest_run", "last_note_at", "next_schedule_at", "enrollments"}   # 학적 이력은 '학년도 고르기'가 쓴다 (F25-o)
    assert rows["2-3-11"]["enrollments"] == [{"school_year": rows["2-3-11"]["school_year"], "display_code": "2-3-11", "status": "enrolled", "ended_on": None}]  # 한 해만 다닌 학생은 지금 자리 한 줄
    db.expire_all()
    assert [(log.action, log.target_type) for log in db.query(AuditLog).filter(AuditLog.action == "list_students").all()] == [("list_students", "counselor")]


def test_other_counselor_sees_only_theirs(client, login_as):
    """다른 상담사로 로그인하면, 그 상담사의 학생만 나온다."""
    response = client.get("/api/students", headers=login_as("other@school.kr"))

    assert codes_of(response) == ["1-1-02"]  # 다른 상담사(다른@school.kr)의 학생은 1명뿐이다


def test_rows_carry_name_and_the_code_is_computed_from_the_seat(client, login_as):
    """학생 줄엔 이름이 실리고, 학생 코드 '2-1-07'은 자리(학년 · 반 · 번호)에서 계산된다 — 저장하지 않는다 (4-9, 결정 10 · 19)."""
    rows = {row["display_code"]: row for row in client.get("/api/students", headers=login_as("test@school.kr")).json()}

    assert (rows["2-1-07"]["name"], rows["2-1-07"]["grade"]) == ("강하루", 2)
    assert set(rows) == {"2-1-07", "3-2-12", "1-2-09", "3-3-21", "2-3-11"}


def test_same_seat_in_the_same_school_year_is_rejected_by_the_db(db):
    """같은 학년도의 같은 자리는 한 명(uq_students_seat). 이름은 같아도 된다 — 동명이인."""
    import pytest
    from sqlalchemy.exc import IntegrityError

    from app.core.clock import current_school_year
    from app.models import Student

    db.add(Student(name="강하루", school_year=current_school_year(), grade=1, class_no=1, number=3))  # 동명이인 — 자리가 다르니 들어간다
    db.commit()
    db.add(Student(name="다른이", school_year=current_school_year(), grade=2, class_no=1, number=7))  # 2-1-07 은 이미 있다
    with pytest.raises(IntegrityError):
        db.commit()
    db.rollback()
    db.add(Student(name="다른이", school_year=current_school_year() + 1, grade=2, class_no=1, number=7))  # 다음 학년도의 같은 자리는 다른 학생
    db.commit()


def test_ties_are_in_seat_order_not_code_string_order(client, login_as, db):
    """같은 자리의 순서는 숫자순 — 9반이 10반보다 앞. 코드 글자순이었다면 '1-10-05'가 '1-9-01' 앞에 온다 (4-9 검토)."""
    from app.core.clock import current_school_year
    from app.models import Counselor, Student

    me_id = db.query(Counselor).filter(Counselor.email == "test@school.kr").one().id
    db.add_all([Student(name="열반", school_year=current_school_year(), grade=1, class_no=10, number=5, counselor_id=me_id),
                Student(name="구반", school_year=current_school_year(), grade=1, class_no=9, number=1, counselor_id=me_id)])
    db.commit()

    codes = codes_of(client.get("/api/students", headers=login_as("test@school.kr")))

    assert codes[-3:] == ["1-9-01", "1-10-05", "2-3-11"]  # 케이스 없는 학생들 — 자리순


def test_flagged_students_come_right_after_open_cases(client, login_as, db):
    """정서행동 관심군의 자살위험 · 우선관리군은 진행 중 케이스 바로 뒤 — 종결 · 케이스 없음보다 앞(F4-2: 표를 쪽으로 나누면 뒤쪽 줄은 안 보인다).
    둘 중엔 자살위험이 먼저. 진행 중 케이스가 있으면 케이스 위험도 자리 그대로이고, 일반관리군은 올리지 않는다. 홈 표도 같은 순서."""
    from datetime import datetime

    from app.core.clock import current_school_year
    from app.models import Case, Counselor, Student

    me_id = db.query(Counselor).filter(Counselor.email == "test@school.kr").one().id
    year = current_school_year()
    def add(seat, name, **flags):
        grade, class_no, number = (int(part) for part in seat.split("-"))
        student = Student(name=name, school_year=year, grade=grade, class_no=class_no, number=number, counselor_id=me_id, **flags)
        db.add(student)
        db.flush()
        return student
    add("3-9-09", "위험이", suicide_risk=True)  # 자리는 뒤여도 케이스 없는 학생들보다 앞
    add("1-5-01", "우선이", concern_group="priority")
    closed = add("1-5-02", "종결이", suicide_risk=True)
    add("1-5-03", "일반이", concern_group="general")
    db.add(Case(student_id=closed.id, risk_level="crisis", status="closed", opened_at=datetime(2026, 9, 1)))
    db.query(Student).filter(Student.name == "임시우").one().suicide_risk = True  # 진행 중(관찰) 케이스가 있는 학생 — 제자리
    db.query(Student).filter(Student.name == "서도담").one().concern_group = "priority"  # 진행 중(주의) — 관심군을 케이스보다 먼저 보면 관찰 뒤로 밀려 잡힌다
    db.commit()

    me = login_as("test@school.kr")
    expected = ["2-1-07", "3-2-12", "1-2-09", "1-5-02", "3-9-09", "1-5-01", "3-3-21", "1-5-03", "2-3-11"]
    assert codes_of(client.get("/api/students", headers=me)) == expected
    assert [row["display_code"] for row in client.get("/api/dashboard", headers=me).json()["students"]] == expected
