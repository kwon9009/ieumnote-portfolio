"""새 학년도 명단으로 지난해 학생을 새 자리로 옮기기."""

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
YEAR = current_school_year()
NEXT = YEAR + 1
QUIET = {"to_confirm": [], "graduating": None, "graduated": 0}

ROSTER = "학년,반,번호,이름,이전 반,이전 번호\n3,1,5,강하루,1,7\n2,2,3,임시우,2,9\n1,1,1,새내기,,\n3,4,9,정우주,,\n"


def upload(client, headers, text, *, year=NEXT, dry_run=False, links=None, **params):
    """명단을 올린다. links는 확인할 줄마다 고른 지난해 학생의 번호({줄: 번호 또는 None})."""
    data = None if links is None else {"links": links if isinstance(links, str) else json.dumps(links)}
    query = {"school_year": year, **({"dry_run": 1} if dry_run else {}), **params}
    return client.post(
        "/api/students/csv",
        params=query,
        files={"file": ("명단.csv", text.encode("utf-8-sig"), "text/csv")},
        data=data,
        headers=headers,
    )


def at(db, year, code) -> Student | None:
    """그 학년도의 자리('2-1-07')에 있는 학생."""
    grade, class_no, number = (int(part) for part in code.split("-"))
    db.expire_all()
    return db.query(Student).filter_by(school_year=year, grade=grade, class_no=class_no, number=number).one_or_none()


def lines_of(db, student_id) -> list[tuple]:
    """학생의 학적 이력. (학년도, 학년, 반, 번호, 상태)"""
    db.expire_all()
    rows = db.query(StudentEnrollment).filter_by(student_id=student_id).order_by(StudentEnrollment.school_year)
    return [(row.school_year, row.grade, row.class_no, row.number, row.status) for row in rows]


def add_student(db, name, code, *, year=YEAR, owner=None) -> int:
    """학생을 넣고 번호를 돌려준다."""
    grade, class_no, number = (int(part) for part in code.split("-"))
    counselor_id = None if owner is None else db.query(Counselor).filter_by(email=owner).one().id
    student = Student(
        name=name, school_year=year, grade=grade, class_no=class_no, number=number, counselor_id=counselor_id
    )
    db.add(student)
    db.commit()
    return student.id


def snapshot(db) -> list[tuple]:
    """학생과 학적 이력 전부. 바뀐 것이 없는지 비교할 때 쓴다."""
    db.expire_all()
    students = [
        (s.id, s.name, s.school_year, s.grade, s.class_no, s.number, s.counselor_id)
        for s in db.query(Student).order_by(Student.id)
    ]
    lines = [
        (row.student_id, row.school_year, row.grade, row.class_no, row.number, row.status, row.ended_on)
        for row in db.query(StudentEnrollment).order_by(StudentEnrollment.id)
    ]
    return students + lines


