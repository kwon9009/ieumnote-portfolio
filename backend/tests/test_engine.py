"""AI 엔진(services/engine.py). 실제 모델 대신 fake_engine.py를 실행한다."""

import json
import os
import sys
import time
from pathlib import Path

import pytest

from app import profiles
from app.core.config import LLM_URL
from app.models import AuditLog
from app.services import engine, installer, llm

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
windows_only = pytest.mark.skipif(sys.platform != "win32", reason="DPAPI는 윈도에서만")


@pytest.fixture
def models_dir(tmp_path, monkeypatch):
    folder = tmp_path / "models"
    folder.mkdir()
    monkeypatch.setattr(engine, "STT_MODEL_DIR", folder)
    monkeypatch.setattr(installer, "STT_MODEL_DIR", folder)
    monkeypatch.delenv("LLAMA_SERVER", raising=False)
    monkeypatch.delenv("IEUMNOTE_FAKE_ENGINE", raising=False)
    return folder


@pytest.fixture
def fake_engine(models_dir, monkeypatch):
    monkeypatch.setenv("IEUMNOTE_FAKE_ENGINE", str(HERE / "fake_engine.py"))
    monkeypatch.setattr(engine, "ENGINE_PORT", profiles.free_port(start=11500))
    monkeypatch.setattr(engine, "LOAD_WAIT", 30)
    yield
    engine.stop()


def test_catalog_and_selection(models_dir):
    assert set(engine.LLM_MODELS) == {"light", "balanced", "strong"}
    assert all(
        row["url"].startswith("https://huggingface.co/") and row["file"].endswith(".gguf")
        for row in engine.LLM_MODELS.values()
    )
    assert engine.selected() == {"llm": None, "stt": "turbo", "engine_on": True}
    assert not engine.bundled()
    rows = engine.llm_models()
    assert [row["key"] for row in rows] == ["light", "balanced", "strong"]
    assert not any(row["ready"] or row["selected"] for row in rows)
    engine.save_selected(llm="balanced", stt="small", engine_on=False)
    assert engine.selected() == {"llm": "balanced", "stt": "small", "engine_on": False}
    assert json.loads(engine.selected_file().read_text(encoding="utf-8"))["llm"] == "balanced"
    engine.save_selected(llm="nope")
    assert engine.selected()["llm"] is None
    assert [row["key"] for row in engine.stt_models()] == ["small", "turbo", "large-v3"]
    assert engine.stt_models()[0]["selected"]
    assert "AI 모델을 아직 다운로드하지 않았습니다" not in (llm.status()["reason"] or "")


def test_fake_engine_start_and_stop(fake_engine, models_dir):
    assert engine.bundled()
    assert engine.command("balanced")[1].endswith("fake_engine.py")
    assert llm.status()["available"] is False
    assert "아직 다운로드하지 않았습니다" in llm.status()["reason"]
    engine.save_selected(llm="balanced")
    engine.start("balanced", wait=True)
    assert engine.running()
    assert not engine.state()["loading"]
    assert engine.state()["selected"] == "balanced"
    status = llm.status()
    assert status == {"available": True, "model": "ieumnote-balanced", "reason": None, "label": "균형"}
    with llm.working():
        assert llm.complete("체계", "안녕하세요\n둘째 줄") == "가짜 엔진 답: 안녕하세요"
    engine.start("balanced")
    assert engine.running()
    engine.stop()
    assert not engine.running()
    assert llm.ADAPTER.url == LLM_URL
    assert not engine.state()["running"]
    engine.save_selected(engine_on=False)
    engine.autostart()
    assert not engine.running()
    engine.save_selected(engine_on=True)
    engine.autostart()
    for _ in range(60):
        if engine.running():
            break
        time.sleep(0.5)
    assert engine.running()


