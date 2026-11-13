"""학교 프로필(app/profiles.py) · 부팅 파일(deploy/windows/ieumnote.py) — F14-b → F16-b: 폴더 이름 · 빈 포트 · DPAPI 잠금 · 새 학교(표) · 환경변수 · 서버 켜고 끄기(진짜 uvicorn, 임시 프로필 폴더)
· 복구 코드 · 가져오기 · 지금 학교(current.json) · 다시 켜기 표시 · 부팅 흐름(첫 실행 '우리 학교' → 등록 → 학교 바꾸기 → 다시 켜짐 → 이미 켜져 있으면 바로 끝).
앱의 기본 DB · 개발 .env는 건드리지 않는다(IEUMNOTE_HOME을 임시 폴더로, 파이썬은 이 시험의 파이썬)."""
import importlib.util
import json
import os
import sys
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

import pytest

from app import profiles

ROOT = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location("ieumnote_boot", ROOT / "deploy" / "windows" / "ieumnote.py")
boot = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(boot)
windows_only = pytest.mark.skipif(sys.platform != "win32", reason="DPAPI는 윈도에서만")


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("IEUMNOTE_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("IEUMNOTE_ROOT", str(ROOT))
    monkeypatch.setenv("IEUMNOTE_PYTHON", sys.executable)
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.delenv("IEUMNOTE_PROFILE", raising=False)
    monkeypatch.delenv("IEUMNOTE_PORT", raising=False)
    return tmp_path / "home"


def get_json(url: str, token: str | None = None) -> dict:
    request = urllib.request.Request(url, headers={"Authorization": "Bearer " + token} if token else {})
    with urllib.request.urlopen(request, timeout=5) as response:
        return json.loads(response.read())


def post_json(url: str, body: dict, token: str | None = None) -> tuple[int, dict]:
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = "Bearer " + token
    request = urllib.request.Request(url, data=json.dumps(body).encode(), headers=headers, method="POST")
    with urllib.request.urlopen(request, timeout=10) as response:
        raw = response.read()
        return response.status, (json.loads(raw) if raw else {})


def login(port: int, email: str, password: str) -> str:
    body = f"username={email}&password={password}".encode()
    request = urllib.request.Request(f"http://127.0.0.1:{port}/api/auth/login", data=body, headers={"Content-Type": "application/x-www-form-urlencoded"}, method="POST")
    with urllib.request.urlopen(request, timeout=5) as response:
        return json.loads(response.read())["access_token"]


def test_slug_and_port():
    assert profiles.slugify(" 대전 ○○중학교! ") == "대전-중학교" and profiles.slugify("///") == "school" and len(profiles.slugify("가" * 80)) == 40
    port = profiles.free_port(taken={profiles.FIRST_PORT})
    assert port != profiles.FIRST_PORT and port > profiles.FIRST_PORT


@windows_only
def test_dpapi_round_trip():
    sealed = profiles.protect(b"secret-bytes")
    assert sealed != b"secret-bytes" and b"secret-bytes" not in sealed and profiles.unprotect(sealed) == b"secret-bytes"
    with pytest.raises(OSError):
        profiles.unprotect(b"not a dpapi blob")


@windows_only
def test_new_school_then_start_and_stop(home):
    profile = profiles.create_profile("대전 시험중학교")
    assert profile.slug == "대전-시험중학교" and profile.folder == home / "profiles" / "대전-시험중학교" and profile.db_path.is_file()
    raw = (profile.folder / "secret.bin").read_bytes()
    keys = profile.secrets()
    assert set(keys) == {"JWT_SECRET", "DATA_KEY"} and keys["DATA_KEY"].encode() not in raw and keys["JWT_SECRET"].encode() not in raw   # 평문은 디스크에 없다
    env = profile.env()
    assert env["DATABASE_URL"] == "sqlite:///" + profile.db_path.resolve().as_posix() and env["APP_ENV"] == "prod" and env["DATA_KEY"] == keys["DATA_KEY"]
    assert Path(env["BACKUP_DIR"]).is_dir() and Path(env["AUDIO_DIR"]).is_dir() and Path(env["STT_MODEL_DIR"]) == home / "models"
    assert env["IEUMNOTE_PROFILE"] == profile.slug and env["IEUMNOTE_HOME"] == str(home) and env["IEUMNOTE_PORT"] == str(profile.port)   # 서버가 '이 PC의 학교'를 다루는 데 쓴다
    assert [p.slug for p in profiles.list_profiles()] == ["대전-시험중학교"]
    second = profiles.create_profile("대전 시험중학교")   # 같은 이름이면 -2, 포트는 다르다
    assert second.slug == "대전-시험중학교-2" and second.port != profile.port

    process = boot.start_server(profile, profile.port)
    try:
        assert boot.is_up(profile.port)
        assert get_json(f"http://127.0.0.1:{profile.port}/api/health")["env"] == "prod"
        assert get_json(f"http://127.0.0.1:{profile.port}/api/setup") == {"needed": True, "school": ""}   # 설치 직후 — 첫 등록 화면
        status, body = post_json(f"http://127.0.0.1:{profile.port}/api/setup", {"school_name": "대전 시험중학교", "email": "Seo@School.kr", "name": "김서연", "password": "launch-pass-1234"})
        assert status == 201 and body["recovery_code"] == keys["DATA_KEY"]   # 첫 등록 응답의 복구 코드 = DPAPI에서 푼 DATA_KEY
        token = login(profile.port, "seo%40school.kr", "launch-pass-1234")
        status, _ = post_json(f"http://127.0.0.1:{profile.port}/api/students", {"name": "가나다", "grade": 2, "class_no": 1, "number": 7}, token)
        assert status == 201   # 학생 하나 — 암호 칸이 생겨 복구 코드 검증(check_encryption)이 뜻을 가진다
        state = get_json(f"http://127.0.0.1:{profile.port}/api/system/state", token)
        assert state["installed"] and state["school"]["slug"] == profile.slug and state["lan_url"] is None and state["stt"]["ready"] is False   # 설치형 — 학교 설정에 '이 PC의 학교' 칸
        with pytest.raises(urllib.error.HTTPError) as refused:
            urllib.request.urlopen(f"http://127.0.0.1:{profile.port}/openapi.json", timeout=5)
        assert refused.value.code == 404   # prod: API 문서 닫힘. 문서의 원본(주소 목록)으로 확인한다. frontend/dist가 있는 PC에서는 /docs 주소를 화면(index.html)이 받아 404가 아니다 (F22-c)
        assert (profile.db_path.parent / "ieumnote.db.server-lock").exists()
    finally:
        boot.stop_server(process)
    assert process.poll() is not None and not boot.is_up(profile.port)
    assert "launch-pass" not in (profile.folder / "server.log").read_text(encoding="utf-8", errors="replace")

    # 복구 코드 · 학교 가져오기 (F14-c): 코드 = DATA_KEY, 옮겨 온 DB + 코드로 새 프로필(토큰 비밀은 새것), 같은 계정으로 로그인된다
    code = profiles.recovery_code(profile)
    assert code == keys["DATA_KEY"] and profiles.RECOVERY_CODE.match(code)
    moved = profiles.import_profile("옮긴 학교", code, profile.db_path)
    assert moved.slug == "옮긴-학교" and moved.verified and moved.secrets()["DATA_KEY"] == code and moved.secrets()["JWT_SECRET"] != keys["JWT_SECRET"] and moved.port not in (profile.port, second.port)
    process = boot.start_server(moved, moved.port)
    try:
        assert login(moved.port, "seo%40school.kr", "launch-pass-1234")
    finally:
        boot.stop_server(process)
    with pytest.raises(RuntimeError, match="복구 코드가 이 DB의 키가 아닙니다"):
        profiles.import_profile("틀린 코드", "A" * 43, profile.db_path)
    assert not (home / "profiles" / "틀린-코드").exists()   # 반쯤 만든 폴더를 남기지 않는다
    with pytest.raises(ValueError, match="모양"):
        profiles.import_profile("짧은 코드", "short", profile.db_path)
    with pytest.raises(ValueError, match="찾을 수 없습니다"):
        profiles.import_profile("없는 파일", code, home / "nope.db")
    empty = profiles.import_profile("빈 학교", "B" * 43, second.db_path)   # 학생이 없는 DB — 키를 검증할 암호문이 없어 받되 verified는 거짓
    assert not empty.verified and empty.db_path.is_file()


@windows_only
def test_current_and_restart_flag(home, monkeypatch):
    """지금 학교(current.json)와 다시 켜기 표시 — 부팅 파일과 서버가 주고받는 두 파일"""
    assert profiles.choose_profile() is None and profiles.read_current() is None
    first = profiles.create_profile("나 학교")
    second = profiles.create_profile("가 학교")
    chosen = profiles.choose_profile()   # 적힌 게 없으면 이름순 첫 학교를 고르고 적는다
    assert chosen.slug == "가-학교" and profiles.read_current() == "가-학교"
    profiles.write_current(first.slug)
    assert profiles.choose_profile().slug == first.slug and profiles.find_profile("없는-학교") is None and profiles.find_profile("../x") is None
    signals = []
    monkeypatch.setattr(profiles, "_signal_self", lambda: signals.append("stop"))
    assert not profiles.restart_requested()
    profiles.request_restart(second.slug, delay=0.05)
    time.sleep(0.5)
    assert profiles.restart_requested() and profiles.read_current() == second.slug and signals == ["stop"]
    profiles.clear_restart()
    assert not profiles.restart_requested()


@windows_only
def test_boot_first_run_switch_and_second_launch(home):
    """부팅 흐름: 학교가 없으면 '우리 학교'를 만들어 켠다 → 첫 등록 → 학교 설정에서 새 학교 · 바꾸기 → 서버가 꺼지고 다시 켜진다(새 학교의 첫 등록 화면) → 켜진 채 또 켜면 바로 0"""
    port = profiles.free_port(start=8200)
    stop = threading.Event()
    result = {}
    thread = threading.Thread(target=lambda: result.setdefault("code", boot.main(["--no-window", "--port", str(port)], until=stop)), daemon=True)
    thread.start()
    try:
        for _ in range(240):
            if boot.is_up(port):
                break
            time.sleep(0.5)
        assert boot.is_up(port)
        assert [p.name for p in profiles.list_profiles()] == [profiles.DEFAULT_SCHOOL] and profiles.read_current() == "우리-학교"   # 첫 실행 — 학교를 만들어 두었다
        assert get_json(f"http://127.0.0.1:{port}/api/setup")["needed"] is True
        assert boot.main(["--no-window", "--port", str(port)]) == 0   # 이미 켜져 있다 → 창만(여기선 없음) 열고 바로 끝
        post_json(f"http://127.0.0.1:{port}/api/setup", {"school_name": "우리 중학교", "email": "a@school.kr", "name": "관리자", "password": "boot-pass-1234"})
        token = login(port, "a%40school.kr", "boot-pass-1234")
        status, made = post_json(f"http://127.0.0.1:{port}/api/system/schools", {"name": "분교"}, token)
        assert status == 201 and made["slug"] == "분교"
        rows = get_json(f"http://127.0.0.1:{port}/api/system/schools", token)
        assert [(r["slug"], r["current"]) for r in rows] == [("분교", False), ("우리-학교", True)]
        status, switched = post_json(f"http://127.0.0.1:{port}/api/system/switch", {"slug": "분교"}, token)
        assert status == 202 and switched["restarting"] is True
        for _ in range(60):   # 꺼졌다가
            if not boot.is_up(port):
                break
            time.sleep(0.5)
        for _ in range(240):   # 다시 켜진다
            if boot.is_up(port):
                break
            time.sleep(0.5)
        assert boot.is_up(port) and profiles.read_current() == "분교" and not profiles.restart_requested()
        assert get_json(f"http://127.0.0.1:{port}/api/setup") == {"needed": True, "school": ""}   # 새 학교 — 첫 등록 화면
        with pytest.raises(urllib.error.HTTPError) as refused:
            get_json(f"http://127.0.0.1:{port}/api/system/state", token)   # 옛 학교의 토큰은 새 학교에서 안 통한다(토큰 비밀이 다르다)
        assert refused.value.code == 401
    finally:
        stop.set()
        thread.join(timeout=30)
    assert result.get("code") == 0 and not boot.is_up(port)


def test_app_window_command(home, monkeypatch):
    """앱 창: Edge가 있으면 --app 명령(프로필은 ieumnote\\window), 없으면 None → 기본 브라우저"""
    monkeypatch.setattr(boot, "edge_path", lambda: Path("C:/fake/Edge/msedge.exe"))
    command = boot.app_window_command("http://127.0.0.1:8100/")
    assert command[0].endswith("msedge.exe") and "--app=http://127.0.0.1:8100/" in command
    assert any(arg.startswith("--user-data-dir=") and arg.endswith("window") and "home" in arg for arg in command)
    monkeypatch.setattr(boot, "edge_path", lambda: None)
    assert boot.app_window_command("http://127.0.0.1:8100/") is None


@windows_only
def test_edge_path_is_a_file_or_none():
    found = boot.edge_path()
    assert found is None or found.is_file()
