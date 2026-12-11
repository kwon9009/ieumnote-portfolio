# test_notes_discard.py : 상담일지 지우기 = 폐기 대기 (P5-5, 결정 4) — 목록에서 빠지고 '지운 일지'에 남으며 되살릴 수 있다. 진짜 지우는 주소는 없다
from datetime import datetime

from app.models import AuditLog, SessionNote
from app.routers import notes as notes_router

NEW_NOTE = {"held_at": "2026-09-01T14:00:00", "content": "개학 첫 주 체크인.", "next_plan": None}


def case_id_of(client, headers, code):
    rows = client.get("/api/students", headers=headers).json()
    return next(row["latest_case"]["id"] for row in rows if row["display_code"] == code)


def detail(client, headers, case_id):
    return client.get(f"/api/cases/{case_id}", headers=headers).json()


def row_of(client, headers, code):
    return next(row for row in client.get("/api/students", headers=headers).json() if row["display_code"] == code)


def test_delete_moves_the_note_to_discarded_and_restore_brings_it_back(client, login_as, db):
    """지우면 목록에서 빠지고 '지운 일지'에 남는다(줄은 그대로). 지운 일지는 고치기 · 다시 지우기 409. 되살리면 원래 자리로 돌아오고, 살아 있는 일지는 되살릴 것이 없다(409). 접속기록 두 줄."""
    me = login_as("test@school.kr")
    case_id = case_id_of(client, me, "2-1-07")
    before = detail(client, me, case_id)
    target = before["notes"][1]  # 가운데 것(6월 30일) — 되살렸을 때 자리가 맞는지 보려고
    assert before["discarded_notes"] == [] and all(note["discarded_at"] is None for note in before["notes"])

    assert client.delete(f"/api/notes/{target['id']}", headers=me).status_code == 204

    after = detail(client, me, case_id)
    assert [n["id"] for n in after["notes"]] == [n["id"] for n in before["notes"] if n["id"] != target["id"]]
    discarded, = after["discarded_notes"]
    assert (discarded["id"], discarded["content"], discarded["kind"]) == (target["id"], target["content"], target["kind"]) and discarded["discarded_at"] is not None
    assert db.query(SessionNote).filter_by(id=target["id"]).one().discarded_at is not None  # 줄은 그대로 있다
    assert client.patch(f"/api/notes/{target['id']}", json={"content": "고침"}, headers=me).status_code == 409
    assert client.delete(f"/api/notes/{target['id']}", headers=me).status_code == 409
    assert client.delete(f"/api/notes/{target['id']}", headers=me).json()["detail"] == "삭제한 일지입니다. 복원한 뒤 수정할 수 있습니다."

    restored = client.post(f"/api/notes/{target['id']}/restore", headers=me)

    assert restored.status_code == 200 and restored.json()["discarded_at"] is None and restored.json()["content"] == target["content"]
    back = detail(client, me, case_id)
    assert [n["id"] for n in back["notes"]] == [n["id"] for n in before["notes"]] and back["discarded_notes"] == []  # 원래 자리(상담 일시 순)
    assert client.post(f"/api/notes/{target['id']}/restore", headers=me).status_code == 409
    patched = client.patch(f"/api/notes/{target['id']}", json={"content": "고침", "discarded_at": "2026-01-01T00:00:00"}, headers=me)  # 고치기로는 지울 수 없다 — 모르는 칸은 무시
    assert patched.status_code == 200 and patched.json()["discarded_at"] is None
    assert [(row.action, row.target_type, row.target_id) for row in
            db.query(AuditLog).filter(AuditLog.action.in_(["discard_note", "restore_note"])).order_by(AuditLog.id)] == [("discard_note", "note", target["id"]), ("restore_note", "note", target["id"])]


def test_discarded_notes_do_not_count_for_last_session(client, login_as):
    """홈 표의 '최근 상담'은 살아 있는 학생 회기만 — 가장 최근 일지를 지우면 그 앞 일지 날짜가 되고, 되살리면 돌아온다."""
    me = login_as("test@school.kr")
    newest = detail(client, me, case_id_of(client, me, "2-1-07"))["notes"][0]  # 8월 12일
    assert row_of(client, me, "2-1-07")["last_note_at"].startswith("2026-08-12")

    client.delete(f"/api/notes/{newest['id']}", headers=me)
    assert row_of(client, me, "2-1-07")["last_note_at"].startswith("2026-06-30")

    client.post(f"/api/notes/{newest['id']}/restore", headers=me)
    assert row_of(client, me, "2-1-07")["last_note_at"].startswith("2026-08-12")


def test_restore_is_blocked_for_others_and_closed_cases(client, login_as):
    """남의 일지는 되살리기도 404. 종결한 케이스는 409 — 그래도 지운 일지는 케이스 상세에 보인다."""
    other = login_as("other@school.kr")
    others_case = case_id_of(client, other, "1-1-02")
    note = client.post(f"/api/cases/{others_case}/notes", json=NEW_NOTE, headers=other).json()
    live = client.post(f"/api/cases/{others_case}/notes", json={**NEW_NOTE, "held_at": "2026-09-08T14:00:00"}, headers=other).json()
    assert client.delete(f"/api/notes/{note['id']}", headers=other).status_code == 204

    assert client.post(f"/api/notes/{note['id']}/restore", headers=login_as("test@school.kr")).status_code == 404
    assert client.patch(f"/api/cases/{others_case}", json={"status": "closed"}, headers=other).status_code == 200
    closed = client.post(f"/api/notes/{note['id']}/restore", headers=other)
    assert closed.status_code == 409 and closed.json()["detail"].startswith("종결한 상담입니다")
    assert client.post(f"/api/notes/{live['id']}/restore", headers=other).json()["detail"].startswith("종결한 상담입니다")  # 종결이 먼저 — '지운 일지가 아닙니다'보다
    assert [n["id"] for n in detail(client, other, others_case)["discarded_notes"]] == [note["id"]]


def test_discarded_notes_are_listed_newest_discard_first_even_within_a_second(client, login_as, monkeypatch):
    """지운 순서의 역순 — 지운 시각이 같은 초면 번호가 큰 것이 위(순서가 흔들리지 않게)."""
    me = login_as("test@school.kr")
    case_id = case_id_of(client, me, "2-1-07")
    first, second, third = [n["id"] for n in detail(client, me, case_id)["notes"]]  # 8월 12일(id 2) · 6월 30일(id 3) · 5월 12일(id 1)
    monkeypatch.setattr(notes_router, "now_kst", lambda: datetime(2026, 10, 27, 9, 0, 0))
    client.delete(f"/api/notes/{third}", headers=me)
    client.delete(f"/api/notes/{first}", headers=me)  # 같은 초
    monkeypatch.setattr(notes_router, "now_kst", lambda: datetime(2026, 10, 27, 9, 0, 1))
    client.delete(f"/api/notes/{second}", headers=me)  # 1초 뒤

    listed = [n["id"] for n in detail(client, me, case_id)["discarded_notes"]]

    assert listed == [second] + sorted([third, first], reverse=True)
