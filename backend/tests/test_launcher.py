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
    profile = launcher.create_profile("대전 시험중학교")
    assert profile.slug == "대전-시험중학교" and profile.folder == home / "profiles" / "대전-시험중학교" and profile.db_path.is_file()
    raw = (profile.folder / "secret.bin").read_bytes()
    keys = profile.secrets()
    assert set(keys) == {"JWT_SECRET", "DATA_KEY"} and keys["DATA_KEY"].encode() not in raw and keys["JWT_SECRET"].encode() not in raw   # 평문은 디스크에 없다
    env = profile.env()
    assert env["DATABASE_URL"] == "sqlite:///" + profile.db_path.resolve().as_posix() and env["APP_ENV"] == "prod" and env["DATA_KEY"] == keys["DATA_KEY"]
    assert Path(env["BACKUP_DIR"]).is_dir() and Path(env["AUDIO_DIR"]).is_dir() and Path(env["STT_MODEL_DIR"]) == home / "models"
    assert [p.slug for p in launcher.list_profiles()] == ["대전-시험중학교"]
    second = launcher.create_profile("대전 시험중학교")   # 같은 이름이면 -2, 포트는 다르다
    assert second.slug == "대전-시험중학교-2" and second.port != profile.port

    process = launcher.start_server(profile)
    try:
        assert launcher.is_up(profile.port)
        with urllib.request.urlopen(f"http://127.0.0.1:{profile.port}/api/health", timeout=5) as response:
            assert json.loads(response.read())["env"] == "prod"
        with urllib.request.urlopen(f"http://127.0.0.1:{profile.port}/api/setup", timeout=5) as response:
            assert json.loads(response.read()) == {"needed": True, "school": ""}   # 설치 직후 — 첫 등록 화면
        setup = urllib.request.Request(f"http://127.0.0.1:{profile.port}/api/setup", data=json.dumps({"school_name": "대전 시험중학교", "email": "Seo@School.kr", "name": "김서연", "password": "launch-pass-1234"}).encode(),
                                       headers={"Content-Type": "application/json"}, method="POST")
        with urllib.request.urlopen(setup, timeout=5) as response:
            assert json.loads(response.read())["recovery_code"] == keys["DATA_KEY"]   # 첫 등록 응답의 복구 코드 = DPAPI에서 푼 DATA_KEY
        body = "username=seo%40school.kr&password=launch-pass-1234"
        request = urllib.request.Request(f"http://127.0.0.1:{profile.port}/api/auth/login", data=body.encode(), headers={"Content-Type": "application/x-www-form-urlencoded"}, method="POST")
        with urllib.request.urlopen(request, timeout=5) as response:
            token = json.loads(response.read())["access_token"]   # 첫 등록한 계정으로 로그인된다
        student = urllib.request.Request(f"http://127.0.0.1:{profile.port}/api/students", data=json.dumps({"name": "가나다", "grade": 2, "class_no": 1, "number": 7}).encode(),
                                         headers={"Content-Type": "application/json", "Authorization": "Bearer " + token}, method="POST")
        with urllib.request.urlopen(student, timeout=5) as response:
            assert response.status == 201   # 학생 하나 — 암호 칸이 생겨 복구 코드 검증(check_encryption)이 뜻을 가진다
        with pytest.raises(urllib.error.HTTPError) as refused:
            urllib.request.urlopen(f"http://127.0.0.1:{profile.port}/docs", timeout=5)
        assert refused.value.code == 404   # prod — API 문서 닫힘
        assert (profile.db_path.parent / "ieumnote.db.server-lock").exists()
    finally:
        launcher.stop_server(process)
    assert process.poll() is not None and not launcher.is_up(profile.port)
    assert "launch-pass" not in (profile.folder / "server.log").read_text(encoding="utf-8", errors="replace")

    # 복구 코드 · 학교 가져오기 (F14-c): 코드 = DATA_KEY, 옮겨 온 DB + 코드로 새 프로필(토큰 비밀은 새것), 같은 계정으로 로그인된다
    code = launcher.recovery_code(profile)
    assert code == keys["DATA_KEY"] and launcher.RECOVERY_CODE.match(code)
    moved = launcher.import_profile("옮긴 학교", code, profile.db_path)
    assert moved.slug == "옮긴-학교" and moved.verified and moved.secrets()["DATA_KEY"] == code and moved.secrets()["JWT_SECRET"] != keys["JWT_SECRET"] and moved.port not in (profile.port, second.port)
    process = launcher.start_server(moved)
    try:
        request = urllib.request.Request(f"http://127.0.0.1:{moved.port}/api/auth/login", data=body.encode(), headers={"Content-Type": "application/x-www-form-urlencoded"}, method="POST")
        with urllib.request.urlopen(request, timeout=5) as response:
            assert "access_token" in json.loads(response.read())
    finally:
        launcher.stop_server(process)
    with pytest.raises(RuntimeError, match="복구 코드가 이 DB의 키가 아닙니다"):
        launcher.import_profile("틀린 코드", "A" * 43, profile.db_path)
    assert not (home / "profiles" / "틀린-코드").exists()   # 반쯤 만든 폴더를 남기지 않는다
    with pytest.raises(ValueError, match="모양"):
        launcher.import_profile("짧은 코드", "short", profile.db_path)
    with pytest.raises(ValueError, match="찾을 수 없습니다"):
        launcher.import_profile("없는 파일", code, home / "nope.db")
    empty = launcher.import_profile("빈 학교", "B" * 43, second.db_path)   # 학생이 없는 DB — 키를 검증할 암호문이 없어 받되 verified는 거짓
    assert not empty.verified and empty.db_path.is_file()


def test_app_window_command(home, monkeypatch):
    """앱 창(F16): Edge가 있으면 --app 명령(프로필은 ieumnote\\window), 없으면 None → 기본 브라우저"""
    monkeypatch.setattr(launcher, "edge_path", lambda: launcher.Path("C:/fake/Edge/msedge.exe"))
    command = launcher.app_window_command("http://127.0.0.1:8100/")
    assert command[0].endswith("msedge.exe") and "--app=http://127.0.0.1:8100/" in command
    assert any(arg.startswith("--user-data-dir=") and arg.endswith("window") and "home" in arg for arg in command)
    monkeypatch.setattr(launcher, "edge_path", lambda: None)
    assert launcher.app_window_command("http://127.0.0.1:8100/") is None


@windows_only
def test_edge_path_is_a_file_or_none():
    found = launcher.edge_path()
    assert found is None or found.is_file()


@windows_only
def test_gui_builds_without_mainloop(home):
    import tkinter as tk
    window = tk.Tk()
    window.withdraw()
    try:
        state = launcher.build_gui(window)
        window.update()
        assert state["process"] is None and state["listbox"].size() == 0 and "새 학교" in state["status"].cget("text")
        launcher.create_profile("창 시험학교")
        state["refresh"]()
        assert state["listbox"].size() == 1 and "창 시험학교" in state["listbox"].get(0)
        state["show_recovery"](launcher.list_profiles()[0], first=True)   # 복구 코드 창이 떠서 그려진다
        window.update()
    finally:
        window.destroy()
