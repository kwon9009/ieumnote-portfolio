"""직인 그림 (F25-q, 결정 157): 올리기, 바꾸기, 보기, 지우기, 넣어 인쇄한 기록. 학교 공용 한 장이고 표 안에 암호로 둔다.
처음에는 없다(설정의 seal이 None). 파일은 머리로 종류를 보고(PNG, JPG, WEBP) 1MB까지 받는다. 넣어 인쇄한 일은 접속기록 print_seal에 서류 이름과 함께 남는다."""
from sqlalchemy import text

from app.models import AuditLog, Counselor, SchoolSeal

ME = "test@school.kr"
OTHER = "other@school.kr"
SECRET = "SECRET-직인-바이트"
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 40   # 파일 머리만 PNG. 서버는 머리로 종류를 본다
JPEG = b"\xff\xd8\xff\xe0" + b"\x00" * 40
WEBP = b"RIFF" + b"\x00" * 4 + b"WEBP" + b"\x00" * 20


def seal_of(client, headers):
    response = client.get("/api/settings", headers=headers)
    assert response.status_code == 200, response.text
    return response.json()["school"]["seal"]


def upload(client, headers, data=PNG, name="seal.png"):
    return client.put("/api/settings/seal", files={"file": (name, data, "application/octet-stream")}, headers=headers)


def logs(db, action):
    db.expire_all()
    return [(row.action, row.target_type, row.target_id, row.detail) for row in db.query(AuditLog).filter(AuditLog.action == action).order_by(AuditLog.id)]


def test_no_seal_at_first(client, login_as, db):
    """처음에는 직인 그림이 없다: 설정의 seal은 None, 그림 주소는 404, 지울 것도 넣어 인쇄할 것도 없다. 로그인 없이는 모두 401"""
    me = login_as(ME)
    assert seal_of(client, me) is None
    assert client.get("/api/settings/seal", headers=me).status_code == 404
    assert client.delete("/api/settings/seal", headers=me).status_code == 404
    used = client.post("/api/settings/seal/uses", json={"document": "상담 사실 확인서"}, headers=me)
    assert used.status_code == 409 and "직인 그림이 없습니다" in used.json()["detail"]
    assert db.query(SchoolSeal).count() == 0 and logs(db, "print_seal") == []
    assert upload(client, {}).status_code == 401
    assert client.get("/api/settings/seal").status_code == 401
    assert client.delete("/api/settings/seal").status_code == 401
    assert client.post("/api/settings/seal/uses", json={"document": "상담 사실 확인서"}).status_code == 401


def test_upload_view_replace_and_delete(client, login_as, db):
    """올리면 설정에 사실(종류, 크기, 올린 때와 사람)이 실리고 그림 주소가 같은 바이트를 준다(캐시에 남기지 않음). 다시 올리면 바꿔 넣는다(한 줄). 지우면 처음으로"""
    me = login_as(ME)
    first = upload(client, me)
    assert first.status_code == 200, first.text
    seal = first.json()["school"]["seal"]
    assert (seal["content_type"], seal["size"], seal["uploaded_by"]) == ("image/png", len(PNG), "테스트상담사") and seal["uploaded_at"] is not None
    assert seal_of(client, me) == seal
    shown = client.get("/api/settings/seal", headers=me)
    assert shown.status_code == 200 and shown.content == PNG
    assert shown.headers["content-type"] == "image/png" and shown.headers["cache-control"] == "no-store"

    other = login_as(OTHER)   # 학교 공용: 다른 상담사에게도 같은 그림이고, 바꾸면 올린 사람이 바뀐다
    assert seal_of(client, other) == seal and client.get("/api/settings/seal", headers=other).content == PNG
    again = upload(client, other, JPEG, "seal.jpg")
    assert again.status_code == 200, again.text
    changed = again.json()["school"]["seal"]
    assert (changed["content_type"], changed["size"], changed["uploaded_by"]) == ("image/jpeg", len(JPEG), "다른상담사")
    assert client.get("/api/settings/seal", headers=me).content == JPEG
    assert db.query(SchoolSeal).count() == 1
    assert upload(client, me, WEBP, "seal.webp").json()["school"]["seal"]["content_type"] == "image/webp"

    gone = client.delete("/api/settings/seal", headers=me)
    assert gone.status_code == 200 and gone.json()["school"]["seal"] is None
    assert client.get("/api/settings/seal", headers=other).status_code == 404 and db.query(SchoolSeal).count() == 0
    assert logs(db, "edit_settings") == [
        ("edit_settings", "settings", None, "직인 그림 등록 image/png 1KB"),
        ("edit_settings", "settings", None, "직인 그림 등록 image/jpeg 1KB"),
        ("edit_settings", "settings", None, "직인 그림 등록 image/webp 1KB"),
        ("edit_settings", "settings", None, "직인 그림 삭제"),
    ]


