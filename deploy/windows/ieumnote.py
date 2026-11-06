"""이음노트 (F16-b, 결정 85): 바탕화면 아이콘이 여는 파일 — 창 없이 서버를 켜고 이음노트 창(Edge 앱 창)을 연다. 실행기 창은 없다.

하는 일: 켤 학교 고르기(current.json → 하나뿐이면 그것 → 없으면 '우리 학교'를 만든다) → 이행(alembic upgrade head) → 서버(uvicorn) → 창 열기.
그 뒤엔 조용히 지킨다 — 창을 모두 닫으면 서버를 끄고 끝난다. 학교 설정에서 '이 학교로 바꾸기' · '교내망에서 열기'를 누르면 서버가 restart.flag를 두고 꺼지고, 여기서 다시 켠다.
켜진 채 아이콘을 또 누르면 창만 하나 더 연다. 오류는 윈도 메시지 상자 한 줄(server.log에 자세히).

묶음의 맨 위 폴더에 놓인다(backend\\ · frontend\\dist · python\\ · ieumnote.py · ieumnote.ico). 저장소 안(deploy/windows/)에서 그대로 실행해도 된다(backend는 두 단계 위).
학교 폴더 · 비밀키 · 복구 코드 · 가져오기는 backend/app/profiles.py(표준 라이브러리만)에 있고, 학교 설정 화면(routers/system)이 같은 모듈을 쓴다.
명령줄: ieumnote.py [--no-window] [--port N]  (시험 · 서버만 켜 볼 때)"""
import argparse
import os
import shutil
import signal
import subprocess
import sys
import time
import urllib.request
import webbrowser
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = Path(os.environ.get("IEUMNOTE_ROOT") or (HERE if (HERE / "backend").is_dir() else HERE.parents[1]))
os.environ.setdefault("IEUMNOTE_ROOT", str(ROOT))
sys.path.insert(0, str(ROOT / "backend"))
from app import profiles  # noqa: E402  — 표준 라이브러리만 쓰는 모듈(비밀키 없이 들여온다)

HEALTH_WAIT = 90   # 서버가 뜨기를 기다리는 초(처음엔 이행 · 모델 올리기로 느릴 수 있다)
IS_WINDOWS = sys.platform == "win32"
QUIET = False      # --no-window(시험)면 메시지 상자 대신 표준 오류로
STOP_TOKEN = __import__("secrets").token_urlsafe(24)   # 이 부팅의 서버를 곱게 끄는 비밀 — 환경변수로만 넘긴다


def alert(text: str) -> None:
    """실행기 창이 없으니 오류는 윈도 메시지 상자 한 줄로"""
    if IS_WINDOWS and not QUIET:
        import ctypes
        ctypes.windll.user32.MessageBoxW(None, text, "이음노트", 0x10)
    else:
        print(text, file=sys.stderr)


# ── 서버 ──
_JOBS: list = []   # 잡 오브젝트 핸들 — 이 프로세스가 끝나면 닫히고, 묶인 서버가 같이 끝난다


def bind_job(process: subprocess.Popen):
    """윈도 잡 오브젝트(KILL_ON_JOB_CLOSE)에 자식을 묶는다 — 부팅 파일이 콘솔 닫힘 · 강제 종료로 죽어도 서버가 남지 않게. 윈도가 아니면 None"""
    if not IS_WINDOWS:
        return None
    import ctypes
    import ctypes.wintypes
    kernel = ctypes.windll.kernel32
    job = kernel.CreateJobObjectW(None, None)
    if not job:
        return None

    class JobLimit(ctypes.Structure):
        _fields_ = [("PerProcessUserTimeLimit", ctypes.c_int64), ("PerJobUserTimeLimit", ctypes.c_int64), ("LimitFlags", ctypes.wintypes.DWORD),
                    ("MinimumWorkingSetSize", ctypes.c_size_t), ("MaximumWorkingSetSize", ctypes.c_size_t), ("ActiveProcessLimit", ctypes.wintypes.DWORD),
                    ("Affinity", ctypes.c_size_t), ("PriorityClass", ctypes.wintypes.DWORD), ("SchedulingClass", ctypes.wintypes.DWORD)]

    class JobLimitEx(ctypes.Structure):
        _fields_ = [("BasicLimitInformation", JobLimit), ("IoInfo", ctypes.c_uint64 * 6), ("ProcessMemoryLimit", ctypes.c_size_t), ("JobMemoryLimit", ctypes.c_size_t),
                    ("PeakProcessMemoryUsed", ctypes.c_size_t), ("PeakJobMemoryUsed", ctypes.c_size_t)]
    info = JobLimitEx()
    info.BasicLimitInformation.LimitFlags = 0x2000   # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
    kernel.SetInformationJobObject(job, 9, ctypes.byref(info), ctypes.sizeof(info))   # JobObjectExtendedLimitInformation
    kernel.AssignProcessToJobObject(job, int(process._handle))
    return job


