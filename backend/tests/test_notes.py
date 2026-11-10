import sqlite3

import pytest


def case_id_of(client, headers, code):
    """그 상담사의 학생 목록에서, 학생 코드로 가장 최근 케이스 번호를 찾는다."""
    rows = client.get("/api/students", headers=headers).json()
    return next(row["latest_case"]["id"] for row in rows if row["display_code"] == code)


# 새로 쓸 일지 — 기존 일지(가장 늦은 게 8월 12일)보다 늦은 날짜라 맨 위에 보여야 한다
NEW_NOTE = {
    "held_at": "2026-09-01T14:00:00",
    "content": "개학 첫 주 체크인. 수면은 조금 나아졌다고 한다.",
    "next_plan": "2주 뒤 재검사",
}


# ── 쓰기 (1-4 ②) ──────────────────────────────────────────
def test_create_note(client, login_as):     # login_as: 테스트용 로그인 토큰을 만들어 주는 fixture
    """내 상담사 학생(2-1-07)의 케이스에 새 상담일지를 쓴다. 작성자는 토큰에서 정해진다."""
    me = login_as("test@school.kr")
    case_id = case_id_of(client, me, "2-1-07")

    response = client.post(f"/api/cases/{case_id}/notes", json=NEW_NOTE, headers=me)

    assert response.status_code == 201  # 200이 아니라 201 — "새로 만들었다"
    created = response.json()
    assert created["content"] == NEW_NOTE["content"]
    notes = client.get(f"/api/cases/{case_id}", headers=me).json()["notes"]
    assert notes[0]["id"] == created["id"]  # 케이스 상세에서 맨 위(최신)에 보인다


def test_create_note_requires_login(client):
    """로그인하지 않고 새 상담일지를 쓰면 401 Unauthorized."""
    response = client.post("/api/cases/1/notes", json=NEW_NOTE)

    assert response.status_code == 401


def test_cannot_write_in_others_case(client, login_as):
    """다른 상담사 학생의 케이스에 새 상담일지를 쓰면 404 Not Found. 남의 케이스엔 아무것도 생기지 않는다."""
    others_case_id = case_id_of(client, login_as("other@school.kr"), "1-1-02")

    response = client.post(f"/api/cases/{others_case_id}/notes", json=NEW_NOTE, headers=login_as("test@school.kr"))

    assert response.status_code == 404
    others_notes = client.get(f"/api/cases/{others_case_id}", headers=login_as("other@school.kr")).json()["notes"]
    assert others_notes == []  # 남의 케이스엔 아무것도 생기지 않았다


def test_empty_content_is_422(client, login_as):
    """빈 상담일지를 쓰면 422 Unprocessable Entity. 빈 일지는 받지 않는다 (스키마의 min_length=1)."""
    me = login_as("test@school.kr")
    case_id = case_id_of(client, me, "2-1-07")

    response = client.post(f"/api/cases/{case_id}/notes", json={"held_at": "2026-09-01T14:00:00", "content": ""}, headers=me)

    assert response.status_code == 422  # 빈 일지는 받지 않는다 (스키마의 min_length=1)



def test_time_with_timezone_is_422(client, login_as):
    """시각 끝에 Z(UTC) 같은 시간대 표시가 붙으면 422. 시각은 한국 시간으로, 시간대 표시 없이 받는다."""
    me = login_as("test@school.kr")
    case_id = case_id_of(client, me, "2-1-07")

    response = client.post(f"/api/cases/{case_id}/notes", json={"held_at": "2026-09-01T05:00:00Z", "content": "시간대가 붙은 시각"}, headers=me)

    assert response.status_code == 422


# ── 고치기·지우기 (1-4 ③) ─────────────────────────────────
def notes_of(client, headers, code):
    """그 학생의 가장 최근 케이스에 달린 일지 목록(최신순)."""
    case_id = case_id_of(client, headers, code)
    return client.get(f"/api/cases/{case_id}", headers=headers).json()["notes"]


