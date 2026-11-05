"""이음노트 실행기 (F14-b, 결정 24 · 84): 상담사 PC에서 학교를 골라 서버를 켜고 브라우저를 연다 — 표준 라이브러리만(tkinter · ctypes · subprocess).

학교마다 프로필 하나: %LOCALAPPDATA%\\ieumnote\\profiles\\<이름>\\ 에 DB(ieumnote.db) · 백업(backups) · 음성(audio) · 설정(profile.json) · 비밀키(secret.bin).
비밀키(JWT_SECRET · DATA_KEY)는 윈도 DPAPI(이 윈도 계정만 풀 수 있다)로 잠가 secret.bin에 두고, 서버를 켤 때 풀어 환경변수로만 넘긴다 — 평문 .env는 없다.
서버는 한 번에 하나(결정 24 — 동시 실행 금지), 프로필마다 포트가 다르고 토큰 비밀이 달라 학교를 바꾸면 다시 로그인하게 된다.
'교내망에서 열기'를 켜면 0.0.0.0에 묶어 같은 교내망의 태블릿 · 컴퓨터실 PC가 /go(다른 기기 실시 · 학급 실시)에 닿는다 — HTTP(교내망 HTTPS는 결정 84, 정식 배포 뒤).
음성 인식 모델은 프로필과 상관없이 %LOCALAPPDATA%\\ieumnote\\models 에 하나.

배포 묶음(build_release.ps1)의 맨 위 폴더에 놓인다: backend\\(.venv는 install.ps1이 만든다) · frontend\\dist · launcher.py · 이음노트.bat.
저장소 안(deploy/windows/)에서 그대로 실행해도 된다(backend는 두 단계 위).
명령줄: launcher.py list | new --name 학교 --email … --counselor 이름 --password-env 변수 | start 폴더이름 [--lan] [--no-browser] | 창(인자 없음)."""
import argparse
import ctypes
import ctypes.wintypes
import json
import os
import re
import secrets
import signal
import socket
import subprocess
import sys
import time
import urllib.request
import webbrowser
from datetime import datetime
from pathlib import Path

ENTROPY = b"ieumnote/profile/v1"
FIRST_PORT = 8100
HEALTH_WAIT = 90   # 서버가 뜨기를 기다리는 초(처음엔 이행 · 모델 올리기로 느릴 수 있다)
IS_WINDOWS = sys.platform == "win32"


# ── 자리 ──
def root_dir() -> Path:
    """배포 묶음의 맨 위 폴더(backend · frontend/dist가 있는 곳). 저장소 안이면 두 단계 위."""
    forced = os.environ.get("IEUMNOTE_ROOT")
    if forced:
        return Path(forced)
    here = Path(__file__).resolve().parent
    return here if (here / "backend").is_dir() else here.parents[1]


def backend_dir() -> Path:
    return root_dir() / "backend"


def python_exe() -> Path:
    forced = os.environ.get("IEUMNOTE_PYTHON")
    if forced:
        return Path(forced)
    return backend_dir() / ".venv" / ("Scripts/python.exe" if IS_WINDOWS else "bin/python")


def dist_dir() -> Path:
    return root_dir() / "frontend" / "dist"


def home_dir() -> Path:
    forced = os.environ.get("IEUMNOTE_HOME")
    if forced:
        return Path(forced)
    base = os.environ.get("LOCALAPPDATA") or str(Path.home())
    return Path(base) / "ieumnote"


def profiles_dir() -> Path:
    return home_dir() / "profiles"


