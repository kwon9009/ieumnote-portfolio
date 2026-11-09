"""학교 프로필 (F14-b → F16-b, 결정 24 · 84 · 85): 상담사 PC의 학교마다 폴더 하나 — %LOCALAPPDATA%\\ieumnote\\profiles\\<이름>\\ 에
DB(ieumnote.db) · 백업(backups) · 음성(audio) · 설정(profile.json) · 비밀키(secret.bin).

비밀키(JWT_SECRET · DATA_KEY)는 윈도 DPAPI(이 윈도 계정만 풀 수 있다)로 잠가 secret.bin에 두고, 서버를 켤 때 풀어 환경변수로만 넘긴다 — 평문 .env는 없다.
DPAPI는 PC · 윈도 계정이 바뀌면 못 푼다 → 복구 코드(= DATA_KEY)를 첫 등록 때 보여 주고 보관하게 하며, '학교 가져오기'(복구 코드 + 옮겨 온 DB)로 다른 PC에서 다시 연다(F14-c).
서버는 한 번에 하나(결정 24). 어느 학교를 켤지는 current.json — 학교 설정의 '이 학교로 바꾸기'가 적고 서버를 다시 켠다(request_restart → 부팅 파일이 다시 켠다).

F16-b: 실행기(tkinter 창)를 없앴다. 이 모듈은 표준 라이브러리만 쓴다(ctypes · json · subprocess) — 비밀키 없이도 들여올 수 있게 core/config를 들이지 않는다.
부팅 파일(deploy/windows/ieumnote.py — 바탕화면 아이콘)과 서버의 routers/system(학교 설정 화면)이 같이 쓴다."""
import json
import os
import re
import secrets
import shutil
import signal
import socket
import subprocess
import sys
import threading
from datetime import datetime
from pathlib import Path

ENTROPY = b"ieumnote/profile/v1"
RECOVERY_CODE = re.compile(r"^[A-Za-z0-9_-]{43}$")   # DATA_KEY 모양(base64url 32바이트) — 복구 코드
FIRST_PORT = 8100
IS_WINDOWS = sys.platform == "win32"
DEFAULT_SCHOOL = "우리 학교"   # 설치 직후 자동으로 만드는 학교 — 이름은 첫 등록 화면에서 적는다


# ── 자리 ──
def backend_dir() -> Path:
    return Path(__file__).resolve().parents[1]


def root_dir() -> Path:
    """배포 묶음의 맨 위 폴더(backend · frontend/dist · python이 있는 곳). 저장소면 저장소 맨 위."""
    forced = os.environ.get("IEUMNOTE_ROOT")
    return Path(forced) if forced else backend_dir().parent


def dist_dir() -> Path:
    return root_dir() / "frontend" / "dist"


def python_exe() -> Path:
    """다른 학교의 표를 만들거나(alembic) 키를 검사할(check_encryption) 때 쓰는 파이썬 — 지금 도는 것과 같은 것(묶음이면 python\\python.exe)"""
    forced = os.environ.get("IEUMNOTE_PYTHON")
    if forced:
        return Path(forced)
    current = Path(sys.executable)
    console = current.with_name("python.exe")   # pythonw로 돌고 있으면 python.exe로(출력을 받게)
    return console if IS_WINDOWS and console.is_file() else current


def home_dir() -> Path:
    forced = os.environ.get("IEUMNOTE_HOME")
    if forced:
        return Path(forced)
    base = os.environ.get("LOCALAPPDATA") or str(Path.home())
    return Path(base) / "ieumnote"


def profiles_dir() -> Path:
    return home_dir() / "profiles"


def models_dir() -> Path:
    """음성 인식 모델 — 학교와 상관없이 하나"""
    return home_dir() / "models"


def downloads_dir() -> Path:
    return home_dir() / "downloads"