def test_the_previous_seat_carries_last_years_student_to_the_new_seat(client, login_as, db):
    me = login_as(ME)
    haru, siu, woo, dodam = (
        at(db, YEAR, "2-1-07").id,
        at(db, YEAR, "1-2-09").id,
        at(db, YEAR, "2-3-11").id,
        at(db, YEAR, "3-2-12").id,
    )
    owner = at(db, YEAR, "2-1-07").counselor_id
    before, count = snapshot(db), db.query(Student).count()

    preview = upload(client, me, ROSTER, dry_run=True)

    assert preview.status_code == 200, preview.text
    assert preview.json() == {
        "school_years": [NEXT],
        "added": 1,
        "linked": 2,
        "skipped": 0,
        "conflicts": [],
        "to_confirm": [
            {
                "line": 5,
                "name": "정우주",
                "display_code": "3-4-09",
                "candidates": [
                    {"id": woo, "name": "정우주", "display_code": "2-3-11", "status": "enrolled", "leaving": False}
                ],
            }
        ],
        "graduating": {"school_year": YEAR, "grade": 3, "count": 2},
        "graduated": 0,
    }
    assert snapshot(db) == before
    assert db.query(AuditLog).filter_by(action="import_students").count() == 0

    done = upload(client, me, ROSTER, links={5: woo})

    assert done.status_code == 200, done.text
    assert done.json() == {"school_years": [NEXT], "added": 1, "linked": 3, "skipped": 0, "conflicts": [], **QUIET}
    moved = at(db, NEXT, "3-1-05")
    assert (moved.id, moved.name, moved.counselor_id) == (haru, "강하루", owner)
    assert at(db, YEAR, "2-1-07") is None
    assert lines_of(db, haru) == [(YEAR, 2, 1, 7, "enrolled"), (NEXT, 3, 1, 5, "enrolled")]
    assert db.query(Case).filter_by(student_id=haru).count() == 1
    assert db.query(SessionNote).filter_by(student_id=haru).count() == 3
    mine = {
        row["id"]: (row["school_year"], row["display_code"], row["status"])
        for row in client.get("/api/students", headers=me).json()
    }
    assert mine[haru] == (NEXT, "3-1-05", "enrolled")
    assert mine[siu] == (NEXT, "2-2-03", "enrolled")
    assert mine[woo] == (NEXT, "3-4-09", "enrolled")
    assert lines_of(db, woo) == [(YEAR, 2, 3, 11, "enrolled"), (NEXT, 3, 4, 9, "enrolled")]
    new = at(db, NEXT, "1-1-01")
    assert (new.name, new.counselor_id) == ("새내기", None)
    assert lines_of(db, new.id) == [(NEXT, 1, 1, 1, "enrolled")]
    assert lines_of(db, dodam) == [(YEAR, 3, 2, 12, "enrolled")]
    assert db.query(Student).count() == count + 1
    assert db.query(AuditLog).filter_by(action="import_students").count() == 1


def test_a_row_with_a_namesake_waits_for_the_counselors_choice(client, login_as, db):
    me = login_as(ME)
    woo = at(db, YEAR, "2-3-11").id
    text = "학년,반,번호,이름\n3,4,9,정우주\n1,1,1,새내기\n"
    before = snapshot(db)

    refused = [
        upload(client, me, text),
        upload(client, me, text, links={2: 999999}),
        upload(client, me, text, links={2: woo, 3: None}),
        upload(client, me, text, links="고른 것"),
        upload(client, me, text, links='{"2": "새 학생"}'),
    ]

    assert [response.status_code for response in refused] == [422] * 5, [response.text for response in refused]
    details = [response.json()["detail"] for response in refused]
    assert details[0] == "2줄: 지난해 학생과 같은 학생인지 골라 주세요."
    assert "지난해 명단에 없습니다" in details[1]
    assert "미리 보기와 달라진 줄" in details[2]
    assert details[3] == details[4] == "고른 값을 읽을 수 없습니다. 미리 보기를 다시 해 주세요."
    assert snapshot(db) == before
    done = upload(client, me, text, links={2: None})
    assert done.status_code == 200
    assert done.json() == {
        "school_years": [NEXT],
        "added": 2,
        "linked": 0,
        "skipped": 0,
        "conflicts": [],
        **QUIET,
    }
    newcomer = at(db, NEXT, "3-4-09")
    assert newcomer.id != woo
    assert newcomer.counselor_id is None
    assert at(db, YEAR, "2-3-11").id == woo
    assert lines_of(db, woo) == [(YEAR, 2, 3, 11, "enrolled")]


def test_two_rows_cannot_take_the_same_student(client, login_as, db):
    me = login_as(ME)
    woo = at(db, YEAR, "2-3-11").id
    text = "학년,반,번호,이름\n3,4,9,정우주\n3,4,10,정우주\n"

    preview = upload(client, me, text, dry_run=True)
    twice = upload(client, me, text, links={2: woo, 3: woo})
    done = upload(client, me, text, links={2: woo, 3: None})

    assert [(one["line"], [c["id"] for c in one["candidates"]]) for one in preview.json()["to_confirm"]] == [
        (2, [woo]),
        (3, [woo]),
    ]
    assert twice.status_code == 422
    assert twice.json()["detail"] == "3줄: 2줄과 같은 지난해 학생을 골랐습니다."
    assert done.status_code == 200
    assert (done.json()["linked"], done.json()["added"]) == (1, 1)
    assert at(db, NEXT, "3-4-09").id == woo
    assert at(db, NEXT, "3-4-10").id != woo