# ── 비밀키(DPAPI) ──
class _Blob(ctypes.Structure):
    _fields_ = [("cbData", ctypes.wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]


def _blob(data: bytes) -> _Blob:
    buffer = ctypes.create_string_buffer(data, len(data))
    return _Blob(len(data), ctypes.cast(buffer, ctypes.POINTER(ctypes.c_char)))


def protect(data: bytes) -> bytes:
    """이 윈도 계정만 풀 수 있게 잠근다(CryptProtectData, 창 없음)."""
    if not IS_WINDOWS:
        raise NotImplementedError("DPAPI는 윈도에서만")
    out = _Blob()
    if not ctypes.windll.crypt32.CryptProtectData(ctypes.byref(_blob(data)), "ieumnote", ctypes.byref(_blob(ENTROPY)), None, None, 0x01, ctypes.byref(out)):
        raise OSError("비밀키를 잠그지 못했습니다(DPAPI).")
    try:
        return ctypes.string_at(out.pbData, out.cbData)
    finally:
        ctypes.windll.kernel32.LocalFree(out.pbData)


def unprotect(data: bytes) -> bytes:
    if not IS_WINDOWS:
        raise NotImplementedError("DPAPI는 윈도에서만")
    out = _Blob()
    if not ctypes.windll.crypt32.CryptUnprotectData(ctypes.byref(_blob(data)), None, ctypes.byref(_blob(ENTROPY)), None, None, 0x01, ctypes.byref(out)):
        raise OSError("비밀키를 풀지 못했습니다 — 이 프로필을 만든 윈도 계정으로 로그인했는지 확인하세요.")
    try:
        return ctypes.string_at(out.pbData, out.cbData)
    finally:
        ctypes.windll.kernel32.LocalFree(out.pbData)


# ── 프로필 ──
def slugify(name: str) -> str:
    """폴더 이름: 한글 · 영문 · 숫자만 남기고 나머지는 '-'. 비면 'school'."""
    slug = re.sub(r"[^0-9A-Za-z가-힣]+", "-", name.strip()).strip("-")[:40]
    return slug or "school"


def free_port(start: int = FIRST_PORT, taken: set[int] = frozenset()) -> int:
    for port in range(start, start + 200):
        if port in taken:
            continue
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
            try:
                probe.bind(("127.0.0.1", port))
            except OSError:
                continue
            return port
    raise RuntimeError("빈 포트가 없습니다.")


class Profile:
    def __init__(self, folder: Path) -> None:
        self.folder = folder
        meta = json.loads((folder / "profile.json").read_text(encoding="utf-8"))
        self.name: str = meta["name"]
        self.port: int = int(meta["port"])
        self.lan: bool = bool(meta.get("lan", False))
        self.created_at: str = meta.get("created_at", "")

    @property
    def slug(self) -> str:
        return self.folder.name

    @property
    def db_path(self) -> Path:
        return self.folder / "ieumnote.db"

    def save(self) -> None:
        (self.folder / "profile.json").write_text(json.dumps({"name": self.name, "port": self.port, "lan": self.lan, "created_at": self.created_at}, ensure_ascii=False, indent=1), encoding="utf-8")

    def secrets(self) -> dict:
        return json.loads(unprotect((self.folder / "secret.bin").read_bytes()).decode("utf-8"))

    def env(self) -> dict:
        """서버 · 명령에 넘길 환경변수 — 비밀키는 여기서만 평문"""
        env = dict(os.environ)
        env.pop("DATABASE_URL", None)
        env.update(self.secrets())
        for sub in ("backups", "audio"):
            (self.folder / sub).mkdir(exist_ok=True)
        (home_dir() / "models").mkdir(parents=True, exist_ok=True)
        env.update({
            "DATABASE_URL": "sqlite:///" + self.db_path.resolve().as_posix(),
            "APP_ENV": "prod",
            "BACKUP_DIR": str(self.folder / "backups"),
            "AUDIO_DIR": str(self.folder / "audio"),
            "STT_MODEL_DIR": str(home_dir() / "models"),
            "PYTHONUTF8": "1",
            "PYTHONDONTWRITEBYTECODE": "1",
        })
        if dist_dir().is_dir():   # 빌드한 화면이 있을 때만(저장소 안에서 API만 켜 보는 시험은 없다)
            env["FRONTEND_DIST"] = str(dist_dir())
        else:
            env.pop("FRONTEND_DIST", None)
        return env


def list_profiles() -> list[Profile]:
    folder = profiles_dir()
    if not folder.is_dir():
        return []
    return sorted((Profile(p) for p in folder.iterdir() if (p / "profile.json").is_file()), key=lambda p: p.name)


def run_backend(args: list[str], env: dict, *, timeout: int = 600) -> subprocess.CompletedProcess:
    return subprocess.run([str(python_exe()), *args], cwd=backend_dir(), env=env, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout,
                          creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))