def test_update_only_sent_fields(client, login_as):
    """보낸 칸(content)만 바뀌고, 안 보낸 칸(held_at)은 그대로다."""
    me = login_as("test@school.kr")
    note = notes_of(client, me, "2-1-07")[0]

    response = client.patch(f"/api/notes/{note['id']}", json={"content": "내용만 고침"}, headers=me)

    assert response.status_code == 200
    updated = response.json()
    assert updated["content"] == "내용만 고침"
    assert updated["held_at"] == note["held_at"]  # 보내지 않은 칸은 그대로


def test_delete_note(client, login_as):
    """일지를 지우면 204, 케이스 상세에서도 사라진다."""
    me = login_as("test@school.kr")
    note = notes_of(client, me, "2-1-07")[0]

    response = client.delete(f"/api/notes/{note['id']}", headers=me)

    assert response.status_code == 204  # 돌려줄 내용이 없다
    remaining_ids = [n["id"] for n in notes_of(client, me, "2-1-07")]
    assert note["id"] not in remaining_ids


def test_cannot_edit_others_note(client, login_as):
    """다른 상담사 학생의 일지를 고치려 하면 404. 그 일지는 그대로다."""
    other = login_as("other@school.kr")
    others_case_id = case_id_of(client, other, "1-1-02")
    others_note = client.post(f"/api/cases/{others_case_id}/notes", json=NEW_NOTE, headers=other).json()  # 다른 상담사가 쓴 일지

    response = client.patch(f"/api/notes/{others_note['id']}", json={"content": "몰래 고침"}, headers=login_as("test@school.kr"))

    assert response.status_code == 404
    assert notes_of(client, other, "1-1-02")[0]["content"] == NEW_NOTE["content"]  # 내용이 그대로다


def test_cannot_delete_others_note(client, login_as):
    """다른 상담사 학생의 일지를 지우려 하면 404. 그 일지는 남아 있다."""
    other = login_as("other@school.kr")
    others_case_id = case_id_of(client, other, "1-1-02")
    others_note = client.post(f"/api/cases/{others_case_id}/notes", json=NEW_NOTE, headers=other).json()

    response = client.delete(f"/api/notes/{others_note['id']}", headers=login_as("test@school.kr"))

    assert response.status_code == 404
    assert len(notes_of(client, other, "1-1-02")) == 1  # 지워지지 않고 남아 있다


# ── 2026-10-22 재검토: 공백만 있는 글 ──────────────────────────
def test_whitespace_only_content_is_422(client, login_as):
    """공백만 친 일지("   ")는 빈 일지와 같이 422 — 앞뒤 공백을 지운 뒤 한 글자 이상이어야 한다. 고칠 때도 같다."""
    me = login_as("test@school.kr")
    case_id = case_id_of(client, me, "2-1-07")

    created = client.post(f"/api/cases/{case_id}/notes", json={"held_at": "2026-09-01T14:00:00", "content": "   \n "}, headers=me)
    before = notes_of(client, me, "2-1-07")
    updated = client.patch(f"/api/notes/{before[0]['id']}", json={"content": " \t "}, headers=me)

    assert (created.status_code, updated.status_code) == (422, 422)
    assert notes_of(client, me, "2-1-07") == before  # 아무것도 바뀌지 않았다


def test_content_is_stored_without_surrounding_whitespace(client, login_as):
    """앞뒤 공백 · 줄바꿈은 지우고 저장한다 — 복사해 붙인 글 끝의 빈 줄이 남지 않게."""
    me = login_as("test@school.kr")
    case_id = case_id_of(client, me, "2-1-07")

    response = client.post(f"/api/cases/{case_id}/notes", json={"held_at": "2026-09-01T14:00:00", "content": "  라포 형성  \n"}, headers=me)

    assert (response.status_code, response.json()["content"]) == (201, "라포 형성")


