def codes_of(response):
    """응답의 학생 코드를 순서대로 모은다."""
    return [row["display_code"] for row in response.json()]


def test_students_requires_login(client):
    response = client.get("/api/students")

    assert response.status_code == 401


def test_only_my_students(client, login_as):
    response = client.get("/api/students", headers=login_as("test@school.kr"))

    assert response.status_code == 200
    assert "1-1-02" not in codes_of(response)
    assert len(codes_of(response)) == 5


def test_sorted_by_risk(client, login_as):
    response = client.get("/api/students", headers=login_as("test@school.kr"))

    # 위기, 주의, 관찰, 정상, 케이스 없음 순
    assert codes_of(response) == ["2-1-07", "3-2-12", "1-2-09", "3-3-21", "2-3-11"]


def test_sorted_by_risk_not_by_insertion_order(client, login_as, db):
    from datetime import datetime

    from app.core.clock import current_school_year
    from app.models import Case, Counselor, Student

    me_id = db.query(Counselor).filter(Counselor.email == "test@school.kr").one().id
    late = Student(
        name="늦은이", school_year=current_school_year(), grade=1, class_no=26, number=99, counselor_id=me_id
    )
    db.add(late)
    db.flush()
    db.add(Case(student_id=late.id, risk_level="crisis", status="open", opened_at=datetime(2026, 10, 1)))
    db.commit()

    response = client.get("/api/students", headers=login_as("test@school.kr"))

    assert codes_of(response) == ["1-26-99", "2-1-07", "3-2-12", "1-2-09", "3-3-21", "2-3-11"]


def test_latest_case_is_shown(client, login_as):
    response = client.get("/api/students", headers=login_as("test@school.kr"))
    rows = {row["display_code"]: row for row in response.json()}

    assert rows["3-3-21"]["latest_case"]["risk_level"] == "none"
    assert rows["2-3-11"]["latest_case"] is None


def test_rows_carry_latest_run_note_and_schedule_like_the_dashboard(client, login_as, db):
    from app.models import AuditLog

    me = login_as("test@school.kr")
    rows = {row["display_code"]: row for row in client.get("/api/students", headers=me).json()}

    assert rows["2-1-07"]["last_note_at"] == "2026-08-12T14:00:00"
    assert (rows["2-1-07"]["latest_run"], rows["2-1-07"]["next_schedule_at"]) == (None, None)
    assert set(rows["2-3-11"]) == {
        "id",
        "display_code",
        "name",
        "grade",
        "school_year",
        "gender",
        "concern_group",
        "suicide_risk",
        "consent_at",
        "under_14",
        "status",
        "latest_case",
        "latest_run",
        "last_note_at",
        "next_schedule_at",
        "enrollments",
    }
    assert rows["2-3-11"]["enrollments"] == [
        {"school_year": rows["2-3-11"]["school_year"], "display_code": "2-3-11", "status": "enrolled", "ended_on": None}
    ]
    db.expire_all()
    assert [
        (log.action, log.target_type) for log in db.query(AuditLog).filter(AuditLog.action == "list_students").all()
    ] == [("list_students", "counselor")]


def test_other_counselor_sees_only_theirs(client, login_as):
    response = client.get("/api/students", headers=login_as("other@school.kr"))

    assert codes_of(response) == ["1-1-02"]


def test_rows_carry_name_and_the_code_is_computed_from_the_seat(client, login_as):
    rows = {row["display_code"]: row for row in client.get("/api/students", headers=login_as("test@school.kr")).json()}

    assert (rows["2-1-07"]["name"], rows["2-1-07"]["grade"]) == ("강하루", 2)
    assert set(rows) == {"2-1-07", "3-2-12", "1-2-09", "3-3-21", "2-3-11"}


def test_same_seat_in_the_same_school_year_is_rejected_by_the_db(db):
    import pytest
    from sqlalchemy.exc import IntegrityError

    from app.core.clock import current_school_year
    from app.models import Student

    db.add(Student(name="강하루", school_year=current_school_year(), grade=1, class_no=1, number=3))
    db.commit()
    db.add(Student(name="다른이", school_year=current_school_year(), grade=2, class_no=1, number=7))
    with pytest.raises(IntegrityError):
        db.commit()
    db.rollback()
    db.add(Student(name="다른이", school_year=current_school_year() + 1, grade=2, class_no=1, number=7))
    db.commit()


def test_ties_are_in_seat_order_not_code_string_order(client, login_as, db):
    from app.core.clock import current_school_year
    from app.models import Counselor, Student

    me_id = db.query(Counselor).filter(Counselor.email == "test@school.kr").one().id
    db.add_all(
        [
            Student(name="열반", school_year=current_school_year(), grade=1, class_no=10, number=5, counselor_id=me_id),
            Student(name="구반", school_year=current_school_year(), grade=1, class_no=9, number=1, counselor_id=me_id),
        ]
    )
    db.commit()

    codes = codes_of(client.get("/api/students", headers=login_as("test@school.kr")))

    assert codes[-3:] == ["1-9-01", "1-10-05", "2-3-11"]


def test_flagged_students_come_right_after_open_cases(client, login_as, db):
    from datetime import datetime

    from app.core.clock import current_school_year
    from app.models import Case, Counselor, Student

    me_id = db.query(Counselor).filter(Counselor.email == "test@school.kr").one().id
    year = current_school_year()

    def add(seat, name, **flags):
        grade, class_no, number = (int(part) for part in seat.split("-"))
        student = Student(
            name=name, school_year=year, grade=grade, class_no=class_no, number=number, counselor_id=me_id, **flags
        )
        db.add(student)
        db.flush()
        return student

    add("3-9-09", "위험이", suicide_risk=True)
    add("1-5-01", "우선이", concern_group="priority")
    closed = add("1-5-02", "종결이", suicide_risk=True)
    add("1-5-03", "일반이", concern_group="general")
    db.add(Case(student_id=closed.id, risk_level="crisis", status="closed", opened_at=datetime(2026, 9, 1)))
    db.query(Student).filter(Student.name == "임시우").one().suicide_risk = True
    db.query(Student).filter(Student.name == "서도담").one().concern_group = "priority"
    db.commit()

    me = login_as("test@school.kr")
    expected = ["2-1-07", "3-2-12", "1-2-09", "1-5-02", "3-9-09", "1-5-01", "3-3-21", "1-5-03", "2-3-11"]
    assert codes_of(client.get("/api/students", headers=me)) == expected
    assert [row["display_code"] for row in client.get("/api/dashboard", headers=me).json()["students"]] == expected
