from datetime import datetime, time, timedelta

import pytest

from app.core.clock import current_school_year, now_kst
from app.models import ScheduleItem, SessionNote, Student
from app.services.builtin_assessments import sync_builtin_assessments

ME = "test@school.kr"


@pytest.fixture(autouse=True)
def builtin_assessments(db):
    sync_builtin_assessments(db)
    db.commit()


def at(days, hour, minute=0):
    return datetime.combine(now_kst().date() + timedelta(days=days), time(hour, minute))


def add_unassigned(db, name, grade, class_no, number):
    """담당이 없는 학생."""
    student = Student(
        name=name, school_year=current_school_year(), grade=grade, class_no=class_no, number=number, counselor_id=None
    )
    db.add(student)
    db.commit()
    return {"id": student.id, "display_code": student.display_code}


def rows(client, headers):
    return {row["display_code"]: row for row in client.get("/api/students", headers=headers).json()}


def case_notes(client, headers, case_id):
    return client.get(f"/api/cases/{case_id}", headers=headers).json()["notes"]


def test_schedule_with_log_is_done_and_the_log_is_on_the_case(client, login_as, db):
    me = login_as(ME)
    a07 = rows(client, me)["2-1-07"]
    when = at(-1, 14)

    response = client.post(
        "/api/schedule",
        json={
            "kind": "student",
            "relation": "guardian",
            "starts_at": when.isoformat(),
            "minutes": 20,
            "student_id": a07["id"],
            "log": {"content": "어머니와 통화, 수면 문제 공유", "method": "phone", "neis_type": "학생관련상담"},
        },
        headers=me,
    )

    assert response.status_code == 201, response.text
    item = response.json()
    assert (item["kind"], item["relation"], item["status"], item["ends_at"]) == (
        "student",
        "guardian",
        "done",
        (when + timedelta(minutes=20)).isoformat(),
    )
    assert item["done_at"] is not None
    assert item["note_id"] is not None
    notes = case_notes(client, me, a07["latest_case"]["id"])
    note = next(n for n in notes if n["id"] == item["note_id"])
    assert (
        note["held_at"],
        note["kind"],
        note["method"],
        note["minutes"],
        note["neis_type"],
        note["schedule_id"],
        note["pre_intake"],
    ) == (when.isoformat(), "guardian", "phone", 20, "학생관련상담", item["id"], False)
    assert [
        row["status"] for row in client.get("/api/dashboard", headers=me).json()["overdue"] if row["id"] == item["id"]
    ] == ["done"]


def test_log_on_a_planned_schedule_completes_it_once(client, login_as):
    me = login_as(ME)
    a07 = rows(client, me)["2-1-07"]
    item = client.post(
        "/api/schedule",
        json={"kind": "student", "starts_at": at(-1, 10).isoformat(), "student_id": a07["id"]},
        headers=me,
    ).json()
    assert item["id"] in [row["id"] for row in client.get("/api/dashboard", headers=me).json()["overdue"]]

    written = client.post(
        f"/api/schedule/{item['id']}/log",
        json={"content": "첫 회기. 라포 형성", "minutes": 45, "neis_type": "학업"},
        headers=me,
    )

    assert written.status_code == 201, written.text
    note = written.json()
    assert (note["held_at"], note["kind"], note["minutes"], note["schedule_id"]) == (
        at(-1, 10).isoformat(),
        "student",
        45,
        item["id"],
    )
    after = client.get(
        "/api/schedule", params={"from": at(-1, 0).date().isoformat(), "to": at(-1, 0).date().isoformat()}, headers=me
    ).json()
    mine = next(row for row in after if row["id"] == item["id"])
    assert (mine["status"], mine["note_id"], mine["ends_at"]) == (
        "done",
        note["id"],
        (at(-1, 10) + timedelta(minutes=45)).isoformat(),
    )
    assert [
        row["status"] for row in client.get("/api/dashboard", headers=me).json()["overdue"] if row["id"] == item["id"]
    ] == ["done"]
    again = client.post(f"/api/schedule/{item['id']}/log", json={"content": "또"}, headers=me)
    assert again.status_code == 409
    assert "이미 상담일지가 있습니다" in again.json()["detail"]
    admin = client.post(
        "/api/schedule", json={"kind": "admin", "starts_at": at(0, 15).isoformat(), "title": "연수"}, headers=me
    ).json()
    assert client.post(f"/api/schedule/{admin['id']}/log", json={"content": "x"}, headers=me).status_code == 422
    cancelled = client.post(
        "/api/schedule",
        json={"kind": "student", "starts_at": at(0, 9).isoformat(), "student_id": a07["id"]},
        headers=me,
    ).json()
    client.patch(f"/api/schedule/{cancelled['id']}", json={"status": "cancelled"}, headers=me)
    assert client.post(f"/api/schedule/{cancelled['id']}/log", json={"content": "x"}, headers=me).status_code == 409
    assert (
        client.post(
            f"/api/schedule/{item['id']}/log", json={"content": "x"}, headers=login_as("other@school.kr")
        ).status_code
        == 404
    )
    bad = client.post(
        "/api/schedule",
        json={"kind": "admin", "starts_at": at(0, 15).isoformat(), "title": "연수", "log": {"content": "x"}},
        headers=me,
    )
    assert bad.status_code == 422
    assert "내담자별 일정에만 함께" in bad.json()["detail"][0]["msg"]


