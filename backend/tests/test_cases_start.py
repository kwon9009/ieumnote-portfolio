from datetime import datetime, time, timedelta

import pytest

from app.core.clock import now_kst, school_year_of
from app.models import Case
from app.services.builtin_assessments import sync_builtin_assessments

ME = "test@school.kr"


@pytest.fixture(autouse=True)
def builtin_assessments(db):
    sync_builtin_assessments(db)
    db.commit()


def at(days, hour, minute=0):
    return datetime.combine(now_kst().date() + timedelta(days=days), time(hour, minute))


def rows(client, headers):
    return {row["display_code"]: row for row in client.get("/api/students", headers=headers).json()}


def test_first_student_session_starts_the_counseling_with_a_case_number(client, login_as, db):
    me = login_as(ME)
    sid = rows(client, me)["2-3-11"]["id"]
    teacher = client.post(
        f"/api/students/{sid}/notes",
        json={"held_at": at(-2, 10).isoformat(), "kind": "teacher", "content": "담임 상의", "minutes": 10},
        headers=me,
    ).json()
    assert teacher["pre_intake"] is True
    assert teacher["case_id"] is None
    assert rows(client, me)["2-3-11"]["latest_case"] is None

    first = client.post(
        f"/api/students/{sid}/notes",
        json={"held_at": at(-1, 14).isoformat(), "kind": "student", "content": "첫 회기", "minutes": 45},
        headers=me,
    )

    assert first.status_code == 201, first.text
    note = first.json()
    assert note["pre_intake"] is False
    assert note["case_id"] is not None
    case = client.get(f"/api/cases/{note['case_id']}", headers=me).json()
    assert case["status"] == "open"
    assert case["risk_level"] == "none"
    assert case["opened_at"] == at(-1, 14).isoformat()
    assert (
        case["case_no"]
        == f"{school_year_of(at(-1, 14).date())}-{len([c for c in db.query(Case).all() if c.case_no and c.case_no.startswith(str(school_year_of(at(-1, 14).date())))]):03d}"
    )
    assert [n["id"] for n in case["notes"]] == [note["id"], teacher["id"]]
    assert case["notes"][1]["pre_intake"] is True
    assert rows(client, me)["2-3-11"]["latest_case"]["id"] == case["id"]
    again = client.post(
        f"/api/students/{sid}/notes",
        json={"held_at": at(0, 9).isoformat(), "kind": "student", "content": "x"},
        headers=me,
    )
    assert again.status_code == 409


def test_case_numbers_count_up_within_a_school_year_and_the_schedule_log_path_also_starts(client, login_as, db):
    me = login_as(ME)
    year = school_year_of(now_kst().date())
    before = max(
        (int(c.case_no.split("-")[1]) for c in db.query(Case).all() if c.case_no and c.case_no.startswith(f"{year}-")),
        default=0,
    )
    free = db.query(Case).count()
    sid = rows(client, me)["2-3-11"]["id"]
    item = client.post(
        "/api/schedule",
        json={
            "kind": "student",
            "starts_at": at(0, 8).isoformat(),
            "student_id": sid,
            "log": {"content": "일정과 함께"},
        },
        headers=me,
    ).json()
    assert item["status"] == "done"
    assert item["note_id"] is not None
    started = db.query(Case).filter(Case.student_id == sid, Case.status != "closed").one()
    assert started.case_no == f"{year}-{before + 1:03d}"
    assert db.query(Case).count() == free + 1

    closed_sid = rows(client, me)["3-3-21"]["id"]
    closed_before = db.query(Case).filter(Case.student_id == closed_sid).count()
    item2 = client.post(
        "/api/schedule",
        json={
            "kind": "student",
            "starts_at": at(0, 9).isoformat(),
            "student_id": closed_sid,
            "log": {"content": "다시 온 학생"},
        },
        headers=me,
    ).json()
    newest = db.query(Case).filter(Case.student_id == closed_sid, Case.status != "closed").one()
    assert newest.case_no == f"{year}-{before + 2:03d}"
    assert item2["note_id"] is not None
    assert db.query(Case).filter(Case.student_id == closed_sid).count() == closed_before + 1


def test_guardian_log_on_a_schedule_stays_pre_intake(client, login_as, db):
    me = login_as(ME)
    sid = rows(client, me)["2-3-11"]["id"]
    item = client.post(
        "/api/schedule",
        json={
            "kind": "student",
            "relation": "guardian",
            "starts_at": at(0, 8).isoformat(),
            "student_id": sid,
            "log": {"content": "어머니 전화"},
        },
        headers=me,
    ).json()
    assert item["note_id"] is not None
    assert db.query(Case).filter(Case.student_id == sid).count() == 0
    assert rows(client, me)["2-3-11"]["latest_case"] is None


def test_formulation_is_saved_whole_encrypted_and_cleared(client, login_as, db, tmp_path):
    me = login_as(ME)
    cid = rows(client, me)["2-1-07"]["latest_case"]["id"]
    saved = client.patch(
        f"/api/cases/{cid}",
        json={"formulation": {"presenting": "학업 스트레스와 수면 문제", "goals": "수면 습관 회복", "family": ""}},
        headers=me,
    )
    assert saved.status_code == 200, saved.text
    assert saved.json()["formulation"] == {
        "personal": None,
        "route": None,
        "presenting": "학업 스트레스와 수면 문제",
        "prior": None,
        "family": None,
        "impression": None,
        "tests": None,
        "strengths": None,
        "goals": "수면 습관 회복",
    }
    import sqlite3

    with sqlite3.connect(tmp_path / "test.db") as con:
        raw = con.execute("SELECT formulation, case_no FROM cases WHERE id = ?", (cid,)).fetchone()
    assert raw[0].startswith("enc:v1:")
    assert "수면" not in raw[0]
    assert client.get(f"/api/cases/{cid}", headers=me).json()["formulation"]["goals"] == "수면 습관 회복"
    assert client.patch(f"/api/cases/{cid}", json={"formulation": {}}, headers=me).json()["formulation"] is None
    assert (
        client.patch(f"/api/cases/{cid}", json={"formulation": {"goals": "가" * 2001}}, headers=me).status_code == 422
    )
    closed = rows(client, me)["3-3-21"]["latest_case"]["id"]
    assert client.patch(f"/api/cases/{closed}", json={"formulation": {"goals": "x"}}, headers=me).status_code == 409


def test_gender_and_memo_on_the_student(client, login_as, db, tmp_path):
    me = login_as(ME)
    sid = rows(client, me)["2-1-07"]["id"]
    before = client.get(f"/api/students/{sid}", headers=me).json()
    assert (before["gender"], before["memo"]) == (None, None)
    saved = client.patch(f"/api/students/{sid}", json={"gender": "F", "memo": "급식 뒤 상담실에 자주 들름"}, headers=me)
    assert saved.status_code == 200
    assert (saved.json()["gender"], saved.json()["memo"]) == (
        "F",
        "급식 뒤 상담실에 자주 들름",
    )
    import sqlite3

    with sqlite3.connect(tmp_path / "test.db") as con:
        raw = con.execute("SELECT gender, memo FROM students WHERE id = ?", (sid,)).fetchone()
    assert raw[0] == "F"
    assert raw[1].startswith("enc:v1:")
    assert client.patch(f"/api/students/{sid}", json={"gender": "X"}, headers=me).status_code == 422
    cleared = client.patch(f"/api/students/{sid}", json={"gender": None, "memo": ""}, headers=me).json()
    assert (cleared["gender"], cleared["memo"]) == (None, None)
