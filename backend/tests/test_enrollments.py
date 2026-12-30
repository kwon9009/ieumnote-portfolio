from datetime import date

from app import demo_pack, seed
from app.core.clock import current_school_year, now_kst
from app.models import Counselor, Student, StudentEnrollment
from app.services.builtin_assessments import sync_builtin_assessments

ME = "test@school.kr"
OTHER = "other@school.kr"
YEAR = current_school_year()


def lines_of(db, student_id: int) -> list[tuple]:
    """학생의 학적 이력. (학년도, 학년, 반, 번호, 상태)"""
    db.expire_all()
    found = db.query(StudentEnrollment).filter_by(student_id=student_id).order_by(StudentEnrollment.school_year).all()
    return [(row.school_year, row.grade, row.class_no, row.number, row.status) for row in found]


def broken_students(db) -> list[int]:
    """지금 자리와 학적 이력이 맞지 않는 학생의 번호. 비어 있어야 한다."""
    db.expire_all()
    broken = []
    for student in db.query(Student).all():
        rows = db.query(StudentEnrollment).filter_by(student_id=student.id).all()
        now = [(row.grade, row.class_no, row.number) for row in rows if row.school_year == student.school_year]
        if now != [(student.grade, student.class_no, student.number)] or any(
            row.school_year > student.school_year for row in rows
        ):
            broken.append(student.id)
    return broken


def named(db, name: str) -> Student:
    db.expire_all()
    return db.query(Student).filter_by(name=name).one()


def test_every_way_of_adding_a_student_writes_the_line(client, login_as, db):
    me = login_as(ME)
    assert db.query(StudentEnrollment).count() == db.query(Student).count() == 6
    assert broken_students(db) == []

    made = client.post("/api/students", json={"name": "김새벽", "grade": 1, "class_no": 1, "number": 3}, headers=me)
    roster = "학년,반,번호,이름\n1,4,1,명단하나\n1,4,2,명단둘\n".encode("utf-8-sig")
    uploaded = client.post("/api/students/csv", files={"file": ("명단.csv", roster, "text/csv")}, headers=me)

    assert made.status_code == 201 and uploaded.status_code == 200, (made.text, uploaded.text)
    assert lines_of(db, made.json()["id"]) == [(YEAR, 1, 1, 3, "enrolled")]
    assert lines_of(db, named(db, "명단둘").id) == [(YEAR, 1, 4, 2, "enrolled")]
    assert db.query(StudentEnrollment).count() == db.query(Student).count() == 9
    assert broken_students(db) == []
    assert all(row.started_on is None and row.ended_on is None for row in db.query(StudentEnrollment))


def test_registering_a_roster_student_does_not_add_a_second_line(client, login_as, db):
    me = login_as(ME)
    db.add(Student(name="명단학생", school_year=YEAR, grade=1, class_no=5, number=9, counselor_id=None))
    db.commit()

    claimed = client.post(
        "/api/students", json={"name": "명단학생", "grade": 1, "class_no": 5, "number": 9}, headers=me
    )

    assert claimed.status_code == 201, claimed.text
    assert lines_of(db, claimed.json()["id"]) == [(YEAR, 1, 5, 9, "enrolled")]


def test_fixing_the_seat_within_the_year_moves_the_same_line(client, login_as, db):
    me = login_as(ME)
    haru = named(db, "강하루")

    fixed = client.patch(f"/api/students/{haru.id}", json={"class_no": 2, "number": 30}, headers=me)

    assert fixed.status_code == 200, fixed.text
    assert lines_of(db, haru.id) == [(YEAR, 2, 2, 30, "enrolled")]
    assert broken_students(db) == []


def test_moving_up_a_year_keeps_the_old_line_and_adds_a_new_one(client, login_as, db):
    me = login_as(ME)
    haru, dodam = named(db, "강하루"), named(db, "서도담")

    up = client.patch(
        f"/api/students/{haru.id}", json={"school_year": YEAR + 1, "grade": 3, "class_no": 4, "number": 2}, headers=me
    )
    skipped = client.patch(
        f"/api/students/{dodam.id}", json={"school_year": YEAR + 2, "grade": 3, "class_no": 1, "number": 1}, headers=me
    )

    assert up.status_code == 200 and skipped.status_code == 200, (up.text, skipped.text)
    assert lines_of(db, haru.id) == [(YEAR, 2, 1, 7, "enrolled"), (YEAR + 1, 3, 4, 2, "enrolled")]
    assert lines_of(db, dodam.id) == [(YEAR, 3, 2, 12, "enrolled"), (YEAR + 2, 3, 1, 1, "enrolled")]
    assert broken_students(db) == []


