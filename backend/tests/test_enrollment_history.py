"""학적 이력을 보고 고치기 (F25-o, 결정 155): 학생 목록의 줄과 학생 한 명의 응답에 학적 이력이 실리고, 잘못 생긴 줄을 지울 수 있다.
피드백(2026-12-04) 7번: 학생 연도별 검색(과거 학생 이력). 13번에서 남은 일: 잘못 이은 학생을 되돌리는 길, 한 명씩 새 학년도로 올리는 길."""
from app import seed
from app.core.clock import current_school_year
from app.models import AuditLog, Case, Counselor, SessionNote, Student, StudentEnrollment

ME = "test@school.kr"
OTHER = "other@school.kr"
YEAR = current_school_year()
NEXT = YEAR + 1

# 시험 자료(conftest): 내 학생은 2-1-07 강하루(진행 중 케이스, 일지 3건), 3-2-12 서도담, 1-2-09 임시우, 3-3-21 류한결, 2-3-11 정우주. 다른 계정의 학생은 1-1-02 문소율


def named(db, name: str) -> Student:
    db.expire_all()
    return db.query(Student).filter_by(name=name).one()


def lines_of(db, student_id: int) -> list[tuple]:
    """한 학생의 학적 줄을 학년도 순서로: (학년도, 학년, 반, 번호, 상태)"""
    db.expire_all()
    found = db.query(StudentEnrollment).filter_by(student_id=student_id).order_by(StudentEnrollment.school_year).all()
    return [(row.school_year, row.grade, row.class_no, row.number, row.status) for row in found]


def line(year: int, code: str, status: str = "enrolled", ended_on: str | None = None) -> dict:
    """응답에 실리는 학적 줄의 모양."""
    return {"school_year": year, "display_code": code, "status": status, "ended_on": ended_on}


def move_up(client, headers, student_id: int, code: str, year: int = NEXT, **more):
    """학생 정보 창이 하듯 학년도와 자리를 함께 고친다(한 명씩 새 학년도로 올리기)."""
    grade, class_no, number = (int(part) for part in code.split("-"))
    return client.patch(f"/api/students/{student_id}", json={"school_year": year, "grade": grade, "class_no": class_no, "number": number, **more}, headers=headers)


def remove(client, headers, student_id: int, year: int):
    return client.delete(f"/api/students/{student_id}/enrollments/{year}", headers=headers)


def test_the_list_carries_each_students_lines_newest_first(client, login_as, db):
    """학생 목록의 줄마다 학적 이력이 늦은 학년도부터 실린다: 화면의 '학년도 고르기'가 그해에 다닌 학생을 그해의 자리로 보여 준다.
    홈의 담당 학생 표는 쓰지 않으니 싣지 않는다(빈 목록)."""
    me = login_as(ME)
    haru = named(db, "강하루").id
    assert move_up(client, me, haru, "3-1-05").status_code == 200

    rows = {row["name"]: row for row in client.get("/api/students", headers=me).json()}
    home = client.get("/api/dashboard", headers=me).json()["students"]

    assert rows["강하루"]["enrollments"] == [line(NEXT, "3-1-05"), line(YEAR, "2-1-07")]
    assert (rows["강하루"]["school_year"], rows["강하루"]["display_code"]) == (NEXT, "3-1-05")   # 줄의 자리는 지금 자리 그대로다
    assert rows["서도담"]["enrollments"] == [line(YEAR, "3-2-12")]
    assert "문소율" not in rows   # 다른 계정의 학생은 줄도 이력도 오지 않는다
    assert len(home) == 5 and all(row["enrollments"] == [] for row in home)


def test_the_student_window_gets_the_lines_with_status_and_date(client, login_as, db):
    """학생 한 명의 응답(학생 정보 창)에는 줄마다 그해의 학적과 날짜가 함께 온다. 새 학년도로 올린 뒤에도 지난해의 줄은 그해의 값 그대로다."""
    me = login_as(ME)
    dodam = named(db, "서도담").id
    left = client.patch(f"/api/students/{dodam}", json={"status": "on_leave", "ended_on": f"{YEAR}-09-01"}, headers=me)
    back = move_up(client, me, dodam, "3-4-02", status="enrolled", ended_on=None)

    assert left.status_code == 200 and left.json()["enrollments"] == [line(YEAR, "3-2-12", "on_leave", f"{YEAR}-09-01")]
    assert back.status_code == 200, back.text
    assert back.json()["enrollments"] == [line(NEXT, "3-4-02"), line(YEAR, "3-2-12", "on_leave", f"{YEAR}-09-01")]
    assert client.get(f"/api/students/{dodam}", headers=me).json()["enrollments"] == back.json()["enrollments"]
    assert (back.json()["status"], back.json()["ended_on"]) == ("enrolled", None)   # 학생의 학적은 지금 학년도의 줄에서 읽는다