def create_profile(name: str, email: str, counselor_name: str, password: str) -> Profile:
    """새 학교: 폴더 · 비밀키(DPAPI) · 표(alembic upgrade head) · 첫 상담사 계정"""
    if len(password) < 8:
        raise ValueError("비밀번호는 8자 이상이어야 합니다.")
    base = slugify(name)
    taken = {p.port for p in list_profiles()}
    folder = profiles_dir() / base
    suffix = 2
    while folder.exists():
        folder = profiles_dir() / f"{base}-{suffix}"
        suffix += 1
    folder.mkdir(parents=True)
    keys = {"JWT_SECRET": secrets.token_urlsafe(48), "DATA_KEY": secrets.token_urlsafe(32)}
    (folder / "secret.bin").write_bytes(protect(json.dumps(keys).encode("utf-8")))
    (folder / "profile.json").write_text(json.dumps({"name": name.strip(), "port": free_port(taken=taken), "lan": False, "created_at": datetime.now().isoformat(timespec="seconds")},
                                                    ensure_ascii=False, indent=1), encoding="utf-8")
    profile = Profile(folder)
    env = profile.env()
    done = run_backend(["-m", "alembic", "upgrade", "head"], env)
    if done.returncode != 0:
        raise RuntimeError("표를 만들지 못했습니다(alembic): " + (done.stderr or done.stdout)[-800:])
    env["IEUMNOTE_PASSWORD"] = password
    done = run_backend(["-m", "app.counselor", "add", "--email", email, "--name", counselor_name, "--password-env", "IEUMNOTE_PASSWORD"], env)
    if done.returncode != 0:
        raise RuntimeError("첫 계정을 만들지 못했습니다: " + (done.stderr or done.stdout)[-800:])
    return profile


# ── 서버 ──
def health_url(port: int) -> str:
    return f"http://127.0.0.1:{port}/api/health"


def is_up(port: int) -> bool:
    try:
        with urllib.request.urlopen(health_url(port), timeout=2) as response:
            return response.status == 200
    except Exception:
        return False


def lan_ip() -> str | None:
    """교내망에서 이 PC의 주소(학생 기기가 칠 주소). 바깥으로 나가는 소켓의 출발 주소를 본다 — 실제로 보내지는 않는다."""
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
            probe.connect(("10.255.255.255", 1))
            return probe.getsockname()[0]
    except OSError:
        return None


def start_server(profile: Profile, *, lan: bool = False) -> subprocess.Popen:
    """서버를 켜고 /api/health가 답할 때까지 기다린다. 켜기 전에 이행(alembic upgrade head) — 새 판을 깔아도 표가 따라온다."""
    env = profile.env()
    done = run_backend(["-m", "alembic", "upgrade", "head"], env)
    if done.returncode != 0:
        raise RuntimeError("표를 맞추지 못했습니다(alembic): " + (done.stderr or done.stdout)[-800:])
    host = "0.0.0.0" if lan else "127.0.0.1"
    flags = (subprocess.CREATE_NO_WINDOW | subprocess.CREATE_NEW_PROCESS_GROUP) if IS_WINDOWS else 0
    log = open(profile.folder / "server.log", "a", encoding="utf-8")
    process = subprocess.Popen([str(python_exe()), "-m", "uvicorn", "app.main:app", "--host", host, "--port", str(profile.port)],
                               cwd=backend_dir(), env=env, stdout=log, stderr=subprocess.STDOUT, creationflags=flags)
    for _ in range(HEALTH_WAIT * 2):
        if process.poll() is not None:
            raise RuntimeError(f"서버가 바로 꺼졌습니다 — {profile.folder / 'server.log'} 끝부분을 보세요.")
        if is_up(profile.port):
            return process
        time.sleep(0.5)
    stop_server(process)
    raise RuntimeError("서버가 제때 뜨지 않았습니다.")