def is_up(port: int) -> bool:
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/health", timeout=2) as response:
            return response.status == 200
    except Exception:
        return False


def start_server(profile: profiles.Profile, port: int) -> subprocess.Popen:
    """서버를 켜고 /api/health가 답할 때까지 기다린다. 켜기 전에 이행(alembic upgrade head) — 새 판을 깔아도 표가 따라온다."""
    env = profile.env()
    env["IEUMNOTE_PORT"] = str(port)
    env["IEUMNOTE_STOP_TOKEN"] = STOP_TOKEN   # 창을 다 닫았을 때 /api/system/shutdown 으로 곱게 끄기 위한 비밀(이 부팅마다 새로)
    done = profiles.run_backend(["-m", "alembic", "upgrade", "head"], env)
    if done.returncode != 0:
        raise RuntimeError("표를 맞추지 못했습니다(alembic): " + (done.stderr or done.stdout)[-800:])
    host = "0.0.0.0" if profile.lan else "127.0.0.1"
    flags = (subprocess.CREATE_NO_WINDOW | subprocess.CREATE_NEW_PROCESS_GROUP) if IS_WINDOWS else 0
    log = open(profile.folder / "server.log", "a", encoding="utf-8")
    process = subprocess.Popen([str(profiles.python_exe()), "-m", "uvicorn", "app.main:app", "--host", host, "--port", str(port)],
                               cwd=profiles.backend_dir(), env=env, stdout=log, stderr=subprocess.STDOUT, creationflags=flags)
    _JOBS.append(bind_job(process))   # 이 부팅 파일이 어떻게 끝나든(창을 닫음 · 강제 종료) 서버도 같이 끝난다 — 고아 서버가 폴더를 붙들지 않게(F16-d)
    for _ in range(HEALTH_WAIT * 2):
        if process.poll() is not None:
            raise RuntimeError(f"서버가 바로 꺼졌습니다 — {profile.folder / 'server.log'} 끝부분을 보세요.")
        if is_up(port):
            return process
        time.sleep(0.5)
    stop_server(process, port)
    raise RuntimeError("서버가 제때 뜨지 않았습니다.")


def stop_server(process: subprocess.Popen, port: int | None = None) -> None:
    """곱게 끈다 — 서버에 /api/system/shutdown(이 부팅의 비밀)을 보내면 lifespan이 엔진을 끄고 잠금을 푼다(창 없이 켠 프로세스엔 콘솔이 없어 Ctrl+Break는 닿지 않는다).
    10초 안에 안 꺼지면 강제로(잡 오브젝트에 묶여 있어 엔진도 같이 끝난다)."""
    if process.poll() is not None:
        return
    asked = False
    if port is not None:
        try:
            request = urllib.request.Request(f"http://127.0.0.1:{port}/api/system/shutdown", data=b"", headers={"X-Stop-Token": STOP_TOKEN}, method="POST")
            with urllib.request.urlopen(request, timeout=3) as response:
                asked = response.status == 202
        except Exception:
            asked = False
    try:
        if not asked:
            process.send_signal(signal.CTRL_BREAK_EVENT if IS_WINDOWS else signal.SIGTERM)
        process.wait(timeout=10)
    except Exception:
        process.kill()
        process.wait(timeout=5)


# ── 창 ──
def edge_path() -> Path | None:
    """Edge 실행 파일 — 앱 창(주소창 · 탭 없는 창)으로 열기 위해. 레지스트리 App Paths → 흔한 두 폴더"""
    if not IS_WINDOWS:
        return None
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\msedge.exe") as key:
            found = Path(winreg.QueryValue(key, None))
            if found.is_file():
                return found
    except OSError:
        pass
    for base in (os.environ.get("ProgramFiles(x86)"), os.environ.get("ProgramFiles")):
        if base and (Path(base) / "Microsoft/Edge/Application/msedge.exe").is_file():
            return Path(base) / "Microsoft/Edge/Application/msedge.exe"
    return None