def test_a_different_name_at_the_previous_seat_is_reported_and_not_added(client, login_as, db):
    me = login_as(ME)
    haru, siu = at(db, YEAR, "2-1-07").id, at(db, YEAR, "1-2-09").id
    text = "학년,반,번호,이름,이전 반,이전 번호\n3,1,5,강하늘,1,7\n2,2,3,임 시우,2,9\n"

    done = upload(client, me, text)

    assert done.status_code == 200, done.text
    assert done.json() == {
        "school_years": [NEXT],
        "added": 0,
        "linked": 1,
        "skipped": 0,
        **QUIET,
        "conflicts": [
            {
                "line": 2,
                "display_code": "3-1-05",
                "name": "강하늘",
                "existing_name": "강하루",
                "kind": "previous_name",
                "previous_code": "2-1-07",
            }
        ],
    }
    assert at(db, YEAR, "2-1-07").id == haru
    assert at(db, NEXT, "3-1-05") is None
    assert (at(db, NEXT, "2-2-03").id, at(db, NEXT, "2-2-03").name) == (siu, "임시우")


def test_uploading_the_same_roster_again_changes_nothing(client, login_as, db):
    me = login_as(ME)
    haru, woo = at(db, YEAR, "2-1-07").id, at(db, YEAR, "2-3-11").id
    assert upload(client, me, ROSTER, links={5: woo}).status_code == 200
    before = snapshot(db)

    preview = upload(client, me, ROSTER, dry_run=True)
    again = upload(client, me, ROSTER)

    assert preview.json() == {
        "school_years": [NEXT],
        "added": 0,
        "linked": 0,
        "skipped": 4,
        "conflicts": [],
        "to_confirm": [],
        "graduating": {"school_year": YEAR, "grade": 3, "count": 2},
        "graduated": 0,
    }
    assert again.status_code == 200
    assert again.json() == {
        "school_years": [NEXT],
        "added": 0,
        "linked": 0,
        "skipped": 4,
        "conflicts": [],
        **QUIET,
    }
    assert snapshot(db) == before
    assert lines_of(db, haru) == [(YEAR, 2, 1, 7, "enrolled"), (NEXT, 3, 1, 5, "enrolled")]


def test_a_student_already_carried_to_another_seat_is_reported(client, login_as, db):
    me = login_as(ME)
    assert upload(client, me, ROSTER, links={5: at(db, YEAR, "2-3-11").id}).status_code == 200
    before = snapshot(db)

    again = upload(client, me, "학년,반,번호,이름,이전 반,이전 번호\n3,2,9,강하루,1,7\n")

    assert again.status_code == 200, again.text
    assert again.json() == {
        "school_years": [NEXT],
        "added": 0,
        "linked": 0,
        "skipped": 0,
        **QUIET,
        "conflicts": [
            {
                "line": 2,
                "display_code": "3-2-09",
                "name": "강하루",
                "existing_name": None,
                "kind": "moved",
                "previous_code": "3-1-05",
            }
        ],
    }
    assert snapshot(db) == before


