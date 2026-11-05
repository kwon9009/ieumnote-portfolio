"""이음노트 실행기 (F14-b, 결정 24 · 84): 상담사 PC에서 학교를 골라 서버를 켜고 브라우저를 연다 — 표준 라이브러리만(tkinter · ctypes · subprocess).

학교마다 프로필 하나: %LOCALAPPDATA%\\ieumnote\\profiles\\<이름>\\ 에 DB(ieumnote.db) · 백업(backups) · 음성(audio) · 설정(profile.json) · 비밀키(secret.bin).
비밀키(JWT_SECRET · DATA_KEY)는 윈도 DPAPI(이 윈도 계정만 풀 수 있다)로 잠가 secret.bin에 두고, 서버를 켤 때 풀어 환경변수로만 넘긴다 — 평문 .env는 없다.
DPAPI는 PC · 윈도 계정이 바뀌면 못 푼다 → 복구 코드(= DATA_KEY)를 만들 때 보여 주고 보관하게 하며, '학교 가져오기'(복구 코드 + 옮겨 온 DB)로 다른 PC에서 다시 연다(F14-c).
서버는 한 번에 하나(결정 24 — 동시 실행 금지), 프로필마다 포트가 다르고 토큰 비밀이 달라 학교를 바꾸면 다시 로그인하게 된다.
'교내망에서 열기'를 켜면 0.0.0.0에 묶어 같은 교내망의 태블릿 · 컴퓨터실 PC가 /go(다른 기기 실시 · 학급 실시)에 닿는다 — HTTP(교내망 HTTPS는 결정 84, 정식 배포 뒤).
음성 인식 모델은 프로필과 상관없이 %LOCALAPPDATA%\\ieumnote\\models 에 하나.

배포 묶음(build_release.ps1)의 맨 위 폴더에 놓인다: backend\\ · frontend\\dist · python\\(내장 파이썬 + 패키지 + tkinter, F16) · launcher.py · ieumnote.bat. 설치 파일(setup.iss)이 이 폴더를 그대로 깐다.
처음 켜면 '우리 학교'를 만들어 바로 켜고 첫 등록 화면(/setup)을 연다 — 거기서 첫 상담사와 학교 이름을 적고 복구 코드를 본다.
화면은 브라우저 탭이 아니라 Edge 앱 창(--app, 주소창 · 탭 없음)으로 연다. Edge가 없으면 기본 브라우저. 켜져 있을 때 '시작'은 창만 다시 연다.
저장소 안(deploy/windows/)에서 그대로 실행해도 된다(backend는 두 단계 위).
명령줄: launcher.py list | new --name 학교 | start 폴더이름 [--lan] [--no-browser] | recovery 폴더이름 | import --name 학교 --code-env 변수 --db 파일 | 창(인자 없음)."""
import argparse
import ctypes
import ctypes.wintypes
import json
import os
import re
import secrets
import shutil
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
RECOVERY_CODE = re.compile(r"^[A-Za-z0-9_-]{43}$")   # DATA_KEY 모양(base64url 32바이트) — 복구 코드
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
    """배포 묶음의 내장 파이썬(python\\python.exe, F16) → 없으면 backend\\.venv → IEUMNOTE_PYTHON이 있으면 그것"""
    forced = os.environ.get("IEUMNOTE_PYTHON")
    if forced:
        return Path(forced)
    embedded = root_dir() / "python" / ("python.exe" if IS_WINDOWS else "bin/python")
    if embedded.is_file():
        return embedded
    return backend_dir() / ".venv" / ("Scripts/python.exe" if IS_WINDOWS else "bin/python")


def prepare_embedded() -> None:
    """내장 파이썬으로 이 실행기가 돌 때 tkinter가 tcl 폴더를 찾게(F16 — 묶음의 python\\tcl)"""
    tcl = root_dir() / "python" / "tcl"
    if tcl.is_dir():
        os.environ.setdefault("TCL_LIBRARY", str(tcl / "tcl8.6"))
        os.environ.setdefault("TK_LIBRARY", str(tcl / "tk8.6"))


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