@windows_only
def test_system_llm_and_stt_endpoints(client, db, login_as, fake_engine, models_dir, tmp_path, monkeypatch):
    from app.core.security import hash_password
    from app.models import Counselor

    home = tmp_path / "home"
    monkeypatch.setenv("IEUMNOTE_HOME", str(home))
    monkeypatch.setenv("IEUMNOTE_ROOT", str(ROOT))
    folder = home / "profiles" / "시험-학교"
    folder.mkdir(parents=True)
    (folder / "profile.json").write_text(
        json.dumps(
            {"name": "시험 학교", "port": 8123, "lan": False, "created_at": "2026-11-06T00:00:00"}, ensure_ascii=False
        ),
        encoding="utf-8",
    )
    (folder / "secret.bin").write_bytes(
        profiles.protect(
            json.dumps({"JWT_SECRET": os.environ["JWT_SECRET"], "DATA_KEY": os.environ["DATA_KEY"]}).encode("utf-8")
        )
    )
    monkeypatch.setenv("IEUMNOTE_PROFILE", "시험-학교")
    db.add(
        Counselor(email="admin@school.kr", name="관리자", role="admin", password_hash=hash_password("test-pass-1234"))
    )
    db.commit()
    admin = login_as("admin@school.kr")
    counselor = login_as("test@school.kr")

    state = client.get("/api/system/state", headers=counselor).json()
    assert state["ai"]["bundled"]
    assert state["ai"]["selected"] is None
    assert [m["key"] for m in state["ai"]["models"]] == ["light", "balanced", "strong"]
    assert state["ai"]["ready"] is False
    assert state["stt"]["selected"] == "turbo"
    assert [m["key"] for m in state["stt"]["models"]] == [
        "small",
        "turbo",
        "large-v3",
    ]
    assert client.post("/api/system/llm/select", json={"key": "balanced"}, headers=admin).status_code == 422
    assert client.post("/api/system/llm/download", json={"key": "nope"}, headers=admin).status_code == 422
    # 관리자가 아니어도 모델을 받고 고를 수 있다
    assert client.post("/api/system/llm/download", json={"key": "nope"}, headers=counselor).status_code == 422
    assert client.post("/api/system/llm/select", json={"key": "balanced"}, headers=counselor).status_code == 422
    assert client.post("/api/system/stt/select", json={"model": "nope"}, headers=counselor).status_code == 422
    assert isinstance(engine.pc_ram_gb(), float)
    assert engine.pc_ram_gb() > 0
    assert state["ram_gb"] == engine.pc_ram_gb()

    small = 4096
    monkeypatch.setitem(engine.LLM_MODELS["balanced"], "size", small)

    def fake_download(url, target, job, *, span, label):
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(engine.GGUF_MAGIC + b"\x00" * (small - 4))
        job.progress = span[1]
        return target

    monkeypatch.setattr(installer, "download_file", fake_download)
    assert client.post("/api/system/llm/download", json={"key": "balanced"}, headers=admin).json() == {"started": True}
    for _ in range(150):
        state = client.get("/api/system/state", headers=admin).json()
        if state["ai"]["running"] and state["ai"]["job"]["done"]:
            break
        time.sleep(0.2)
    assert state["ai"]["running"]
    assert state["ai"]["selected"] == "balanced"
    assert state["ai"]["ready"]
    assert state["ai"]["model"] == "ieumnote-balanced"
    assert state["ai"]["job"]["done"]
    assert engine.model_ready("balanced")
    assert state["ai"]["models"][1]["ready"]
    assert state["ai"]["models"][1]["selected"]

    assert client.post("/api/system/llm/engine", json={"on": False}, headers=admin).json()["running"] is False
    assert engine.selected()["engine_on"] is False
    assert client.get("/api/system/state", headers=admin).json()["ai"]["ready"] is False
    assert client.post("/api/system/llm/engine", json={"on": True}, headers=admin).status_code == 200
    for _ in range(100):
        if engine.running():
            break
        time.sleep(0.2)
    assert engine.running()
    assert client.delete("/api/system/llm/strong", headers=admin).status_code == 204
    assert client.delete("/api/system/llm/balanced", headers=admin).status_code == 204
    assert not engine.model_file("balanced").exists()
    assert engine.selected()["llm"] is None
    assert not engine.running()

    # 받은 모델만 고를 수 있고, 쓰는 중인 모델은 지울 수 없다
    (models_dir / "small").mkdir()
    (models_dir / "small" / "model.bin").write_bytes(b"x")
    assert client.post("/api/system/stt/select", json={"model": "large-v3"}, headers=admin).status_code == 422
    assert client.post("/api/system/stt/select", json={"model": "small"}, headers=admin).json()["selected"] == "small"
    assert client.delete("/api/system/stt/small", headers=admin).status_code == 409
    assert client.post("/api/system/stt/select", json={"model": "turbo"}, headers=admin).status_code == 422
    (models_dir / "turbo").mkdir()
    (models_dir / "turbo" / "model.bin").write_bytes(b"x")
    assert client.post("/api/system/stt/select", json={"model": "turbo"}, headers=admin).json()["selected"] == "turbo"
    assert client.delete("/api/system/stt/small", headers=admin).status_code == 204
    assert not (models_dir / "small").exists()
    actions = [row.action for row in db.query(AuditLog).filter_by(target_type="system").order_by("id")]
    assert actions == [
        "llm_download",
        "llm_engine_off",
        "llm_engine_on",
        "llm_remove",
        "llm_remove",
        "stt_select",
        "stt_select",
        "stt_remove",
    ]
