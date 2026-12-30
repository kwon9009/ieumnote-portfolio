from app import seed
from app.core.clock import current_school_year
from app.models import AuditLog, Case, Counselor, SessionNote, Student, StudentEnrollment

ME = "test@school.kr"
OTHER = "other@school.kr"
YEAR = current_school_year()
NEXT = YEAR + 1


def named(db, name: str) -> Student:
    db.expire_all()
    return db.query(Student).filter_by(name=name).one()


def lines_of(db, student_id: int) -> list[tuple]:
    """학생의 학적 이력. (학년도, 학년, 반, 번호, 상태)"""
    db.expire_all()
    found = db.query(StudentEnrollment).filter_by(student_id=student_id).order_by(StudentEnrollment.school_year).all()
    return [(row.school_year, row.grade, row.class_no, row.number, row.status) for row in found]


def line(year: int, code: str, status: str = "enrolled", ended_on: str | None = None) -> dict:
    """응답에 들어 있는 학적 이력 한 줄."""
    return {"school_year": year, "display_code": code, "status": status, "ended_on": ended_on}


def move_up(client, headers, student_id: int, code: str, year: int = NEXT, **more):
    """학년도와 자리를 함께 고쳐 새 학년도로 올린다."""
    grade, class_no, number = (int(part) for part in code.split("-"))
    return client.patch(
        f"/api/students/{student_id}",
        json={"school_year": year, "grade": grade, "class_no": class_no, "number": number, **more},
        headers=headers,
    )


def remove(client, headers, student_id: int, year: int):
    return client.delete(f"/api/students/{student_id}/enrollments/{year}", headers=headers)


def test_the_list_carries_each_students_lines_newest_first(client, login_as, db):
    me = login_as(ME)
    haru = named(db, "강하루").id
    assert move_up(client, me, haru, "3-1-05").status_code == 200

    rows = {row["name"]: row for row in client.get("/api/students", headers=me).json()}
    home = client.get("/api/dashboard", headers=me).json()["students"]

    assert rows["강하루"]["enrollments"] == [line(NEXT, "3-1-05"), line(YEAR, "2-1-07")]
    assert (rows["강하루"]["school_year"], rows["강하루"]["display_code"]) == (NEXT, "3-1-05")
    assert rows["서도담"]["enrollments"] == [line(YEAR, "3-2-12")]
    assert "문소율" not in rows
    assert len(home) == 5
    assert all(row["enrollments"] == [] for row in home)


def test_the_student_window_gets_the_lines_with_status_and_date(client, login_as, db):
    me = login_as(ME)
    dodam = named(db, "서도담").id
    left = client.patch(f"/api/students/{dodam}", json={"status": "on_leave", "ended_on": f"{YEAR}-09-01"}, headers=me)
    back = move_up(client, me, dodam, "3-4-02", status="enrolled", ended_on=None)

    assert left.status_code == 200
    assert left.json()["enrollments"] == [line(YEAR, "3-2-12", "on_leave", f"{YEAR}-09-01")]
    assert back.status_code == 200, back.text
    assert back.json()["enrollments"] == [line(NEXT, "3-4-02"), line(YEAR, "3-2-12", "on_leave", f"{YEAR}-09-01")]
    assert client.get(f"/api/students/{dodam}", headers=me).json()["enrollments"] == back.json()["enrollments"]
    assert (back.json()["status"], back.json()["ended_on"]) == ("enrolled", None)


def test_deleting_an_older_line_removes_only_that_line(client, login_as, db):
    me = login_as(ME)
    haru = named(db, "강하루").id
    assert move_up(client, me, haru, "3-1-05").status_code == 200
    records = (
        db.query(Case).filter_by(student_id=haru).count(),
        db.query(SessionNote).filter_by(student_id=haru).count(),
    )

    done = remove(client, me, haru, YEAR)

    assert done.status_code == 200 and done.json()["enrollments"] == [line(NEXT, "3-1-05")], done.text
    assert (done.json()["school_year"], done.json()["display_code"]) == (NEXT, "3-1-05")
    assert lines_of(db, haru) == [(NEXT, 3, 1, 5, "enrolled")]
    assert (
        (db.query(Case).filter_by(student_id=haru).count(), db.query(SessionNote).filter_by(student_id=haru).count())
        == records
        == (1, 3)
    )
    assert db.query(AuditLog).filter_by(action="delete_enrollment", target_type="student", target_id=haru).count() == 1


def test_deleting_the_newest_line_puts_the_student_back(client, login_as, db):
    me = login_as(ME)
    haru = named(db, "강하루").id
    assert client.patch(f"/api/students/{haru}", json={"status": "on_leave"}, headers=me).status_code == 200
    assert move_up(client, me, haru, "3-1-05", status="enrolled").status_code == 200
    assert lines_of(db, haru) == [(YEAR, 2, 1, 7, "on_leave"), (NEXT, 3, 1, 5, "enrolled")]

    done = remove(client, me, haru, NEXT)
    newcomer = client.post(
        "/api/students",
        json={"name": "새로온이", "school_year": NEXT, "grade": 3, "class_no": 1, "number": 5},
        headers=me,
    )

    assert done.status_code == 200 and done.json()["enrollments"] == [line(YEAR, "2-1-07", "on_leave")], done.text
    assert (done.json()["school_year"], done.json()["display_code"], done.json()["status"]) == (
        YEAR,
        "2-1-07",
        "on_leave",
    )
    assert lines_of(db, haru) == [(YEAR, 2, 1, 7, "on_leave")]
    assert newcomer.status_code == 201, newcomer.text
    assert (
        db.query(Case).filter_by(student_id=haru).count(),
        db.query(SessionNote).filter_by(student_id=haru).count(),
    ) == (1, 3)


