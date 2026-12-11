"""새 학년도 명단으로 잇기 (F25-n, 결정 154): 명단의 '이전 반, 이전 번호'로 지난해 학생을 새 자리로 옮긴다. 학생은 같은 학생으로 남고 기록이 이어진다.
이전 자리로 잇지 못한 줄에 이름이 같은 지난해 학생이 있으면 상담사가 고른다. 새 명단에 없는 지난해 맨 위 학년은 한꺼번에 졸업으로 바꿀 수 있다.
피드백(2026-12-04) 13번: 학생 승급 및 이관 관리는 어떻게 할 것인지."""
import json
import re
from datetime import date, timedelta
from pathlib import Path
from typing import get_args

import pytest

from app.core.clock import current_school_year, now_kst
from app.database import Base
from app.models import AuditLog, Case, Counselor, SessionNote, Student, StudentEnrollment
from app.schemas.student import CsvConflict
from app.services import roster

ME = "test@school.kr"
OTHER = "other@school.kr"
YEAR = current_school_year()   # 시험 자료의 학생들이 있는 학년도
NEXT = YEAR + 1                # 올리는 명단의 학년도
QUIET = {"to_confirm": [], "graduating": None, "graduated": 0}   # 실제로 올린 응답에서 늘 같은 칸(졸업을 고르지 않았을 때)

# 시험 자료(conftest): 내 학생은 2-1-07 강하루(진행 중 케이스, 일지 3건), 3-2-12 서도담, 1-2-09 임시우, 3-3-21 류한결, 2-3-11 정우주. 다른 계정의 학생은 1-1-02 문소율
ROSTER = (
    "학년,반,번호,이름,이전 반,이전 번호\n"
    "3,1,5,강하루,1,7\n"      # 2줄: 지난해 2-1-07의 강하루를 3-1-05로 잇는다
    "2,2,3,임시우,2,9\n"      # 3줄: 지난해 1-2-09의 임시우를 2-2-03으로 잇는다
    "1,1,1,새내기,,\n"        # 4줄: 신입생. 새 줄로 넣는다
    "3,4,9,정우주,,\n"        # 5줄: 이전 자리가 없고 지난해 2-3-11에 같은 이름이 있다. 같은 학생인지 상담사가 고른다
)


def upload(client, headers, text, *, year=NEXT, dry_run=False, links=None, **params):
    """명단을 올린다. links는 확인할 줄마다 고른 것({줄: 지난해 학생 번호 또는 None})이고 양식 칸에 JSON으로 간다. 글자를 주면 그대로 보낸다."""
    data = None if links is None else {"links": links if isinstance(links, str) else json.dumps(links)}
    query = {"school_year": year, **({"dry_run": 1} if dry_run else {}), **params}
    return client.post("/api/students/csv", params=query, files={"file": ("명단.csv", text.encode("utf-8-sig"), "text/csv")}, data=data, headers=headers)


def at(db, year, code) -> Student | None:
    """그 학년도의 그 자리('2-1-07')에 지금 앉은 학생."""
    grade, class_no, number = (int(part) for part in code.split("-"))
    db.expire_all()
    return db.query(Student).filter_by(school_year=year, grade=grade, class_no=class_no, number=number).one_or_none()


def lines_of(db, student_id) -> list[tuple]:
    """한 학생의 학적 줄을 학년도 순서로: (학년도, 학년, 반, 번호, 상태)"""
    db.expire_all()
    rows = db.query(StudentEnrollment).filter_by(student_id=student_id).order_by(StudentEnrollment.school_year)
    return [(row.school_year, row.grade, row.class_no, row.number, row.status) for row in rows]


def add_student(db, name, code, *, year=YEAR, owner=None) -> int:
    """학생 하나를 넣고 번호를 돌려준다. owner가 없으면 담당 없는 학생(명단으로만 올린 것과 같다), 있으면 그 계정(메일)의 학생."""
    grade, class_no, number = (int(part) for part in code.split("-"))
    counselor_id = None if owner is None else db.query(Counselor).filter_by(email=owner).one().id
    student = Student(name=name, school_year=year, grade=grade, class_no=class_no, number=number, counselor_id=counselor_id)
    db.add(student)
    db.commit()
    return student.id


def snapshot(db) -> list[tuple]:
    """학생과 학적 줄 전부: 아무것도 적히지 않았는지 볼 때 견준다."""
    db.expire_all()
    students = [(s.id, s.name, s.school_year, s.grade, s.class_no, s.number, s.counselor_id) for s in db.query(Student).order_by(Student.id)]
    lines = [(row.student_id, row.school_year, row.grade, row.class_no, row.number, row.status, row.ended_on) for row in db.query(StudentEnrollment).order_by(StudentEnrollment.id)]
    return students + lines


