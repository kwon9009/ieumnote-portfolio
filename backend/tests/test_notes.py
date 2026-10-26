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
    assert (refused.status_code, refused.json()["detail"]) == (409, "종결한 케이스입니다. 다시 온 학생은 새로 접수하세요.")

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
    assert client.post(f"/api/cases/{case_id}/notes", json={**NEW_NOTE, "kind": "teacher"}, headers=me).status_code == 422