# ── 비밀키(DPAPI) ──
def _crypt_blob(data: bytes):
    import ctypes
    import ctypes.wintypes

    class Blob(ctypes.Structure):
        _fields_ = [("cbData", ctypes.wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]
    buffer = ctypes.create_string_buffer(data, len(data))
    return Blob(len(data), ctypes.cast(buffer, ctypes.POINTER(ctypes.c_char))), Blob


def protect(data: bytes) -> bytes:
    """이 윈도 계정만 풀 수 있게 잠근다(CryptProtectData, 창 없음)."""
    if not IS_WINDOWS:
        raise NotImplementedError("DPAPI는 윈도에서만")
    import ctypes
    blob, Blob = _crypt_blob(data)
    entropy, _ = _crypt_blob(ENTROPY)
    out = Blob()
    if not ctypes.windll.crypt32.CryptProtectData(ctypes.byref(blob), "ieumnote", ctypes.byref(entropy), None, None, 0x01, ctypes.byref(out)):
        raise OSError("비밀키를 잠그지 못했습니다(DPAPI).")
    try:
        return ctypes.string_at(out.pbData, out.cbData)
    finally:
        ctypes.windll.kernel32.LocalFree(out.pbData)


def unprotect(data: bytes) -> bytes:
    if not IS_WINDOWS:
        raise NotImplementedError("DPAPI는 윈도에서만")
    import ctypes
    blob, Blob = _crypt_blob(data)
    entropy, _ = _crypt_blob(ENTROPY)
    out = Blob()
    if not ctypes.windll.crypt32.CryptUnprotectData(ctypes.byref(blob), None, ctypes.byref(entropy), None, None, 0x01, ctypes.byref(out)):
        raise OSError("비밀키를 풀지 못했습니다. 이 프로필을 만든 윈도 계정으로 로그인했는지 확인하세요.")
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
        self.backup_dir: str = str(meta.get("backup_dir") or "")   # 비면 학교 폴더 아래 backups, USB면 'E:\\이음노트 백업'(F16-c)
        self.verified: bool = True

    @property
    def slug(self) -> str:
        return self.folder.name

    @property
    def db_path(self) -> Path:
        return self.folder / "ieumnote.db"

    def save(self) -> None:
        (self.folder / "profile.json").write_text(json.dumps({"name": self.name, "port": self.port, "lan": self.lan, "created_at": self.created_at, "backup_dir": self.backup_dir}, ensure_ascii=False, indent=1), encoding="utf-8")

    def secrets(self) -> dict:
        return json.loads(unprotect((self.folder / "secret.bin").read_bytes()).decode("utf-8"))

    def env(self) -> dict:
        """서버 · 명령에 넘길 환경변수 — 비밀키는 여기서만 평문. IEUMNOTE_*는 서버의 학교 설정 화면(routers/system)이 이 PC의 학교를 다루게"""
        env = dict(os.environ)
        env.pop("DATABASE_URL", None)
        env.update(self.secrets())
        for sub in ("backups", "audio"):
            (self.folder / sub).mkdir(exist_ok=True)
        models_dir().mkdir(parents=True, exist_ok=True)
        env.update({
            "DATABASE_URL": "sqlite:///" + self.db_path.resolve().as_posix(),
            "APP_ENV": "prod",
            "BACKUP_DIR": self.backup_dir or str(self.folder / "backups"),
            "AUDIO_DIR": str(self.folder / "audio"),
            "STT_MODEL_DIR": str(models_dir()),
            "IEUMNOTE_HOME": str(home_dir()),
            "IEUMNOTE_PROFILE": self.slug,
            "IEUMNOTE_ROOT": str(root_dir()),
            "IEUMNOTE_PYTHON": str(python_exe()),
            "IEUMNOTE_PORT": str(self.port),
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


def find_profile(slug: str) -> Profile | None:
    folder = profiles_dir() / slug
    return Profile(folder) if slug and "/" not in slug and "\\" not in slug and (folder / "profile.json").is_file() else None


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
        raise ValueError("복구 코드 모양이 아닙니다(영문, 숫자, 붙임표(-), 밑줄(_)로 43자). 적어 둔 코드를 그대로 넣어 주세요.")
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
    """새 학교: 폴더 · 비밀키(DPAPI) · 표(alembic upgrade head). 첫 상담사는 첫 등록 화면(/setup)에서 — 그때 복구 코드도 보여 준다(F16)"""
    profile = new_folder(name, {"JWT_SECRET": secrets.token_urlsafe(48), "DATA_KEY": secrets.token_urlsafe(32)})
    env = profile.env()
    done = run_backend(["-m", "alembic", "upgrade", "head"], env)
    if done.returncode != 0:
        raise RuntimeError("표를 만들지 못했습니다(alembic): " + (done.stderr or done.stdout)[-800:])
    return profile


# ── 지금 학교 · 다시 켜기 ──
def current_file() -> Path:
    return home_dir() / "current.json"


def read_current() -> str | None:
    try:
        return json.loads(current_file().read_text(encoding="utf-8")).get("slug") or None
    except (OSError, ValueError):
        return None


def write_current(slug: str) -> None:
    home_dir().mkdir(parents=True, exist_ok=True)
    current_file().write_text(json.dumps({"slug": slug}), encoding="utf-8")


def choose_profile() -> Profile | None:
    """켤 학교: current.json의 학교 → 없으면 학교가 하나뿐일 때 그것 → 여럿이면 이름순 첫 학교(그리고 current에 적는다). 학교가 없으면 None"""
    chosen = find_profile(read_current() or "")
    if chosen is not None:
        return chosen
    profiles = list_profiles()
    if not profiles:
        return None
    write_current(profiles[0].slug)
    return profiles[0]


def current_profile() -> Profile | None:
    """서버 자신이 어느 학교로 켜졌나(부팅 파일이 넣은 IEUMNOTE_PROFILE). 설치형이 아니면(개발 · 시연 서버) None"""
    return find_profile(os.environ.get("IEUMNOTE_PROFILE", ""))


def restart_flag() -> Path:
    return home_dir() / "restart.flag"


def restart_requested() -> bool:
    return restart_flag().is_file()


def clear_restart() -> None:
    try:
        restart_flag().unlink()
    except OSError:
        pass


def _signal_self() -> None:
    """서버 자신을 곱게 끈다 — 부팅 파일은 restart.flag를 보고 다시 켠다. 파이썬 안에서 SIGTERM을 올리면(raise_signal) uvicorn이 건 종료 처리기가 주 스레드에서 돌아
    곱게 닫는다(창 없이 켠 프로세스엔 콘솔이 없어 Ctrl+Break 는 닿지 않는다). 15초 안에 안 꺼지면 강제로."""
    try:
        signal.raise_signal(signal.SIGTERM)
    except (OSError, ValueError):
        os._exit(0)
    forced = threading.Timer(15.0, lambda: os._exit(0))
    forced.daemon = True
    forced.start()


def request_stop(*, delay: float = 0.3) -> None:
    """부팅 파일이 창이 모두 닫힌 것을 보고 끄라고 했다(/api/system/shutdown, F16-d) — 곱게 끈다(lifespan이 엔진을 끄고 잠금을 푼다). 다시 켜지 않는다"""
    timer = threading.Timer(delay, _signal_self)
    timer.daemon = True
    timer.start()


def request_restart(slug: str, *, delay: float = 0.6) -> None:
    """학교를 바꾸거나(current.json) 교내망 설정을 바꾼 뒤: 표시 파일을 두고 잠시 뒤 서버를 끈다 — 응답이 나간 뒤에 꺼지게. 부팅 파일이 다시 켠다"""
    write_current(slug)
    home_dir().mkdir(parents=True, exist_ok=True)
    restart_flag().write_text(datetime.now().isoformat(timespec="seconds"), encoding="utf-8")
    timer = threading.Timer(delay, _signal_self)
    timer.daemon = True
    timer.start()


def lan_ip() -> str | None:
    """교내망에서 이 PC의 주소(학생 기기가 칠 주소). 바깥으로 나가는 소켓의 출발 주소를 본다 — 실제로 보내지는 않는다."""
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
            probe.connect(("10.255.255.255", 1))
            return probe.getsockname()[0]
    except OSError:
        return None


# ── 학교 이름 · USB · 백업에서 복원 · 정리 (F16-c) ──
def rename_current(name: str) -> None:
    """첫 등록 · 학교 설정에서 학교 이름을 저장할 때 — 이 PC의 학교 목록에 그 이름이 보이게(profile.json). 설치형이 아니면 아무것도 안 한다"""
    profile = current_profile()
    cleaned = name.strip()
    if profile is not None and cleaned and profile.name != cleaned:
        profile.name = cleaned
        profile.save()


def removable_drives() -> list[dict]:
    """꽂힌 USB(이동식 드라이브) — [{'drive': 'E:', 'label': '…'}]. 윈도에서만"""
    if not IS_WINDOWS:
        return []
    import ctypes
    import string
    found = []
    mask = ctypes.windll.kernel32.GetLogicalDrives()
    for index, letter in enumerate(string.ascii_uppercase):
        if not mask & (1 << index):
            continue
        root = f"{letter}:\\"
        if ctypes.windll.kernel32.GetDriveTypeW(root) != 2:   # DRIVE_REMOVABLE
            continue
        label = ctypes.create_unicode_buffer(261)
        ctypes.windll.kernel32.GetVolumeInformationW(root, label, 261, None, None, None, None, 0)
        found.append({"drive": f"{letter}:", "label": label.value or "USB"})
    return found


def restore_profile(name: str, data_key: str, inbak: Path) -> Profile:
    """백업 파일에서 새 학교(F16-c): 새 폴더(새 JWT, 백업의 DATA_KEY) → 하위 프로세스(app.restore_profile)가 그 키로 풀어 ieumnote.db를 쓴다 → alembic → check_encryption.
    키는 환경변수로만 넘긴다. 어디서 멈춰도 반쯤 만든 폴더는 남기지 않는다"""
    profile = new_folder(name, {"JWT_SECRET": secrets.token_urlsafe(48), "DATA_KEY": data_key})
    try:
        env = profile.env()
        done = run_backend(["-m", "app.restore_profile", str(inbak), str(profile.db_path)], env)
        if done.returncode != 0:
            raise RuntimeError("백업 파일을 풀지 못했습니다: " + (done.stdout or done.stderr).strip()[-300:])
        done = run_backend(["-m", "alembic", "upgrade", "head"], env)
        if done.returncode != 0:
            raise RuntimeError("표를 맞추지 못했습니다(alembic): " + (done.stderr or done.stdout)[-800:])
        done = run_backend(["-m", "app.check_encryption"], env)
        if done.returncode not in (0, 2):
            raise RuntimeError("되살린 기록이 이 열쇠로 풀리지 않습니다. 이음노트 담당자에게 알려 주세요.")
    except Exception:
        shutil.rmtree(profile.folder, ignore_errors=True)
        raise
    profile.verified = done.returncode == 0
    return profile


def cleanup_file() -> Path:
    return home_dir() / "cleanup.json"


def mark_cleanup(slug: str) -> None:
    """다시 켤 때 지울 학교 폴더(설치 직후 백업에서 복원했을 때의 빈 '우리 학교')"""
    home_dir().mkdir(parents=True, exist_ok=True)
    cleanup_file().write_text(json.dumps({"remove": slug}), encoding="utf-8")


def take_cleanup() -> str | None:
    """적힌 폴더 이름을 돌려주고 표시를 지운다 — 부팅 파일이 다시 켤 때"""
    try:
        slug = json.loads(cleanup_file().read_text(encoding="utf-8")).get("remove") or None
    except (OSError, ValueError):
        return None
    try:
        cleanup_file().unlink()
    except OSError:
        pass
    return slug if slug and "/" not in slug and "\\" not in slug else None
