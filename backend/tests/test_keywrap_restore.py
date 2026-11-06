"""열쇠를 비밀번호로 싸기 · 백업 머리 · 복원 (F16-c, 결정 86): 싸기/풀기 · 틀린 비밀번호 · 지문; 첫 등록 · 계정 추가 · 비밀번호 바꾸기 · 로그인이 key_wrap을 채운다;
백업 파일 머리에 학교 이름 · 싼 열쇠가 들어가고 평문 열쇠는 없다; 복원 API — 관리자(새 학교로 더함) · 틀린 비밀번호 422 · 백업 아닌 파일 422 · 설치 직후(상담사 없음)는 로그인 없이 받고
빈 학교를 정리 표시 + 다시 켜기; 학교 이름이 profile.json에 동기화된다."""
import json
import os
import sys
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker

from app import profiles
from app.core import backup_format, backups, keywrap
from app.core.security import hash_password
from app.database import Base, get_db, make_engine
from app.main import app
from app.models import Counselor
from app.services import engine, installer

ROOT = Path(__file__).resolve().parents[2]
windows_only = pytest.mark.skipif(sys.platform != "win32", reason="DPAPI는 윈도에서만")


def test_wrap_and_unwrap():
    key = "A" * 43
    blob = keywrap.wrap("first-pass-1234", key)
    assert blob.startswith("kw1$") and key not in blob and len(blob) < 200
    assert keywrap.unwrap("first-pass-1234", blob) == key
    assert keywrap.unwrap("wrong-pass-1234", blob) is None and keywrap.unwrap("first-pass-1234", blob[:-4] + "AAAA") is None and keywrap.unwrap("x", "garbage") is None
    assert keywrap.wrap("first-pass-1234", key) != blob   # salt · nonce가 새로
    assert keywrap.fingerprint(key) == keywrap.fingerprint(key) and keywrap.fingerprint(key) != keywrap.fingerprint("B" * 43)
    stored = keywrap.stored_for("first-pass-1234")
    assert stored.startswith(keywrap.fingerprint(os.environ["DATA_KEY"]) + ":") and keywrap.is_current(stored) and not keywrap.is_current(None) and not keywrap.is_current("oldfp:" + blob)
    assert keywrap.unwrap("first-pass-1234", keywrap.blob_of(stored)) == os.environ["DATA_KEY"]


@pytest.fixture
def empty_client(tmp_path):
    engine = make_engine(f"sqlite:///{tmp_path / 'fresh.db'}")
    Session = sessionmaker(bind=engine, autoflush=False)
    Base.metadata.create_all(bind=engine)

    def get_test_db():
        db = Session()
        try:
            yield db
        finally:
            db.close()
    app.dependency_overrides[get_db] = get_test_db
    yield TestClient(app), Session
    app.dependency_overrides.clear()
    engine.dispose()