def test_an_empty_roster_row_at_the_new_seat_gives_way_to_the_carried_student(client, login_as, db):
    me = login_as(ME)
    haru, count = at(db, YEAR, "2-1-07").id, db.query(Student).count()
    assert upload(client, me, "학년,반,번호,이름\n3,1,5,강하루\n", links={2: None}).status_code == 200
    empty = at(db, NEXT, "3-1-05").id
    assert empty != haru
    assert db.query(Student).count() == count + 1
    text = "학년,반,번호,이름,이전 반,이전 번호\n3,1,5,강하루,1,7\n"

    preview = upload(client, me, text, dry_run=True)
    done = upload(client, me, text)

    assert (
        preview.json()["linked"],
        preview.json()["added"],
        preview.json()["skipped"],
        preview.json()["conflicts"],
    ) == (1, 0, 0, [])
    assert done.status_code == 200
    assert done.json() == {
        "school_years": [NEXT],
        "added": 0,
        "linked": 1,
        "skipped": 0,
        "conflicts": [],
        **QUIET,
    }
    assert at(db, NEXT, "3-1-05").id == haru
    assert db.get(Student, empty) is None
    assert db.query(Student).count() == count
    assert db.query(StudentEnrollment).filter_by(student_id=empty).count() == 0
    assert lines_of(db, haru) == [
        (YEAR, 2, 1, 7, "enrolled"),
        (NEXT, 3, 1, 5, "enrolled"),
    ]


def test_a_registered_namesake_at_the_new_seat_blocks_the_link(client, login_as, db):
    me = login_as(ME)
    haru = at(db, YEAR, "2-1-07").id
    registered = client.post(
        "/api/students",
        json={"name": "강하루", "school_year": NEXT, "grade": 3, "class_no": 1, "number": 5},
        headers=me,
    )
    assert registered.status_code == 201, registered.text
    before = snapshot(db)

    done = upload(client, me, "학년,반,번호,이름,이전 반,이전 번호\n3,1,5,강하루,1,7\n")

    assert done.status_code == 200, done.text
    assert done.json() == {
        "school_years": [NEXT],
        "added": 0,
        "linked": 0,
        "skipped": 0,
        **QUIET,
        "conflicts": [
            {
                "line": 2,
                "display_code": "3-1-05",
                "name": "강하루",
                "existing_name": None,
                "kind": "occupied",
                "previous_code": "2-1-07",
            }
        ],
    }
    assert snapshot(db) == before
    assert at(db, YEAR, "2-1-07").id == haru
    assert at(db, NEXT, "3-1-05").id == registered.json()["id"]


def test_another_accounts_student_is_neither_moved_nor_named(client, login_as, db):
    me, other = login_as(ME), login_as(OTHER)
    soyul = at(db, YEAR, "1-1-02").id
    text = "학년,반,번호,이름,이전 반,이전 번호\n2,1,2,문소율,1,2\n"

    hidden = upload(client, me, "학년,반,번호,이름\n1,1,2,다른이\n", year=YEAR)
    preview = upload(client, me, text, dry_run=True)
    mine = upload(client, me, text)

    assert hidden.json()["conflicts"] == [
        {
            "line": 2,
            "display_code": "1-1-02",
            "name": "다른이",
            "existing_name": None,
            "kind": "seat",
            "previous_code": None,
        }
    ]
    assert (preview.json()["added"], preview.json()["linked"], preview.json()["to_confirm"]) == (1, 0, [])
    assert mine.status_code == 200
    assert (mine.json()["added"], mine.json()["linked"]) == (1, 0)
    row = at(db, NEXT, "2-1-02")
    empty_row = row.id
    assert empty_row != soyul
    assert row.counselor_id is None
    assert lines_of(db, soyul) == [(YEAR, 1, 1, 2, "enrolled")]
    theirs = upload(client, other, text)
    assert theirs.status_code == 200
    assert (theirs.json()["added"], theirs.json()["linked"]) == (0, 1)
    assert at(db, NEXT, "2-1-02").id == soyul
    assert at(db, NEXT, "2-1-02").counselor_id is not None
    assert db.query(Student).filter(Student.id == empty_row).count() == 0
    assert lines_of(db, empty_row) == []


