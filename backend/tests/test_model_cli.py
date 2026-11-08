"""모델 명령 (F17): llm · stt 받기(가짜 다운로드) · --select 로 고르기 · 엔진은 켜지 않는다 · 모르는 이름은 2 · show"""
from pathlib import Path

from app import model_cli
from app.services import engine, installer


def test_model_cli_llm_and_stt(tmp_path, monkeypatch, capsys):
    folder = tmp_path / "models"
    folder.mkdir()
    monkeypatch.setattr(engine, "STT_MODEL_DIR", folder)
    monkeypatch.setattr(installer, "STT_MODEL_DIR", folder)
    monkeypatch.delenv("IEUMNOTE_FAKE_ENGINE", raising=False)
    monkeypatch.delenv("LLAMA_SERVER", raising=False)
    small = 4096
    monkeypatch.setitem(engine.LLM_MODELS["light"], "size", small)

    def fake_download(url, target, job, *, span, label):
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(engine.GGUF_MAGIC + b"\x00" * (small - 4))
        job.progress = 99
        job.message = label + " 받음"
        return target
    monkeypatch.setattr(installer, "download_file", fake_download)

    def fake_stt(job, name):
        (folder / name).mkdir(parents=True, exist_ok=True)
        (folder / name / "model.bin").write_bytes(b"x")
        job.message = name + " 받음"
    monkeypatch.setattr(installer, "stt_download", fake_stt)

    assert model_cli.main(["x", "llm", "nope"]) == 2 and model_cli.main(["x"]) == 2 and model_cli.main(["x", "what", "light"]) == 2
    assert model_cli.main(["x", "llm", "light", "--select"]) == 0
    assert engine.model_ready("light") and engine.selected()["llm"] == "light" and not engine.running()   # 엔진은 켜지 않는다
    assert model_cli.main(["x", "llm", "light"]) == 0 and "이미 있습니다" in capsys.readouterr().out
    assert model_cli.main(["x", "stt", "small", "--select"]) == 0
    assert engine.stt_ready("small") and engine.selected()["stt"] == "small"
    assert model_cli.main(["x", "show"]) == 0
    out = capsys.readouterr().out
    assert "light(있음)" in out and "small(있음)" in out and "고른 것: light" in out
    assert Path(folder / "selected.json").is_file()