# ── 종결한 케이스 (4-5) ─────────────────────────────────────
def test_notes_are_blocked_on_closed_case(client, login_as):
    """종결한 케이스에는 일지를 쓸 수도, 있던 일지를 고치거나 지울 수도 없다(409) — 화면만이 아니라 서버가 막는다."""
    me = login_as("test@school.kr")
    closed_case_id = case_id_of(client, me, "3-3-21")  # 종결한 케이스
    refused = client.post(f"/api/cases/{closed_case_id}/notes", json=NEW_NOTE, headers=me)
    assert (refused.status_code, refused.json()["detail"]) == (409, "종결한 상담입니다. 새 상담일지를 쓰면 새 상담이 시작됩니다.")

    open_case_id = case_id_of(client, me, "2-1-07")  # 일지 3건이 있는 진행 중 케이스를 종결한 뒤
    note_id = client.get(f"/api/cases/{open_case_id}", headers=me).json()["notes"][0]["id"]
    assert client.patch(f"/api/cases/{open_case_id}", json={"status": "closed"}, headers=me).status_code == 200
    assert client.patch(f"/api/notes/{note_id}", json={"content": "고침"}, headers=me).status_code == 409
    assert client.delete(f"/api/notes/{note_id}", headers=me).status_code == 409
    assert len(client.get(f"/api/cases/{open_case_id}", headers=me).json()["notes"]) == 3  # 그대로


# ── 구분: 학생 회기 · 보호자 상담 (4-10, 결정 18) ─────────────
def test_guardian_note_is_saved_with_its_kind_and_not_counted_as_a_session(client, login_as):
    """보호자 상담 일지는 kind=guardian — 같은 케이스의 일지 목록에 들어가지만 '최근 상담'(학생 회기)에는 세지 않는다. 비우면 학생 회기."""
    me = login_as("test@school.kr")
    case_id = case_id_of(client, me, "2-1-07")

    guardian = client.post(f"/api/cases/{case_id}/notes", json={**NEW_NOTE, "kind": "guardian", "content": "어머니와 통화 — 수면 패턴 공유"}, headers=me)
    plain = client.post(f"/api/cases/{case_id}/notes", json={**NEW_NOTE, "held_at": "2026-08-20T10:00:00"}, headers=me)

    assert (guardian.status_code, guardian.json()["kind"]) == (201, "guardian")
    assert (plain.status_code, plain.json()["kind"]) == (201, "student")
    notes = client.get(f"/api/cases/{case_id}", headers=me).json()["notes"]
    assert [(note["kind"], note["held_at"][:10]) for note in notes[:2]] == [("guardian", "2026-09-01"), ("student", "2026-08-20")]
    row = next(r for r in client.get("/api/students", headers=me).json() if r["display_code"] == "2-1-07")
    assert row["last_note_at"] == "2026-08-20T10:00:00"  # 9월 1일 보호자 통화는 최근 상담이 아니다


def test_note_kind_can_be_changed_and_bad_values_are_rejected(client, login_as):
    me = login_as("test@school.kr")
    case_id = case_id_of(client, me, "2-1-07")
    note_id = client.post(f"/api/cases/{case_id}/notes", json=NEW_NOTE, headers=me).json()["id"]

    changed = client.patch(f"/api/notes/{note_id}", json={"kind": "guardian"}, headers=me)

    assert (changed.status_code, changed.json()["kind"], changed.json()["content"]) == (200, "guardian", NEW_NOTE["content"])  # 다른 칸은 그대로
    assert client.post(f"/api/cases/{case_id}/notes", json={**NEW_NOTE, "kind": "friend"}, headers=me).status_code == 422   # 담임/교사(teacher)는 F9-a부터 된다


# ── 나이스 묶음 (F9-a, 결정 37 · 38) ──────────────────────────
def raw(path, sql, *params):
    with sqlite3.connect(path) as con:
        return con.execute(sql, params).fetchall()


