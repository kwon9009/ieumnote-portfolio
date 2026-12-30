import sqlite3

import pytest


def case_id_of(client, headers, code):
    """학생 코드로 가장 최근 케이스의 번호를 찾는다."""
    rows = client.get("/api/students", headers=headers).json()
    return next(row["latest_case"]["id"] for row in rows if row["display_code"] == code)


# 이미 있는 일지보다 늦은 날짜라 맨 위에 나온다
NEW_NOTE = {
    "held_at": "2026-09-01T14:00:00",
    "content": "개학 첫 주 체크인. 수면은 조금 나아졌다고 한다.",
    "next_plan": "2주 뒤 재검사",
}


def test_create_note(client, login_as):
    me = login_as("test@school.kr")
    case_id = case_id_of(client, me, "2-1-07")

    response = client.post(f"/api/cases/{case_id}/notes", json=NEW_NOTE, headers=me)

    assert response.status_code == 201
    created = response.json()
    assert created["content"] == NEW_NOTE["content"]
    notes = client.get(f"/api/cases/{case_id}", headers=me).json()["notes"]
    assert notes[0]["id"] == created["id"]


def test_create_note_requires_login(client):
    response = client.post("/api/cases/1/notes", json=NEW_NOTE)

    assert response.status_code == 401


def test_cannot_write_in_others_case(client, login_as):
    others_case_id = case_id_of(client, login_as("other@school.kr"), "1-1-02")

    response = client.post(f"/api/cases/{others_case_id}/notes", json=NEW_NOTE, headers=login_as("test@school.kr"))

    assert response.status_code == 404
    others_notes = client.get(f"/api/cases/{others_case_id}", headers=login_as("other@school.kr")).json()["notes"]
    assert others_notes == []


def test_empty_content_is_422(client, login_as):
    me = login_as("test@school.kr")
    case_id = case_id_of(client, me, "2-1-07")

    response = client.post(
        f"/api/cases/{case_id}/notes", json={"held_at": "2026-09-01T14:00:00", "content": ""}, headers=me
    )

    assert response.status_code == 422


def test_time_with_timezone_is_422(client, login_as):
    me = login_as("test@school.kr")
    case_id = case_id_of(client, me, "2-1-07")

    response = client.post(
        f"/api/cases/{case_id}/notes",
        json={"held_at": "2026-09-01T05:00:00Z", "content": "시간대가 붙은 시각"},
        headers=me,
    )

    assert response.status_code == 422


def notes_of(client, headers, code):
    """학생의 가장 최근 케이스에 있는 일지(최신순)."""
    case_id = case_id_of(client, headers, code)
    return client.get(f"/api/cases/{case_id}", headers=headers).json()["notes"]


def test_update_only_sent_fields(client, login_as):
    me = login_as("test@school.kr")
    note = notes_of(client, me, "2-1-07")[0]

    response = client.patch(f"/api/notes/{note['id']}", json={"content": "내용만 고침"}, headers=me)

    assert response.status_code == 200
    updated = response.json()
    assert updated["content"] == "내용만 고침"
    assert updated["held_at"] == note["held_at"]


def test_delete_note(client, login_as):
    me = login_as("test@school.kr")
    note = notes_of(client, me, "2-1-07")[0]

    response = client.delete(f"/api/notes/{note['id']}", headers=me)

    assert response.status_code == 204
    remaining_ids = [n["id"] for n in notes_of(client, me, "2-1-07")]
    assert note["id"] not in remaining_ids


def test_cannot_edit_others_note(client, login_as):
    other = login_as("other@school.kr")
    others_case_id = case_id_of(client, other, "1-1-02")
    others_note = client.post(f"/api/cases/{others_case_id}/notes", json=NEW_NOTE, headers=other).json()

    response = client.patch(
        f"/api/notes/{others_note['id']}", json={"content": "몰래 고침"}, headers=login_as("test@school.kr")
    )

    assert response.status_code == 404
    assert notes_of(client, other, "1-1-02")[0]["content"] == NEW_NOTE["content"]


def test_cannot_delete_others_note(client, login_as):
    other = login_as("other@school.kr")
    others_case_id = case_id_of(client, other, "1-1-02")
    others_note = client.post(f"/api/cases/{others_case_id}/notes", json=NEW_NOTE, headers=other).json()

    response = client.delete(f"/api/notes/{others_note['id']}", headers=login_as("test@school.kr"))

    assert response.status_code == 404
    assert len(notes_of(client, other, "1-1-02")) == 1