def test_files_are_checked_by_type_and_size(client, login_as, db):
    """그림이 아닌 파일, 빈 파일은 422. 1MB를 넘으면 413. 이름과 보낸 종류는 믿지 않는다. 거절한 파일은 저장되지 않고 앞서 올린 그림은 그대로다"""
    me = login_as(ME)
    assert upload(client, me).status_code == 200
    for data, name in ((b"GIF89a" + b"\x00" * 40, "seal.png"), (b"", "seal.png"), (b"<svg xmlns='http://www.w3.org/2000/svg'/>", "seal.svg"), (b"%PDF-1.7", "seal.pdf")):
        refused = upload(client, me, data, name)
        assert refused.status_code == 422 and "PNG, JPG, WEBP" in refused.json()["detail"], (name, refused.text)
    edge = upload(client, me, PNG + b"\x00" * (1024 * 1024 - len(PNG)))   # 꼭 1MB는 받는다
    assert edge.status_code == 200 and edge.json()["school"]["seal"]["size"] == 1024 * 1024
    big = upload(client, me, PNG + b"\x00" * (1024 * 1024))
    assert big.status_code == 413 and "1MB까지" in big.json()["detail"]
    assert seal_of(client, me)["size"] == 1024 * 1024 and db.query(SchoolSeal).count() == 1
    missing = client.put("/api/settings/seal", headers=me)
    assert missing.status_code == 422   # 파일이 없는 요청


def test_seal_is_stored_encrypted(client, login_as, db, tmp_path):
    """표에는 암호문뿐이다: DB 파일 어디에도 그림 바이트와 PNG 머리가 그대로 있지 않다"""
    me = login_as(ME)
    assert upload(client, me, PNG + SECRET.encode("utf-8")).status_code == 200
    (data,) = db.execute(text("SELECT data FROM school_seals")).one()
    assert data.startswith("enc:v1:")
    db_bytes = (tmp_path / "test.db").read_bytes()
    assert SECRET.encode("utf-8") not in db_bytes and b"\x89PNG" not in db_bytes
    assert client.get("/api/settings/seal", headers=me).content == PNG + SECRET.encode("utf-8")


def test_printing_with_the_seal_is_logged(client, login_as, db):
    """직인 그림을 넣어 인쇄할 때마다 접속기록 한 줄: 누가, 어느 서류에. 서류 이름은 양끝 공백을 떼고, 비었거나 60자를 넘으면 422(기록하지 않는다)"""
    me = login_as(ME)
    assert upload(client, me).status_code == 200
    used = client.post("/api/settings/seal/uses", json={"document": "  상담 사실 확인서 "}, headers=me)
    assert used.status_code == 204 and used.content == b""
    other = login_as(OTHER)
    assert client.post("/api/settings/seal/uses", json={"document": "상담관리대장"}, headers=other).status_code == 204
    for body in ({"document": "   "}, {"document": "가" * 61}, {}):
        assert client.post("/api/settings/seal/uses", json=body, headers=me).status_code == 422, body
    assert client.post("/api/settings/seal/uses", json={"document": "가" * 60}, headers=me).status_code == 204
    db.expire_all()
    email = dict(db.query(Counselor.id, Counselor.email).all())
    rows = [(email[row.counselor_id], row.target_type, row.target_id, row.detail) for row in db.query(AuditLog).filter(AuditLog.action == "print_seal").order_by(AuditLog.id)]
    assert rows == [(ME, "settings", None, "상담 사실 확인서"), (OTHER, "settings", None, "상담관리대장"), (ME, "settings", None, "가" * 60)]
    assert client.delete("/api/settings/seal", headers=me).status_code == 200   # 지운 뒤에는 넣어 인쇄할 수 없다
    assert client.post("/api/settings/seal/uses", json={"document": "상담 사실 확인서"}, headers=me).status_code == 409
    assert len(logs(db, "print_seal")) == 3


def test_school_settings_save_keeps_the_seal(client, login_as):
    """학교 설정(이름, 교시)을 저장해도 직인 그림은 그대로다. 저장 요청에 seal을 실어 보내도 무시한다(그림은 제 주소로만 바꾼다)"""
    me = login_as(ME)
    seal = upload(client, me).json()["school"]["seal"]
    body = {"name": "이음중학교", "wee": "Wee클래스", "second_term_from": "09-01", "periods": ["09:00"], "seal": None}
    saved = client.put("/api/settings/school", json=body, headers=me)
    assert saved.status_code == 200 and saved.json()["school"]["seal"] == seal and saved.json()["school"]["name"] == "이음중학교"
    mine = client.put("/api/settings/me", json={"neis_category": "순회상담", "neis_affiliation": "전문상담사"}, headers=me)
    assert mine.status_code == 200 and mine.json()["school"]["seal"] == seal