def test_note_defaults_fill_the_neis_fields_and_the_seat_of_the_day(client, login_as, tmp_path):
    """나이스 칸을 안 보내면: 방법 대면 · 시간 · 상담구분 · 한 줄은 비어 있다(저장을 막지 않는다). 그날의 자리는 학생 자리에서 채우고,
    학생이 반을 옮겨도 일지의 자리는 그대로(진급해도 지난 대장 · 나이스 줄이 바뀌지 않게)"""
    me = login_as("test@school.kr")
    case_id = case_id_of(client, me, "2-1-07")
    created = client.post(f"/api/cases/{case_id}/notes", json=NEW_NOTE, headers=me).json()
    assert (created["method"], created["minutes"], created["neis_type"], created["neis_line"]) == ("in_person", None, None, None)
    student_id = next(r for r in client.get("/api/students", headers=me).json() if r["display_code"] == "2-1-07")["id"]
    assert raw(tmp_path / "test.db", "SELECT school_year, grade, class_no FROM session_notes WHERE id = ?", created["id"]) == [(raw(tmp_path / "test.db", "SELECT school_year FROM students WHERE id = ?", student_id)[0][0], 2, 1)]
    assert client.patch(f"/api/students/{student_id}", json={"class_no": 4}, headers=me).status_code == 200
    assert raw(tmp_path / "test.db", "SELECT grade, class_no FROM session_notes WHERE id = ?", created["id"]) == [(2, 1)]   # 그날의 자리 그대로
    late = client.post(f"/api/cases/{case_id}/notes", json={**NEW_NOTE, "held_at": "2026-02-20T14:00:00"}, headers=me).json()   # 2월 = 지난 학년도(2025)
    assert raw(tmp_path / "test.db", "SELECT school_year, grade, class_no FROM session_notes WHERE id = ?", late["id"]) == [(2025, None, None)]   # 학년도는 일시에서, 학년 · 반은 모른다
    assert client.patch(f"/api/notes/{late['id']}", json={"held_at": "2026-09-03T14:00:00"}, headers=me).status_code == 200   # 일시를 올해로 옮기면 자리도 다시
    assert raw(tmp_path / "test.db", "SELECT school_year, grade, class_no FROM session_notes WHERE id = ?", late["id"]) == [(2026, 2, 4)]
    blank = client.post(f"/api/cases/{case_id}/notes", json={**NEW_NOTE, "held_at": "2026-09-02T14:00:00", "neis_line": "   "}, headers=me).json()
    assert blank["neis_line"] is None   # 공백만 적은 한 줄은 비움 — 자유 글 칸은 NULL 그대로(내보낼 때 자동 문장)
    empty_type = client.post(f"/api/cases/{case_id}/notes", json={**NEW_NOTE, "held_at": "2026-09-04T14:00:00", "neis_type": ""}, headers=me)
    assert empty_type.status_code == 201 and empty_type.json()["neis_type"] is None   # 만들기의 ""도 비움(고치기와 같은 뜻)
    assert raw(tmp_path / "test.db", "SELECT neis_line FROM session_notes WHERE id = ?", blank["id"]) == [(None,)]


def test_neis_fields_round_trip_and_are_stored_encrypted(client, login_as, tmp_path):
    """보호자 · 전화 · 20분 · 상담구분 '학생관련상담' · 한 줄 — 그대로 돌아오고, 상담구분 · 한 줄은 DB에 암호문(결정 32), 방법 · 시간은 평문 칸"""
    me = login_as("test@school.kr")
    case_id = case_id_of(client, me, "2-1-07")
    body = {**NEW_NOTE, "kind": "guardian", "method": "phone", "minutes": 20, "neis_type": "학생관련상담", "neis_line": " 보호자와 통화 — 수면 패턴 공유 "}
    created = client.post(f"/api/cases/{case_id}/notes", json=body, headers=me)
    assert created.status_code == 201, created.text
    note = created.json()
    assert (note["kind"], note["method"], note["minutes"], note["neis_type"], note["neis_line"]) == ("guardian", "phone", 20, "학생관련상담", "보호자와 통화 — 수면 패턴 공유")
    [(stored_type, stored_line, method, minutes)] = raw(tmp_path / "test.db", "SELECT neis_type, neis_line, method, minutes FROM session_notes WHERE id = ?", note["id"])
    assert stored_type.startswith("enc:v1:") and stored_line.startswith("enc:v1:") and (method, minutes) == ("phone", 20)
    shown = next(n for n in client.get(f"/api/cases/{case_id}", headers=me).json()["notes"] if n["id"] == note["id"])
    assert shown["neis_type"] == "학생관련상담" and shown["neis_line"] == "보호자와 통화 — 수면 패턴 공유"