def test_the_previous_seat_carries_last_years_student_to_the_new_seat(client, login_as, db):
    """세어 보기는 수와 확인할 줄, 졸업으로 바꿀 수 있는 학생 수를 알리고 아무것도 적지 않는다. 올리면 이어진 학생은 같은 학생(같은 번호)으로 새 자리에 앉고,
    케이스와 일지가 그대로 붙어 있으며, 학적 이력에는 지난해의 줄이 남고 새 학년도의 줄이 생긴다. 담당은 바뀌지 않는다."""
    me = login_as(ME)
    haru, siu, woo, dodam = at(db, YEAR, "2-1-07").id, at(db, YEAR, "1-2-09").id, at(db, YEAR, "2-3-11").id, at(db, YEAR, "3-2-12").id
    owner = at(db, YEAR, "2-1-07").counselor_id
    before, count = snapshot(db), db.query(Student).count()

    preview = upload(client, me, ROSTER, dry_run=True)

    assert preview.status_code == 200, preview.text
    assert preview.json() == {"school_years": [NEXT], "added": 1, "linked": 2, "skipped": 0, "conflicts": [],
                              "to_confirm": [{"line": 5, "name": "정우주", "display_code": "3-4-09",
                                              "candidates": [{"id": woo, "name": "정우주", "display_code": "2-3-11", "status": "enrolled", "leaving": False}]}],
                              "graduating": {"school_year": YEAR, "grade": 3, "count": 2}, "graduated": 0}   # 새 명단에 없는 지난해 3학년: 서도담, 류한결
    assert snapshot(db) == before and db.query(AuditLog).filter_by(action="import_students").count() == 0

    done = upload(client, me, ROSTER, links={5: woo})

    assert done.status_code == 200, done.text
    assert done.json() == {"school_years": [NEXT], "added": 1, "linked": 3, "skipped": 0, "conflicts": [], **QUIET}
    moved = at(db, NEXT, "3-1-05")
    assert (moved.id, moved.name, moved.counselor_id) == (haru, "강하루", owner) and at(db, YEAR, "2-1-07") is None
    assert lines_of(db, haru) == [(YEAR, 2, 1, 7, "enrolled"), (NEXT, 3, 1, 5, "enrolled")]
    assert db.query(Case).filter_by(student_id=haru).count() == 1 and db.query(SessionNote).filter_by(student_id=haru).count() == 3   # 기록은 그 학생에게 그대로
    mine = {row["id"]: (row["school_year"], row["display_code"], row["status"]) for row in client.get("/api/students", headers=me).json()}
    assert mine[haru] == (NEXT, "3-1-05", "enrolled") and mine[siu] == (NEXT, "2-2-03", "enrolled") and mine[woo] == (NEXT, "3-4-09", "enrolled")
    assert lines_of(db, woo) == [(YEAR, 2, 3, 11, "enrolled"), (NEXT, 3, 4, 9, "enrolled")]   # 상담사가 같은 학생이라고 고른 줄
    new = at(db, NEXT, "1-1-01")
    assert (new.name, new.counselor_id) == ("새내기", None) and lines_of(db, new.id) == [(NEXT, 1, 1, 1, "enrolled")]
    assert lines_of(db, dodam) == [(YEAR, 3, 2, 12, "enrolled")]   # 졸업을 고르지 않았으면 지난해 3학년은 그대로
    assert db.query(Student).count() == count + 1 and db.query(AuditLog).filter_by(action="import_students").count() == 1


def test_a_row_with_a_namesake_waits_for_the_counselors_choice(client, login_as, db):
    """이전 자리가 없는 줄에 이름이 같은 지난해 학생이 있으면, 고르지 않고는 올릴 수 없다(아무것도 넣지 않는다). 지난해 명단에 없는 학생이나
    확인할 줄이 아닌 줄을 골라 보내도, 읽을 수 없는 값을 보내도 거절한다. '새 학생'으로 고르면 새 줄이 생기고 지난해 학생은 그대로 남는다."""
    me = login_as(ME)
    woo = at(db, YEAR, "2-3-11").id
    text = "학년,반,번호,이름\n3,4,9,정우주\n1,1,1,새내기\n"
    before = snapshot(db)

    refused = [upload(client, me, text), upload(client, me, text, links={2: 999999}), upload(client, me, text, links={2: woo, 3: None}),
               upload(client, me, text, links="고른 것"), upload(client, me, text, links='{"2": "새 학생"}')]

    assert [response.status_code for response in refused] == [422] * 5, [response.text for response in refused]
    details = [response.json()["detail"] for response in refused]
    assert details[0] == "2줄: 지난해 학생과 같은 학생인지 골라 주세요." and "지난해 명단에 없습니다" in details[1] and "미리 보기와 달라진 줄" in details[2]
    assert details[3] == details[4] == "고른 값을 읽을 수 없습니다. 미리 보기를 다시 해 주세요."
    assert snapshot(db) == before   # 새내기도 들어가지 않았다
    done = upload(client, me, text, links={2: None})
    assert done.status_code == 200 and done.json() == {"school_years": [NEXT], "added": 2, "linked": 0, "skipped": 0, "conflicts": [], **QUIET}
    newcomer = at(db, NEXT, "3-4-09")
    assert newcomer.id != woo and newcomer.counselor_id is None and at(db, YEAR, "2-3-11").id == woo and lines_of(db, woo) == [(YEAR, 2, 3, 11, "enrolled")]


