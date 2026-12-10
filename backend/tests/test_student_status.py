"""학적 상태와 '지난 학생' (F25-m, 결정 153): 학생 정보에서 전출, 졸업 같은 학적과 그 날짜를 적으면 지금 학년도의 학적 줄에 남는다.
지난 학생은 반 명단과 새 학급 실시에서 빠지고, 내 학생 목록에는 상태와 함께 남는다(화면이 '지난 학생' 탭으로 가른다). 기록은 그대로 열린다."""
import re
from datetime import timedelta
from pathlib import Path

import pytest

from app import demo_pack, seed
from app.core.clock import current_school_year, now_kst
from app.core.restore_changes import ENROLL_NAME
from app.models import ENROLLMENT_STATUSES, Case, Counselor, Student, StudentEnrollment
from app.services.builtin_assessments import sync_builtin_assessments

ME = "test@school.kr"
OTHER = "other@school.kr"
YEAR = current_school_year()
TODAY = now_kst().date()
LAST_WEEK = (TODAY - timedelta(days=7)).isoformat()


def student_at(db, seat: str) -> Student:
    """자리('2-1-07')로 올해의 학생을 찾는다."""
    grade, class_no, number = (int(part) for part in seat.split("-"))
    db.expire_all()
    return db.query(Student).filter_by(school_year=YEAR, grade=grade, class_no=class_no, number=number).one()


def lines_of(db, student_id: int) -> list[tuple]:
    """한 학생의 학적 줄을 학년도 순서로: (학년도, 학년, 반, 번호, 상태, 끝난 날)"""
    db.expire_all()
    found = db.query(StudentEnrollment).filter_by(student_id=student_id).order_by(StudentEnrollment.school_year).all()
    return [(row.school_year, row.grade, row.class_no, row.number, row.status, row.ended_on.isoformat() if row.ended_on else None) for row in found]


def mark(client, headers, student_id: int, **body):
    return client.patch(f"/api/students/{student_id}", json=body, headers=headers)


def roster_names(client, headers) -> set[str]:
    return {row["name"] for row in client.get("/api/students/roster", headers=headers).json()}


def my_rows(client, headers) -> dict[str, dict]:
    """내 학생 목록을 이름으로 찾게."""
    return {row["name"]: row for row in client.get("/api/students", headers=headers).json()}


def test_marking_a_student_as_transferred_writes_the_line_of_this_year(client, login_as, db):
    """전출과 날짜를 적으면 지금 학년도의 학적 줄에 남고, 고치기 응답, 학생 한 명 주소, 내 학생 목록이 모두 그 상태를 말한다."""
    me = login_as(ME)
    haru = student_at(db, "2-1-07")
    assert my_rows(client, me)["강하루"]["status"] == "enrolled"

    saved = mark(client, me, haru.id, status="transferred", ended_on=LAST_WEEK)

    assert saved.status_code == 200, saved.text
    assert (saved.json()["status"], saved.json()["ended_on"]) == ("transferred", LAST_WEEK)
    assert lines_of(db, haru.id) == [(YEAR, 2, 1, 7, "transferred", LAST_WEEK)]
    detail = client.get(f"/api/students/{haru.id}", headers=me).json()
    assert (detail["status"], detail["ended_on"]) == ("transferred", LAST_WEEK)
    assert my_rows(client, me)["강하루"]["status"] == "transferred"
    assert my_rows(client, me)["서도담"]["status"] == "enrolled"   # 다른 학생은 그대로


def test_only_what_was_sent_changes_and_enrolled_clears_the_date(client, login_as, db):
    """상태만 보내면 날짜는 그대로, 날짜만 보내면 상태는 그대로다. 날짜는 비워 둘 수 있다. 재학으로 돌리면 날짜는 늘 비워진다(날짜를 함께 보내도)."""
    me = login_as(ME)
    haru = student_at(db, "2-1-07")

    assert mark(client, me, haru.id, status="withdrawn").json()["ended_on"] is None          # 날짜 없이 자퇴
    assert lines_of(db, haru.id) == [(YEAR, 2, 1, 7, "withdrawn", None)]
    assert mark(client, me, haru.id, ended_on=LAST_WEEK).json()["status"] == "withdrawn"     # 날짜만
    assert lines_of(db, haru.id) == [(YEAR, 2, 1, 7, "withdrawn", LAST_WEEK)]
    assert mark(client, me, haru.id, status="graduated").json()["ended_on"] == LAST_WEEK     # 상태만
    assert mark(client, me, haru.id, memo="메모만 고침").json()["status"] == "graduated"        # 다른 칸만 고쳐도 그대로
    assert lines_of(db, haru.id) == [(YEAR, 2, 1, 7, "graduated", LAST_WEEK)]
    assert mark(client, me, haru.id, ended_on=None).json()["ended_on"] is None               # 날짜 비우기
    assert lines_of(db, haru.id) == [(YEAR, 2, 1, 7, "graduated", None)]

    back = mark(client, me, haru.id, status="enrolled", ended_on=LAST_WEEK)
    assert (back.json()["status"], back.json()["ended_on"]) == ("enrolled", None)
    assert lines_of(db, haru.id) == [(YEAR, 2, 1, 7, "enrolled", None)]