def test_neis_type_must_belong_to_the_who(client, login_as):
    """상담구분은 '누구와'의 나이스 목록에서만 — 보호자 목록의 값을 학생 일지에, 아무 값이나 '기타'에 쓰면 422(어느 목록인지 말한다). 담임/교사는 교원 자문 목록"""
    me = login_as("test@school.kr")
    case_id = case_id_of(client, me, "2-1-07")
    wrong = client.post(f"/api/cases/{case_id}/notes", json={**NEW_NOTE, "neis_type": "학생관련상담"}, headers=me)
    assert wrong.status_code == 422 and "'학생 본인' 일지의 나이스 상담구분 목록에 없습니다" in wrong.json()["detail"]
    other = client.post(f"/api/cases/{case_id}/notes", json={**NEW_NOTE, "kind": "other", "neis_type": "기타"}, headers=me)
    assert other.status_code == 422 and "'기타' 일지에는 나이스 상담구분을 두지 않습니다" in other.json()["detail"]
    teacher = client.post(f"/api/cases/{case_id}/notes", json={**NEW_NOTE, "kind": "teacher", "neis_type": "정서발달", "content": "담임과 상의"}, headers=me)
    assert (teacher.status_code, teacher.json()["neis_type"]) == (201, "정서발달")
    row = next(r for r in client.get("/api/students", headers=me).json() if r["display_code"] == "2-1-07")
    assert row["last_note_at"] != NEW_NOTE["held_at"]   # 담임 상의는 '최근 상담'(학생 회기)이 아니다


def test_update_checks_the_pair_and_clears_with_empty_strings(client, login_as):
    """고치기: '누구와'만 바꾸면 남은 상담구분이 새 목록에 없어 422(아무것도 안 바뀜) · 짝으로 보내면 200 · ""는 비우기 · 시간 0 · 한 줄 201자는 422"""
    me = login_as("test@school.kr")
    case_id = case_id_of(client, me, "2-1-07")
    note_id = client.post(f"/api/cases/{case_id}/notes", json={**NEW_NOTE, "neis_type": "대인관계", "minutes": 45}, headers=me).json()["id"]
    refused = client.patch(f"/api/notes/{note_id}", json={"kind": "guardian"}, headers=me)
    assert refused.status_code == 422 and "'보호자' 일지의 나이스 상담구분 목록에 없습니다" in refused.json()["detail"]
    unchanged = next(n for n in client.get(f"/api/cases/{case_id}", headers=me).json()["notes"] if n["id"] == note_id)
    assert (unchanged["kind"], unchanged["neis_type"]) == ("student", "대인관계")
    changed = client.patch(f"/api/notes/{note_id}", json={"kind": "guardian", "neis_type": "학습", "method": "phone"}, headers=me).json()
    assert (changed["kind"], changed["neis_type"], changed["method"], changed["minutes"]) == ("guardian", "학습", "phone", 45)
    cleared = client.patch(f"/api/notes/{note_id}", json={"neis_type": "", "neis_line": ""}, headers=me).json()
    assert cleared["neis_type"] is None and cleared["neis_line"] is None
    assert client.patch(f"/api/notes/{note_id}", json={"minutes": 0}, headers=me).status_code == 422
    assert client.patch(f"/api/notes/{note_id}", json={"neis_line": "가" * 201}, headers=me).status_code == 422
    assert client.patch(f"/api/notes/{note_id}", json={"method": "letter"}, headers=me).status_code == 422


def test_old_type_outside_a_changed_list_does_not_block_editing(client, login_as, monkeypatch):
    """해가 바뀌어 목록에서 빠진 상담구분이 든 일지: 상담구분을 그대로 둔 채 내용만 고치면 200(옛 값은 내보내기의 '채울 줄'이 본다), 바꾸면 그때 목록을 본다"""
    from app.services import neis
    me = login_as("test@school.kr")
    case_id = case_id_of(client, me, "2-1-07")
    note_id = client.post(f"/api/cases/{case_id}/notes", json={**NEW_NOTE, "neis_type": "학업"}, headers=me).json()["id"]
    monkeypatch.setattr(neis, "types_for", lambda kind: ["진로"] if kind == "student" else [])   # 다음 해의 목록엔 '학업'이 없다고 치고
    kept = client.patch(f"/api/notes/{note_id}", json={"content": "고친 내용", "neis_type": "학업"}, headers=me)   # 화면은 늘 상담구분을 함께 보낸다
    assert (kept.status_code, kept.json()["neis_type"], kept.json()["content"]) == (200, "학업", "고친 내용")
    assert client.patch(f"/api/notes/{note_id}", json={"neis_type": "성격"}, headers=me).status_code == 422
    assert client.patch(f"/api/notes/{note_id}", json={"neis_type": "진로"}, headers=me).status_code == 200