def test_a_log_for_a_student_without_a_case_is_pre_intake_and_claims_the_student(client, login_as, db):
    me = login_as(ME)
    free = add_unassigned(db, "홍길동", 1, 1, 9)
    item = client.post(
        "/api/schedule",
        json={
            "kind": "student",
            "starts_at": at(0, 8).isoformat(),
            "student_id": free["id"],
            "log": {"content": "복도에서 잠깐 이야기"},
        },
        headers=me,
    ).json()
    note = db.get(SessionNote, item["note_id"])
    assert note.pre_intake is False
    assert note.case_id is not None
    assert note.schedule_id == item["id"]
    assert rows(client, me)[free["display_code"]]["id"] == free["id"]


def test_case_and_student_notes_get_a_done_schedule_and_follow_edits(client, login_as, db):
    me = login_as(ME)
    a07 = rows(client, me)["2-1-07"]
    held = at(-3, 15)

    note = client.post(
        f"/api/cases/{a07['latest_case']['id']}/notes",
        json={"held_at": held.isoformat(), "content": "회기", "minutes": 45},
        headers=me,
    ).json()

    assert note["schedule_id"] is not None
    item = db.get(ScheduleItem, note["schedule_id"])
    assert (item.kind, item.relation, item.starts_at, item.ends_at, item.status, item.student_id) == (
        "student",
        "student",
        held,
        held + timedelta(minutes=45),
        "done",
        a07["id"],
    )
    assert item.done_at is not None
    day = client.get(
        "/api/schedule", params={"from": held.date().isoformat(), "to": held.date().isoformat()}, headers=me
    ).json()
    assert [row["note_id"] for row in day if row["id"] == item.id] == [note["id"]]

    moved = client.patch(
        f"/api/notes/{note['id']}",
        json={"held_at": at(-2, 16).isoformat(), "kind": "guardian", "neis_type": "", "minutes": 20},
        headers=me,
    )
    assert moved.status_code == 200, moved.text
    db.expire_all()
    item = db.get(ScheduleItem, note["schedule_id"])
    assert (item.starts_at, item.relation, item.ends_at) == (at(-2, 16), "guardian", at(-2, 16) + timedelta(minutes=20))

    assert client.delete(f"/api/notes/{note['id']}", headers=me).status_code == 204
    db.expire_all()
    assert (db.get(ScheduleItem, note["schedule_id"]).status, db.get(ScheduleItem, note["schedule_id"]).done_at) == (
        "cancelled",
        None,
    )
    assert client.post(f"/api/notes/{note['id']}/restore", headers=me).status_code == 200
    db.expire_all()
    assert db.get(ScheduleItem, note["schedule_id"]).status == "done"

    free = add_unassigned(db, "홍길순", 1, 1, 10)
    quick = client.post(
        f"/api/students/{free['id']}/notes",
        json={"held_at": at(0, 9).isoformat(), "kind": "teacher", "content": "담임 상의", "minutes": 10},
        headers=me,
    ).json()
    quick_item = db.get(ScheduleItem, quick["schedule_id"])
    assert (quick_item.kind, quick_item.relation, quick_item.status, quick_item.student_id) == (
        "student",
        "teacher",
        "done",
        free["id"],
    )