def test_the_top_grade_of_last_year_can_graduate_with_the_same_upload(client, login_as, db):
    me = login_as(ME)
    dodam, hangyeol, woo = at(db, YEAR, "3-2-12").id, at(db, YEAR, "3-3-21").id, at(db, YEAR, "2-3-11").id
    listed, theirs, left = (
        add_student(db, "명단삼", "3-1-01"),
        add_student(db, "남의삼", "3-4-01", owner=OTHER),
        add_student(db, "떠난삼", "3-4-02"),
    )
    assert client.patch(f"/api/students/{left}", json={"status": "transferred"}, headers=me).status_code == 200
    text = "학년,반,번호,이름,이전 학년,이전 반,이전 번호\n3,1,5,강하루,,1,7\n3,3,1,류한결,3,3,21\n"
    day = date(YEAR, 3, 1)
    before = snapshot(db)

    preview = upload(client, me, text, dry_run=True)
    ahead = upload(client, me, text, graduate=1, graduated_on=(now_kst().date() + timedelta(days=1)).isoformat())
    assert ahead.status_code == 422
    assert ahead.json()["detail"] == "학적이 바뀐 날짜를 확인해 주세요."
    assert snapshot(db) == before
    done = upload(client, me, text, graduate=1, graduated_on=day.isoformat())

    assert (preview.json()["linked"], preview.json()["graduating"]) == (
        2,
        {"school_year": YEAR, "grade": 3, "count": 2},
    )
    assert done.status_code == 200, done.text
    assert done.json() == {
        "school_years": [NEXT],
        "added": 0,
        "linked": 2,
        "skipped": 0,
        "conflicts": [],
        "to_confirm": [],
        "graduating": None,
        "graduated": 2,
    }
    db.expire_all()
    ended = {
        row.student_id: (row.status, row.ended_on) for row in db.query(StudentEnrollment).filter_by(school_year=YEAR)
    }
    assert ended[dodam] == ended[listed] == ("graduated", day)
    assert ended[hangyeol] == ended[woo] == ended[theirs] == ("enrolled", None)
    assert ended[left] == ("transferred", None)
    assert lines_of(db, hangyeol) == [(YEAR, 3, 3, 21, "enrolled"), (NEXT, 3, 3, 1, "enrolled")]
    statuses = {row["id"]: row["status"] for row in client.get("/api/students", headers=me).json()}
    assert statuses[dodam] == "graduated"
    assert statuses[hangyeol] == statuses[woo] == "enrolled"


@pytest.mark.parametrize(
    "text",
    [
        "신학년,신반,신번호,성명,구반,구번호\n3,1,5,강하루,1,7\n",
        "학년,반,번호,이름,이전학년,이전반,이전번호\n3,1,5,강하루,2학년,1반,7번\n",
        "지난해 반,지난해 번호,학년,반,번호,이름\n1,7,3,1,5,강하루\n",
    ],
)
def test_previous_seat_columns_come_under_several_names(client, login_as, db, text):
    haru = at(db, YEAR, "2-1-07").id

    done = upload(client, login_as(ME), text)

    assert done.status_code == 200 and done.json()["linked"] == 1, done.text
    assert at(db, NEXT, "3-1-05").id == haru


@pytest.mark.parametrize(
    "text, reason",
    [
        (
            "학년,반,번호,이름,이전 반\n3,1,5,강하루,1\n",
            "이전 반과 이전 번호 칸은 함께 있어야 합니다(이전 학년 칸은 없어도 됩니다).",
        ),
        (
            "학년,반,번호,이름,이전 학년\n3,1,5,강하루,2\n",
            "이전 반과 이전 번호 칸은 함께 있어야 합니다(이전 학년 칸은 없어도 됩니다).",
        ),
        ("학년,반,번호,이름,이전 반,이전 번호\n3,1,5,강하루,1,\n", "2줄: 이전 반과 이전 번호를 함께 적어 주세요."),
        (
            "학년,반,번호,이름,이전 반,이전 번호\n1,1,5,강하루,1,7\n",
            "2줄: 1학년 줄에 이전 반과 이전 번호가 있습니다. 이전 학년을 함께 적어 주세요.",
        ),
        (
            "학년,반,번호,이름,이전 반,이전 번호\n3,1,5,강하루,1,7\n3,1,6,강하루,1,7\n",
            "3줄: 2줄과 이전 자리가 같습니다 (2-1-07).",
        ),
        (
            "학년,반,번호,이름,이전 반,이전 번호\n3,1,5,강하루,A,7\n",
            "2줄: 이전 반 칸의 'A'을(를) 숫자로 읽을 수 없습니다.",
        ),
    ],
)
def test_a_broken_previous_seat_writes_nothing_and_says_why(client, login_as, db, text, reason):
    before = snapshot(db)

    refused = upload(client, login_as(ME), text)

    assert refused.status_code == 422 and refused.json()["detail"] == reason, refused.text
    assert snapshot(db) == before


