from datetime import date, datetime
from io import BytesIO

from openpyxl import load_workbook

from app.models import AuditLog
from app.services.exports import period_label, when_text
from app.services.forms import default_spec

LEDGER_COLUMNS = [field["label"] for field in default_spec("ledger")["groups"][0]["fields"] if field["show"]]
FULL = {"kind": "student", "content": "회기", "method": "in_person", "minutes": 45, "neis_type": "학업"}


def case_of(client, headers, code):
    return next(row for row in client.get("/api/students", headers=headers).json() if row["display_code"] == code)


def note(client, headers, case_id, held_at, **body):
    response = client.post(f"/api/cases/{case_id}/notes", json={**FULL, "held_at": held_at, **body}, headers=headers)
    assert response.status_code == 201, response.text
    return response.json()


def ledger(client, headers, start, end):
    response = client.get("/api/exports/ledger", params={"start": start, "end": end}, headers=headers)
    assert response.status_code == 200, response.text
    return response.json()


def sheet_rows(content: bytes) -> list[list]:
    return [[cell.value for cell in row] for row in load_workbook(BytesIO(content)).active.iter_rows()]


def test_ledger_rows_are_my_counselling_notes_in_order_with_seat_topic_opinion_plan(client, login_as):
    me = login_as("test@school.kr")
    a07 = case_of(client, me, "2-1-07")
    first = note(client, me, a07["latest_case"]["id"], "2026-09-01T14:00:00", next_plan="수면 기록 확인")
    guardian = note(
        client,
        me,
        a07["latest_case"]["id"],
        "2026-09-03T16:00:00",
        kind="guardian",
        method="phone",
        minutes=20,
        neis_type="학생관련상담",
        neis_line="보호자와 통화, 수면 패턴 공유",
    )
    other_kind = note(client, me, a07["latest_case"]["id"], "2026-09-02T14:00:00", kind="other", neis_type=None)
    gone = note(client, me, a07["latest_case"]["id"], "2026-09-04T14:00:00")
    assert client.delete(f"/api/notes/{gone['id']}", headers=me).status_code == 204
    c11 = case_of(client, me, "2-3-11")
    teacher = client.post(
        f"/api/students/{c11['id']}/notes",
        json={
            "held_at": "2026-09-05T10:00:00",
            "kind": "teacher",
            "content": "담임 상의",
            "minutes": 10,
            "neis_type": "정서발달",
        },
        headers=me,
    ).json()
    quick = client.post(
        f"/api/students/{c11['id']}/notes",
        json={
            "held_at": "2026-09-06T10:00:00",
            "kind": "student",
            "content": "복도에서 잠깐",
            "minutes": 10,
            "neis_type": "대인관계",
        },
        headers=me,
    ).json()

    body = ledger(client, me, "2026-09-01", "2026-09-30")

    assert body["title"] == "2026년 9월 상담관리대장"
    assert body["ledger_until"] is None
    rows = body["rows"]
    assert [(row["no"], row["held_at"][:10]) for row in rows] == [
        (1, "2026-09-01"),
        (2, "2026-09-03"),
        (3, "2026-09-06"),
    ]
    one, two, three = rows
    assert (
        one["seat"],
        one["student_name"],
        one["group"],
        one["neis_type"],
        one["opinion"],
        one["plan"],
        one["title"],
    ) == ("2-1", "강하루", "개인상담", "학업", "학업 관련 개인상담", "수면 기록 확인", None)
    assert one["case_id"] == a07["latest_case"]["id"]
    assert one["student_id"] == a07["id"]
    assert (two["group"], two["neis_type"], two["opinion"], two["minutes"]) == (
        "학부모상담",
        "학생관련상담",
        "보호자와 통화, 수면 패턴 공유",
        20,
    )
    assert (three["seat"], three["student_name"], three["group"]) == ("2-3", "정우주", "개인상담")
    assert three["case_id"] is not None
    assert three["case_no"].startswith("2026-")
    assert len(rows) == 3
    assert {first["id"], guardian["id"], quick["id"]}
    assert teacher["id"] != other_kind["id"]
    assert ledger(client, login_as("other@school.kr"), "2026-09-01", "2026-09-30")["rows"] == []