def test_two_rows_cannot_take_the_same_student(client, login_as, db):
    """이름이 같은 두 줄이 지난해의 한 학생을 함께 고를 수 없다. 한 줄만 그 학생과 잇고 다른 줄은 새 학생으로 올릴 수 있다."""
    me = login_as(ME)
    woo = at(db, YEAR, "2-3-11").id
    text = "학년,반,번호,이름\n3,4,9,정우주\n3,4,10,정우주\n"

    preview = upload(client, me, text, dry_run=True)
    twice = upload(client, me, text, links={2: woo, 3: woo})
    done = upload(client, me, text, links={2: woo, 3: None})

    assert [(one["line"], [c["id"] for c in one["candidates"]]) for one in preview.json()["to_confirm"]] == [(2, [woo]), (3, [woo])]
    assert twice.status_code == 422 and twice.json()["detail"] == "3줄: 2줄과 같은 지난해 학생을 골랐습니다."
    assert done.status_code == 200 and (done.json()["linked"], done.json()["added"]) == (1, 1)
    assert at(db, NEXT, "3-4-09").id == woo and at(db, NEXT, "3-4-10").id != woo


def test_a_different_name_at_the_previous_seat_is_reported_and_not_added(client, login_as, db):
    """지난해 그 자리의 학생 이름이 줄의 이름과 다르면 넣지 않고 알린다(누구였는지와 함께). 빈칸만 다른 이름은 같은 이름이고, 저장된 이름은 그대로 둔다."""
    me = login_as(ME)
    haru, siu = at(db, YEAR, "2-1-07").id, at(db, YEAR, "1-2-09").id
    text = "학년,반,번호,이름,이전 반,이전 번호\n3,1,5,강하늘,1,7\n2,2,3,임 시우,2,9\n"

    done = upload(client, me, text)

    assert done.status_code == 200, done.text
    assert done.json() == {"school_years": [NEXT], "added": 0, "linked": 1, "skipped": 0, **QUIET,
                           "conflicts": [{"line": 2, "display_code": "3-1-05", "name": "강하늘", "existing_name": "강하루", "kind": "previous_name", "previous_code": "2-1-07"}]}
    assert at(db, YEAR, "2-1-07").id == haru and at(db, NEXT, "3-1-05") is None
    assert (at(db, NEXT, "2-2-03").id, at(db, NEXT, "2-2-03").name) == (siu, "임시우")


def test_uploading_the_same_roster_again_changes_nothing(client, login_as, db):
    """명단을 다시 올려도 안전하다: 이미 이어진 학생과 이미 넣은 줄은 건너뛰고, 학적 줄이 더 생기지 않는다. 다시 고를 것도 없다."""
    me = login_as(ME)
    haru, woo = at(db, YEAR, "2-1-07").id, at(db, YEAR, "2-3-11").id
    assert upload(client, me, ROSTER, links={5: woo}).status_code == 200
    before = snapshot(db)

    preview = upload(client, me, ROSTER, dry_run=True)
    again = upload(client, me, ROSTER)

    assert preview.json() == {"school_years": [NEXT], "added": 0, "linked": 0, "skipped": 4, "conflicts": [], "to_confirm": [], "graduating": {"school_year": YEAR, "grade": 3, "count": 2}, "graduated": 0}
    assert again.status_code == 200 and again.json() == {"school_years": [NEXT], "added": 0, "linked": 0, "skipped": 4, "conflicts": [], **QUIET}
    assert snapshot(db) == before and lines_of(db, haru) == [(YEAR, 2, 1, 7, "enrolled"), (NEXT, 3, 1, 5, "enrolled")]


def test_a_student_already_carried_to_another_seat_is_reported(client, login_as, db):
    """이미 새 학년도의 다른 자리로 이어진 학생을 또 다른 자리로 올리면, 새 줄을 만들지 않고 지금 자리를 알린다(자리는 학생 정보에서 고친다)."""
    me = login_as(ME)
    assert upload(client, me, ROSTER, links={5: at(db, YEAR, "2-3-11").id}).status_code == 200
    before = snapshot(db)

    again = upload(client, me, "학년,반,번호,이름,이전 반,이전 번호\n3,2,9,강하루,1,7\n")

    assert again.status_code == 200, again.text
    assert again.json() == {"school_years": [NEXT], "added": 0, "linked": 0, "skipped": 0, **QUIET,
                            "conflicts": [{"line": 2, "display_code": "3-2-09", "name": "강하루", "existing_name": None, "kind": "moved", "previous_code": "3-1-05"}]}
    assert snapshot(db) == before