def test_deleting_an_older_line_removes_only_that_line(client, login_as, db):
    """지난 학년도의 줄을 지우면 그 줄만 없어진다. 학생의 지금 자리, 케이스와 일지는 그대로다. 지운 일은 기록에 남는다."""
    me = login_as(ME)
    haru = named(db, "강하루").id
    assert move_up(client, me, haru, "3-1-05").status_code == 200
    records = (db.query(Case).filter_by(student_id=haru).count(), db.query(SessionNote).filter_by(student_id=haru).count())

    done = remove(client, me, haru, YEAR)

    assert done.status_code == 200 and done.json()["enrollments"] == [line(NEXT, "3-1-05")], done.text
    assert (done.json()["school_year"], done.json()["display_code"]) == (NEXT, "3-1-05")
    assert lines_of(db, haru) == [(NEXT, 3, 1, 5, "enrolled")]
    assert (db.query(Case).filter_by(student_id=haru).count(), db.query(SessionNote).filter_by(student_id=haru).count()) == records == (1, 3)
    assert db.query(AuditLog).filter_by(action="delete_enrollment", target_type="student", target_id=haru).count() == 1


def test_deleting_the_newest_line_puts_the_student_back(client, login_as, db):
    """지금 학년도의 줄을 지우면 학생이 바로 앞 학년도의 자리로 돌아간다: 명단을 올리다 잘못 이어진 학생을 되돌리는 길이다.
    학적은 돌아간 줄의 값으로 읽히고, 비운 새 학년도의 자리에는 다른 학생을 넣을 수 있다. 케이스와 일지는 그대로다."""
    me = login_as(ME)
    haru = named(db, "강하루").id
    assert client.patch(f"/api/students/{haru}", json={"status": "on_leave"}, headers=me).status_code == 200
    assert move_up(client, me, haru, "3-1-05", status="enrolled").status_code == 200
    assert lines_of(db, haru) == [(YEAR, 2, 1, 7, "on_leave"), (NEXT, 3, 1, 5, "enrolled")]

    done = remove(client, me, haru, NEXT)
    newcomer = client.post("/api/students", json={"name": "새로온이", "school_year": NEXT, "grade": 3, "class_no": 1, "number": 5}, headers=me)

    assert done.status_code == 200 and done.json()["enrollments"] == [line(YEAR, "2-1-07", "on_leave")], done.text
    assert (done.json()["school_year"], done.json()["display_code"], done.json()["status"]) == (YEAR, "2-1-07", "on_leave")
    assert lines_of(db, haru) == [(YEAR, 2, 1, 7, "on_leave")]
    assert newcomer.status_code == 201, newcomer.text
    assert (db.query(Case).filter_by(student_id=haru).count(), db.query(SessionNote).filter_by(student_id=haru).count()) == (1, 3)


def test_going_back_lands_on_the_nearest_earlier_year(client, login_as, db):
    """이력이 세 줄이면 지금 학년도의 줄을 지웠을 때 바로 앞 학년도의 자리로 돌아간다(가장 오래된 줄이 아니다). 그보다 앞의 줄은 그대로 남는다."""
    me = login_as(ME)
    haru = named(db, "강하루")
    seed.add_earlier_seats(db, YEAR - 1, ((haru, "1-1-05"),))
    db.commit()
    haru = haru.id
    assert move_up(client, me, haru, "3-1-05").status_code == 200

    done = remove(client, me, haru, NEXT)

    assert done.status_code == 200 and done.json()["enrollments"] == [line(YEAR, "2-1-07"), line(YEAR - 1, "1-1-05")], done.text
    assert (done.json()["school_year"], done.json()["display_code"]) == (YEAR, "2-1-07")
    assert lines_of(db, haru) == [(YEAR - 1, 1, 1, 5, "enrolled"), (YEAR, 2, 1, 7, "enrolled")]


def test_the_only_line_cannot_be_deleted(client, login_as, db):
    """이력이 한 줄뿐이면 지울 수 없다(학생에게는 지금 자리가 있어야 한다). 아무것도 바뀌지 않고 기록도 남지 않는다."""
    me = login_as(ME)
    uju = named(db, "정우주").id

    refused = remove(client, me, uju, YEAR)

    assert refused.status_code == 409 and refused.json()["detail"] == "학적 이력이 한 줄뿐이라 삭제할 수 없습니다."
    assert lines_of(db, uju) == [(YEAR, 2, 3, 11, "enrolled")]
    assert db.query(AuditLog).filter_by(action="delete_enrollment").count() == 0