def test_when_text_and_period_label():
    assert when_text(datetime(2026, 10, 29, 14, 0), 45) == "2026.10.29.(목) 14:00~14:45"
    assert when_text(datetime(2026, 3, 10, 9, 0), None) == "2026.03.10.(화) 09:00"
    assert period_label(date(2026, 10, 1), date(2026, 10, 31)) == "2026년 10월 상담관리대장"
    assert period_label(date(2026, 12, 1), date(2026, 12, 31)) == "2026년 12월 상담관리대장"
    assert period_label(date(2026, 9, 1), date(2027, 2, 28)) == "2026.09.01~2027.02.28 상담관리대장"


def test_ledger_file_has_title_header_and_hidden_names(client, login_as, db):
    me = login_as("test@school.kr")
    case_id = case_of(client, me, "2-1-07")["latest_case"]["id"]
    note(client, me, case_id, "2026-09-01T14:00:00", next_plan="다음 주 확인")
    ledger(client, me, "2026-09-01", "2026-09-30")

    response = client.post("/api/exports/ledger/file", json={"start": "2026-09-01", "end": "2026-09-30"}, headers=me)

    assert response.status_code == 200
    assert 'filename="ledger_2026-09-01_2026-09-30.xlsx"' in response.headers["content-disposition"]
    lines = sheet_rows(response.content)
    assert lines[0][0] == "2026년 9월 상담관리대장"
    assert lines[2] == LEDGER_COLUMNS
    assert lines[3] == [
        1,
        "2026.09.01.(화) 14:00~14:45",
        None,
        "2-1",
        "강하루",
        "개인상담",
        "학업",
        "학업 관련 개인상담",
        "다음 주 확인",
    ]
    assert (
        client.post("/api/exports/neis/file", json={"start": "2026-09-01", "end": "2026-09-30"}, headers=me).status_code
        == 200
    )
    hidden = sheet_rows(
        client.post(
            "/api/exports/ledger/file",
            json={"start": "2026-09-01", "end": "2026-09-30", "hide_names": True},
            headers=me,
        ).content
    )
    assert hidden[3][2] == "20260901_1"
    assert hidden[3][3] == "2-1"
    assert hidden[3][4] is None
    empty = sheet_rows(
        client.post("/api/exports/ledger/file", json={"start": "2030-01-01", "end": "2030-01-31"}, headers=me).content
    )
    assert len(empty) == 3
    assert [
        row.action
        for row in db.query(AuditLog)
        .filter(AuditLog.action.in_(("view_ledger", "export_ledger")))
        .order_by(AuditLog.id)
    ] == ["view_ledger", "export_ledger", "export_ledger", "export_ledger"]
    assert (
        client.get("/api/exports/ledger", params={"start": "2026-09-30", "end": "2026-09-01"}, headers=me).status_code
        == 422
    )
    assert (
        client.get("/api/exports/ledger", params={"start": "2025-01-01", "end": "2026-09-01"}, headers=me).status_code
        == 422
    )


def test_ledger_submitted_marks_until_and_can_be_cleared(client, login_as, db):
    me = login_as("test@school.kr")
    assert client.post("/api/exports/ledger/submitted", json={"until": "2026-09-30"}, headers=me).json() == {
        "ledger_until": "2026-09-30"
    }
    assert ledger(client, me, "2026-10-01", "2026-10-31")["ledger_until"] == "2026-09-30"
    assert ledger(client, login_as("other@school.kr"), "2026-10-01", "2026-10-31")["ledger_until"] is None
    assert client.post("/api/exports/ledger/submitted", json={"until": None}, headers=me).json() == {
        "ledger_until": None
    }
    assert [
        row.detail for row in db.query(AuditLog).filter(AuditLog.action == "mark_ledger").order_by(AuditLog.id)
    ] == ["2026-09-30", "지움"]


def test_ledger_requires_login(client):
    assert client.get("/api/exports/ledger", params={"start": "2026-09-01", "end": "2026-09-30"}).status_code == 401
    assert client.post("/api/exports/ledger/file", json={"start": "2026-09-01", "end": "2026-09-30"}).status_code == 401
    assert client.post("/api/exports/ledger/submitted", json={"until": None}).status_code == 401
    assert client.get("/api/exports/crisis").status_code == 404