def test_an_empty_roster_row_at_the_new_seat_gives_way_to_the_carried_student(client, login_as, db):
    """이전 자리 없이 먼저 올려 생긴 빈 명단 줄(담당도 기록도 없다)이 새 자리에 있으면, 이전 자리가 있는 명단을 올릴 때 그 줄을 없애고 지난해 학생을 그 자리로 잇는다."""
    me = login_as(ME)
    haru, count = at(db, YEAR, "2-1-07").id, db.query(Student).count()
    assert upload(client, me, "학년,반,번호,이름\n3,1,5,강하루\n", links={2: None}).status_code == 200   # '새 학생'으로 올려 같은 사람이 두 줄이 되었다
    empty = at(db, NEXT, "3-1-05").id
    assert empty != haru and db.query(Student).count() == count + 1
    text = "학년,반,번호,이름,이전 반,이전 번호\n3,1,5,강하루,1,7\n"

    preview = upload(client, me, text, dry_run=True)
    done = upload(client, me, text)

    assert (preview.json()["linked"], preview.json()["added"], preview.json()["skipped"], preview.json()["conflicts"]) == (1, 0, 0, [])
    assert done.status_code == 200 and done.json() == {"school_years": [NEXT], "added": 0, "linked": 1, "skipped": 0, "conflicts": [], **QUIET}
    assert at(db, NEXT, "3-1-05").id == haru and db.get(Student, empty) is None and db.query(Student).count() == count
    assert db.query(StudentEnrollment).filter_by(student_id=empty).count() == 0 and lines_of(db, haru) == [(YEAR, 2, 1, 7, "enrolled"), (NEXT, 3, 1, 5, "enrolled")]


def test_a_registered_namesake_at_the_new_seat_blocks_the_link(client, login_as, db):
    """새 자리의 같은 이름 학생이 이미 누군가의 학생이면(등록했거나 일을 시작했다) 없애지 않는다. 잇지 않고 알린다."""
    me = login_as(ME)
    haru = at(db, YEAR, "2-1-07").id
    registered = client.post("/api/students", json={"name": "강하루", "school_year": NEXT, "grade": 3, "class_no": 1, "number": 5}, headers=me)
    assert registered.status_code == 201, registered.text
    before = snapshot(db)

    done = upload(client, me, "학년,반,번호,이름,이전 반,이전 번호\n3,1,5,강하루,1,7\n")

    assert done.status_code == 200, done.text
    assert done.json() == {"school_years": [NEXT], "added": 0, "linked": 0, "skipped": 0, **QUIET,
                           "conflicts": [{"line": 2, "display_code": "3-1-05", "name": "강하루", "existing_name": None, "kind": "occupied", "previous_code": "2-1-07"}]}
    assert snapshot(db) == before and at(db, YEAR, "2-1-07").id == haru and at(db, NEXT, "3-1-05").id == registered.json()["id"]


def test_another_accounts_student_is_neither_moved_nor_named(client, login_as, db):
    """다른 계정의 학생은 내 명단으로 옮겨지지 않고 후보로도 나오지 않는다. 그 학생이 앉은 자리와 겹치면 이름 없이 알린다(결정 150).
    그 계정이 같은 명단을 올리면, 내가 올려 생긴 빈 명단 줄을 없애고 제 학생을 잇는다."""
    me, other = login_as(ME), login_as(OTHER)
    soyul = at(db, YEAR, "1-1-02").id
    text = "학년,반,번호,이름,이전 반,이전 번호\n2,1,2,문소율,1,2\n"

    hidden = upload(client, me, "학년,반,번호,이름\n1,1,2,다른이\n", year=YEAR)
    preview = upload(client, me, text, dry_run=True)
    mine = upload(client, me, text)

    assert hidden.json()["conflicts"] == [{"line": 2, "display_code": "1-1-02", "name": "다른이", "existing_name": None, "kind": "seat", "previous_code": None}]
    assert (preview.json()["added"], preview.json()["linked"], preview.json()["to_confirm"]) == (1, 0, [])
    assert mine.status_code == 200 and (mine.json()["added"], mine.json()["linked"]) == (1, 0)
    row = at(db, NEXT, "2-1-02")
    empty_row = row.id   # 뒤에서 이 줄이 지워진다. 번호를 먼저 받아 둔다
    assert empty_row != soyul and row.counselor_id is None and lines_of(db, soyul) == [(YEAR, 1, 1, 2, "enrolled")]   # 그 학생은 지난해 자리에 그대로
    theirs = upload(client, other, text)
    assert theirs.status_code == 200 and (theirs.json()["added"], theirs.json()["linked"]) == (0, 1)
    assert at(db, NEXT, "2-1-02").id == soyul and at(db, NEXT, "2-1-02").counselor_id is not None
    assert db.query(Student).filter(Student.id == empty_row).count() == 0 and lines_of(db, empty_row) == []   # 빈 명단 줄은 학적 줄까지 사라졌다