def test_every_listed_type_fits_the_encrypted_block(tmp_path, monkeypatch):
    """목록의 상담구분은 모두 암호 칸의 채움 크기(64바이트)에 든다 — 넘는 값을 더하면 그 값을 고른 저장이 깨지므로 파일을 읽을 때 멈춘다"""
    import json
    from app.core import crypto
    from app.services import neis
    for kind in neis.neis_types()["kinds"].values():
        for value in kind["types"]:
            crypto.pack(value, neis.NEIS_TYPE_BLOCK)
    too_long = tmp_path / "neis_types.json"
    too_long.write_text(json.dumps({"methods": {}, "kinds": {"student": {"types": ["가" * 22]}}}, ensure_ascii=False), encoding="utf-8")
    monkeypatch.setattr(neis, "NEIS_FILE", too_long)
    neis.neis_types.cache_clear()
    try:
        with pytest.raises(RuntimeError, match="너무 깁니다"):
            neis.neis_types()
    finally:
        neis.neis_types.cache_clear()


def test_neis_types_come_from_the_data_file(client, login_as):
    """GET /api/notes/neis-types: 로그인한 상담사에게 data/neis_types.json 그대로(학생 14 · 보호자 4 · 담임/교사 6 · 기타 0, 방법 셋) — 설명 칸은 빼고"""
    assert client.get("/api/notes/neis-types").status_code == 401
    types = client.get("/api/notes/neis-types", headers=login_as("test@school.kr")).json()
    kinds = types["kinds"]
    assert [len(kinds[k]["types"]) for k in ("student", "guardian", "teacher", "other")] == [14, 4, 6, 0]
    assert "자해 및 자살" in kinds["student"]["types"] and kinds["teacher"]["group"] == "교원 자문" and kinds["other"]["group"] is None
    assert set(types["methods"]) == {"in_person", "phone", "online"} and not any(key.startswith("_") for key in types)


def test_neis_tree_matches_the_note_lists():
    """data/neis_types.json: 일지의 묶음(kinds)은 분류 트리(tree)의 같은 묶음과 값이 같아야 한다 — 둘을 따로 고치면 일지와 일정 · 내보내기가 어긋난다 (F9-a2-①a, 결정 55)"""
    from app.services.neis import neis_types, schedule_groups_for, types_in_group
    data = neis_types()
    for kind in data["kinds"].values():
        if kind["group"] is not None:
            assert data["tree"][kind["category"]][kind["group"]] == kind["types"]
    assert schedule_groups_for("program") == ["프로그램 운영", "집단상담", "심리검사"] and types_in_group("심리검사") == ["개인 심리검사", "집단 심리검사", "기타"]
    assert "개인상담" not in schedule_groups_for("admin") and schedule_groups_for("student") == [] and schedule_groups_for("other") == []


# ── 케이스 없는 학생의 '기록 한 줄' (F9-a2-①b, 결정 38 · 53) ──────────────────
def student_id_of(client, headers, code):
    """전교생 명단(/students/roster)에서 학생 코드로 번호를 찾는다 — 케이스 없는 학생도, 담당 없는 학생도 명단엔 있다."""
    return next(row["id"] for row in client.get("/api/students/roster", headers=headers).json() if row["display_code"] == code)


def row_of(client, headers, student_id):
    return next(row for row in client.get("/api/students", headers=headers).json() if row["id"] == student_id)


# 담임이 와서 10분 상의한 기록 — 누구와 · 방법 · 걸린 시간 · 상담구분 · 메모 한 줄(content)
QUICK = {"held_at": "2026-09-02T10:10:00", "kind": "teacher", "method": "in_person", "minutes": 10, "neis_type": "정서발달",
         "content": "담임: 말수가 줄었다고 함 — 다음 주에 한 번 보기로"}