def app_window_command(url: str) -> list[str] | None:
    """다른 상담 도구처럼 제 창으로: Edge 앱 모드(--app — 주소창 · 탭 없이 제목 표시줄만). 프로필은 %LOCALAPPDATA%\\ieumnote\\window —
    상담사가 쓰는 Edge와 섞이지 않고, 창을 모두 닫으면 그 Edge 프로세스가 끝나 서버도 끌 수 있다. Edge가 없으면 None(기본 브라우저로)"""
    edge = edge_path()
    if edge is None:
        return None
    return [str(edge), f"--app={url}", f"--user-data-dir={profiles.home_dir() / 'window'}", "--window-size=1280,900", "--no-first-run", "--no-default-browser-check",
            "--disable-background-mode", "--disable-extensions"]


def open_window(url: str) -> subprocess.Popen | None:
    """창을 연다 — Edge 앱 창이면 그 프로세스(창을 다 닫으면 끝난다)를 돌려주고, 기본 브라우저면 None(지켜볼 수 없다)"""
    command = app_window_command(url)
    if command is None:
        webbrowser.open(url)
        return None
    try:
        return subprocess.Popen(command, close_fds=True)
    except OSError:
        webbrowser.open(url)
        return None


# ── 흐름 ──
def main(argv: list[str] | None = None, *, until=None) -> int:
    """until: 시험이 주는 threading.Event — 켜지면 서버를 끄고 끝난다"""
    global QUIET
    parser = argparse.ArgumentParser(prog="ieumnote.py", description="이음노트 — 서버를 켜고 창을 연다")
    parser.add_argument("--no-window", action="store_true", help="창을 열지 않는다(시험)")
    parser.add_argument("--port", type=int, default=int(os.environ.get("IEUMNOTE_PORT") or 0), help="포트(기본은 학교 프로필의 포트)")
    args = parser.parse_args(argv)
    QUIET = args.no_window
    try:
        profile = profiles.choose_profile()
        if profile is None:   # 설치 직후 — 학교를 만들어 두면 첫 등록 화면이 뜬다
            profile = profiles.create_profile(profiles.DEFAULT_SCHOOL)
            profiles.write_current(profile.slug)
    except Exception as error:
        alert(f"학교 폴더를 준비하지 못했습니다.\n{error}")
        return 1
    port = args.port or profile.port
    url = f"http://127.0.0.1:{port}/"
    if is_up(port):   # 이미 켜져 있다(아이콘을 또 눌렀다) — 창만 하나 더
        if not args.no_window:
            open_window(url)
        return 0
    try:
        process = start_server(profile, port)
    except Exception as error:
        alert(f"{profile.name}을(를) 켜지 못했습니다.\n{error}")
        return 1
    print("켜짐:", url, flush=True)
    window = None if args.no_window else open_window(url)
    opened_at = time.monotonic()
    try:
        while True:
            time.sleep(0.5)
            if until is not None and until.is_set():
                stop_server(process, port)
                return 0
            code = process.poll()
            if code is not None:
                if profiles.restart_requested():   # 학교 바꾸기 · 교내망 설정 — 다시 켠다(화면은 스스로 새로고침)
                    profiles.clear_restart()
                    profile = profiles.choose_profile() or profile
                    gone = profiles.take_cleanup()   # 백업에서 복원한 직후 — 비어 있던 '우리 학교' 폴더를 지운다(F16-c)
                    if gone and gone != profile.slug:
                        shutil.rmtree(profiles.profiles_dir() / gone, ignore_errors=True)
                    try:
                        process = start_server(profile, port)
                    except Exception as error:
                        alert(f"{profile.name}을(를) 다시 켜지 못했습니다.\n{error}")
                        return 1
                    print("다시 켜짐:", profile.name, flush=True)
                    continue
                if code != 0:
                    alert(f"서버가 꺼졌습니다(코드 {code}) — {profile.folder / 'server.log'} 끝부분을 보세요.")
                return code
            if window is not None and window.poll() is not None:
                if time.monotonic() - opened_at < 5:   # 금방 끝났다 = 이미 떠 있던 Edge에 창을 넘겼다 — 창을 지켜볼 수 없으니 서버는 둔다
                    window = None
                    continue
                stop_server(process, port)   # 창을 모두 닫았다 — 서버도 끈다
                return 0
    except KeyboardInterrupt:
        stop_server(process, port)
        return 0


if __name__ == "__main__":
    sys.exit(main())