def login(client, email, password):
    response = client.post("/api/auth/login", data={"username": email, "password": password})
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def test_setup_accounts_and_login_fill_key_wrap(empty_client):
    client, Session = empty_client
    assert client.post("/api/setup", json={"school_name": "대전 시험중학교", "email": "seo@school.kr", "name": "김서연", "password": "first-pass-1234"}).status_code == 201
    with Session() as db:
        admin = db.query(Counselor).one()
        assert keywrap.is_current(admin.key_wrap) and keywrap.unwrap("first-pass-1234", keywrap.blob_of(admin.key_wrap)) == os.environ["DATA_KEY"]
        db.add(Counselor(email="old@school.kr", name="옛 상담사", password_hash=hash_password("old-pass-1234"), key_wrap=None))   # 이행 전부터 있던 상담사 — 비어 있다
        db.commit()
    headers = login(client, "seo@school.kr", "first-pass-1234")
    added = client.post("/api/counselors", json={"email": "ji@school.kr", "name": "박지훈", "password": "second-pass-1234"}, headers=headers).json()
    client.post(f"/api/counselors/{added['id']}/password", json={"password": "third-pass-1234"}, headers=headers)
    login(client, "old@school.kr", "old-pass-1234")   # 로그인이 채운다
    with Session() as db:
        wraps = {row.email: row.key_wrap for row in db.query(Counselor)}
        assert keywrap.unwrap("third-pass-1234", keywrap.blob_of(wraps["ji@school.kr"])) == os.environ["DATA_KEY"]   # 관리자가 바꾼 비밀번호로 다시 쌌다
        assert keywrap.unwrap("old-pass-1234", keywrap.blob_of(wraps["old@school.kr"])) == os.environ["DATA_KEY"]
    other = login(client, "ji@school.kr", "third-pass-1234")
    client.put("/api/counselors/me/password", json={"current": "third-pass-1234", "password": "fourth-pass-1234"}, headers=other)
    with Session() as db:
        stored = db.query(Counselor).filter(Counselor.email == "ji@school.kr").one().key_wrap
        assert keywrap.unwrap("fourth-pass-1234", keywrap.blob_of(stored)) == os.environ["DATA_KEY"] and keywrap.unwrap("third-pass-1234", keywrap.blob_of(stored)) is None


def test_backup_head_carries_school_and_wraps(client, login_as, tmp_path):
    headers = login_as("test@school.kr")   # 로그인이 key_wrap을 채운다
    client.put("/api/settings/school", json={"name": "대전 시험중학교", "wee": client.get("/api/settings", headers=headers).json()["options"]["wee"][0], "second_term_from": "09-01", "periods": ["09:00"]}, headers=headers)
    db_file = tmp_path / "test.db"
    made = backups.run(db_file, "manual")
    head = backup_format.read_head(made.read_bytes()[:backup_format.HEAD_MAX])
    assert head.meta["school"] == "대전 시험중학교" and set(head.meta["wraps"]) == {"test@school.kr"}
    assert keywrap.unwrap("test-pass-1234", head.meta["wraps"]["test@school.kr"]) == os.environ["DATA_KEY"]
    raw = made.read_bytes()
    assert os.environ["DATA_KEY"].encode() not in raw and b"test-pass" not in raw   # 평문 열쇠 · 비밀번호는 파일에 없다
    assert backups.restore_meta(tmp_path / "nope.db") == {}


@pytest.fixture
def installed(tmp_path, monkeypatch):
    home = tmp_path / "home"
    monkeypatch.setenv("IEUMNOTE_HOME", str(home))
    monkeypatch.setenv("IEUMNOTE_ROOT", str(ROOT))
    monkeypatch.setenv("IEUMNOTE_PYTHON", sys.executable)
    folder = home / "profiles" / "우리-학교"
    folder.mkdir(parents=True)
    (folder / "profile.json").write_text(json.dumps({"name": "우리 학교", "port": 8123, "lan": False, "created_at": "2026-11-06T00:00:00"}, ensure_ascii=False), encoding="utf-8")
    (folder / "secret.bin").write_bytes(profiles.protect(json.dumps({"JWT_SECRET": os.environ["JWT_SECRET"], "DATA_KEY": os.environ["DATA_KEY"]}).encode("utf-8")))
    monkeypatch.setenv("IEUMNOTE_PROFILE", "우리-학교")
    profiles.write_current("우리-학교")
    monkeypatch.setattr(installer, "STT_MODEL_DIR", home / "models")
    monkeypatch.setattr(engine, "STT_MODEL_DIR", home / "models")
    monkeypatch.setattr(installer.llm, "status", lambda: {"available": False, "model": "x", "reason": "x"})
    signals = []
    monkeypatch.setattr(profiles, "_signal_self", lambda: signals.append("stop"))
    return home, signals


