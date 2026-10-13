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
    """내 상담사 학생(중2-A-07)의 케이스에 새 상담일지를 쓴다. 작성자는 토큰에서 정해진다."""
    me = login_as("test@school.kr")
    case_id = case_id_of(client, me, "중2-A-07")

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
    others_case_id = case_id_of(client, login_as("other@school.kr"), "중1-A-02")

    response = client.post(f"/api/cases/{others_case_id}/notes", json=NEW_NOTE, headers=login_as("test@school.kr"))

    assert response.status_code == 404
    others_notes = client.get(f"/api/cases/{others_case_id}", headers=login_as("other@school.kr")).json()["notes"]
    assert others_notes == []  # 남의 케이스엔 아무것도 생기지 않았다


def test_empty_content_is_422(client, login_as):
    """빈 상담일지를 쓰면 422 Unprocessable Entity. 빈 일지는 받지 않는다 (스키마의 min_length=1)."""
    me = login_as("test@school.kr")
    case_id = case_id_of(client, me, "중2-A-07")

    response = client.post(f"/api/cases/{case_id}/notes", json={"held_at": "2026-09-01T14:00:00", "content": ""}, headers=me)

    assert response.status_code == 422  # 빈 일지는 받지 않는다 (스키마의 min_length=1)