def test_going_back_is_refused_when_the_old_seat_is_taken(client, login_as, db):
    """돌아갈 자리에 지금 다른 학생이 앉아 있으면 거절하고 아무것도 바꾸지 않는다. 내게 보이는 학생이면 이름을 알리고, 다른 계정의 학생이면 알리지 않는다(결정 150)."""
    me = login_as(ME)
    haru, uju = named(db, "강하루").id, named(db, "정우주").id
    assert move_up(client, me, haru, "3-1-05").status_code == 200
    assert move_up(client, me, uju, "3-1-06").status_code == 200
    taken = client.post("/api/students", json={"name": "뒤에온이", "grade": 2, "class_no": 1, "number": 7}, headers=me)   # 강하루가 떠난 올해 2-1-07에 새 학생
    other = db.query(Counselor).filter_by(email=OTHER).one().id
    db.add(Student(name="남의학생", school_year=YEAR, grade=2, class_no=3, number=11, counselor_id=other))   # 정우주가 떠난 올해 2-3-11에 다른 계정의 학생
    db.commit()

    mine = remove(client, me, haru, NEXT)
    hidden = remove(client, me, uju, NEXT)

    assert taken.status_code == 201
    assert mine.status_code == 409 and mine.json()["detail"] == f"돌아갈 자리({YEAR}학년도 2-1-07)에 뒤에온이 학생이 있습니다."
    assert hidden.status_code == 409 and hidden.json()["detail"] == f"돌아갈 자리({YEAR}학년도 2-3-11)에 다른 학생이 있습니다."
    assert lines_of(db, haru) == [(YEAR, 2, 1, 7, "enrolled"), (NEXT, 3, 1, 5, "enrolled")]
    assert lines_of(db, uju) == [(YEAR, 2, 3, 11, "enrolled"), (NEXT, 3, 1, 6, "enrolled")]
    assert db.query(AuditLog).filter_by(action="delete_enrollment").count() == 0


def test_only_my_students_lines_and_only_known_years(client, login_as, db):
    """다른 계정의 학생은 없는 학생과 똑같이 404이고, 이력에 없는 학년도도 404다. 아무것도 바뀌지 않는다."""
    me = login_as(ME)
    soyul, haru = named(db, "문소율").id, named(db, "강하루").id
    db.execute(StudentEnrollment.__table__.insert().values(student_id=soyul, school_year=YEAR - 1, grade=1, class_no=1, number=1))   # 다른 계정 학생의 지난 줄
    db.commit()

    theirs = remove(client, me, soyul, YEAR - 1)
    unknown = remove(client, me, haru, YEAR - 3)
    nobody = remove(client, me, 9999, YEAR)

    assert theirs.status_code == 404 and theirs.json()["detail"] == nobody.json()["detail"] == "학생을 찾을 수 없습니다."
    assert unknown.status_code == 404 and unknown.json()["detail"] == "학적 이력에 없는 학년도입니다."
    assert len(lines_of(db, soyul)) == 2 and lines_of(db, haru) == [(YEAR, 2, 1, 7, "enrolled")]


def test_sample_data_can_give_last_years_seats(client, login_as, db):
    """가상 자료의 지난해 자리(seed.add_earlier_seats): 학생에게 지난 학년도의 줄이 하나 더 생겨 목록의 응답에 실리고, 지금 자리와 학적은 그대로다."""
    me = login_as(ME)
    haru, dodam = named(db, "강하루"), named(db, "서도담")
    seed.add_earlier_seats(db, YEAR - 1, ((haru, "1-1-05"), (dodam, "2-2-11")))
    db.commit()

    rows = {row["name"]: row for row in client.get("/api/students", headers=me).json()}

    assert rows["강하루"]["enrollments"] == [line(YEAR, "2-1-07"), line(YEAR - 1, "1-1-05")]
    assert rows["서도담"]["enrollments"] == [line(YEAR, "3-2-12"), line(YEAR - 1, "2-2-11")]
    assert (rows["강하루"]["school_year"], rows["강하루"]["display_code"], rows["강하루"]["status"]) == (YEAR, "2-1-07", "enrolled")
    assert rows["정우주"]["enrollments"] == [line(YEAR, "2-3-11")]
