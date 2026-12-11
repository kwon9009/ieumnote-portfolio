"""이 PC의 이음노트 (F16-b, routers/system): 설치형이 아니면 학교 칸은 409, 상담사는 403; 관리자는 목록 · 새 학교 · 바꾸기(현재 학교 적고 다시 켜기 표시 · 끄기 신호) · 없는 학교 404
· 가져오기(코드 모양 · DB 파일 아님 · 빈 DB는 받되 미검증) · 복구 코드(틀린 비밀번호 422, 맞으면 DATA_KEY) · 교내망(바뀔 때만 다시 켜기) · 받기 작업(가짜로 — 상태가 진행 → 끝 → ready)."""
import json
import os
import sys
import time
from pathlib import Path

import pytest

from app import profiles
from app.core.security import hash_password
from app.models import AuditLog, Counselor
from app.services import engine, installer

ROOT = Path(__file__).resolve().parents[2]
windows_only = pytest.mark.skipif(sys.platform != "win32", reason="DPAPI는 윈도에서만")


@pytest.fixture
def admin(client, db, login_as):
    db.add(Counselor(email="admin@school.kr", name="관리자", role="admin", password_hash=hash_password("test-pass-1234")))
    db.commit()
    return login_as("admin@school.kr")


@pytest.fixture
def quiet_ai(monkeypatch):
    """바깥(Ollama)에 닿지 않게"""
    monkeypatch.setattr(installer.llm, "status", lambda: {"available": False, "model": "x", "reason": "AI 도우미 서버에 연결할 수 없습니다."})


@pytest.fixture
def installed(tmp_path, monkeypatch, quiet_ai):
    """설치형 흉내: 임시 홈에 '지금 학교' 프로필 폴더(profile.json · DPAPI secret.bin) + IEUMNOTE_PROFILE. 서버 DB는 시험 DB 그대로"""
    home = tmp_path / "home"
    monkeypatch.setenv("IEUMNOTE_HOME", str(home))
    monkeypatch.setenv("IEUMNOTE_ROOT", str(ROOT))
    monkeypatch.setenv("IEUMNOTE_PYTHON", sys.executable)
    folder = home / "profiles" / "시험-학교"
    folder.mkdir(parents=True)
    (folder / "profile.json").write_text(json.dumps({"name": "시험 학교", "port": 8123, "lan": False, "created_at": "2026-11-06T00:00:00"}, ensure_ascii=False), encoding="utf-8")
    (folder / "secret.bin").write_bytes(profiles.protect(json.dumps({"JWT_SECRET": os.environ["JWT_SECRET"], "DATA_KEY": os.environ["DATA_KEY"]}).encode("utf-8")))
    monkeypatch.setenv("IEUMNOTE_PROFILE", "시험-학교")
    profiles.write_current("시험-학교")
    monkeypatch.setattr(installer, "STT_MODEL_DIR", home / "models")
    monkeypatch.setattr(engine, "STT_MODEL_DIR", home / "models")
    signals = []
    monkeypatch.setattr(profiles, "_signal_self", lambda: signals.append("stop"))
    return home, signals


def test_not_installed(client, login_as, admin, quiet_ai, monkeypatch):
    monkeypatch.delenv("IEUMNOTE_PROFILE", raising=False)
    state = client.get("/api/system/state", headers=login_as("test@school.kr")).json()
    assert state["installed"] is False and state["school"] is None and state["ai"]["bundled"] is False and state["stt"]["job"]["running"] is False
    assert client.get("/api/system/schools", headers=admin).status_code == 409   # 개발 · 시연 서버엔 학교 칸이 없다
    assert client.post("/api/system/recovery", json={"password": "test-pass-1234"}, headers=admin).status_code == 409