def test_going_back_a_year_drops_the_later_line(client, login_as, db):
    me = login_as(ME)
    haru, dodam = named(db, "강하루"), named(db, "서도담")
    client.patch(
        f"/api/students/{haru.id}", json={"school_year": YEAR + 1, "grade": 3, "class_no": 4, "number": 2}, headers=me
    )

    back = client.patch(
        f"/api/students/{haru.id}", json={"school_year": YEAR, "grade": 2, "class_no": 1, "number": 8}, headers=me
    )
    earlier = client.patch(f"/api/students/{dodam.id}", json={"school_year": YEAR - 1}, headers=me)

    assert back.status_code == 200 and earlier.status_code == 200, (back.text, earlier.text)
    assert lines_of(db, haru.id) == [(YEAR, 2, 1, 8, "enrolled")]
    assert lines_of(db, dodam.id) == [(YEAR - 1, 3, 2, 12, "enrolled")]
    assert broken_students(db) == []


def test_saving_other_fields_leaves_the_lines_alone(client, login_as, db):
    me = login_as(ME)
    haru = named(db, "강하루")
    line = db.query(StudentEnrollment).filter_by(student_id=haru.id).one()
    line.status, line.ended_on = "transferred", date(YEAR, 9, 1)
    db.commit()

    memo = client.patch(f"/api/students/{haru.id}", json={"memo": "전학 감", "name": "강하루"}, headers=me)
    moved = client.patch(f"/api/students/{haru.id}", json={"number": 9}, headers=me)

    assert memo.status_code == 200 and moved.status_code == 200, (memo.text, moved.text)
    assert lines_of(db, haru.id) == [(YEAR, 2, 1, 9, "transferred")]
    assert db.query(StudentEnrollment).filter_by(student_id=haru.id).one().ended_on == date(YEAR, 9, 1)


def test_a_refused_seat_change_writes_nothing(client, login_as, db):
    me = login_as(ME)
    haru = named(db, "강하루")

    refused = client.patch(f"/api/students/{haru.id}", json={"grade": 3, "class_no": 2, "number": 12}, headers=me)

    assert refused.status_code == 409
    assert lines_of(db, haru.id) == [(YEAR, 2, 1, 7, "enrolled")]
    assert broken_students(db) == []


def test_demo_data_also_gets_lines(client, db):
    sync_builtin_assessments(db)
    me, other = (db.query(Counselor).filter_by(email=email).one() for email in (ME, OTHER))
    today = now_kst().date()

    seed.add_demo_school(db, me, today)
    seed.add_bulk_school(db, me, other, 60, today)
    demo_pack.add_pack(db, other, students=10, rng_seed=1)
    db.commit()

    students = db.query(Student).count()
    earlier = db.query(StudentEnrollment).filter(StudentEnrollment.school_year == YEAR - 1).count()
    assert students > 300
    assert db.query(StudentEnrollment).filter_by(school_year=YEAR).count() == students
    assert broken_students(db) == []
    assert 1 <= earlier <= 4
    assert db.query(StudentEnrollment).count() == students + earlier


def test_the_pack_skips_a_last_year_seat_that_is_taken(client, db):
    sync_builtin_assessments(db)
    db.commit()
    me, other = (db.query(Counselor).filter_by(email=email).one() for email in (ME, OTHER))

    def last_year() -> dict[tuple, int]:
        return {
            (row.grade, row.class_no, row.number): row.student_id
            for row in db.query(StudentEnrollment).filter_by(school_year=YEAR - 1)
        }

    demo_pack.add_pack(db, other, students=10, rng_seed=1)
    planned = sorted(last_year())
    db.rollback()
    holder = db.query(Student).filter_by(counselor_id=me.id).first().id
    grade, class_no, number = planned[0]
    db.execute(
        StudentEnrollment.__table__.insert().values(
            student_id=holder, school_year=YEAR - 1, grade=grade, class_no=class_no, number=number
        )
    )
    db.commit()

    made = demo_pack.add_pack(db, other, students=10, rng_seed=1)
    db.commit()

    owners = last_year()
    assert 1 <= len(planned) <= 4
    assert owners[planned[0]] == holder
    assert made["earlier"] == len(owners) - 1 >= len(planned) - 1
    assert broken_students(db) == []