def new_folder(name: str, keys: dict) -> Profile:
    """프로필 폴더 하나: 이름으로 폴더(같은 이름이면 -2), 비밀키는 DPAPI로 secret.bin에, profile.json(이름 · 빈 포트)"""
    base = slugify(name)
    taken = {p.port for p in list_profiles()}
    folder = profiles_dir() / base
    suffix = 2
    while folder.exists():
        folder = profiles_dir() / f"{base}-{suffix}"
        suffix += 1
    folder.mkdir(parents=True)
    (folder / "secret.bin").write_bytes(protect(json.dumps(keys).encode("utf-8")))
    (folder / "profile.json").write_text(json.dumps({"name": name.strip(), "port": free_port(taken=taken), "lan": False, "created_at": datetime.now().isoformat(timespec="seconds")},
                                                    ensure_ascii=False, indent=1), encoding="utf-8")
    return Profile(folder)


def recovery_code(profile: Profile) -> str:
    """복구 코드 = DATA_KEY. 이것만 있으면 다른 PC · 다른 윈도 계정에서도 DB와 백업을 연다(로그인 토큰 비밀은 새로 만들어도 된다). 결정 31: 보호책임자 + 상담사가 한 부씩 보관."""
    return profile.secrets()["DATA_KEY"]


def import_profile(name: str, code: str, db_file: Path) -> Profile:
    """학교 가져오기(PC 이사 · 윈도 계정이 바뀜): 복구 코드 + 옮겨 온 ieumnote.db → 새 프로필. 코드가 그 DB의 키인지 검사(app.check_encryption)한 뒤에만 남긴다."""
    code = code.strip()
    if not RECOVERY_CODE.match(code):
        raise ValueError("복구 코드 모양이 아닙니다(영문 · 숫자 · - · _ 43자). 적어 둔 코드를 그대로 넣어 주세요.")
    db_file = Path(db_file)
    if not db_file.is_file():
        raise ValueError("DB 파일(ieumnote.db)을 찾을 수 없습니다.")
    profile = new_folder(name, {"JWT_SECRET": secrets.token_urlsafe(48), "DATA_KEY": code})
    try:
        shutil.copyfile(db_file, profile.db_path)
        env = profile.env()
        done = run_backend(["-m", "alembic", "upgrade", "head"], env)
        if done.returncode != 0:
            raise RuntimeError("표를 맞추지 못했습니다(alembic): " + (done.stderr or done.stdout)[-800:])
        done = run_backend(["-m", "app.check_encryption"], env)
        if done.returncode not in (0, 2):   # 2 = 검사할 암호문이 없는 빈 DB(키가 맞는지 알 수 없다 — 잃을 기록도 없다)
            raise RuntimeError("복구 코드가 이 DB의 키가 아닙니다. 그 학교를 만들 때 적어 둔 복구 코드와 그 학교의 ieumnote.db인지 확인하세요.")
    except Exception:
        shutil.rmtree(profile.folder, ignore_errors=True)   # 반쯤 만든 프로필을 남기지 않는다
        raise
    profile.verified = done.returncode == 0
    return profile


def create_profile(name: str) -> Profile:
    """새 학교: 폴더 · 비밀키(DPAPI) · 표(alembic upgrade head). 첫 상담사는 브라우저의 첫 등록 화면(/setup)에서 — 그때 복구 코드도 보여 준다(F16)"""
    profile = new_folder(name, {"JWT_SECRET": secrets.token_urlsafe(48), "DATA_KEY": secrets.token_urlsafe(32)})
    env = profile.env()
    done = run_backend(["-m", "alembic", "upgrade", "head"], env)
    if done.returncode != 0:
        raise RuntimeError("표를 만들지 못했습니다(alembic): " + (done.stderr or done.stdout)[-800:])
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


def edge_path() -> Path | None:
    """Edge 실행 파일 — 앱 창(주소창 · 탭 없는 창, F16)으로 열기 위해. 레지스트리 App Paths → 흔한 두 폴더"""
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
    """다른 상담 도구처럼 제 창으로(F16): Edge 앱 모드(--app — 주소창 · 탭 없이 제목 표시줄만). 프로필은 %LOCALAPPDATA%\\ieumnote\\window —
    상담사가 쓰는 Edge와 섞이지 않는다. Edge가 없으면 None(기본 브라우저로)"""
    edge = edge_path()
    if edge is None:
        return None
    return [str(edge), f"--app={url}", f"--user-data-dir={home_dir() / 'window'}", "--window-size=1280,900", "--no-first-run", "--no-default-browser-check"]