def stop_server(process: subprocess.Popen) -> None:
    """곱게 끈다(윈도는 Ctrl+Break, 그 밖은 SIGTERM) — lifespan이 정리하고 잠금을 푼다. 10초 안에 안 꺼지면 강제로."""
    if process.poll() is not None:
        return
    try:
        process.send_signal(signal.CTRL_BREAK_EVENT if IS_WINDOWS else signal.SIGTERM)
        process.wait(timeout=10)
    except Exception:
        process.kill()
        process.wait(timeout=5)


# ── 창 ──
def gui() -> int:
    import tkinter as tk
    window = tk.Tk()
    build_gui(window)
    window.mainloop()
    return 0


def build_gui(window) -> dict:
    """창의 부품을 만든다(mainloop는 밖에서) — 시험이 창을 만들어만 본다. 돌려주는 dict엔 상태(process · profile)와 refresh가 있다."""
    import tkinter as tk
    from tkinter import messagebox, simpledialog, ttk

    state = {"process": None, "profile": None}
    window.title("이음노트 실행기")
    window.geometry("520x360")
    frame = ttk.Frame(window, padding=12)
    frame.pack(fill="both", expand=True)
    ttk.Label(frame, text="학교를 고르고 '시작'을 누르세요. 서버는 한 번에 하나만 켭니다.").pack(anchor="w")
    listbox = tk.Listbox(frame, height=8, font=("Malgun Gothic", 11))
    listbox.pack(fill="both", expand=True, pady=8)
    lan_var = tk.BooleanVar(value=False)
    ttk.Checkbutton(frame, text="교내망에서 열기 — 태블릿 · 컴퓨터실 PC가 /go 로 검사(다른 기기 실시 · 학급 실시)", variable=lan_var).pack(anchor="w")
    status = ttk.Label(frame, text="")
    status.pack(anchor="w", pady=(6, 0))
    buttons = ttk.Frame(frame)
    buttons.pack(fill="x", pady=(8, 0))

    def refresh() -> None:
        listbox.delete(0, "end")
        for profile in list_profiles():
            listbox.insert("end", f"{profile.name}   (포트 {profile.port})")

    def chosen() -> Profile | None:
        selected = listbox.curselection()
        profiles = list_profiles()
        if not selected or not profiles:
            messagebox.showinfo("이음노트", "학교를 먼저 고르세요.")
            return None
        return profiles[selected[0]]

    def start() -> None:
        if state["process"] is not None:
            messagebox.showinfo("이음노트", f"{state['profile'].name} 서버가 켜져 있습니다. 먼저 '중지'를 누르세요.")
            return
        profile = chosen()
        if profile is None:
            return
        status.config(text=f"{profile.name} 켜는 중… (처음엔 1분쯤)")
        window.update_idletasks()
        try:
            state["process"] = start_server(profile, lan=lan_var.get())
            state["profile"] = profile
        except Exception as error:
            status.config(text="")
            messagebox.showerror("이음노트", str(error))
            return
        url = f"http://127.0.0.1:{profile.port}/"
        line = f"{profile.name} 켜짐 — {url}"
        if lan_var.get():
            ip = lan_ip()
            if ip:
                line += f"\n학생 기기: http://{ip}:{profile.port}/go"
        status.config(text=line)
        webbrowser.open(url)

    def stop() -> None:
        if state["process"] is None:
            return
        stop_server(state["process"])
        status.config(text=f"{state['profile'].name} 껐습니다.")
        state["process"], state["profile"] = None, None

    def new_school() -> None:
        name = simpledialog.askstring("새 학교", "학교 이름", parent=window)
        if not name:
            return
        email = simpledialog.askstring("새 학교", "첫 상담사 이메일(로그인 아이디)", parent=window)
        counselor = simpledialog.askstring("새 학교", "상담사 이름", parent=window)
        password = simpledialog.askstring("새 학교", "비밀번호(8자 이상)", parent=window, show="*")
        again = simpledialog.askstring("새 학교", "비밀번호 확인", parent=window, show="*")
        if not (email and counselor and password):
            return
        if password != again:
            messagebox.showerror("이음노트", "두 비밀번호가 다릅니다.")
            return
        status.config(text=f"{name} 만드는 중…")
        window.update_idletasks()
        try:
            create_profile(name, email, counselor, password)
        except Exception as error:
            status.config(text="")
            messagebox.showerror("이음노트", str(error))
            return
        refresh()
        status.config(text=f"{name}을(를) 만들었습니다. 골라서 '시작'을 누르세요.")

    def open_folder() -> None:
        profile = chosen()
        if profile is not None:
            os.startfile(profile.folder) if IS_WINDOWS else subprocess.Popen(["xdg-open", str(profile.folder)])

    def on_close() -> None:
        if state["process"] is not None:
            if not messagebox.askyesno("이음노트", "서버를 끄고 닫을까요?"):
                return
            stop()
        window.destroy()

    for text, command in (("시작", start), ("중지", stop), ("새 학교", new_school), ("폴더 열기", open_folder)):
        ttk.Button(buttons, text=text, command=command).pack(side="left", padx=(0, 6))
    window.protocol("WM_DELETE_WINDOW", on_close)
    refresh()
    if not list_profiles():
        status.config(text="아직 학교가 없습니다. '새 학교'로 시작하세요.")
    state["refresh"], state["listbox"], state["status"] = refresh, listbox, status
    return state