def test_going_back_lands_on_the_nearest_earlier_year(client, login_as, db):
    me = login_as(ME)
    haru = named(db, "강하루")
    seed.add_earlier_seats(db, YEAR - 1, ((haru, "1-1-05"),))
    db.commit()
    haru = haru.id
    assert move_up(client, me, haru, "3-1-05").status_code == 200

    done = remove(client, me, haru, NEXT)

    assert done.status_code == 200 and done.json()["enrollments"] == [line(YEAR, "2-1-07"), line(YEAR - 1, "1-1-05")], (
        done.text
    )
    assert (done.json()["school_year"], done.json()["display_code"]) == (YEAR, "2-1-07")
    assert lines_of(db, haru) == [(YEAR - 1, 1, 1, 5, "enrolled"), (YEAR, 2, 1, 7, "enrolled")]


def test_the_only_line_cannot_be_deleted(client, login_as, db):
    me = login_as(ME)
    uju = named(db, "정우주").id

    refused = remove(client, me, uju, YEAR)

    assert refused.status_code == 409
    assert refused.json()["detail"] == "학적 이력이 한 줄뿐이라 삭제할 수 없습니다."
    assert lines_of(db, uju) == [(YEAR, 2, 3, 11, "enrolled")]
    assert db.query(AuditLog).filter_by(action="delete_enrollment").count() == 0


def test_going_back_is_refused_when_the_old_seat_is_taken(client, login_as, db):
    me = login_as(ME)
    haru, uju = named(db, "강하루").id, named(db, "정우주").id
    assert move_up(client, me, haru, "3-1-05").status_code == 200
    assert move_up(client, me, uju, "3-1-06").status_code == 200
    taken = client.post("/api/students", json={"name": "뒤에온이", "grade": 2, "class_no": 1, "number": 7}, headers=me)
    other = db.query(Counselor).filter_by(email=OTHER).one().id
    db.add(Student(name="남의학생", school_year=YEAR, grade=2, class_no=3, number=11, counselor_id=other))
    db.commit()

    mine = remove(client, me, haru, NEXT)
    hidden = remove(client, me, uju, NEXT)

    assert taken.status_code == 201
    assert mine.status_code == 409
    assert mine.json()["detail"] == f"돌아갈 자리({YEAR}학년도 2-1-07)에 뒤에온이 학생이 있습니다."
    assert hidden.status_code == 409
    assert hidden.json()["detail"] == f"돌아갈 자리({YEAR}학년도 2-3-11)에 다른 학생이 있습니다."
    assert lines_of(db, haru) == [(YEAR, 2, 1, 7, "enrolled"), (NEXT, 3, 1, 5, "enrolled")]
    assert lines_of(db, uju) == [(YEAR, 2, 3, 11, "enrolled"), (NEXT, 3, 1, 6, "enrolled")]
    assert db.query(AuditLog).filter_by(action="delete_enrollment").count() == 0


def test_only_my_students_lines_and_only_known_years(client, login_as, db):
    me = login_as(ME)
    soyul, haru = named(db, "문소율").id, named(db, "강하루").id
    db.execute(
        StudentEnrollment.__table__.insert().values(
            student_id=soyul, school_year=YEAR - 1, grade=1, class_no=1, number=1
        )
    )
    db.commit()

    theirs = remove(client, me, soyul, YEAR - 1)
    unknown = remove(client, me, haru, YEAR - 3)
    nobody = remove(client, me, 9999, YEAR)

    assert theirs.status_code == 404
    assert theirs.json()["detail"] == nobody.json()["detail"] == "학생을 찾을 수 없습니다."
    assert unknown.status_code == 404
    assert unknown.json()["detail"] == "학적 이력에 없는 학년도입니다."
    assert len(lines_of(db, soyul)) == 2
    assert lines_of(db, haru) == [(YEAR, 2, 1, 7, "enrolled")]


def test_sample_data_can_give_last_years_seats(client, login_as, db):
    me = login_as(ME)
    haru, dodam = named(db, "강하루"), named(db, "서도담")
    seed.add_earlier_seats(db, YEAR - 1, ((haru, "1-1-05"), (dodam, "2-2-11")))
    db.commit()

    rows = {row["name"]: row for row in client.get("/api/students", headers=me).json()}

    assert rows["강하루"]["enrollments"] == [line(YEAR, "2-1-07"), line(YEAR - 1, "1-1-05")]
    assert rows["서도담"]["enrollments"] == [line(YEAR, "3-2-12"), line(YEAR - 1, "2-2-11")]
    assert (rows["강하루"]["school_year"], rows["강하루"]["display_code"], rows["강하루"]["status"]) == (
        YEAR,
        "2-1-07",
        "enrolled",
    )
    assert rows["정우주"]["enrollments"] == [line(YEAR, "2-3-11")]