def test_candidates_are_promoted_namesakes_first_and_repeaters_only_when_none(client, login_as, db):
    """한 학년 아래의 학생을 먼저 찾고, 없을 때만 같은 학년에서 찾는다(유급)."""
    me = login_as(ME)
    first, second, third = (
        add_student(db, "한별", "1-3-01"),
        add_student(db, "한별", "2-3-02"),
        add_student(db, "한별", "3-4-03"),
    )
    away, stays, gone = (
        add_student(db, "두리", "1-4-01"),
        add_student(db, "다온", "2-4-01"),
        add_student(db, "솔", "3-4-05"),
    )
    assert client.patch(f"/api/students/{away}", json={"status": "transferred"}, headers=me).status_code == 200
    assert client.patch(f"/api/students/{gone}", json={"status": "graduated"}, headers=me).status_code == 200
    text = "학년,반,번호,이름\n2,1,1,한별\n3,1,1,한별\n1,1,1,한별\n2,1,2,두리\n2,1,3,다온\n3,1,3,솔\n3,1,2,두리\n"

    preview = upload(client, me, text, dry_run=True)

    assert preview.status_code == 200, preview.text
    found = {
        one["line"]: [(c["id"], c["display_code"], c["status"]) for c in one["candidates"]]
        for one in preview.json()["to_confirm"]
    }
    assert found == {
        2: [(first, "1-3-01", "enrolled")],
        3: [(second, "2-3-02", "enrolled")],
        5: [(away, "1-4-01", "transferred")],
        6: [(stays, "2-4-01", "enrolled")],
    }
    # 1학년 한별, 3학년 솔(졸업), 3학년 두리(두 학년 차이)는 후보가 없어 새 학생으로 센다
    assert preview.json()["added"] == 3
    assert third not in [c["id"] for one in preview.json()["to_confirm"] for c in one["candidates"]]


def test_a_repeater_picked_by_name_is_not_graduated(client, login_as, db):
    me = login_as(ME)
    dodam, hangyeol = at(db, YEAR, "3-2-12").id, at(db, YEAR, "3-3-21").id
    text = "학년,반,번호,이름\n3,3,1,류한결\n"

    preview = upload(client, me, text, dry_run=True)
    done = upload(client, me, text, links={2: hangyeol}, graduate=1)

    assert preview.json()["graduating"] == {"school_year": YEAR, "grade": 3, "count": 2}
    assert preview.json()["to_confirm"][0]["candidates"] == [
        {"id": hangyeol, "name": "류한결", "display_code": "3-3-21", "status": "enrolled", "leaving": True}
    ]
    assert done.status_code == 200 and (done.json()["linked"], done.json()["graduated"]) == (1, 1), done.text
    assert lines_of(db, hangyeol) == [(YEAR, 3, 3, 21, "enrolled"), (NEXT, 3, 3, 1, "enrolled")]
    assert lines_of(db, dodam) == [(YEAR, 3, 2, 12, "graduated")]


def test_no_graduation_when_the_roster_has_a_higher_grade(client, login_as, db):
    me = login_as(ME)
    dodam = at(db, YEAR, "3-2-12").id
    text = "학년,반,번호,이름\n4,1,1,새사학년\n"

    preview = upload(client, me, text, dry_run=True)
    done = upload(client, me, text, graduate=1)

    assert preview.json()["graduating"] is None
    assert preview.json()["added"] == 1
    assert done.status_code == 200 and (done.json()["added"], done.json()["graduated"]) == (1, 0), done.text
    assert lines_of(db, dodam) == [(YEAR, 3, 2, 12, "enrolled")]


