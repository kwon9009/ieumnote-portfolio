"""이음노트 실행 파일. 서버를 켜고 화면을 연다.

    python ieumnote.py [--no-window] [--port N]

마이그레이션을 먼저 실행하고, 화면은 Edge 앱 창으로 연다(Edge가 없으면 기본 브라우저).
창을 모두 닫으면 서버도 끈다. 이미 켜져 있으면 창만 하나 더 연다.
학교를 바꾸면 서버가 restart.flag를 남기고 꺼지고, 여기서 다시 켠다.
"""

import argparse
import os
import secrets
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
from app import profiles  # noqa: E402

HEALTH_WAIT = 90  # 초. 처음에는 마이그레이션이 있어 오래 걸릴 수 있다
IS_WINDOWS = sys.platform == "win32"
QUIET = False  # --no-window면 메시지 상자 대신 stderr에 쓴다
# 서버를 끌 때 보내는 토큰. 실행할 때마다 새로 만들고 환경변수로만 넘긴다
STOP_TOKEN = secrets.token_urlsafe(24)


def alert(text: str) -> None:
    """오류를 메시지 상자로 보여 준다."""
    if IS_WINDOWS and not QUIET:
        import ctypes

        ctypes.windll.user32.MessageBoxW(None, text, "이음노트", 0x10)
    else:
        print(text, file=sys.stderr)


_JOBS: list = []  # 이 프로세스가 끝나면 핸들이 닫히면서 서버도 함께 끝난다


def bind_job(process: subprocess.Popen):
    """자식 프로세스를 잡 오브젝트(KILL_ON_JOB_CLOSE)에 넣는다.

    이 프로그램이 강제로 종료돼도 서버가 남지 않는다. Windows가 아니면 None.
    """
    if not IS_WINDOWS:
        return None
    import ctypes
    import ctypes.wintypes

    kernel = ctypes.windll.kernel32
    job = kernel.CreateJobObjectW(None, None)
    if not job:
        return None

    class JobLimit(ctypes.Structure):
        _fields_ = [
            ("PerProcessUserTimeLimit", ctypes.c_int64),
            ("PerJobUserTimeLimit", ctypes.c_int64),
            ("LimitFlags", ctypes.wintypes.DWORD),
            ("MinimumWorkingSetSize", ctypes.c_size_t),
            ("MaximumWorkingSetSize", ctypes.c_size_t),
            ("ActiveProcessLimit", ctypes.wintypes.DWORD),
            ("Affinity", ctypes.c_size_t),
            ("PriorityClass", ctypes.wintypes.DWORD),
            ("SchedulingClass", ctypes.wintypes.DWORD),
        ]

    class JobLimitEx(ctypes.Structure):
        _fields_ = [
            ("BasicLimitInformation", JobLimit),
            ("IoInfo", ctypes.c_uint64 * 6),
            ("ProcessMemoryLimit", ctypes.c_size_t),
            ("JobMemoryLimit", ctypes.c_size_t),
            ("PeakProcessMemoryUsed", ctypes.c_size_t),
            ("PeakJobMemoryUsed", ctypes.c_size_t),
        ]

    info = JobLimitEx()
    info.BasicLimitInformation.LimitFlags = 0x2000  # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
    # JobObjectExtendedLimitInformation
    kernel.SetInformationJobObject(job, 9, ctypes.byref(info), ctypes.sizeof(info))
    kernel.AssignProcessToJobObject(job, int(process._handle))
    return job


def is_up(port: int) -> bool:
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/health", timeout=2) as response:
            return response.status == 200
    except Exception:
        return False


def start_server(profile: profiles.Profile, port: int) -> subprocess.Popen:
    """마이그레이션을 실행하고 서버를 켠 뒤, /api/health가 응답할 때까지 기다린다."""
    env = profile.env()
    env["IEUMNOTE_PORT"] = str(port)
    env["IEUMNOTE_STOP_TOKEN"] = STOP_TOKEN
    done = profiles.run_backend(["-m", "alembic", "upgrade", "head"], env)
    if done.returncode != 0:
        raise RuntimeError("표를 맞추지 못했습니다(alembic): " + (done.stderr or done.stdout)[-800:])
    host = "0.0.0.0" if profile.lan else "127.0.0.1"
    flags = (subprocess.CREATE_NO_WINDOW | subprocess.CREATE_NEW_PROCESS_GROUP) if IS_WINDOWS else 0
    log = open(profile.folder / "server.log", "a", encoding="utf-8")
    process = subprocess.Popen(
        [str(profiles.python_exe()), "-m", "uvicorn", "app.main:app", "--host", host, "--port", str(port)],
        cwd=profiles.backend_dir(),
        env=env,
        stdout=log,
        stderr=subprocess.STDOUT,
        creationflags=flags,
    )
    _JOBS.append(bind_job(process))
    for _ in range(HEALTH_WAIT * 2):
        if process.poll() is not None:
            raise RuntimeError(f"서버가 바로 꺼졌습니다. {profile.folder / 'server.log'} 끝부분을 보세요.")
        if is_up(port):
            return process
        time.sleep(0.5)
    stop_server(process, port)
    raise RuntimeError("서버가 제때 뜨지 않았습니다.")