def test_a_date_ahead_and_an_unknown_status_are_refused(client, login_as, db):
    """앞날의 날짜, 연도 오타, 모르는 상태는 422. 아무것도 적히지 않는다."""
    me = login_as(ME)
    haru = student_at(db, "2-1-07")
    tomorrow = (TODAY + timedelta(days=1)).isoformat()

    assert mark(client, me, haru.id, status="transferred", ended_on=tomorrow).status_code == 422
    assert mark(client, me, haru.id, status="transferred", ended_on="1999-12-31").status_code == 422
    assert mark(client, me, haru.id, status="dropped").status_code == 422
    assert mark(client, me, haru.id, status="transferred", ended_on=TODAY.isoformat()).status_code == 200   # 오늘은 된다
    assert lines_of(db, haru.id) == [(YEAR, 2, 1, 7, "transferred", TODAY.isoformat())]


def test_every_status_of_the_official_list_is_taken_and_reads_as_past(client, login_as, db):
    """재학이 아닌 여덟 가지(지침 별표 7의 용어) 어느 것으로 적어도 줄에 남고, 명단에서 빠지고, 재학으로 되돌리면 돌아온다."""
    me = login_as(ME)
    haru = student_at(db, "2-1-07")
    assert ENROLLMENT_STATUSES == ("enrolled", "transferred", "on_leave", "exempted", "deferred", "removed", "withdrawn", "expelled", "graduated")

    for status in ENROLLMENT_STATUSES[1:]:
        assert mark(client, me, haru.id, status=status, ended_on=LAST_WEEK).json()["status"] == status
        assert lines_of(db, haru.id) == [(YEAR, 2, 1, 7, status, LAST_WEEK)]
        assert "강하루" not in roster_names(client, me) and my_rows(client, me)["강하루"]["status"] == status
        assert mark(client, me, haru.id, status="enrolled").json()["status"] == "enrolled"
        assert "강하루" in roster_names(client, me)


def test_the_screen_and_the_restore_preview_name_the_same_statuses():
    """화면의 글(labels.ts), 화면의 타입(types.ts), 복구 미리 보기의 글이 서버의 목록과 같은 값, 같은 순서, 같은 이름이다."""
    front = Path(__file__).resolve().parents[2] / "frontend" / "src"
    block = re.search(r"STUDENT_STATUS_LABEL: Record<StudentStatus, string> = \{(.*?)\}", (front / "labels.ts").read_text(encoding="utf-8"), re.S).group(1)
    labels = dict(re.findall(r'(\w+): "([^"]+)"', block))
    union = re.search(r"export type StudentStatus = (.*)", (front / "types.ts").read_text(encoding="utf-8")).group(1)

    assert tuple(labels) == ENROLLMENT_STATUSES
    assert tuple(re.findall(r'"(\w+)"', union)) == ENROLLMENT_STATUSES
    assert labels == ENROLL_NAME and tuple(ENROLL_NAME) == ENROLLMENT_STATUSES
    assert all(len(status) <= 12 for status in ENROLLMENT_STATUSES)   # 학적 줄의 상태 칸은 12글자


def test_the_info_window_sends_the_seat_and_the_status_together(client, login_as, db):
    """학생 정보 창은 모든 칸을 한 번에 보낸다. 자리와 학적이 함께 와도 같은 줄에 둘 다 적힌다. 자리가 겹쳐 거절되면 학적도 적히지 않는다."""
    me = login_as(ME)
    haru = student_at(db, "2-1-07")

    moved = mark(client, me, haru.id, name="강하루", grade=2, class_no=1, number=30, birth_date=None, status="transferred", ended_on=LAST_WEEK)
    assert moved.status_code == 200 and moved.json()["display_code"] == "2-1-30" and moved.json()["status"] == "transferred"
    assert lines_of(db, haru.id) == [(YEAR, 2, 1, 30, "transferred", LAST_WEEK)]

    taken = mark(client, me, haru.id, grade=3, class_no=2, number=12, status="enrolled")   # 서도담의 자리
    assert taken.status_code == 409
    assert lines_of(db, haru.id) == [(YEAR, 2, 1, 30, "transferred", LAST_WEEK)]