def open_window(url: str) -> None:
    command = app_window_command(url)
    if command is None:
        webbrowser.open(url)
        return
    try:
        subprocess.Popen(command, close_fds=True)
    except OSError:
        webbrowser.open(url)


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
    prepare_embedded()
    import tkinter as tk
    window = tk.Tk()
    icon = Path(__file__).resolve().parent / "ieumnote.ico"   # 저장소에선 deploy/windows, 묶음에선 맨 위 폴더
    if icon.is_file():
        try:
            window.iconbitmap(str(icon))
        except Exception:
            pass
    build_gui(window, auto_first_run=True)
    window.mainloop()
    return 0


def build_gui(window, *, auto_first_run: bool = False) -> dict:
    """창의 부품을 만든다(mainloop는 밖에서) — 시험이 창을 만들어만 본다. 돌려주는 dict엔 상태(process · profile)와 refresh가 있다.
    auto_first_run: 학교가 하나도 없으면 '우리 학교'를 만들어 바로 켜고 브라우저를 연다(설치 직후 — 첫 등록 화면으로, F16)."""
    import tkinter as tk
    from tkinter import messagebox, simpledialog, ttk

    state = {"process": None, "profile": None}
    window.title("이음노트 실행기")
    window.geometry("640x380")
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
            open_window(f"http://127.0.0.1:{state['profile'].port}/")   # 켜져 있으면 창만 다시 연다(닫았을 때)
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
        open_window(url)

    def stop() -> None:
        if state["process"] is None:
            return
        stop_server(state["process"])
        status.config(text=f"{state['profile'].name} 껐습니다.")
        state["process"], state["profile"] = None, None

    def show_recovery(profile: Profile, *, first: bool) -> None:
        """복구 코드 창 — 고를 수 있는 글 칸 + 복사. 처음 만들 때는 반드시, 그 뒤엔 '복구 코드 보기'로"""
        top = tk.Toplevel(window)
        top.title("복구 코드 — " + profile.name)
        top.transient(window)
        box = ttk.Frame(top, padding=14)
        box.pack(fill="both", expand=True)
        lead = "이 학교의 기록(DB · 백업)을 여는 열쇠입니다. PC를 바꾸거나 윈도 계정이 바뀌면 이 코드로만 열 수 있습니다." if first else "주변에 다른 사람이 없을 때 보세요."
        ttk.Label(box, text=lead, wraplength=460).pack(anchor="w")
        ttk.Label(box, text="적어서 학교 개인정보 보호책임자와 상담사가 한 부씩 보관하세요(결정 31). 사진 · 메신저로 보내지 않습니다.", wraplength=460).pack(anchor="w", pady=(4, 8))
        entry = ttk.Entry(box, width=50, font=("Consolas", 12))
        entry.insert(0, recovery_code(profile))
        entry.config(state="readonly")
        entry.pack(fill="x")
        row = ttk.Frame(box)
        row.pack(fill="x", pady=(10, 0))

        def copy() -> None:
            window.clipboard_clear()
            window.clipboard_append(recovery_code(profile))
            done.config(text="복사했습니다. 적은 뒤 클립보드는 다른 글로 덮으세요.")
        ttk.Button(row, text="복사", command=copy).pack(side="left")
        ttk.Button(row, text="닫기", command=top.destroy).pack(side="left", padx=(6, 0))
        done = ttk.Label(box, text="")
        done.pack(anchor="w", pady=(6, 0))
        top.grab_set()

    def recovery() -> None:
        profile = chosen()
        if profile is None:
            return
        if messagebox.askyesno("이음노트", f"{profile.name}의 복구 코드를 화면에 보일까요? 주변에 다른 사람이 없을 때 보세요."):
            show_recovery(profile, first=False)

    def import_school() -> None:
        from tkinter import filedialog
        name = simpledialog.askstring("학교 가져오기", "학교 이름(이 PC에서 부를 이름)", parent=window)
        if not name:
            return
        code = simpledialog.askstring("학교 가져오기", "복구 코드(43자)", parent=window)
        if not code:
            return
        db_file = filedialog.askopenfilename(parent=window, title="옮겨 온 ieumnote.db 고르기", filetypes=[("이음노트 DB", "*.db"), ("모든 파일", "*.*")])
        if not db_file:
            return
        status.config(text=f"{name} 가져오는 중…")
        window.update_idletasks()
        try:
            imported = import_profile(name, code, Path(db_file))
        except Exception as error:
            status.config(text="")
            messagebox.showerror("이음노트", str(error))
            return
        refresh()
        status.config(text=f"{name}을(를) 가져왔습니다. 골라서 '시작'을 누르세요(계정 · 비밀번호는 옮겨 온 그대로)." + ("" if imported.verified else " 학생 기록이 없는 DB라 코드가 맞는지는 확인하지 못했습니다."))

    def new_school() -> None:
        name = simpledialog.askstring("새 학교", "학교 이름", parent=window)
        if not name:
            return
        status.config(text=f"{name} 만드는 중…")
        window.update_idletasks()
        try:
            create_profile(name)
        except Exception as error:
            status.config(text="")
            messagebox.showerror("이음노트", str(error))
            return
        refresh()
        listbox.selection_clear(0, "end")
        listbox.selection_set("end")
        status.config(text=f"{name}을(를) 만들었습니다. '시작'을 누르면 브라우저에서 첫 상담사를 등록합니다.")

    def first_run() -> None:
        """설치 직후: 학교가 없으면 '우리 학교'를 만들고 바로 켠다 — 브라우저가 첫 등록 화면을 연다"""
        if list_profiles():
            return
        status.config(text="처음 켰습니다. '우리 학교'를 만드는 중…")
        window.update_idletasks()
        try:
            create_profile("우리 학교")
        except Exception as error:
            status.config(text="")
            messagebox.showerror("이음노트", str(error))
            return
        refresh()
        listbox.selection_set(0)
        start()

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

    for text, command in (("시작", start), ("중지", stop), ("새 학교", new_school), ("학교 가져오기", import_school), ("복구 코드 보기", recovery), ("폴더 열기", open_folder)):
        ttk.Button(buttons, text=text, command=command).pack(side="left", padx=(0, 6))
    window.protocol("WM_DELETE_WINDOW", on_close)
    refresh()
    if not list_profiles():
        status.config(text="아직 학교가 없습니다. '새 학교'로 시작하세요.")
    state["refresh"], state["listbox"], state["status"], state["show_recovery"] = refresh, listbox, status, show_recovery
    if auto_first_run and not list_profiles():
        window.after(300, first_run)
    return state