def test_quick_record_is_saved_without_a_case_and_listed_on_the_student(client, login_as, tmp_path):
    """케이스 없는 학생(2-3-11)에 기록 한 줄: 201, 케이스 번호 없이 학생 번호 · pre_intake로 저장되고 그 학생의 기록 목록에 보인다.
    학생 목록 줄의 '최근 상담'은 학생과 한 기록만 — 담임 상의는 올리지 않는다(4-10)."""
    me = login_as("test@school.kr")
    sid = student_id_of(client, me, "2-3-11")

    created = client.post(f"/api/students/{sid}/notes", json=QUICK, headers=me)

    assert created.status_code == 201
    body = created.json()
    assert body["pre_intake"] is True and body["kind"] == "teacher" and body["neis_type"] == "정서발달" and body["minutes"] == 10 and body["discarded_at"] is None
    assert [note["id"] for note in client.get(f"/api/students/{sid}/notes", headers=me).json()] == [body["id"]]
    assert raw(tmp_path / "test.db", "SELECT case_id, student_id, pre_intake, school_year FROM session_notes WHERE id = ?", body["id"]) == [(None, sid, 1, 2026)]
    assert row_of(client, me, sid)["last_note_at"] is None and row_of(client, me, sid)["latest_case"] is None   # 담임 상의는 '최근 상담'이 아니다
    client.post(f"/api/students/{sid}/notes", json={**QUICK, "kind": "student", "neis_type": "대인관계", "held_at": "2026-09-03T12:30:00"}, headers=me)
    assert row_of(client, me, sid)["last_note_at"] == "2026-09-03T12:30:00"   # 학생과 한 기록은 케이스가 없어도 '최근 상담'


def test_quick_record_refused_while_a_case_is_active(client, login_as):
    """진행 중 케이스가 있는 학생(2-1-07)엔 409 — 일지는 케이스 화면에 쓴다. 화면은 그 줄에 '기록'을 두지 않지만 서버도 막는다."""
    me = login_as("test@school.kr")
    sid = student_id_of(client, me, "2-1-07")

    response = client.post(f"/api/students/{sid}/notes", json=QUICK, headers=me)

    assert response.status_code == 409 and "상담 화면" in response.json()["detail"]


def test_quick_record_for_others_student_is_404_and_leaves_nothing(client, login_as):
    """남의 학생(1-1-02)엔 쓰기도 목록도 404 — 있다는 것도 알려 주지 않고, 그 학생의 케이스엔 아무것도 생기지 않는다."""
    me, other = login_as("test@school.kr"), login_as("other@school.kr")
    sid = student_id_of(client, other, "1-1-02")

    assert client.post(f"/api/students/{sid}/notes", json=QUICK, headers=me).status_code == 404
    assert client.get(f"/api/students/{sid}/notes", headers=me).status_code == 404
    assert client.get(f"/api/cases/{case_id_of(client, other, '1-1-02')}", headers=other).json()["notes"] == []


def test_quick_record_claims_an_unassigned_student(client, login_as, db):
    """명단에만 있는 학생(담당 없음)에 기록 한 줄을 적으면 적은 내가 담당이 된다(결정 17 — 접수 · 검사 · 일정과 같은 첫 행동). 그 뒤 다른 상담사에겐 404.
    (한 명 등록은 F18-g부터 등록한 상담사의 담당이라, 담당 없는 학생은 명단처럼 바로 넣는다 — 결정 93)"""
    from app.core.clock import current_school_year
    from app.models import Student
    me = login_as("test@school.kr")
    roster_only = Student(name="새학생", school_year=current_school_year(), grade=1, class_no=5, number=3, counselor_id=None)
    db.add(roster_only)
    db.commit()
    sid = roster_only.id
    assert client.get(f"/api/students/{sid}", headers=me).json()["is_mine"] is False

    assert client.post(f"/api/students/{sid}/notes", json=QUICK, headers=me).status_code == 201

    assert client.get(f"/api/students/{sid}", headers=me).json()["is_mine"] is True
    assert client.post(f"/api/students/{sid}/notes", json=QUICK, headers=login_as("other@school.kr")).status_code == 404