def test_the_status_belongs_to_the_school_year(client, login_as, db):
    """상태는 그 학년도의 줄에 붙는다. 학년도가 올라가면 새 줄은 재학으로 시작하고 앞 학년도의 줄은 그대로 남는다.
    학년도와 학적을 한 번에 고치면 학적은 새 학년도의 줄에 적힌다."""
    me = login_as(ME)
    haru, dodam = student_at(db, "2-1-07"), student_at(db, "3-2-12")
    mark(client, me, haru.id, status="transferred", ended_on=LAST_WEEK)

    returned = mark(client, me, haru.id, school_year=YEAR + 1, grade=3, class_no=1, number=7)   # 다음 해에 돌아옴
    assert returned.status_code == 200 and (returned.json()["status"], returned.json()["ended_on"]) == ("enrolled", None)
    assert lines_of(db, haru.id) == [(YEAR, 2, 1, 7, "transferred", LAST_WEEK), (YEAR + 1, 3, 1, 7, "enrolled", None)]

    both = mark(client, me, dodam.id, school_year=YEAR + 1, grade=3, class_no=2, number=12, status="graduated", ended_on=LAST_WEEK)
    assert both.status_code == 200 and both.json()["status"] == "graduated"
    assert lines_of(db, dodam.id) == [(YEAR, 3, 2, 12, "enrolled", None), (YEAR + 1, 3, 2, 12, "graduated", LAST_WEEK)]


def test_past_students_leave_the_roster_but_stay_in_my_list_with_their_records(client, login_as, db):
    """지난 학생은 전교생 명단(반 명단, 등록 화면의 이름 확인)에 없다. 내 학생 목록에는 상태와 함께 남고, 케이스와 검사 이력도 그대로 열린다."""
    me = login_as(ME)
    haru = student_at(db, "2-1-07")
    case_id = my_rows(client, me)["강하루"]["latest_case"]["id"]
    assert "강하루" in roster_names(client, me)

    mark(client, me, haru.id, status="transferred", ended_on=LAST_WEEK)

    assert "강하루" not in roster_names(client, me) and "서도담" in roster_names(client, me)
    assert my_rows(client, me)["강하루"]["status"] == "transferred" and len(my_rows(client, me)) == 5   # 목록에서 빠지지 않는다
    case = client.get(f"/api/cases/{case_id}", headers=me)
    assert case.status_code == 200 and case.json()["student"]["status"] == "transferred" and len(case.json()["notes"]) == 3
    runs = client.get(f"/api/students/{haru.id}/runs", headers=me)
    assert runs.status_code == 200 and runs.json()["student"]["status"] == "transferred"
    home = client.get("/api/dashboard", headers=me).json()
    assert {row["name"]: row["status"] for row in home["students"]}["강하루"] == "transferred"   # 홈이 쓰는 줄(일정의 링크, 학생 고르기)에도 남는다

    mark(client, me, haru.id, status="enrolled")
    assert "강하루" in roster_names(client, me)


def test_the_roster_brings_past_students_only_when_asked(client, login_as, db):
    """등록 화면이 자리의 주인을 확인할 때는 past=true로 지난 학생까지 받는다: 전출한 학생의 자리가 빈 자리로 보이지 않게. 줄마다 학적이 실린다."""
    me = login_as(ME)
    haru = student_at(db, "2-1-07")
    mark(client, me, haru.id, status="transferred", ended_on=LAST_WEEK)

    plain = client.get("/api/students/roster", params={"q": "2-1-07"}, headers=me).json()
    asked = client.get("/api/students/roster", params={"q": "2-1-07", "past": "true"}, headers=me).json()
    everyone = client.get("/api/students/roster", params={"past": "true"}, headers=me).json()

    assert plain == []
    assert [(row["name"], row["display_code"], row["status"], row["is_mine"]) for row in asked] == [("강하루", "2-1-07", "transferred", True)]
    assert {row["status"] for row in everyone if row["name"] != "강하루"} == {"enrolled"}
    assert all(row["display_code"] != "1-1-02" for row in everyone)   # 다른 계정의 학생(문소율)은 past로도 오지 않는다 (F25-j)