# ── 명령줄 ──
def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="launcher.py", description="이음노트 실행기 — 인자 없이 열면 창")
    commands = parser.add_subparsers(dest="command")
    commands.add_parser("list")
    creating = commands.add_parser("new")
    creating.add_argument("--name", required=True)
    creating.add_argument("--email", required=True)
    creating.add_argument("--counselor", required=True)
    creating.add_argument("--password-env", required=True)
    starting = commands.add_parser("start")
    starting.add_argument("slug")
    starting.add_argument("--lan", action="store_true")
    starting.add_argument("--no-browser", action="store_true")
    args = parser.parse_args(argv)
    if args.command is None:
        return gui()
    if args.command == "list":
        for profile in list_profiles():
            print(f"{profile.slug}\t{profile.name}\t포트 {profile.port}")
        return 0
    if args.command == "new":
        password = os.environ.get(args.password_env, "")
        profile = create_profile(args.name, args.email, args.counselor, password)
        print(f"만들었습니다: {profile.slug} (포트 {profile.port}) — {profile.folder}")
        return 0
    profile = next((p for p in list_profiles() if p.slug == args.slug), None)
    if profile is None:
        print("없는 학교입니다:", args.slug)
        return 2
    process = start_server(profile, lan=args.lan)
    url = f"http://127.0.0.1:{profile.port}/"
    print("켜짐:", url, flush=True)
    if args.lan:
        print("학생 기기:", f"http://{lan_ip()}:{profile.port}/go", flush=True)
    if not args.no_browser:
        webbrowser.open(url)
    try:
        process.wait()
    except KeyboardInterrupt:
        stop_server(process)
    return 0


if __name__ == "__main__":
    sys.exit(main())