def test_whitespace_only_content_is_422(client, login_as):
    me = login_as("test@school.kr")
    case_id = case_id_of(client, me, "2-1-07")

    created = client.post(
        f"/api/cases/{case_id}/notes", json={"held_at": "2026-09-01T14:00:00", "content": "   \n "}, headers=me
    )
    before = notes_of(client, me, "2-1-07")
    updated = client.patch(f"/api/notes/{before[0]['id']}", json={"content": " \t "}, headers=me)

    assert (created.status_code, updated.status_code) == (422, 422)
    assert notes_of(client, me, "2-1-07") == before


def test_content_is_stored_without_surrounding_whitespace(client, login_as):
    me = login_as("test@school.kr")
    case_id = case_id_of(client, me, "2-1-07")

    response = client.post(
        f"/api/cases/{case_id}/notes", json={"held_at": "2026-09-01T14:00:00", "content": "  라포 형성  \n"}, headers=me
    )

    assert (response.status_code, response.json()["content"]) == (201, "라포 형성")


def test_notes_are_blocked_on_closed_case(client, login_as):
    me = login_as("test@school.kr")
    closed_case_id = case_id_of(client, me, "3-3-21")
    refused = client.post(f"/api/cases/{closed_case_id}/notes", json=NEW_NOTE, headers=me)
    assert (refused.status_code, refused.json()["detail"]) == (
        409,
        "종결한 상담입니다. 새 상담일지를 쓰면 새 상담이 시작됩니다.",
    )

    open_case_id = case_id_of(client, me, "2-1-07")
    note_id = client.get(f"/api/cases/{open_case_id}", headers=me).json()["notes"][0]["id"]
    assert client.patch(f"/api/cases/{open_case_id}", json={"status": "closed"}, headers=me).status_code == 200
    assert client.patch(f"/api/notes/{note_id}", json={"content": "고침"}, headers=me).status_code == 409
    assert client.delete(f"/api/notes/{note_id}", headers=me).status_code == 409
    assert len(client.get(f"/api/cases/{open_case_id}", headers=me).json()["notes"]) == 3


def test_guardian_note_is_saved_with_its_kind_and_not_counted_as_a_session(client, login_as):
    me = login_as("test@school.kr")
    case_id = case_id_of(client, me, "2-1-07")

    guardian = client.post(
        f"/api/cases/{case_id}/notes",
        json={**NEW_NOTE, "kind": "guardian", "content": "어머니와 통화, 수면 패턴 공유"},
        headers=me,
    )
    plain = client.post(f"/api/cases/{case_id}/notes", json={**NEW_NOTE, "held_at": "2026-08-20T10:00:00"}, headers=me)

    assert (guardian.status_code, guardian.json()["kind"]) == (201, "guardian")
    assert (plain.status_code, plain.json()["kind"]) == (201, "student")
    notes = client.get(f"/api/cases/{case_id}", headers=me).json()["notes"]
    assert [(note["kind"], note["held_at"][:10]) for note in notes[:2]] == [
        ("guardian", "2026-09-01"),
        ("student", "2026-08-20"),
    ]
    row = next(r for r in client.get("/api/students", headers=me).json() if r["display_code"] == "2-1-07")
    assert row["last_note_at"] == "2026-08-20T10:00:00"


def test_note_kind_can_be_changed_and_bad_values_are_rejected(client, login_as):
    me = login_as("test@school.kr")
    case_id = case_id_of(client, me, "2-1-07")
    note_id = client.post(f"/api/cases/{case_id}/notes", json=NEW_NOTE, headers=me).json()["id"]

    changed = client.patch(f"/api/notes/{note_id}", json={"kind": "guardian"}, headers=me)

    assert (changed.status_code, changed.json()["kind"], changed.json()["content"]) == (
        200,
        "guardian",
        NEW_NOTE["content"],
    )
    assert (
        client.post(f"/api/cases/{case_id}/notes", json={**NEW_NOTE, "kind": "friend"}, headers=me).status_code == 422
    )


def raw(path, sql, *params):
    with sqlite3.connect(path) as con:
        return con.execute(sql, params).fetchall()