def test_a_roster_only_student_can_be_marked_and_others_students_cannot(client, login_as, db):
    """명단으로만 있는 학생(담당 없음)도 학적을 적을 수 있고, 적으면 명단에서 빠진다. 다른 계정의 학생은 없는 학생과 똑같이 404."""
    me = login_as(ME)
    db.add(Student(name="명단학생", school_year=YEAR, grade=1, class_no=5, number=9, counselor_id=None))
    db.commit()
    listed = db.query(Student).filter_by(name="명단학생").one()
    assert "명단학생" in roster_names(client, me)

    assert mark(client, me, listed.id, status="transferred").status_code == 200
    assert "명단학생" not in roster_names(client, me)
    assert db.get(Student, listed.id).counselor_id is None   # 적는 것만으로 담당이 되지는 않는다

    soyul = student_at(db, "1-1-02")   # 다른 계정의 학생
    assert mark(client, me, soyul.id, status="transferred").status_code == 404
    assert lines_of(db, soyul.id) == [(YEAR, 1, 1, 2, "enrolled", None)]


def test_a_student_without_a_line_gets_one_when_marked(client, login_as, db):
    """학적 줄 없이 들어온 학생(앱 밖에서 넣은 줄)은 재학으로 읽히고, 학적을 적으면 지금 자리로 줄이 생긴다."""
    me = login_as(ME)
    haru = student_at(db, "2-1-07")
    db.query(StudentEnrollment).filter_by(student_id=haru.id).delete()
    db.commit()
    assert my_rows(client, me)["강하루"]["status"] == "enrolled" and "강하루" in roster_names(client, me)

    assert mark(client, me, haru.id, status="withdrawn", ended_on=LAST_WEEK).json()["status"] == "withdrawn"
    assert lines_of(db, haru.id) == [(YEAR, 2, 1, 7, "withdrawn", LAST_WEEK)]


def test_counts_above_the_table_skip_past_students(client, login_as, db):
    """표 위의 관심군 수(상담 진행 중이 아닌 자살위험, 우선관리군)는 지난 학생을 세지 않는다."""
    me = login_as(ME)
    wooju, hangyeol = student_at(db, "2-3-11"), student_at(db, "3-3-21")   # 케이스 없음, 종결한 케이스만
    wooju.suicide_risk, wooju.concern_group, hangyeol.concern_group = True, "priority", "priority"
    db.commit()
    counts = client.get("/api/dashboard", headers=me).json()["counts"]
    assert (counts["suicide_outside"], counts["priority_outside"]) == (1, 1)

    mark(client, me, wooju.id, status="withdrawn")
    mark(client, me, hangyeol.id, status="graduated")

    counts = client.get("/api/dashboard", headers=me).json()["counts"]
    assert (counts["suicide_outside"], counts["priority_outside"]) == (0, 0)


def test_schedule_rows_carry_the_status_of_the_student(client, login_as, db):
    """일정 줄의 학생 모양(ORM에서 바로 만드는 길)에도 상태가 실린다. 지난 학생에게 잡아 둔 일정은 그대로 남는다(지우지 않는다)."""
    me = login_as(ME)
    haru = student_at(db, "2-1-07")
    starts = f"{(TODAY + timedelta(days=2)).isoformat()}T10:00:00"
    made = client.post("/api/schedule", json={"kind": "student", "student_id": haru.id, "starts_at": starts}, headers=me)
    assert made.status_code == 201, made.text

    mark(client, me, haru.id, status="transferred", ended_on=LAST_WEEK)

    month = client.get("/api/schedule", params={"from": TODAY.isoformat(), "to": (TODAY + timedelta(days=7)).isoformat()}, headers=me)
    assert month.status_code == 200, month.text
    mine = [item for item in month.json() if item["id"] == made.json()["id"]]
    assert len(mine) == 1 and mine[0]["student"]["status"] == "transferred"


