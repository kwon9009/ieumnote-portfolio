from datetime import timedelta

from sqlalchemy import text

from app.core.clock import now_kst
from app.models import AuditLog, DrawingImage, DrawingRecord, Student

ME = "test@school.kr"
OTHER = "other@school.kr"
SECRET = "SECRET-그림 뒤 이야기"
BODY = {
    "kind": "htp",
    "tested_on": "2026-11-02",
    "minutes": 25,
    "layout": "separate",
    "inquiry": {"house": "이 집에는 누가 사나요? 우리 가족이요. " + SECRET, "tree": "몇 살쯤 되었나요? 백 살이요."},
    "observation": "집을 먼저, 사람은 한참 망설이다 그림",
    "opinion": "다음 회기에 가족 이야기를 이어서 " + SECRET,
}
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 40
JPEG = b"\xff\xd8\xff\xe0" + b"\x00" * 40


def student_id_of(client, headers, code):
    rows = client.get("/api/students/roster", headers=headers).json()
    return next(row["id"] for row in rows if row["display_code"] == code)


def create(client, headers, student_id, **changes):
    response = client.post(f"/api/students/{student_id}/drawing-records", json={**BODY, **changes}, headers=headers)
    assert response.status_code == 201, response.text
    return response.json()


def listed(client, headers, student_id):
    response = client.get(f"/api/students/{student_id}/runs", headers=headers)
    assert response.status_code == 200, response.text
    return response.json()["drawing_records"]


def attach(client, headers, record_id, part, data=PNG, name="house.png"):
    return client.post(
        f"/api/drawing-records/{record_id}/images",
        data={"part": part},
        files={"file": (name, data, "application/octet-stream")},
        headers=headers,
    )


def test_create_lists_in_history_newest_first_and_logs(client, login_as, db):
    me = login_as(ME)
    haru = student_id_of(client, me, "2-1-07")
    first = create(client, me, haru)
    assert {
        key: first[key]
        for key in (
            "student_id",
            "kind",
            "tested_on",
            "minutes",
            "layout",
            "inquiry",
            "observation",
            "opinion",
            "images",
            "recorded_by_name",
            "updated_at",
        )
    } == {
        "student_id": haru,
        "kind": "htp",
        "tested_on": "2026-11-02",
        "minutes": 25,
        "layout": "separate",
        "inquiry": BODY["inquiry"],
        "observation": BODY["observation"],
        "opinion": BODY["opinion"],
        "images": [],
        "recorded_by_name": "테스트상담사",
        "updated_at": None,
    }
    later = create(
        client,
        me,
        haru,
        kind="kfd",
        layout="single",
        tested_on="2026-11-05",
        inquiry={"family": "모두 저녁을 먹어요"},
        minutes=None,
        observation=None,
        opinion=None,
    )
    rows = listed(client, me, haru)
    assert [row["id"] for row in rows] == [later["id"], first["id"]]
    assert rows[0]["inquiry"] == {"family": "모두 저녁을 먹어요"}
    assert rows[0]["minutes"] is None
    assert rows[0]["observation"] is None
    actions = [row.action for row in db.query(AuditLog).filter(AuditLog.target_type == "drawing").order_by(AuditLog.id)]
    assert actions == ["create_drawing", "create_drawing"]