def test_a_roster_only_student_is_carried_and_stays_unassigned(client, login_as, db):
    me = login_as(ME)
    listed = add_student(db, "명단하나", "1-4-05")

    done = upload(client, me, "학년,반,번호,이름,이전 반,이전 번호\n2,3,7,명단하나,4,5\n")

    assert done.status_code == 200 and (done.json()["linked"], done.json()["added"]) == (1, 0), done.text
    moved = at(db, NEXT, "2-3-07")
    assert (moved.id, moved.counselor_id) == (listed, None)
    assert lines_of(db, listed) == [
        (YEAR, 1, 4, 5, "enrolled"),
        (NEXT, 2, 3, 7, "enrolled"),
    ]
    assert listed not in [row["id"] for row in client.get("/api/students", headers=me).json()]


def test_a_student_who_was_away_last_year_comes_back_enrolled(client, login_as, db):
    me = login_as(ME)
    woo = at(db, YEAR, "2-3-11").id
    assert client.patch(f"/api/students/{woo}", json={"status": "deferred"}, headers=me).status_code == 200

    done = upload(client, me, "학년,반,번호,이름,이전 반,이전 번호\n3,4,9,정우주,3,11\n")

    assert done.status_code == 200 and done.json()["linked"] == 1, done.text
    assert lines_of(db, woo) == [(YEAR, 2, 3, 11, "deferred"), (NEXT, 3, 4, 9, "enrolled")]
    assert (
        next(row["status"] for row in client.get("/api/students", headers=me).json() if row["id"] == woo) == "enrolled"
    )


def test_a_student_carried_by_seat_is_not_offered_to_a_namesake_row(client, login_as, db):
    me = login_as(ME)
    haru = at(db, YEAR, "2-1-07").id
    text = "학년,반,번호,이름,이전 반,이전 번호\n3,1,6,강하루,,\n3,1,5,강하루,1,7\n"

    preview = upload(client, me, text, dry_run=True)
    done = upload(client, me, text)

    assert (preview.json()["to_confirm"], preview.json()["added"], preview.json()["linked"]) == ([], 1, 1)
    assert done.status_code == 200
    assert at(db, NEXT, "3-1-05").id == haru
    assert at(db, NEXT, "3-1-06").id != haru


def test_a_new_seat_taken_by_someone_else_stops_the_link(client, login_as, db):
    me = login_as(ME)
    haru, sitting = at(db, YEAR, "2-1-07").id, add_student(db, "앉은이", "3-1-05", year=NEXT)
    before = snapshot(db)

    done = upload(client, me, "학년,반,번호,이름,이전 반,이전 번호\n3,1,5,강하루,1,7\n")

    assert done.status_code == 200, done.text
    assert done.json() == {
        "school_years": [NEXT],
        "added": 0,
        "linked": 0,
        "skipped": 0,
        **QUIET,
        "conflicts": [
            {
                "line": 2,
                "display_code": "3-1-05",
                "name": "강하루",
                "existing_name": "앉은이",
                "kind": "seat",
                "previous_code": None,
            }
        ],
    }
    assert snapshot(db) == before
    assert at(db, NEXT, "3-1-05").id == sitting
    assert at(db, YEAR, "2-1-07").id == haru


def test_no_graduation_for_a_roster_of_two_school_years(client, login_as, db):
    me = login_as(ME)
    dodam = at(db, YEAR, "3-2-12").id
    text = f"학년도,학년,반,번호,이름\n{NEXT},1,1,1,새내기\n{NEXT + 1},1,1,2,다음새내기\n"

    preview = upload(client, me, text, dry_run=True)
    done = upload(client, me, text, graduate=1)

    assert preview.json()["graduating"] is None
    assert preview.json()["added"] == 2
    assert done.status_code == 200 and (done.json()["added"], done.json()["graduated"]) == (2, 0), done.text
    assert lines_of(db, dodam) == [(YEAR, 3, 2, 12, "enrolled")]