def test_note_defaults_fill_the_neis_fields_and_the_seat_of_the_day(client, login_as, tmp_path):
    me = login_as("test@school.kr")
    case_id = case_id_of(client, me, "2-1-07")
    created = client.post(f"/api/cases/{case_id}/notes", json=NEW_NOTE, headers=me).json()
    assert (created["method"], created["minutes"], created["neis_type"], created["neis_line"]) == (
        "in_person",
        None,
        None,
        None,
    )
    student_id = next(r for r in client.get("/api/students", headers=me).json() if r["display_code"] == "2-1-07")["id"]
    assert raw(
        tmp_path / "test.db", "SELECT school_year, grade, class_no FROM session_notes WHERE id = ?", created["id"]
    ) == [(raw(tmp_path / "test.db", "SELECT school_year FROM students WHERE id = ?", student_id)[0][0], 2, 1)]
    assert client.patch(f"/api/students/{student_id}", json={"class_no": 4}, headers=me).status_code == 200
    assert raw(tmp_path / "test.db", "SELECT grade, class_no FROM session_notes WHERE id = ?", created["id"]) == [
        (2, 1)
    ]
    late = client.post(
        f"/api/cases/{case_id}/notes", json={**NEW_NOTE, "held_at": "2026-02-20T14:00:00"}, headers=me
    ).json()
    assert raw(
        tmp_path / "test.db", "SELECT school_year, grade, class_no FROM session_notes WHERE id = ?", late["id"]
    ) == [(2025, None, None)]
    assert (
        client.patch(f"/api/notes/{late['id']}", json={"held_at": "2026-09-03T14:00:00"}, headers=me).status_code == 200
    )
    assert raw(
        tmp_path / "test.db", "SELECT school_year, grade, class_no FROM session_notes WHERE id = ?", late["id"]
    ) == [(2026, 2, 4)]
    blank = client.post(
        f"/api/cases/{case_id}/notes",
        json={**NEW_NOTE, "held_at": "2026-09-02T14:00:00", "neis_line": "   "},
        headers=me,
    ).json()
    assert blank["neis_line"] is None
    empty_type = client.post(
        f"/api/cases/{case_id}/notes", json={**NEW_NOTE, "held_at": "2026-09-04T14:00:00", "neis_type": ""}, headers=me
    )
    assert empty_type.status_code == 201
    assert empty_type.json()["neis_type"] is None
    assert raw(tmp_path / "test.db", "SELECT neis_line FROM session_notes WHERE id = ?", blank["id"]) == [(None,)]


def test_neis_fields_round_trip_and_are_stored_encrypted(client, login_as, tmp_path):
    me = login_as("test@school.kr")
    case_id = case_id_of(client, me, "2-1-07")
    body = {
        **NEW_NOTE,
        "kind": "guardian",
        "method": "phone",
        "minutes": 20,
        "neis_type": "학생관련상담",
        "neis_line": " 보호자와 통화, 수면 패턴 공유 ",
    }
    created = client.post(f"/api/cases/{case_id}/notes", json=body, headers=me)
    assert created.status_code == 201, created.text
    note = created.json()
    assert (note["kind"], note["method"], note["minutes"], note["neis_type"], note["neis_line"]) == (
        "guardian",
        "phone",
        20,
        "학생관련상담",
        "보호자와 통화, 수면 패턴 공유",
    )
    [(stored_type, stored_line, method, minutes)] = raw(
        tmp_path / "test.db", "SELECT neis_type, neis_line, method, minutes FROM session_notes WHERE id = ?", note["id"]
    )
    assert stored_type.startswith("enc:v1:")
    assert stored_line.startswith("enc:v1:")
    assert (method, minutes) == ("phone", 20)
    shown = next(n for n in client.get(f"/api/cases/{case_id}", headers=me).json()["notes"] if n["id"] == note["id"])
    assert shown["neis_type"] == "학생관련상담"
    assert shown["neis_line"] == "보호자와 통화, 수면 패턴 공유"


