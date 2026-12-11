"""AI 엔진 내장 (F16-d, 결정 87): 모델 목록 · 고르기(selected.json) · 가짜 엔진으로 켜고 끄기(어댑터가 바뀌어 끼워졌다가 돌아온다) · 상태 문장 ·
학교 설정 API(받기 — 가짜 다운로드 · 고르기 · 엔진 켜기 끄기 · 삭제 · 음성 인식 모델 고르기 · 삭제). llama-server 실제 파일은 묶음에서만(사용자 시험)."""
import json
import os
import sys
import time
from pathlib import Path

import pytest

from app import profiles
from app.core.config import LLM_URL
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
    assert set(engine.LLM_MODELS) == {"light", "balanced", "strong"} and all(row["url"].startswith("https://huggingface.co/") and row["file"].endswith(".gguf") for row in engine.LLM_MODELS.values())
    assert engine.selected() == {"llm": None, "stt": "turbo", "engine_on": True} and not engine.bundled()
    rows = engine.llm_models()
    assert [row["key"] for row in rows] == ["light", "balanced", "strong"] and not any(row["ready"] or row["selected"] for row in rows)
    engine.save_selected(llm="balanced", stt="small", engine_on=False)
    assert engine.selected() == {"llm": "balanced", "stt": "small", "engine_on": False} and json.loads(engine.selected_file().read_text(encoding="utf-8"))["llm"] == "balanced"
    engine.save_selected(llm="nope")
    assert engine.selected()["llm"] is None   # 모르는 키는 없는 것으로
    assert [row["key"] for row in engine.stt_models()] == ["small", "turbo", "large-v3"] and engine.stt_models()[0]["selected"]
    assert "AI 모델을 아직 다운로드하지 않았습니다" not in (llm.status()["reason"] or "")   # 내장 엔진이 없으면 옛 길(바깥 서버) 문장