def test_images_attach_replace_view_and_detach(client, login_as, db):
    me = login_as(ME)
    haru = student_id_of(client, me, "2-1-07")
    record = create(client, me, haru)
    house = attach(client, me, record["id"], "house")
    assert house.status_code == 201, house.text
    assert {key: house.json()[key] for key in ("part", "content_type", "size")} == {
        "part": "house",
        "content_type": "image/png",
        "size": len(PNG),
    }
    tree = attach(client, me, record["id"], "tree", JPEG, "tree.jpg")
    assert tree.json()["content_type"] == "image/jpeg"
    again = attach(client, me, record["id"], "house", JPEG, "house2.jpg")
    assert again.status_code == 201
    assert again.json()["id"] != house.json()["id"]
    row = listed(client, me, haru)[0]
    assert sorted((image["part"], image["content_type"]) for image in row["images"]) == [
        ("house", "image/jpeg"),
        ("tree", "image/jpeg"),
    ]
    assert row["updated_at"] is not None

    shown = client.get(f"/api/drawing-images/{again.json()['id']}", headers=me)
    assert shown.status_code == 200
    assert shown.content == JPEG
    assert shown.headers["content-type"].startswith("image/jpeg")
    assert shown.headers["cache-control"] == "no-store"
    assert client.get(f"/api/drawing-images/{house.json()['id']}", headers=me).status_code == 404

    assert client.delete(f"/api/drawing-images/{tree.json()['id']}", headers=me).status_code == 204
    assert [image["part"] for image in listed(client, me, haru)[0]["images"]] == ["house"]
    actions = [row.action for row in db.query(AuditLog).filter(AuditLog.target_type == "drawing").order_by(AuditLog.id)]
    assert actions == [
        "create_drawing",
        "add_drawing_image",
        "add_drawing_image",
        "add_drawing_image",
        "view_drawing_image",
        "delete_drawing_image",
    ]


def test_images_are_checked_by_part_type_and_size(client, login_as):
    me = login_as(ME)
    haru = student_id_of(client, me, "2-1-07")
    record = create(client, me, haru)
    assert attach(client, me, record["id"], "combined").status_code == 422
    assert attach(client, me, record["id"], "family").status_code == 422
    assert attach(client, me, record["id"], "house", b"GIF89a" + b"\x00" * 30, "x.gif").status_code == 422
    assert attach(client, me, record["id"], "house", b"<svg/>", "x.svg").status_code == 422
    assert (
        attach(client, me, record["id"], "house", b"RIFF\x00\x00\x00\x00WEBPVP8 ", "x.webp").json()["content_type"]
        == "image/webp"
    )
    too_big = client.post(
        f"/api/drawing-records/{record['id']}/images",
        data={"part": "tree"},
        files={"file": ("big.png", PNG + b"\x00" * (4 * 1024 * 1024), "image/png")},
        headers=me,
    )
    assert too_big.status_code == 413
    combined = create(client, me, haru, layout="combined")
    assert attach(client, me, combined["id"], "combined").status_code == 201
    assert attach(client, me, combined["id"], "house").status_code == 422


def test_update_keeps_kind_and_guards_layout_with_images(client, login_as, db):
    me = login_as(ME)
    haru = student_id_of(client, me, "2-1-07")
    record = create(client, me, haru)
    changed = client.patch(
        f"/api/drawing-records/{record['id']}",
        json={
            **BODY,
            "minutes": 40,
            "inquiry": {"person1": "이 사람은 누구인가요? 저요.", "house": "  "},
            "opinion": None,
        },
        headers=me,
    )
    assert changed.status_code == 200, changed.text
    assert changed.json()["minutes"] == 40
    assert changed.json()["inquiry"] == {"person1": "이 사람은 누구인가요? 저요."}
    assert changed.json()["opinion"] is None
    assert changed.json()["updated_at"] is not None
    assert changed.json()["recorded_by_name"] == "테스트상담사"
    assert (
        client.patch(
            f"/api/drawing-records/{record['id']}", json={**BODY, "kind": "kfd", "layout": "single"}, headers=me
        ).status_code
        == 422
    )
    assert attach(client, me, record["id"], "house").status_code == 201
    blocked = client.patch(f"/api/drawing-records/{record['id']}", json={**BODY, "layout": "combined"}, headers=me)
    assert blocked.status_code == 422
    assert "먼저 삭제해" in blocked.json()["detail"]
    db.expire_all()
    assert db.get(DrawingRecord, record["id"]).layout == "separate"


