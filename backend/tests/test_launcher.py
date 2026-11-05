"""실행기 (F14-b, deploy/windows/launcher.py): 폴더 이름 · 빈 포트 · DPAPI 잠금 · 새 학교(표 + 첫 계정) · 환경변수 · 서버 켜고 끄기(진짜 uvicorn, 임시 프로필 폴더).
앱의 기본 DB · 개발 .env는 건드리지 않는다(IEUMNOTE_HOME을 임시 폴더로, 파이썬은 이 시험의 파이썬)."""
import importlib.util
import json
import os
import sys
import urllib.request
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location("ieumnote_launcher", ROOT / "deploy" / "windows" / "launcher.py")
launcher = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(launcher)
windows_only = pytest.mark.skipif(sys.platform != "win32", reason="DPAPI는 윈도에서만")


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("IEUMNOTE_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("IEUMNOTE_ROOT", str(ROOT))
    monkeypatch.setenv("IEUMNOTE_PYTHON", sys.executable)
    monkeypatch.delenv("DATABASE_URL", raising=False)
    return tmp_path / "home"


def test_slug_and_port():
    assert launcher.slugify(" 대전 ○○중학교! ") == "대전-중학교" and launcher.slugify("///") == "school" and len(launcher.slugify("가" * 80)) == 40
    port = launcher.free_port(taken={launcher.FIRST_PORT})
    assert port != launcher.FIRST_PORT and port > launcher.FIRST_PORT


@windows_only
def test_dpapi_round_trip():
    sealed = launcher.protect(b"secret-bytes")
    assert sealed != b"secret-bytes" and b"secret-bytes" not in sealed and launcher.unprotect(sealed) == b"secret-bytes"
    with pytest.raises(OSError):
        launcher.unprotect(b"not a dpapi blob")


@windows_only
def test_new_school_then_start_and_stop(home):
    profile = launcher.create_profile("대전 시험중학교", "Seo@School.kr", "김서연", "launch-pass-1234")
    assert profile.slug == "대전-시험중학교" and profile.folder == home / "profiles" / "대전-시험중학교" and profile.db_path.is_file()
    raw = (profile.folder / "secret.bin").read_bytes()
    keys = profile.secrets()
    assert set(keys) == {"JWT_SECRET", "DATA_KEY"} and keys["DATA_KEY"].encode() not in raw and keys["JWT_SECRET"].encode() not in raw   # 평문은 디스크에 없다
    env = profile.env()
    assert env["DATABASE_URL"] == "sqlite:///" + profile.db_path.resolve().as_posix() and env["APP_ENV"] == "prod" and env["DATA_KEY"] == keys["DATA_KEY"]
    assert Path(env["BACKUP_DIR"]).is_dir() and Path(env["AUDIO_DIR"]).is_dir() and Path(env["STT_MODEL_DIR"]) == home / "models"
    assert [p.slug for p in launcher.list_profiles()] == ["대전-시험중학교"]
    second = launcher.create_profile("대전 시험중학교", "b@school.kr", "박지훈", "launch-pass-1234")   # 같은 이름이면 -2, 포트는 다르다
    assert second.slug == "대전-시험중학교-2" and second.port != profile.port

    process = launcher.start_server(profile)
    try:
        assert launcher.is_up(profile.port)
        with urllib.request.urlopen(f"http://127.0.0.1:{profile.port}/api/health", timeout=5) as response:
            assert json.loads(response.read())["env"] == "prod"
        body = "username=seo%40school.kr&password=launch-pass-1234"
        request = urllib.request.Request(f"http://127.0.0.1:{profile.port}/api/auth/login", data=body.encode(), headers={"Content-Type": "application/x-www-form-urlencoded"}, method="POST")
        with urllib.request.urlopen(request, timeout=5) as response:
            assert "access_token" in json.loads(response.read())   # 실행기가 만든 첫 계정으로 로그인된다
        with pytest.raises(urllib.error.HTTPError) as refused:
            urllib.request.urlopen(f"http://127.0.0.1:{profile.port}/docs", timeout=5)
        assert refused.value.code == 404   # prod — API 문서 닫힘
        assert (profile.db_path.parent / "ieumnote.db.server-lock").exists()
    finally:
        launcher.stop_server(process)
    assert process.poll() is not None and not launcher.is_up(profile.port)
    assert "launch-pass" not in (profile.folder / "server.log").read_text(encoding="utf-8", errors="replace")


@windows_only
def test_gui_builds_without_mainloop(home):
    import tkinter as tk
    window = tk.Tk()
    window.withdraw()
    try:
        state = launcher.build_gui(window)
        window.update()
        assert state["process"] is None and state["listbox"].size() == 0 and "새 학교" in state["status"].cget("text")
        launcher.create_profile("창 시험학교", "gui@school.kr", "창", "launch-pass-1234")
        state["refresh"]()
        assert state["listbox"].size() == 1 and "창 시험학교" in state["listbox"].get(0)
    finally:
        window.destroy()