def test_quick_records_become_pre_intake_notes_of_the_new_case(client, login_as):
    """접수하면 케이스 없이 적어 둔 기록(지운 것까지)이 그 케이스에 붙는다 — pre_intake는 남고, 케이스에 새로 쓴 일지는 pre_intake가 아니다.
    붙은 뒤엔 학생의 기록 목록은 비고, 진행 중 케이스가 생겼으니 기록 한 줄은 409."""
    me = login_as("test@school.kr")
    sid = student_id_of(client, me, "2-3-11")
    live = client.post(f"/api/students/{sid}/notes", json=QUICK, headers=me).json()
    gone = client.post(f"/api/students/{sid}/notes", json={**QUICK, "content": "잘못 적음"}, headers=me).json()
    assert client.delete(f"/api/notes/{gone['id']}", headers=me).status_code == 204   # 케이스 없이도 지울 수 있다(폐기 대기)

    opened = client.post(f"/api/students/{sid}/cases", json={"summary": "담임 의뢰"}, headers=me)

    assert opened.status_code == 201
    detail = opened.json()
    assert [note["id"] for note in detail["notes"]] == [live["id"]] and detail["notes"][0]["pre_intake"] is True
    assert [note["id"] for note in detail["discarded_notes"]] == [gone["id"]]   # 지운 것도 따라온다 — 케이스의 '지운 일지'에서 되살릴 수 있다
    assert client.get(f"/api/students/{sid}/notes", headers=me).json() == []
    fresh = client.post(f"/api/cases/{detail['id']}/notes", json=NEW_NOTE, headers=me).json()
    assert fresh["pre_intake"] is False
    assert client.post(f"/api/students/{sid}/notes", json=QUICK, headers=me).status_code == 409


def test_quick_record_after_closure_attaches_only_to_the_new_case(client, login_as):
    """종결한 케이스만 있는 학생(3-3-21)도 기록 한 줄을 적을 수 있고, 다시 접수하면 새 케이스에만 붙는다 — 옛 케이스는 그대로."""
    me = login_as("test@school.kr")
    sid = student_id_of(client, me, "3-3-21")
    old_case = case_id_of(client, me, "3-3-21")
    note = client.post(f"/api/students/{sid}/notes", json=QUICK, headers=me)
    assert note.status_code == 201

    new_case = client.post(f"/api/students/{sid}/cases", json={}, headers=me).json()

    assert [n["id"] for n in new_case["notes"]] == [note.json()["id"]]
    assert client.get(f"/api/cases/{old_case}", headers=me).json()["notes"] == []


def test_quick_record_is_checked_edited_discarded_and_restored_like_a_note(client, login_as):
    """케이스 없는 기록도 일지와 같은 규칙: 상담구분은 '누구와'의 목록에 있어야 하고(422), 고치기 · 지우기 · 되살리기가 되며, 남의 상담사는 404."""
    me = login_as("test@school.kr")
    sid = student_id_of(client, me, "2-3-11")
    assert client.post(f"/api/students/{sid}/notes", json={**QUICK, "neis_type": "학업"}, headers=me).status_code == 422   # 담임/교사 목록에 없는 짝
    note = client.post(f"/api/students/{sid}/notes", json=QUICK, headers=me).json()

    edited = client.patch(f"/api/notes/{note['id']}", json={"content": "보호자 통화로 고침", "kind": "guardian", "neis_type": "학생관련상담", "held_at": "2026-09-02T17:00:00"}, headers=me)
    assert edited.status_code == 200 and edited.json()["kind"] == "guardian" and edited.json()["pre_intake"] is True and edited.json()["held_at"] == "2026-09-02T17:00:00"
    assert client.delete(f"/api/notes/{note['id']}", headers=me).status_code == 204
    assert client.get(f"/api/students/{sid}/notes", headers=me).json() == []
    assert client.post(f"/api/notes/{note['id']}/restore", headers=me).status_code == 200
    assert [n["id"] for n in client.get(f"/api/students/{sid}/notes", headers=me).json()] == [note["id"]]
    assert client.patch(f"/api/notes/{note['id']}", json={"content": "x"}, headers=login_as("other@school.kr")).status_code == 404


def test_listing_quick_records_leaves_an_access_row(client, login_as, db):
    """기록 목록은 내용이 실리므로 열람 기록 한 줄(list_notes · 학생)을 남긴다."""
    from app.models import AuditLog
    me = login_as("test@school.kr")
    sid = student_id_of(client, me, "2-3-11")

    client.get(f"/api/students/{sid}/notes", headers=me)

    assert db.query(AuditLog).filter_by(action="list_notes", target_type="student", target_id=sid).count() == 1