def test_neis_type_must_belong_to_the_who(client, login_as):
    me = login_as("test@school.kr")
    case_id = case_id_of(client, me, "2-1-07")
    wrong = client.post(f"/api/cases/{case_id}/notes", json={**NEW_NOTE, "neis_type": "학생관련상담"}, headers=me)
    assert wrong.status_code == 422
    assert "'학생 본인' 일지의 나이스 상담구분 목록에 없습니다" in wrong.json()["detail"]
    other = client.post(
        f"/api/cases/{case_id}/notes", json={**NEW_NOTE, "kind": "other", "neis_type": "기타"}, headers=me
    )
    assert other.status_code == 422
    assert "'기타' 일지에는 나이스 상담구분을 두지 않습니다" in other.json()["detail"]
    teacher = client.post(
        f"/api/cases/{case_id}/notes",
        json={**NEW_NOTE, "kind": "teacher", "neis_type": "정서발달", "content": "담임과 상의"},
        headers=me,
    )
    assert (teacher.status_code, teacher.json()["neis_type"]) == (201, "정서발달")
    row = next(r for r in client.get("/api/students", headers=me).json() if r["display_code"] == "2-1-07")
    assert row["last_note_at"] != NEW_NOTE["held_at"]


def test_update_checks_the_pair_and_clears_with_empty_strings(client, login_as):
    me = login_as("test@school.kr")
    case_id = case_id_of(client, me, "2-1-07")
    note_id = client.post(
        f"/api/cases/{case_id}/notes", json={**NEW_NOTE, "neis_type": "대인관계", "minutes": 45}, headers=me
    ).json()["id"]
    refused = client.patch(f"/api/notes/{note_id}", json={"kind": "guardian"}, headers=me)
    assert refused.status_code == 422
    assert "'보호자' 일지의 나이스 상담구분 목록에 없습니다" in refused.json()["detail"]
    unchanged = next(n for n in client.get(f"/api/cases/{case_id}", headers=me).json()["notes"] if n["id"] == note_id)
    assert (unchanged["kind"], unchanged["neis_type"]) == ("student", "대인관계")
    changed = client.patch(
        f"/api/notes/{note_id}", json={"kind": "guardian", "neis_type": "학습", "method": "phone"}, headers=me
    ).json()
    assert (changed["kind"], changed["neis_type"], changed["method"], changed["minutes"]) == (
        "guardian",
        "학습",
        "phone",
        45,
    )
    cleared = client.patch(f"/api/notes/{note_id}", json={"neis_type": "", "neis_line": ""}, headers=me).json()
    assert cleared["neis_type"] is None
    assert cleared["neis_line"] is None
    assert client.patch(f"/api/notes/{note_id}", json={"minutes": 0}, headers=me).status_code == 422
    assert client.patch(f"/api/notes/{note_id}", json={"neis_line": "가" * 201}, headers=me).status_code == 422
    assert client.patch(f"/api/notes/{note_id}", json={"method": "letter"}, headers=me).status_code == 422


def test_old_type_outside_a_changed_list_does_not_block_editing(client, login_as, monkeypatch):
    from app.services import neis

    me = login_as("test@school.kr")
    case_id = case_id_of(client, me, "2-1-07")
    made = client.post(f"/api/cases/{case_id}/notes", json={**NEW_NOTE, "neis_type": "학업"}, headers=me)
    note_id = made.json()["id"]
    monkeypatch.setattr(neis, "types_for", lambda kind: ["진로"] if kind == "student" else [])
    kept = client.patch(f"/api/notes/{note_id}", json={"content": "고친 내용", "neis_type": "학업"}, headers=me)
    assert (kept.status_code, kept.json()["neis_type"], kept.json()["content"]) == (200, "학업", "고친 내용")
    assert client.patch(f"/api/notes/{note_id}", json={"neis_type": "성격"}, headers=me).status_code == 422
    assert client.patch(f"/api/notes/{note_id}", json={"neis_type": "진로"}, headers=me).status_code == 200


def test_every_listed_type_fits_the_encrypted_block(tmp_path, monkeypatch):
    import json

    from app.core import crypto
    from app.services import neis

    for kind in neis.neis_types()["kinds"].values():
        for value in kind["types"]:
            crypto.pack(value, neis.NEIS_TYPE_BLOCK)
    too_long = tmp_path / "neis_types.json"
    too_long.write_text(
        json.dumps({"methods": {}, "kinds": {"student": {"types": ["가" * 22]}}}, ensure_ascii=False), encoding="utf-8"
    )
    monkeypatch.setattr(neis, "NEIS_FILE", too_long)
    neis.neis_types.cache_clear()
    try:
        with pytest.raises(RuntimeError, match="너무 깁니다"):
            neis.neis_types()
    finally:
        neis.neis_types.cache_clear()