def test_the_top_grade_of_last_year_can_graduate_with_the_same_upload(client, login_as, db):
    """새 명단에 없는 지난해 맨 위 학년의 학생(내 학생과 담당 없는 학생)을 올릴 때 한꺼번에 졸업으로 적는다. 날짜는 그 줄의 끝난 날이 된다.
    명단에 다시 나온 학생(유급), 아래 학년의 학생, 다른 계정의 학생은 그대로다. 앞날의 졸업일은 받지 않는다."""
    me = login_as(ME)
    dodam, hangyeol, woo = at(db, YEAR, "3-2-12").id, at(db, YEAR, "3-3-21").id, at(db, YEAR, "2-3-11").id
    listed, theirs, left = add_student(db, "명단삼", "3-1-01"), add_student(db, "남의삼", "3-4-01", owner=OTHER), add_student(db, "떠난삼", "3-4-02")
    assert client.patch(f"/api/students/{left}", json={"status": "transferred"}, headers=me).status_code == 200   # 이미 전출로 적힌 3학년
    text = "학년,반,번호,이름,이전 학년,이전 반,이전 번호\n3,1,5,강하루,,1,7\n3,3,1,류한결,3,3,21\n"   # 류한결은 3학년에 다시 나온다(이전 학년 3)
    day = date(YEAR, 3, 1)   # 학년도의 첫날: 언제 돌려도 오늘보다 앞이거나 오늘이다
    before = snapshot(db)

    preview = upload(client, me, text, dry_run=True)
    ahead = upload(client, me, text, graduate=1, graduated_on=(now_kst().date() + timedelta(days=1)).isoformat())
    assert ahead.status_code == 422 and ahead.json()["detail"] == "학적이 바뀐 날짜를 확인해 주세요." and snapshot(db) == before
    done = upload(client, me, text, graduate=1, graduated_on=day.isoformat())

    assert (preview.json()["linked"], preview.json()["graduating"]) == (2, {"school_year": YEAR, "grade": 3, "count": 2})   # 서도담과 명단삼
    assert done.status_code == 200, done.text
    assert done.json() == {"school_years": [NEXT], "added": 0, "linked": 2, "skipped": 0, "conflicts": [], "to_confirm": [], "graduating": None, "graduated": 2}
    db.expire_all()
    ended = {row.student_id: (row.status, row.ended_on) for row in db.query(StudentEnrollment).filter_by(school_year=YEAR)}
    assert ended[dodam] == ended[listed] == ("graduated", day)
    assert ended[hangyeol] == ended[woo] == ended[theirs] == ("enrolled", None)
    assert ended[left] == ("transferred", None)   # 이미 재학이 아닌 학생의 학적은 덮어쓰지 않는다
    assert lines_of(db, hangyeol) == [(YEAR, 3, 3, 21, "enrolled"), (NEXT, 3, 3, 1, "enrolled")]
    statuses = {row["id"]: row["status"] for row in client.get("/api/students", headers=me).json()}
    assert statuses[dodam] == "graduated" and statuses[hangyeol] == statuses[woo] == "enrolled"


@pytest.mark.parametrize("text", [
    "신학년,신반,신번호,성명,구반,구번호\n3,1,5,강하루,1,7\n",
    "학년,반,번호,이름,이전학년,이전반,이전번호\n3,1,5,강하루,2학년,1반,7번\n",
    "지난해 반,지난해 번호,학년,반,번호,이름\n1,7,3,1,5,강하루\n",
])
def test_previous_seat_columns_come_under_several_names(client, login_as, db, text):
    """칸 이름은 '이전 반'과 '이전 번호'(빈칸은 없어도 된다), 반편성 자료의 '구반, 신반' 같은 말로도 읽는다. 이전 학년은 없으면 한 학년 아래다."""
    haru = at(db, YEAR, "2-1-07").id

    done = upload(client, login_as(ME), text)

    assert done.status_code == 200 and done.json()["linked"] == 1, done.text
    assert at(db, NEXT, "3-1-05").id == haru


@pytest.mark.parametrize("text, reason", [
    ("학년,반,번호,이름,이전 반\n3,1,5,강하루,1\n", "이전 반과 이전 번호 칸은 함께 있어야 합니다(이전 학년 칸은 없어도 됩니다)."),
    ("학년,반,번호,이름,이전 학년\n3,1,5,강하루,2\n", "이전 반과 이전 번호 칸은 함께 있어야 합니다(이전 학년 칸은 없어도 됩니다)."),
    ("학년,반,번호,이름,이전 반,이전 번호\n3,1,5,강하루,1,\n", "2줄: 이전 반과 이전 번호를 함께 적어 주세요."),
    ("학년,반,번호,이름,이전 반,이전 번호\n1,1,5,강하루,1,7\n", "2줄: 1학년 줄에 이전 반과 이전 번호가 있습니다. 이전 학년을 함께 적어 주세요."),
    ("학년,반,번호,이름,이전 반,이전 번호\n3,1,5,강하루,1,7\n3,1,6,강하루,1,7\n", "3줄: 2줄과 이전 자리가 같습니다 (2-1-07)."),
    ("학년,반,번호,이름,이전 반,이전 번호\n3,1,5,강하루,A,7\n", "2줄: 이전 반 칸의 'A'을(를) 숫자로 읽을 수 없습니다."),
])
def test_a_broken_previous_seat_writes_nothing_and_says_why(client, login_as, db, text, reason):
    """이전 자리를 반만 적었거나 읽을 수 없으면 아무것도 넣지 않고 줄 번호와 까닭을 알린다(조용히 다른 학생과 잇지 않게)."""
    before = snapshot(db)

    refused = upload(client, login_as(ME), text)

    assert refused.status_code == 422 and refused.json()["detail"] == reason, refused.text
    assert snapshot(db) == before