def test_the_result_names_the_school_years_the_rows_go_into(client, login_as, db):
    me = login_as(ME)
    haru = at(db, YEAR, "2-1-07").id
    written = f"학년도,학년,반,번호,이름,이전 반,이전 번호\n{NEXT},3,1,5,강하루,1,7\n{NEXT},1,1,1,새내기,,\n"
    split = f"학년도,학년,반,번호,이름\n{NEXT},1,1,1,새내기\n,1,4,2,올해새내기\n"

    preview = upload(client, me, written, year=YEAR, dry_run=True)
    mixed = upload(client, me, split, year=YEAR, dry_run=True)
    done = upload(client, me, written, year=YEAR)

    assert preview.status_code == 200 and (
        preview.json()["school_years"],
        preview.json()["linked"],
        preview.json()["added"],
    ) == ([NEXT], 1, 1), preview.text
    assert preview.json()["graduating"] == {"school_year": YEAR, "grade": 3, "count": 2}
    assert (mixed.json()["school_years"], mixed.json()["added"], mixed.json()["graduating"]) == ([YEAR, NEXT], 2, None)
    assert done.status_code == 200 and done.json()["school_years"] == [NEXT], done.text
    assert at(db, NEXT, "3-1-05").id == haru
    assert lines_of(db, haru) == [
        (YEAR, 2, 1, 7, "enrolled"),
        (NEXT, 3, 1, 5, "enrolled"),
    ]


def test_a_seat_filled_in_the_same_moment_refuses_the_whole_upload(client, login_as, db, monkeypatch):
    me = login_as(ME)
    haru = at(db, YEAR, "2-1-07").id
    assert upload(client, me, "학년,반,번호,이름\n3,1,5,강하루\n", links={2: None}).status_code == 200
    empty, plan_import = at(db, NEXT, "3-1-05").id, roster.plan_import

    def planned_a_moment_ago(session, rows, counselor_id):
        plan = plan_import(session, rows, counselor_id)
        add_student(db, "먼저온이", "1-1-01", year=NEXT)
        return plan

    monkeypatch.setattr(roster, "plan_import", planned_a_moment_ago)
    refused = upload(client, me, "학년,반,번호,이름,이전 반,이전 번호\n1,1,1,새내기,,\n3,1,5,강하루,1,7\n")

    assert (
        refused.status_code == 409
        and refused.json()["detail"] == "같은 자리가 방금 등록되었습니다. 명단을 다시 업로드해 주세요."
    ), refused.text
    assert at(db, YEAR, "2-1-07").id == haru
    assert at(db, NEXT, "3-1-05").id == empty
    assert at(db, NEXT, "1-1-01").name == "먼저온이"
    assert lines_of(db, haru) == [(YEAR, 2, 1, 7, "enrolled")]
    assert lines_of(db, empty) == [(NEXT, 3, 1, 5, "enrolled")]


def test_every_table_that_points_at_a_student_counts_as_a_record():
    pointing = {
        table.name
        for table in Base.metadata.tables.values()
        if any(key.column.table.name == "students" for key in table.foreign_keys)
    }

    assert pointing == {table.__tablename__ for table in roster.RECORD_TABLES} | {StudentEnrollment.__tablename__}


def test_the_screen_knows_every_reason_a_row_is_left_out():
    front = Path(__file__).resolve().parents[2] / "frontend" / "src"
    kinds = set(get_args(CsvConflict.model_fields["kind"].annotation))
    union = re.search(r'kind: ("\w+"(?: \| "\w+")*)', (front / "types.ts").read_text(encoding="utf-8")).group(1)
    page = (front / "pages" / "StudentRegisterPage.tsx").read_text(encoding="utf-8")

    assert kinds == {"seat", "previous_name", "moved", "occupied"}
    assert set(re.findall(r'"(\w+)"', union)) == kinds
    assert set(re.findall(r'case "(\w+)":', page)) == kinds - {"seat"}