@windows_only
def test_restore_as_admin_and_on_fresh_install(client, db, login_as, installed, tmp_path):
    home, signals = installed
    db.add(Counselor(email="admin@school.kr", name="관리자", role="admin", password_hash=hash_password("test-pass-1234")))
    db.commit()
    admin = login_as("admin@school.kr")
    headers = login_as("test@school.kr")
    client.put("/api/settings/school", json={"name": "대전 시험중학교", "wee": client.get("/api/settings", headers=headers).json()["options"]["wee"][0], "second_term_from": "09-01", "periods": ["09:00"]}, headers=admin)
    assert profiles.find_profile("우리-학교").name == "대전 시험중학교"   # 학교 이름이 폴더 이름표에도
    from sqlalchemy import text
    from app.core import restores
    db.execute(text("CREATE TABLE IF NOT EXISTS alembic_version (version_num VARCHAR(32) NOT NULL)"))   # 시험 DB는 create_all로 만들어 이행 표가 없다 — 실제 DB처럼 head를 적어 둔다
    db.execute(text("DELETE FROM alembic_version"))
    db.execute(text("INSERT INTO alembic_version (version_num) VALUES (:head)"), {"head": restores.code_head()[0]})
    db.commit()
    made = backups.run(tmp_path / "test.db", "manual")
    blob = made.read_bytes()

    wrong = client.post("/api/system/restore", data={"email": "test@school.kr", "password": "wrong-pass-1234"}, files={"file": ("backup.inbak", blob)}, headers=admin)
    assert wrong.status_code == 422 and "맞지 않거나" in wrong.json()["detail"]
    bogus = client.post("/api/system/restore", data={"email": "test@school.kr", "password": "test-pass-1234"}, files={"file": ("backup.inbak", b"not a backup" * 10)}, headers=admin)
    assert bogus.status_code == 422 and "백업 파일이 아닙니다" in bogus.json()["detail"]
    assert client.post("/api/system/restore", data={"email": "test@school.kr", "password": "test-pass-1234"}, files={"file": ("backup.inbak", blob)}, headers=headers).status_code == 403   # 상담사는 못 한다

    done = client.post("/api/system/restore", data={"email": "Test@School.kr", "password": "test-pass-1234"}, files={"file": ("backup.inbak", blob)}, headers=admin)
    assert done.status_code == 201, done.text
    assert done.json() == {"slug": "대전-시험중학교", "name": "대전 시험중학교", "restarting": False}
    restored = profiles.find_profile("대전-시험중학교")
    assert restored.db_path.is_file() and restored.secrets()["DATA_KEY"] == os.environ["DATA_KEY"] and restored.secrets()["JWT_SECRET"] != os.environ["JWT_SECRET"]
    assert not (home / "downloads" / "restore").exists() and signals == []
    assert [row["name"] for row in client.get("/api/system/schools", headers=admin).json()] == ["대전 시험중학교", "대전 시험중학교"]

    # 설치 직후(상담사 없음): 로그인 없이 받고, 빈 학교를 정리 표시하고, 그 학교로 다시 켠다
    engine = make_engine(f"sqlite:///{tmp_path / 'fresh.db'}")
    Session = sessionmaker(bind=engine, autoflush=False)
    Base.metadata.create_all(bind=engine)

    def fresh_db():
        session = Session()
        try:
            yield session
        finally:
            session.close()
    app.dependency_overrides[get_db] = fresh_db
    try:
        fresh = client.post("/api/system/restore", data={"email": "test@school.kr", "password": "test-pass-1234"}, files={"file": ("backup.inbak", blob)})
        assert fresh.status_code == 201 and fresh.json()["restarting"] is True and fresh.json()["slug"] == "대전-시험중학교-2"
        time.sleep(1.0)
        assert profiles.read_current() == "대전-시험중학교-2" and profiles.restart_requested() and signals == ["stop"]
        assert profiles.take_cleanup() == "우리-학교" and profiles.take_cleanup() is None
    finally:
        app.dependency_overrides.clear()
        engine.dispose()
        profiles.clear_restart()