def test_candidates_are_promoted_namesakes_first_and_repeaters_only_when_none(client, login_as, db):
    """후보는 이름이 같은 지난해 학생 가운데 한 학년 아래의 학생이다(진급). 그런 학생이 없는 줄에서만 같은 학년에서 찾는다(유급).
    다른 줄의 진급 후보가 된 학생은 유급 후보로 나오지 않고(올라간 학생과 이름이 같은 신입생에게 그 학생을 묻지 않는다), 졸업한 학생은 후보가 아니다.
    전출처럼 재학이 아닌 학생은 학적과 함께 나온다. 후보가 없는 줄은 묻지 않고 새 줄로 센다."""
    me = login_as(ME)
    first, second, third = add_student(db, "한별", "1-3-01"), add_student(db, "한별", "2-3-02"), add_student(db, "한별", "3-4-03")
    away, stays, gone = add_student(db, "두리", "1-4-01"), add_student(db, "다온", "2-4-01"), add_student(db, "솔", "3-4-05")
    assert client.patch(f"/api/students/{away}", json={"status": "transferred"}, headers=me).status_code == 200
    assert client.patch(f"/api/students/{gone}", json={"status": "graduated"}, headers=me).status_code == 200
    text = "학년,반,번호,이름\n2,1,1,한별\n3,1,1,한별\n1,1,1,한별\n2,1,2,두리\n2,1,3,다온\n3,1,3,솔\n3,1,2,두리\n"

    preview = upload(client, me, text, dry_run=True)

    assert preview.status_code == 200, preview.text
    found = {one["line"]: [(c["id"], c["display_code"], c["status"]) for c in one["candidates"]] for one in preview.json()["to_confirm"]}
    assert found == {2: [(first, "1-3-01", "enrolled")],        # 2학년 줄의 한별: 지난해 1학년의 한별. 같은 학년(2학년)의 한별은 진급 후보가 있어 묻지 않는다
                     3: [(second, "2-3-02", "enrolled")],       # 3학년 줄의 한별: 지난해 2학년의 한별. 3학년의 한별(third)은 나오지 않는다
                     5: [(away, "1-4-01", "transferred")],      # 2학년 줄의 두리: 전출한 학생도 학적과 함께
                     6: [(stays, "2-4-01", "enrolled")]}        # 2학년 줄의 다온: 한 학년 아래에 없어 같은 학년에서 찾았다(유급)
    # 묻지 않고 새 줄로 세는 줄: 1학년 줄의 한별(지난해 1학년의 한별은 2학년 줄의 진급 후보다), 3학년 줄의 솔(졸업했다), 3학년 줄의 두리(두 학년 아래는 후보가 아니다)
    assert preview.json()["added"] == 3 and third not in [c["id"] for one in preview.json()["to_confirm"] for c in one["candidates"]]


def test_a_repeater_picked_by_name_is_not_graduated(client, login_as, db):
    """졸업으로 바뀔 학생(지난해 맨 위 학년)이 후보로 나오면 그렇다고 알린다. 같은 학생으로 고르면 그 학생은 새 자리로 이어지고 졸업하지 않는다."""
    me = login_as(ME)
    dodam, hangyeol = at(db, YEAR, "3-2-12").id, at(db, YEAR, "3-3-21").id
    text = "학년,반,번호,이름\n3,3,1,류한결\n"   # 이전 자리 없이 3학년에 다시 나온 류한결

    preview = upload(client, me, text, dry_run=True)
    done = upload(client, me, text, links={2: hangyeol}, graduate=1)

    assert preview.json()["graduating"] == {"school_year": YEAR, "grade": 3, "count": 2}   # 서도담과 류한결
    assert preview.json()["to_confirm"][0]["candidates"] == [{"id": hangyeol, "name": "류한결", "display_code": "3-3-21", "status": "enrolled", "leaving": True}]
    assert done.status_code == 200 and (done.json()["linked"], done.json()["graduated"]) == (1, 1), done.text
    assert lines_of(db, hangyeol) == [(YEAR, 3, 3, 21, "enrolled"), (NEXT, 3, 3, 1, "enrolled")] and lines_of(db, dodam) == [(YEAR, 3, 2, 12, "graduated")]


def test_no_graduation_when_the_roster_has_a_higher_grade(client, login_as, db):
    """명단에 지난해의 맨 위 학년보다 높은 학년이 있으면 그 학년은 졸업 학년이 아니다. 졸업을 묻지 않고, 졸업으로 보내도 아무도 바뀌지 않는다."""
    me = login_as(ME)
    dodam = at(db, YEAR, "3-2-12").id
    text = "학년,반,번호,이름\n4,1,1,새사학년\n"

    preview = upload(client, me, text, dry_run=True)
    done = upload(client, me, text, graduate=1)

    assert preview.json()["graduating"] is None and preview.json()["added"] == 1
    assert done.status_code == 200 and (done.json()["added"], done.json()["graduated"]) == (1, 0), done.text
    assert lines_of(db, dodam) == [(YEAR, 3, 2, 12, "enrolled")]