def test_neis_types_come_from_the_data_file(client, login_as):
    assert client.get("/api/notes/neis-types").status_code == 401
    types = client.get("/api/notes/neis-types", headers=login_as("test@school.kr")).json()
    kinds = types["kinds"]
    assert [len(kinds[k]["types"]) for k in ("student", "guardian", "teacher", "other")] == [14, 4, 6, 0]
    assert "자해 및 자살" in kinds["student"]["types"]
    assert kinds["teacher"]["group"] == "교원 자문"
    assert kinds["other"]["group"] is None
    assert set(types["methods"]) == {"in_person", "phone", "online"}
    assert not any(key.startswith("_") for key in types)


def test_neis_tree_matches_the_note_lists():
    from app.services.neis import neis_types, schedule_groups_for, types_in_group

    data = neis_types()
    for kind in data["kinds"].values():
        if kind["group"] is not None:
            assert data["tree"][kind["category"]][kind["group"]] == kind["types"]
    assert schedule_groups_for("program") == ["프로그램 운영", "집단상담", "심리검사"]
    assert types_in_group("심리검사") == ["개인 심리검사", "집단 심리검사", "기타"]
    assert "개인상담" not in schedule_groups_for("admin")
    assert schedule_groups_for("student") == []
    assert schedule_groups_for("other") == []


def student_id_of(client, headers, code):
    """명단에서 학생 코드로 번호를 찾는다."""
    return next(
        row["id"] for row in client.get("/api/students/roster", headers=headers).json() if row["display_code"] == code
    )


def row_of(client, headers, student_id):
    return next(row for row in client.get("/api/students", headers=headers).json() if row["id"] == student_id)


# 담임과 10분 동안 상의한 기록
QUICK = {
    "held_at": "2026-09-02T10:10:00",
    "kind": "teacher",
    "method": "in_person",
    "minutes": 10,
    "neis_type": "정서발달",
    "content": "담임: 말수가 줄었다고 함, 다음 주에 한 번 보기로",
}


def test_quick_record_is_saved_without_a_case_and_listed_on_the_student(client, login_as, tmp_path):
    me = login_as("test@school.kr")
    sid = student_id_of(client, me, "2-3-11")

    created = client.post(f"/api/students/{sid}/notes", json=QUICK, headers=me)

    assert created.status_code == 201
    body = created.json()
    assert body["pre_intake"] is True
    assert body["kind"] == "teacher"
    assert body["neis_type"] == "정서발달"
    assert body["minutes"] == 10
    assert body["discarded_at"] is None
    assert [note["id"] for note in client.get(f"/api/students/{sid}/notes", headers=me).json()] == [body["id"]]
    assert raw(
        tmp_path / "test.db",
        "SELECT case_id, student_id, pre_intake, school_year FROM session_notes WHERE id = ?",
        body["id"],
    ) == [(None, sid, 1, 2026)]
    assert row_of(client, me, sid)["last_note_at"] is None
    assert row_of(client, me, sid)["latest_case"] is None
    client.post(
        f"/api/students/{sid}/notes",
        json={**QUICK, "kind": "student", "neis_type": "대인관계", "held_at": "2026-09-03T12:30:00"},
        headers=me,
    )
    assert row_of(client, me, sid)["last_note_at"] == "2026-09-03T12:30:00"


def test_quick_record_refused_while_a_case_is_active(client, login_as):
    me = login_as("test@school.kr")
    sid = student_id_of(client, me, "2-1-07")

    response = client.post(f"/api/students/{sid}/notes", json=QUICK, headers=me)

    assert response.status_code == 409
    assert "상담 화면" in response.json()["detail"]


def test_quick_record_for_others_student_is_404_and_leaves_nothing(client, login_as):
    me, other = login_as("test@school.kr"), login_as("other@school.kr")
    sid = student_id_of(client, other, "1-1-02")

    assert client.post(f"/api/students/{sid}/notes", json=QUICK, headers=me).status_code == 404
    assert client.get(f"/api/students/{sid}/notes", headers=me).status_code == 404
    assert client.get(f"/api/cases/{case_id_of(client, other, '1-1-02')}", headers=other).json()["notes"] == []