def test_dates_layouts_and_parts_are_validated(client, login_as):
    me = login_as(ME)
    haru = student_id_of(client, me, "2-1-07")
    tomorrow = (now_kst().date() + timedelta(days=1)).isoformat()
    for body, why in (
        ({**BODY, "tested_on": tomorrow}, "오늘 이후"),
        ({**BODY, "tested_on": "1999-12-31"}, "2000년"),
        ({**BODY, "kind": "kfd"}, "방식"),
        ({**BODY, "layout": "single"}, "방식"),
        ({**BODY, "inquiry": {"family": "x"}}, "그림"),
        ({**BODY, "minutes": 0}, None),
        ({**BODY, "kind": "sct"}, None),
    ):
        response = client.post(f"/api/students/{haru}/drawing-records", json=body, headers=me)
        assert response.status_code == 422, (body, response.text)
        if why:
            assert why in str(response.json()["detail"]), (body, response.text)


def test_only_my_students_and_claim_on_create(client, login_as, db):
    me, other = login_as(ME), login_as(OTHER)
    haru = student_id_of(client, me, "2-1-07")
    record = create(client, me, haru)
    image = attach(client, me, record["id"], "house").json()
    assert client.post(f"/api/students/{haru}/drawing-records", json=BODY, headers=other).status_code == 404
    assert client.patch(f"/api/drawing-records/{record['id']}", json=BODY, headers=other).status_code == 404
    assert client.delete(f"/api/drawing-records/{record['id']}", headers=other).status_code == 404
    assert client.get(f"/api/drawing-images/{image['id']}", headers=other).status_code == 404
    assert client.delete(f"/api/drawing-images/{image['id']}", headers=other).status_code == 404
    assert attach(client, other, record["id"], "tree").status_code == 404
    assert client.get(f"/api/students/{haru}/runs", headers=other).status_code == 404
    # 담당이 없는 학생에게 기록하면 내 담당이 된다
    free = db.query(Student).filter_by(name="정우주").one()
    free.counselor_id = None
    db.commit()
    created = create(client, other, free.id, kind="kfd", layout="single", inquiry={})
    db.expire_all()
    assert db.get(Student, free.id).counselor_id is not None
    assert created["recorded_by_name"] == "다른상담사"


def test_delete_removes_images_too(client, login_as, db):
    me = login_as(ME)
    haru = student_id_of(client, me, "2-1-07")
    record = create(client, me, haru)
    image = attach(client, me, record["id"], "house").json()
    assert client.delete(f"/api/drawing-records/{record['id']}", headers=me).status_code == 204
    assert listed(client, me, haru) == []
    assert db.get(DrawingRecord, record["id"]) is None
    assert db.get(DrawingImage, image["id"]) is None
    assert client.get(f"/api/drawing-images/{image['id']}", headers=me).status_code == 404
    assert db.query(AuditLog).filter(AuditLog.action == "delete_drawing").count() == 1


def test_text_and_image_are_stored_encrypted(client, login_as, db, tmp_path):
    me = login_as(ME)
    haru = student_id_of(client, me, "2-1-07")
    record = create(client, me, haru)
    attach(client, me, record["id"], "house", PNG + SECRET.encode("utf-8"))
    raw = db.execute(
        text("SELECT inquiry, observation, opinion FROM drawing_records WHERE id = :id"), {"id": record["id"]}
    ).one()
    assert all(value.startswith("enc:v1:") for value in raw)
    (data,) = db.execute(text("SELECT data FROM drawing_images")).one()
    assert data.startswith("enc:v1:")
    db_bytes = (tmp_path / "test.db").read_bytes()
    assert SECRET.encode("utf-8") not in db_bytes
    assert b"\x89PNG" not in db_bytes


def test_summary_counts_drawing_records(client, login_as):
    me = login_as(ME)
    haru = student_id_of(client, me, "2-1-07")
    create(client, me, haru, tested_on="2026-11-02")
    create(client, me, haru, tested_on="2026-10-02")
    summary = client.get("/api/exports/summary", params={"start": "2026-11-01", "end": "2026-11-30"}, headers=me)
    assert summary.status_code == 200, summary.text
    assert summary.json()["drawings"] == 1
    assert summary.json()["external"] == 0