def test_a_roster_only_student_is_carried_and_stays_unassigned(client, login_as, db):
    """담당 없는 명단 학생도 이전 자리로 이어진다. 이어도 누구의 학생이 되지는 않는다(내 학생 목록에 없다)."""
    me = login_as(ME)
    listed = add_student(db, "명단하나", "1-4-05")

    done = upload(client, me, "학년,반,번호,이름,이전 반,이전 번호\n2,3,7,명단하나,4,5\n")

    assert done.status_code == 200 and (done.json()["linked"], done.json()["added"]) == (1, 0), done.text
    moved = at(db, NEXT, "2-3-07")
    assert (moved.id, moved.counselor_id) == (listed, None) and lines_of(db, listed) == [(YEAR, 1, 4, 5, "enrolled"), (NEXT, 2, 3, 7, "enrolled")]
    assert listed not in [row["id"] for row in client.get("/api/students", headers=me).json()]


def test_a_student_who_was_away_last_year_comes_back_enrolled(client, login_as, db):
    """지난해 유예였던 학생이 새 명단에 있으면 이어지고, 새 학년도의 줄은 재학으로 시작한다. 지난해의 줄은 유예 그대로 남는다."""
    me = login_as(ME)
    woo = at(db, YEAR, "2-3-11").id
    assert client.patch(f"/api/students/{woo}", json={"status": "deferred"}, headers=me).status_code == 200

    done = upload(client, me, "학년,반,번호,이름,이전 반,이전 번호\n3,4,9,정우주,3,11\n")

    assert done.status_code == 200 and done.json()["linked"] == 1, done.text
    assert lines_of(db, woo) == [(YEAR, 2, 3, 11, "deferred"), (NEXT, 3, 4, 9, "enrolled")]
    assert next(row["status"] for row in client.get("/api/students", headers=me).json() if row["id"] == woo) == "enrolled"


def test_a_student_carried_by_seat_is_not_offered_to_a_namesake_row(client, login_as, db):
    """이전 자리로 이어진 학생은 이름이 같은 다른 줄의 후보로 나오지 않는다. 그 줄은 묻지 않고 새 줄이 된다(이전 자리가 없는 줄이 파일에서 먼저 나와도 같다)."""
    me = login_as(ME)
    haru = at(db, YEAR, "2-1-07").id
    text = "학년,반,번호,이름,이전 반,이전 번호\n3,1,6,강하루,,\n3,1,5,강하루,1,7\n"

    preview = upload(client, me, text, dry_run=True)
    done = upload(client, me, text)

    assert (preview.json()["to_confirm"], preview.json()["added"], preview.json()["linked"]) == ([], 1, 1)
    assert done.status_code == 200 and at(db, NEXT, "3-1-05").id == haru and at(db, NEXT, "3-1-06").id != haru


def test_a_new_seat_taken_by_someone_else_stops_the_link(client, login_as, db):
    """새 자리에 다른 이름의 학생이 이미 있으면 잇지 않고 알린다. 앉아 있던 학생도 지난해 학생도 그대로다."""
    me = login_as(ME)
    haru, sitting = at(db, YEAR, "2-1-07").id, add_student(db, "앉은이", "3-1-05", year=NEXT)
    before = snapshot(db)

    done = upload(client, me, "학년,반,번호,이름,이전 반,이전 번호\n3,1,5,강하루,1,7\n")

    assert done.status_code == 200, done.text
    assert done.json() == {"school_years": [NEXT], "added": 0, "linked": 0, "skipped": 0, **QUIET,
                           "conflicts": [{"line": 2, "display_code": "3-1-05", "name": "강하루", "existing_name": "앉은이", "kind": "seat", "previous_code": None}]}
    assert snapshot(db) == before and at(db, NEXT, "3-1-05").id == sitting and at(db, YEAR, "2-1-07").id == haru


def test_no_graduation_for_a_roster_of_two_school_years(client, login_as, db):
    """학년도 칸에 두 학년도가 섞인 명단에서는 졸업을 묻지 않는다(어느 해의 맨 위 학년인지 정할 수 없다). 졸업으로 보내도 아무도 바뀌지 않는다."""
    me = login_as(ME)
    dodam = at(db, YEAR, "3-2-12").id
    text = f"학년도,학년,반,번호,이름\n{NEXT},1,1,1,새내기\n{NEXT + 1},1,1,2,다음새내기\n"

    preview = upload(client, me, text, dry_run=True)
    done = upload(client, me, text, graduate=1)

    assert preview.json()["graduating"] is None and preview.json()["added"] == 2
    assert done.status_code == 200 and (done.json()["added"], done.json()["graduated"]) == (2, 0), done.text
    assert lines_of(db, dodam) == [(YEAR, 3, 2, 12, "enrolled")]