@windows_only
def test_schools_switch_recovery_lan(client, login_as, admin, installed, db):
    home, signals = installed
    counselor = login_as("test@school.kr")
    state = client.get("/api/system/state", headers=counselor).json()
    assert state["installed"] and state["school"] == {"slug": "시험-학교", "name": "시험 학교", "lan": False, "port": 8123} and state["lan_url"] is None
    assert client.get("/api/system/schools", headers=counselor).status_code == 403   # 상담사는 못 한다
    assert client.get("/api/system/schools", headers=admin).json() == [{"slug": "시험-학교", "name": "시험 학교", "created_at": "2026-11-06T00:00:00", "current": True}]

    made = client.post("/api/system/schools", json={"name": "분교"}, headers=admin)
    assert made.status_code == 201 and made.json()["slug"] == "분교" and (home / "profiles" / "분교" / "ieumnote.db").is_file()
    assert [r["slug"] for r in client.get("/api/system/schools", headers=admin).json()] == ["분교", "시험-학교"]

    assert client.post("/api/system/switch", json={"slug": "없는-학교"}, headers=admin).status_code == 404
    switched = client.post("/api/system/switch", json={"slug": "분교"}, headers=admin)
    assert switched.status_code == 202 and switched.json() == {"restarting": True, "slug": "분교", "name": "분교"}
    time.sleep(1.0)
    assert profiles.read_current() == "분교" and profiles.restart_requested() and signals == ["stop"]   # 표시 파일 + 끄기 신호(부팅 파일이 다시 켠다)
    profiles.clear_restart()
    profiles.write_current("시험-학교")

    # 복구 코드 — 관리자 비밀번호를 다시 넣어야
    assert client.post("/api/system/recovery", json={"password": "wrong-pass-1234"}, headers=admin).status_code == 422
    assert client.post("/api/system/recovery", json={"password": "test-pass-1234"}, headers=admin).json() == {"code": os.environ["DATA_KEY"]}
    assert client.post("/api/system/recovery", json={"password": "test-pass-1234"}, headers=counselor).status_code == 403

    # 교내망 — 바뀔 때만 다시 켠다
    assert client.post("/api/system/lan", json={"on": False}, headers=admin).json() == {"on": False, "restarting": False}
    assert client.post("/api/system/lan", json={"on": True}, headers=admin).json() == {"on": True, "restarting": True}
    time.sleep(1.0)
    assert profiles.find_profile("시험-학교").lan is True and profiles.restart_requested() and signals == ["stop", "stop"]
    state = client.get("/api/system/state", headers=admin).json()
    assert state["school"]["lan"] is True and (state["lan_url"] is None or state["lan_url"].endswith(":8123/go"))
    profiles.clear_restart()
    actions = [(row.action, row.detail) for row in db.query(AuditLog).filter(AuditLog.target_type == "system").order_by(AuditLog.id)]   # 접속기록 — 코드 값은 없다
    assert actions == [("school_create", "분교"), ("school_switch", "분교"), ("recovery_code", "시험-학교"), ("lan_on", "시험-학교")]


@windows_only
def test_import_school(client, admin, installed, db, tmp_path):
    home, _ = installed
    source = profiles.create_profile("원본")   # 학생이 없는 DB — 어떤 43자 코드든 받되 verified는 거짓
    db_bytes = source.db_path.read_bytes()
    short = client.post("/api/system/import", data={"name": "옮긴 학교", "code": "short"}, files={"file": ("ieumnote.db", db_bytes, "application/octet-stream")}, headers=admin)
    assert short.status_code == 422 and "모양" in short.json()["detail"]
    bogus = client.post("/api/system/import", data={"name": "옮긴 학교", "code": "B" * 43}, files={"file": ("ieumnote.db", b"not a database at all " * 100, "application/octet-stream")}, headers=admin)
    assert bogus.status_code == 422 and "ieumnote.db 파일이 아닙니다" in bogus.json()["detail"]
    done = client.post("/api/system/import", data={"name": "옮긴 학교", "code": "B" * 43}, files={"file": ("ieumnote.db", db_bytes, "application/octet-stream")}, headers=admin)
    assert done.status_code == 201 and done.json() == {"slug": "옮긴-학교", "name": "옮긴 학교", "verified": False}
    assert (home / "profiles" / "옮긴-학교" / "ieumnote.db").is_file() and not (home / "downloads" / "import").exists()   # 올린 사본은 남기지 않는다
    actions = [(row.action, row.detail) for row in db.query(AuditLog).filter(AuditLog.target_type == "system").order_by(AuditLog.id)]
    assert actions == [("school_import", "옮긴-학교 unverified")]


@windows_only
def test_download_jobs(client, admin, installed, monkeypatch):
    home, _ = installed

    def fake_stt(job, name):
        job.message = "다운로드 중"
        target = installer.STT_MODEL_DIR / name
        target.mkdir(parents=True, exist_ok=True)
        (target / "model.bin").write_bytes(b"x")
        job.message = f"{name} 모델을 다운로드했습니다."
    monkeypatch.setattr(installer, "stt_download", fake_stt)
    assert client.post("/api/system/stt/download", json={"model": "nope"}, headers=admin).status_code == 422
    assert client.get("/api/system/state", headers=admin).json()["stt"]["ready"] is False
    assert client.post("/api/system/stt/download", json={"model": "small"}, headers=admin).json() == {"started": True}
    for _ in range(50):
        state = client.get("/api/system/state", headers=admin).json()["stt"]
        if state["job"]["done"]:
            break
        time.sleep(0.1)
    assert state["job"] == {"running": False, "progress": 100, "message": "small 모델을 다운로드했습니다.", "error": "", "done": True, "target": "small"}
    assert engine.stt_ready("small") and (home / "models" / "small" / "model.bin").is_file()

    def fake_llm(job, key):
        raise RuntimeError("다운로드한 모델 파일이 온전하지 않습니다.")
    monkeypatch.setattr(installer, "llm_download", fake_llm)
    for _ in range(100):   # 앞 시험의 받기 작업이 아직 돌고 있으면 기다린다
        if not installer.llm_job.running:
            break
        time.sleep(0.1)
    assert client.post("/api/system/llm/download", json={"key": "balanced"}, headers=admin).json() == {"started": True}
    for _ in range(50):
        state = client.get("/api/system/state", headers=admin).json()["ai"]
        if not state["job"]["running"]:
            break
        time.sleep(0.1)
    assert state["job"]["error"] == "다운로드한 모델 파일이 온전하지 않습니다." and state["job"]["done"] is False and state["ready"] is False
