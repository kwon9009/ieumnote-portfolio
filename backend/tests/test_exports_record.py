from app.models import AuditLog

FULL = {"kind": "student", "content": "회기", "method": "in_person", "minutes": 45, "neis_type": "학업"}


def case_of(client, headers, code):
    return next(row for row in client.get("/api/students", headers=headers).json() if row["display_code"] == code)


def note(client, headers, case_id, held_at, **body):
    response = client.post(f"/api/cases/{case_id}/notes", json={**FULL, "held_at": held_at, **body}, headers=headers)
    assert response.status_code == 201, response.text
    return response.json()


def test_record_is_chronological_with_session_numbers_and_form4_fields(client, login_as, db):
    me = login_as("test@school.kr")
    a07 = case_of(client, me, "2-1-07")
    case_id = a07["latest_case"]["id"]
    assert (
        client.patch(
            f"/api/cases/{case_id}", json={"formulation": {"presenting": "수면 문제", "goals": "수면 안정"}}, headers=me
        ).status_code
        == 200
    )
    guardian = note(
        client,
        me,
        case_id,
        "2026-09-02T16:00:00",
        kind="guardian",
        method="phone",
        minutes=20,
        neis_type="학생관련상담",
        neis_line="보호자와 통화",
    )
    fourth = note(client, me, case_id, "2026-09-03T14:00:00", next_plan="2주 뒤 재검사", neis_line="수면과 학업 부담")
    gone = note(client, me, case_id, "2026-09-04T14:00:00")
    assert client.delete(f"/api/notes/{gone['id']}", headers=me).status_code == 204
    other_kind = note(
        client,
        me,
        case_id,
        "2026-09-05T11:00:00",
        kind="other",
        method="online",
        neis_type=None,
        content="또래 상담자 통화",
    )

    body = client.get(f"/api/exports/record/{a07['id']}", headers=me).json()

    student = body["student"]
    assert (student["name"], student["display_code"], student["seat"], student["counselor_name"]) == (
        "강하루",
        "2-1-07",
        "2-1",
        "테스트상담사",
    )
    assert [case["id"] for case in body["cases"]] == [case_id]
    assert body["cases"][0]["formulation"] == {
        "presenting": "수면 문제",
        "goals": "수면 안정",
    }
    notes = body["notes"]
    assert [row["held_at"][:10] for row in notes] == [
        "2026-05-12",
        "2026-06-30",
        "2026-08-12",
        "2026-09-02",
        "2026-09-03",
        "2026-09-05",
    ]
    assert [row["session_no"] for row in notes] == [1, 2, 3, None, 4, None]
    g, f, o = notes[3], notes[4], notes[5]
    assert (g["id"], g["target"], g["method"], g["group"], g["neis_type"], g["topic"]) == (
        guardian["id"],
        "보호자",
        "비대면(전화)",
        "학부모상담",
        "학생관련상담",
        "보호자와 통화",
    )
    assert (
        f["id"],
        f["target"],
        f["method"],
        f["neis_type"],
        f["topic"],
        f["next_plan"],
        f["content"],
        f["author"],
    ) == (fourth["id"], "본인", "대면", "학업", "수면과 학업 부담", "2주 뒤 재검사", "회기", "테스트상담사")
    assert (o["id"], o["target"], o["method"], o["group"], o["neis_type"], o["topic"]) == (
        other_kind["id"],
        "기타",
        "비대면(온라인)",
        None,
        None,
        None,
    )
    assert notes[0]["topic"] is None
    assert notes[0]["neis_type"] is None
    assert db.query(AuditLog).filter(AuditLog.action == "export_record", AuditLog.target_id == a07["id"]).count() == 1