def stop_server(process: subprocess.Popen, port: int | None = None) -> None:
    """서버에 종료를 요청하고, 10초 안에 꺼지지 않으면 강제로 종료한다.

    창 없이 켠 프로세스에는 Ctrl+Break가 가지 않아 /api/system/shutdown을 쓴다.
    """
    if process.poll() is not None:
        return
    asked = False
    if port is not None:
        try:
            request = urllib.request.Request(
                f"http://127.0.0.1:{port}/api/system/shutdown",
                data=b"",
                headers={"X-Stop-Token": STOP_TOKEN},
                method="POST",
            )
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


def edge_path() -> Path | None:
    """Edge의 위치. 레지스트리에 없으면 기본 설치 폴더에서 찾는다."""
    if not IS_WINDOWS:
        return None
    try:
        import winreg

        with winreg.OpenKey(
            winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\msedge.exe"
        ) as key:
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
    """Edge를 앱 모드(주소창과 탭이 없는 창)로 여는 명령. Edge가 없으면 None.

    프로필 폴더를 따로 써서 평소에 쓰는 Edge와 섞이지 않고, 창을 모두 닫으면 프로세스가 끝난다.
    """
    edge = edge_path()
    if edge is None:
        return None
    return [
        str(edge),
        f"--app={url}",
        f"--user-data-dir={profiles.home_dir() / 'window'}",
        "--window-size=1280,900",
        "--no-first-run",
        "--no-default-browser-check",
        "--disable-background-mode",
        "--disable-extensions",
    ]


def open_window(url: str) -> subprocess.Popen | None:
    """화면을 연다. 기본 브라우저로 열면 언제 닫히는지 알 수 없어 None을 돌려준다."""
    command = app_window_command(url)
    if command is None:
        webbrowser.open(url)
        return None
    try:
        return subprocess.Popen(command, close_fds=True)
    except OSError:
        webbrowser.open(url)
        return None


def main(argv: list[str] | None = None, *, until=None) -> int:
    """until은 테스트에서 서버를 끄는 데 쓰는 threading.Event."""
    global QUIET
    parser = argparse.ArgumentParser(prog="ieumnote.py", description="이음노트: 서버를 켜고 창을 연다")
    parser.add_argument("--no-window", action="store_true", help="창을 열지 않는다(시험)")
    parser.add_argument(
        "--port", type=int, default=int(os.environ.get("IEUMNOTE_PORT") or 0), help="포트(기본은 학교 프로필의 포트)"
    )
    args = parser.parse_args(argv)
    QUIET = args.no_window
    try:
        profile = profiles.choose_profile()
        if profile is None:  # 설치한 직후. 학교가 있어야 첫 등록 화면이 나온다
            profile = profiles.create_profile(profiles.DEFAULT_SCHOOL)
            profiles.write_current(profile.slug)
    except Exception as error:
        alert(f"학교 폴더를 준비하지 못했습니다.\n{error}")
        return 1
    port = args.port or profile.port
    url = f"http://127.0.0.1:{port}/"
    if is_up(port):  # 이미 켜져 있으면 창만 하나 더 연다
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
                if profiles.restart_requested():  # 학교나 교내망 설정을 바꾼 경우
                    profiles.clear_restart()
                    profile = profiles.choose_profile() or profile
                    gone = profiles.take_cleanup()  # 백업으로 복원한 뒤 남은 빈 학교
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
                    alert(f"서버가 꺼졌습니다(코드 {code}). {profile.folder / 'server.log'} 끝부분을 보세요.")
                return code
            if window is not None and window.poll() is not None:
                # 이미 떠 있던 Edge로 창이 넘어가면 바로 끝난다. 이때는 서버를 그대로 둔다
                if time.monotonic() - opened_at < 5:
                    window = None
                    continue
                stop_server(process, port)
                return 0
    except KeyboardInterrupt:
        stop_server(process, port)
        return 0


if __name__ == "__main__":
    sys.exit(main())