def test_demo_data_has_past_students(client, login_as, db):
    """가상 자료의 지난 학생: seed의 두 명(전출, 지난 학년도의 졸업)과 체험 묶음의 한 명(종결한 날 전출). 기록이 있고, 내 목록에는 상태와 함께, 명단에는 없다."""
    sync_builtin_assessments(db)
    me, other = (db.query(Counselor).filter_by(email=email).one() for email in (ME, OTHER))

    assert seed.add_past_students(db, me, YEAR) == 2
    pack = demo_pack.add_pack(db, other, students=30, rng_seed=1)
    db.commit()

    mine = my_rows(client, login_as(ME))
    assert (mine["채은결"]["status"], mine["채은결"]["display_code"], mine["채은결"]["school_year"]) == ("transferred", "2-2-25", YEAR)
    assert (mine["남지안"]["status"], mine["남지안"]["display_code"], mine["남지안"]["school_year"]) == ("graduated", "3-1-12", YEAR - 1)
    assert all(mine[name]["latest_case"]["status"] == "closed" and mine[name]["last_note_at"] is not None for name in ("채은결", "남지안"))
    assert lines_of(db, mine["남지안"]["id"]) == [(YEAR - 1, 3, 1, 12, "graduated", "2026-02-12")]
    assert not {"채은결", "남지안"} & roster_names(client, login_as(ME))
    numbers = [case_no for (case_no,) in db.query(Case.case_no).all() if case_no]
    assert len(numbers) == len(set(numbers))   # 고유번호가 겹치지 않는다

    others = client.get("/api/students", headers=login_as(OTHER)).json()
    left = [row for row in others if row["status"] != "enrolled"]
    assert pack["past"] == 1 and len(left) == 1 and left[0]["status"] == "transferred" and left[0]["latest_case"]["status"] == "closed"


@pytest.fixture
def class_2_1(db):
    """2학년 1반: 강하루(내 학생, 7번)와 담당 없는 둘(8번, 9번)."""
    sync_builtin_assessments(db)
    for number, name in ((8, "새학생팔"), (9, "새학생구")):
        db.add(Student(name=name, school_year=YEAR, grade=2, class_no=1, number=number, counselor_id=None))
    db.commit()


def open_session(client, headers, **more):
    response = client.post("/api/class-sessions", json={"assessment_id": "gad_7", "grade": 2, "class_no": 1, **more}, headers=headers)
    assert response.status_code == 201, response.text
    return response.json()


def test_a_new_class_session_leaves_past_students_out(client, login_as, db, class_2_1):
    """새로 여는 학급 실시의 명단과 학생 기기의 번호 목록에 지난 학생은 없고, 그 번호를 직접 불러도 명단에 없는 번호와 똑같이 답한다. 지난 학생을 골라 열 수도 없다."""
    me = login_as(ME)
    eight = student_at(db, "2-1-08")
    mark(client, me, eight.id, status="transferred", ended_on=LAST_WEEK)

    session = open_session(client, me)

    assert [row["number"] for row in session["rows"]] == [7, 9]
    numbers = client.post("/api/go", json={"code": session["code"]}).json()
    assert [one["number"] for one in numbers["numbers"]] == [7, 9]
    refused = client.post(f"/api/class/{session['code']}/join", json={"number": 8})
    assert refused.status_code == 404 and "명단에 없어요" in refused.json()["detail"]
    picked = client.post("/api/class-sessions", json={"assessment_id": "gad_7", "grade": 2, "class_no": 1, "student_ids": [eight.id]}, headers=me)
    assert picked.status_code == 422


def test_a_student_who_left_after_starting_keeps_the_row_in_that_session(client, login_as, db, class_2_1):
    """세션에서 검사를 시작한 학생이 그 뒤에 전출해도 그 세션의 현황에는 줄이 남고, 하던 검사는 이어서 할 수 있다. 시작하지 않은 학생은 줄에서 빠진다."""
    me = login_as(ME)
    session = open_session(client, me)
    joined = client.post(f"/api/class/{session['code']}/join", json={"number": 8})
    assert joined.status_code == 200, joined.text

    mark(client, me, student_at(db, "2-1-08").id, status="transferred", ended_on=TODAY.isoformat())   # 검사를 시작한 학생
    mark(client, me, student_at(db, "2-1-09").id, status="transferred", ended_on=TODAY.isoformat())   # 시작하지 않은 학생

    now = client.get(f"/api/class-sessions/{session['id']}", headers=me).json()
    assert [(row["number"], row["status"]) for row in now["rows"]] == [(7, "none"), (8, "joined")]
    assert client.post(f"/api/class/{session['code']}/join", json={"number": 8}).status_code == 200   # 이어서
    assert client.post(f"/api/class/{session['code']}/join", json={"number": 9}).status_code == 404