def test_record_counts_sessions_per_case_and_marks_pre_intake(client, login_as):
    me = login_as("test@school.kr")
    c21 = case_of(client, me, "3-3-21")
    body = client.get(f"/api/exports/record/{c21['id']}", headers=me).json()
    assert [case["status"] for case in body["cases"]] == ["closed", "closed"]
    assert body["notes"] == []
    c11 = case_of(client, me, "2-3-11")
    quick = client.post(
        f"/api/students/{c11['id']}/notes",
        json={
            "held_at": "2026-09-01T10:00:00",
            "kind": "teacher",
            "content": "담임 상의",
            "minutes": 10,
            "neis_type": "정서발달",
        },
        headers=me,
    ).json()
    first = client.post(
        f"/api/students/{c11['id']}/notes", json={**FULL, "held_at": "2026-09-08T10:00:00"}, headers=me
    ).json()
    second = client.post(
        f"/api/cases/{first['case_id']}/notes", json={**FULL, "held_at": "2026-09-15T10:00:00"}, headers=me
    ).json()

    body = client.get(f"/api/exports/record/{c11['id']}", headers=me).json()
    assert [(row["id"], row["session_no"], row["pre_intake"]) for row in body["notes"]] == [
        (quick["id"], None, True),
        (first["id"], 1, False),
        (second["id"], 2, False),
    ]
    assert body["cases"][0]["case_no"].startswith("2026-")
    later = client.get(
        f"/api/exports/record/{c11['id']}", params={"start": "2026-09-10", "end": "2026-09-30"}, headers=me
    ).json()
    assert [(row["id"], row["session_no"]) for row in later["notes"]] == [(second["id"], 2)]
    assert later["start"] == "2026-09-10"


def test_certificate_lists_sessions_in_period_with_counts_and_types(client, login_as, db):
    me = login_as("test@school.kr")
    a07 = case_of(client, me, "2-1-07")
    case_id = a07["latest_case"]["id"]
    note(client, me, case_id, "2026-09-01T14:00:00", neis_type="대인관계")
    note(
        client,
        me,
        case_id,
        "2026-09-02T16:00:00",
        kind="guardian",
        method="phone",
        minutes=20,
        neis_type="학생관련상담",
    )
    note(client, me, case_id, "2026-09-03T14:00:00", neis_type="학업")
    note(client, me, case_id, "2026-09-04T14:00:00", neis_type="대인관계")
    note(client, me, case_id, "2026-09-05T11:00:00", kind="other", neis_type=None)

    body = client.get(
        f"/api/exports/certificate/{a07['id']}", params={"start": "2026-09-01", "end": "2026-09-30"}, headers=me
    ).json()

    assert [(row["held_at"][5:10], row["target"], row["minutes"]) for row in body["sessions"]] == [
        ("09-01", "본인", 45),
        ("09-02", "보호자", 20),
        ("09-03", "본인", 45),
        ("09-04", "본인", 45),
    ]
    assert body["counts"] == {"student": 3, "guardian": 1, "teacher": 0}
    assert body["types"] == ["대인관계", "학업"]
    assert "content" not in body["sessions"][0]
    assert body["student"]["name"] == "강하루"
    assert (
        client.get(
            f"/api/exports/certificate/{a07['id']}", params={"start": "2026-09-30", "end": "2026-09-01"}, headers=me
        ).status_code
        == 422
    )
    assert client.get(f"/api/exports/certificate/{a07['id']}", headers=me).status_code == 422
    assert db.query(AuditLog).filter(AuditLog.action == "export_certificate").count() == 1


def test_record_and_certificate_are_for_my_students_only(client, login_as):
    me = login_as("test@school.kr")
    theirs = case_of(client, login_as("other@school.kr"), "1-1-02")
    assert client.get(f"/api/exports/record/{theirs['id']}", headers=me).status_code == 404
    assert (
        client.get(
            f"/api/exports/certificate/{theirs['id']}", params={"start": "2026-09-01", "end": "2026-09-30"}, headers=me
        ).status_code
        == 404
    )
    assert client.get("/api/exports/record/1").status_code == 401
    assert (
        client.get("/api/exports/certificate/1", params={"start": "2026-09-01", "end": "2026-09-30"}).status_code == 401
    )