def test_fake_engine_start_and_stop(fake_engine, models_dir):
    assert engine.bundled() and engine.command("balanced")[1].endswith("fake_engine.py")
    assert llm.status()["available"] is False and "아직 다운로드하지 않았습니다" in llm.status()["reason"]   # 고른 모델이 없다
    engine.save_selected(llm="balanced")
    engine.start("balanced", wait=True)
    assert engine.running() and not engine.state()["loading"] and engine.state()["selected"] == "balanced"
    status = llm.status()
    assert status == {"available": True, "model": "ieumnote-balanced", "reason": None, "label": "균형"}   # 내장 모델은 구분 이름이 함께 간다(F20-a)
    text, _seconds = llm.generate("체계", "안녕하세요\n둘째 줄")
    assert text == "가짜 엔진 답: 안녕하세요"
    engine.start("balanced")   # 같은 모델이면 그대로
    assert engine.running()
    engine.stop()
    assert not engine.running() and llm.ADAPTER.url == LLM_URL and not engine.state()["running"]
    engine.save_selected(engine_on=False)
    engine.autostart()
    assert not engine.running()   # 꺼 두기로 했으면 켜지 않는다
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
    (folder / "profile.json").write_text(json.dumps({"name": "시험 학교", "port": 8123, "lan": False, "created_at": "2026-11-06T00:00:00"}, ensure_ascii=False), encoding="utf-8")
    (folder / "secret.bin").write_bytes(profiles.protect(json.dumps({"JWT_SECRET": os.environ["JWT_SECRET"], "DATA_KEY": os.environ["DATA_KEY"]}).encode("utf-8")))
    monkeypatch.setenv("IEUMNOTE_PROFILE", "시험-학교")
    db.add(Counselor(email="admin@school.kr", name="관리자", role="admin", password_hash=hash_password("test-pass-1234")))
    db.commit()
    admin = login_as("admin@school.kr")
    counselor = login_as("test@school.kr")

    state = client.get("/api/system/state", headers=counselor).json()
    assert state["ai"]["bundled"] and state["ai"]["selected"] is None and [m["key"] for m in state["ai"]["models"]] == ["light", "balanced", "strong"] and state["ai"]["ready"] is False
    assert state["stt"]["selected"] == "turbo" and [m["key"] for m in state["stt"]["models"]] == ["small", "turbo", "large-v3"]
    assert client.post("/api/system/llm/select", json={"key": "balanced"}, headers=admin).status_code == 422   # 아직 안 받았다
    assert client.post("/api/system/llm/download", json={"key": "nope"}, headers=admin).status_code == 422
    # 관리자가 아니어도 모델을 받고 고른다(F20-c, 결정 97) — 권한(403)이 아니라 값에서 걸린다. 화면엔 이 PC의 램이 같이 온다
    assert client.post("/api/system/llm/download", json={"key": "nope"}, headers=counselor).status_code == 422
    assert client.post("/api/system/llm/select", json={"key": "balanced"}, headers=counselor).status_code == 422
    assert client.post("/api/system/stt/select", json={"model": "nope"}, headers=counselor).status_code == 422
    assert isinstance(engine.pc_ram_gb(), float) and engine.pc_ram_gb() > 0 and state["ram_gb"] == engine.pc_ram_gb()

    small = 4096
    monkeypatch.setitem(engine.LLM_MODELS["balanced"], "size", small)

    def fake_download(url, target, job, *, span, label):   # 인터넷 없이 — 머리 'GGUF' + 크기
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
    assert state["ai"]["running"] and state["ai"]["selected"] == "balanced" and state["ai"]["ready"] and state["ai"]["model"] == "ieumnote-balanced" and state["ai"]["job"]["done"]
    assert engine.model_ready("balanced") and state["ai"]["models"][1]["ready"] and state["ai"]["models"][1]["selected"]

    assert client.post("/api/system/llm/engine", json={"on": False}, headers=admin).json()["running"] is False and engine.selected()["engine_on"] is False
    assert client.get("/api/system/state", headers=admin).json()["ai"]["ready"] is False
    assert client.post("/api/system/llm/engine", json={"on": True}, headers=admin).status_code == 200
    for _ in range(100):
        if engine.running():
            break
        time.sleep(0.2)
    assert engine.running()
    assert client.delete("/api/system/llm/strong", headers=admin).status_code == 204   # 없는 파일 삭제도 조용히
    assert client.delete("/api/system/llm/balanced", headers=admin).status_code == 204 and not engine.model_file("balanced").exists() and engine.selected()["llm"] is None and not engine.running()

    # 음성 인식 모델 — 고르기는 받은 것만, 쓰는 모델은 지우지 못한다
    (models_dir / "small").mkdir()
    (models_dir / "small" / "model.bin").write_bytes(b"x")
    assert client.post("/api/system/stt/select", json={"model": "large-v3"}, headers=admin).status_code == 422
    assert client.post("/api/system/stt/select", json={"model": "small"}, headers=admin).json()["selected"] == "small"
    assert client.delete("/api/system/stt/small", headers=admin).status_code == 409
    assert client.post("/api/system/stt/select", json={"model": "turbo"}, headers=admin).status_code == 422   # turbo는 없다
    (models_dir / "turbo").mkdir()
    (models_dir / "turbo" / "model.bin").write_bytes(b"x")
    assert client.post("/api/system/stt/select", json={"model": "turbo"}, headers=admin).json()["selected"] == "turbo"
    assert client.delete("/api/system/stt/small", headers=admin).status_code == 204 and not (models_dir / "small").exists()
    actions = [row.action for row in db.query(__import__("app.models", fromlist=["AuditLog"]).AuditLog).filter_by(target_type="system").order_by("id")]
    assert actions == ["llm_download", "llm_engine_off", "llm_engine_on", "llm_remove", "llm_remove", "stt_select", "stt_select", "stt_remove"]
