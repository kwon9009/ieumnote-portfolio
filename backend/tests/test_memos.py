from datetime import datetime, timedelta

from app.core.clock import now_kst
from app.models import Counselor, Memo


def memos_on_dashboard(client, headers):
    return client.get("/api/dashboard", headers=headers).json()["memos"]


def test_memo_requires_login(client):
    assert client.post("/api/memos", json={"content": "할 일"}).status_code == 401


def test_create_memo_strips_and_shows_on_dashboard(client, login_as):
    me = login_as("test@school.kr")

    response = client.post("/api/memos", json={"content": "  상담실 검사지 재고 확인  "}, headers=me)

    assert response.status_code == 201
    assert (response.json()["content"], response.json()["done_at"]) == ("상담실 검사지 재고 확인", None)
    assert [memo["content"] for memo in memos_on_dashboard(client, me)] == ["상담실 검사지 재고 확인"]


def test_blank_or_too_long_memo_is_422(client, login_as):
    me = login_as("test@school.kr")

    blank = client.post("/api/memos", json={"content": "   "}, headers=me)
    too_long = client.post("/api/memos", json={"content": "가" * 501}, headers=me)

    assert (blank.status_code, too_long.status_code) == (422, 422)
    assert memos_on_dashboard(client, me) == []


def test_done_toggles_and_content_can_be_edited(client, login_as):
    me = login_as("test@school.kr")
    memo_id = client.post("/api/memos", json={"content": "보호자 연락"}, headers=me).json()["id"]

    done = client.patch(f"/api/memos/{memo_id}", json={"done": True}, headers=me).json()
    assert abs(datetime.fromisoformat(done["done_at"]) - now_kst()) < timedelta(minutes=1)

    edited = client.patch(f"/api/memos/{memo_id}", json={"content": "보호자 연락 — 수요일"}, headers=me).json()
    assert (edited["content"], edited["done_at"]) == ("보호자 연락 — 수요일", done["done_at"])

    undone = client.patch(f"/api/memos/{memo_id}", json={"done": False}, headers=me).json()
    assert undone["done_at"] is None


def test_delete_memo(client, login_as):
    me = login_as("test@school.kr")
    memo_id = client.post("/api/memos", json={"content": "지울 메모"}, headers=me).json()["id"]

    assert client.delete(f"/api/memos/{memo_id}", headers=me).status_code == 204
    assert memos_on_dashboard(client, me) == []
    assert client.delete(f"/api/memos/{memo_id}", headers=me).status_code == 404


def test_others_memo_is_404_and_untouched(client, login_as, db):
    other_id = db.query(Counselor).filter(Counselor.email == "other@school.kr").one().id
    theirs = Memo(counselor_id=other_id, content="남의 메모")
    db.add(theirs)
    db.commit()
    me = login_as("test@school.kr")

    patched = client.patch(f"/api/memos/{theirs.id}", json={"done": True}, headers=me)
    deleted = client.delete(f"/api/memos/{theirs.id}", headers=me)
    missing = client.patch("/api/memos/9999", json={"done": True}, headers=me)

    assert [r.status_code for r in (patched, deleted, missing)] == [404, 404, 404]
    assert patched.json() == missing.json() == {"detail": "메모를 찾을 수 없습니다."}
    db.expire_all()
    assert (db.get(Memo, theirs.id).done_at, memos_on_dashboard(client, me)) == (None, [])