def test_the_result_names_the_school_years_the_rows_go_into(client, login_as, db):
    """미리 보기와 결과의 학년도는 줄들이 실제로 들어가는 학년도다. 화면에서 고른 학년도(school_year)는 학년도 칸을 비운 줄에만 적용된다.
    화면을 올해에 둔 채 학년도 칸에 다음 해를 적은 명단을 올리면 다음 해를 알리고, 잇기와 졸업 묻기도 그 해를 기준으로 한다.
    칸을 비운 줄이 섞여 두 해로 나뉘면 둘 다 알린다: 되돌리기가 없는 올리기라 미리 보기에서 알아챌 수 있어야 한다."""
    me = login_as(ME)
    haru = at(db, YEAR, "2-1-07").id
    written = f"학년도,학년,반,번호,이름,이전 반,이전 번호\n{NEXT},3,1,5,강하루,1,7\n{NEXT},1,1,1,새내기,,\n"
    split = f"학년도,학년,반,번호,이름\n{NEXT},1,1,1,새내기\n,1,4,2,올해새내기\n"

    preview = upload(client, me, written, year=YEAR, dry_run=True)
    mixed = upload(client, me, split, year=YEAR, dry_run=True)
    done = upload(client, me, written, year=YEAR)

    assert preview.status_code == 200 and (preview.json()["school_years"], preview.json()["linked"], preview.json()["added"]) == ([NEXT], 1, 1), preview.text
    assert preview.json()["graduating"] == {"school_year": YEAR, "grade": 3, "count": 2}   # 서도담과 류한결. 화면의 학년도가 아니라 명단의 학년도에서 한 해 앞을 본다
    assert (mixed.json()["school_years"], mixed.json()["added"], mixed.json()["graduating"]) == ([YEAR, NEXT], 2, None)
    assert done.status_code == 200 and done.json()["school_years"] == [NEXT], done.text
    assert at(db, NEXT, "3-1-05").id == haru and lines_of(db, haru) == [(YEAR, 2, 1, 7, "enrolled"), (NEXT, 3, 1, 5, "enrolled")]


def test_a_seat_filled_in_the_same_moment_refuses_the_whole_upload(client, login_as, db, monkeypatch):
    """세어 본 뒤 적기 전에 다른 요청이 같은 자리를 먼저 넣으면 409로 답하고 아무것도 적지 않는다: 이으려던 학생도, 없애려던 빈 명단 줄도 그대로다."""
    me = login_as(ME)
    haru = at(db, YEAR, "2-1-07").id
    assert upload(client, me, "학년,반,번호,이름\n3,1,5,강하루\n", links={2: None}).status_code == 200   # 새 자리에 같은 이름의 빈 명단 줄
    empty, plan_import = at(db, NEXT, "3-1-05").id, roster.plan_import

    def planned_a_moment_ago(session, rows, counselor_id):
        plan = plan_import(session, rows, counselor_id)
        add_student(db, "먼저온이", "1-1-01", year=NEXT)   # 계획을 세운 뒤에 다른 요청이 1-1-01을 넣었다
        return plan

    monkeypatch.setattr(roster, "plan_import", planned_a_moment_ago)
    refused = upload(client, me, "학년,반,번호,이름,이전 반,이전 번호\n1,1,1,새내기,,\n3,1,5,강하루,1,7\n")

    assert refused.status_code == 409 and refused.json()["detail"] == "같은 자리가 방금 등록되었습니다. 명단을 다시 업로드해 주세요.", refused.text
    assert at(db, YEAR, "2-1-07").id == haru and at(db, NEXT, "3-1-05").id == empty and at(db, NEXT, "1-1-01").name == "먼저온이"
    assert lines_of(db, haru) == [(YEAR, 2, 1, 7, "enrolled")] and lines_of(db, empty) == [(NEXT, 3, 1, 5, "enrolled")]


def test_every_table_that_points_at_a_student_counts_as_a_record():
    """학생을 가리키는 표는 학적 줄을 빼고 모두 '기록'으로 센다(빈 명단 줄을 없애기 전에 기록이 있는지 보는 목록). 그런 표가 새로 생기면 이 목록에 넣어야 한다."""
    pointing = {table.name for table in Base.metadata.tables.values() if any(key.column.table.name == "students" for key in table.foreign_keys)}

    assert pointing == {table.__tablename__ for table in roster.RECORD_TABLES} | {StudentEnrollment.__tablename__}


def test_the_screen_knows_every_reason_a_row_is_left_out():
    """넣지 않은 줄의 까닭(kind)은 서버의 목록, 화면의 타입(types.ts), 화면의 문장(학생 등록 화면)이 같다. 까닭이 늘면 화면의 문장도 함께 늘어야 한다."""
    front = Path(__file__).resolve().parents[2] / "frontend" / "src"
    kinds = set(get_args(CsvConflict.model_fields["kind"].annotation))
    union = re.search(r'kind: ("\w+"(?: \| "\w+")*)', (front / "types.ts").read_text(encoding="utf-8")).group(1)
    page = (front / "pages" / "StudentRegisterPage.tsx").read_text(encoding="utf-8")

    assert kinds == {"seat", "previous_name", "moved", "occupied"}
    assert set(re.findall(r'"(\w+)"', union)) == kinds
    assert set(re.findall(r'case "(\w+)":', page)) == kinds - {"seat"}   # seat는 switch의 default 가지가 말한다