# ── 명령줄 ──
def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="launcher.py", description="이음노트 실행기 — 인자 없이 열면 창")
    commands = parser.add_subparsers(dest="command")
    commands.add_parser("list")
    creating = commands.add_parser("new")
    creating.add_argument("--name", required=True)
    starting = commands.add_parser("start")
    starting.add_argument("slug")
    starting.add_argument("--lan", action="store_true")
    starting.add_argument("--no-browser", action="store_true")
    commands.add_parser("recovery").add_argument("slug")
    importing = commands.add_parser("import")
    importing.add_argument("--name", required=True)
    importing.add_argument("--code-env", required=True, help="복구 코드가 든 환경변수 이름")
    importing.add_argument("--db", required=True, help="옮겨 온 ieumnote.db")
    args = parser.parse_args(argv)
    if args.command is None:
        return gui()
    if args.command == "list":
        for profile in list_profiles():
            print(f"{profile.slug}\t{profile.name}\t포트 {profile.port}")
        return 0
    if args.command == "new":
        profile = create_profile(args.name)
        print(f"만들었습니다: {profile.slug} (포트 {profile.port}) — {profile.folder}. 켜면 브라우저에서 첫 상담사를 등록합니다.")
        return 0
    if args.command == "import":
        profile = import_profile(args.name, os.environ.get(args.code_env, ""), Path(args.db))
        print(f"가져왔습니다: {profile.slug} (포트 {profile.port}) — {profile.folder}" + ("" if profile.verified else " (학생 기록이 없는 DB라 코드 검증은 못 했습니다)"))
        return 0
    profile = next((p for p in list_profiles() if p.slug == args.slug), None)
    if profile is None:
        print("없는 학교입니다:", args.slug)
        return 2
    if args.command == "recovery":
        print(recovery_code(profile))
        return 0
    process = start_server(profile, lan=args.lan)
    url = f"http://127.0.0.1:{profile.port}/"
    print("켜짐:", url, flush=True)
    if args.lan:
        print("학생 기기:", f"http://{lan_ip()}:{profile.port}/go", flush=True)
    if not args.no_browser:
        open_window(url)
    try:
        process.wait()
    except KeyboardInterrupt:
        stop_server(process)
    return 0


if __name__ == "__main__":
    sys.exit(main())