def test_quick_record_claims_an_unassigned_student(client, login_as, db):
    from app.core.clock import current_school_year
    from app.models import Student

    me = login_as("test@school.kr")
    roster_only = Student(
        name="새학생", school_year=current_school_year(), grade=1, class_no=5, number=3, counselor_id=None
    )
    db.add(roster_only)
    db.commit()
    sid = roster_only.id
    assert client.get(f"/api/students/{sid}", headers=me).json()["is_mine"] is False

    assert client.post(f"/api/students/{sid}/notes", json=QUICK, headers=me).status_code == 201

    assert client.get(f"/api/students/{sid}", headers=me).json()["is_mine"] is True
    assert client.post(f"/api/students/{sid}/notes", json=QUICK, headers=login_as("other@school.kr")).status_code == 404


def test_quick_records_become_pre_intake_notes_of_the_new_case(client, login_as):
    me = login_as("test@school.kr")
    sid = student_id_of(client, me, "2-3-11")
    live = client.post(f"/api/students/{sid}/notes", json=QUICK, headers=me).json()
    gone = client.post(f"/api/students/{sid}/notes", json={**QUICK, "content": "잘못 적음"}, headers=me).json()
    assert client.delete(f"/api/notes/{gone['id']}", headers=me).status_code == 204

    opened = client.post(f"/api/students/{sid}/cases", json={"summary": "담임 의뢰"}, headers=me)

    assert opened.status_code == 201
    detail = opened.json()
    assert [note["id"] for note in detail["notes"]] == [live["id"]]
    assert detail["notes"][0]["pre_intake"] is True
    assert [note["id"] for note in detail["discarded_notes"]] == [gone["id"]]
    assert client.get(f"/api/students/{sid}/notes", headers=me).json() == []
    fresh = client.post(f"/api/cases/{detail['id']}/notes", json=NEW_NOTE, headers=me).json()
    assert fresh["pre_intake"] is False
    assert client.post(f"/api/students/{sid}/notes", json=QUICK, headers=me).status_code == 409


def test_quick_record_after_closure_attaches_only_to_the_new_case(client, login_as):
    me = login_as("test@school.kr")
    sid = student_id_of(client, me, "3-3-21")
    old_case = case_id_of(client, me, "3-3-21")
    note = client.post(f"/api/students/{sid}/notes", json=QUICK, headers=me)
    assert note.status_code == 201

    new_case = client.post(f"/api/students/{sid}/cases", json={}, headers=me).json()

    assert [n["id"] for n in new_case["notes"]] == [note.json()["id"]]
    assert client.get(f"/api/cases/{old_case}", headers=me).json()["notes"] == []


def test_quick_record_is_checked_edited_discarded_and_restored_like_a_note(client, login_as):
    me = login_as("test@school.kr")
    sid = student_id_of(client, me, "2-3-11")
    assert client.post(f"/api/students/{sid}/notes", json={**QUICK, "neis_type": "학업"}, headers=me).status_code == 422
    note = client.post(f"/api/students/{sid}/notes", json=QUICK, headers=me).json()

    edited = client.patch(
        f"/api/notes/{note['id']}",
        json={
            "content": "보호자 통화로 고침",
            "kind": "guardian",
            "neis_type": "학생관련상담",
            "held_at": "2026-09-02T17:00:00",
        },
        headers=me,
    )
    assert edited.status_code == 200
    assert edited.json()["kind"] == "guardian"
    assert edited.json()["pre_intake"] is True
    assert edited.json()["held_at"] == "2026-09-02T17:00:00"
    assert client.delete(f"/api/notes/{note['id']}", headers=me).status_code == 204
    assert client.get(f"/api/students/{sid}/notes", headers=me).json() == []
    assert client.post(f"/api/notes/{note['id']}/restore", headers=me).status_code == 200
    assert [n["id"] for n in client.get(f"/api/students/{sid}/notes", headers=me).json()] == [note["id"]]
    assert (
        client.patch(f"/api/notes/{note['id']}", json={"content": "x"}, headers=login_as("other@school.kr")).status_code
        == 404
    )


def test_listing_quick_records_leaves_an_access_row(client, login_as, db):
    from app.models import AuditLog

    me = login_as("test@school.kr")
    sid = student_id_of(client, me, "2-3-11")

    client.get(f"/api/students/{sid}/notes", headers=me)

    assert db.query(AuditLog).filter_by(action="list_notes", target_type="student", target_id=sid).count() == 1
