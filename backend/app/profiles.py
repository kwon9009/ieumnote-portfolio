"""학교 프로필. 설치한 PC에서는 학교마다 폴더(%LOCALAPPDATA%/ieumnote/profiles/<이름>)를 따로 둔다.

폴더에는 DB와 백업, 음성, 설정(profile.json), 비밀키(secret.bin)가 있다.
비밀키(JWT_SECRET, DATA_KEY)는 Windows DPAPI로 잠가 두고, 서버를 켤 때 풀어 환경변수로 넘긴다.
DPAPI로 잠근 값은 PC나 Windows 계정이 바뀌면 풀 수 없어서, 첫 등록 때 복구 코드(DATA_KEY)를 보여 주고 보관하게 한다.
비밀키 없이도 import할 수 있도록 core/config는 쓰지 않는다.
"""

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
RECOVERY_CODE = re.compile(r"^[A-Za-z0-9_-]{43}$")  # DATA_KEY의 형식(base64url 32바이트)
FIRST_PORT = 8100
IS_WINDOWS = sys.platform == "win32"
DEFAULT_SCHOOL = "우리 학교"  # 설치한 직후 자동으로 만드는 학교


def backend_dir() -> Path:
    return Path(__file__).resolve().parents[1]


def root_dir() -> Path:
    """설치 폴더(저장소에서는 저장소의 최상위 폴더)."""
    forced = os.environ.get("IEUMNOTE_ROOT")
    return Path(forced) if forced else backend_dir().parent


def dist_dir() -> Path:
    return root_dir() / "frontend" / "dist"


def python_exe() -> Path:
    """alembic 같은 명령을 실행할 파이썬."""
    forced = os.environ.get("IEUMNOTE_PYTHON")
    if forced:
        return Path(forced)
    current = Path(sys.executable)
    console = current.with_name("python.exe")  # pythonw로 실행 중이면 출력을 받을 수 없어 python.exe를 쓴다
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
    """음성 인식 모델 폴더. 모든 학교가 함께 쓴다."""
    return home_dir() / "models"


def downloads_dir() -> Path:
    return home_dir() / "downloads"


def _crypt_blob(data: bytes):
    import ctypes
    import ctypes.wintypes

    class Blob(ctypes.Structure):
        _fields_ = [("cbData", ctypes.wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]

    buffer = ctypes.create_string_buffer(data, len(data))
    return Blob(len(data), ctypes.cast(buffer, ctypes.POINTER(ctypes.c_char))), Blob


def protect(data: bytes) -> bytes:
    """지금 Windows 계정만 풀 수 있게 암호화한다(DPAPI)."""
    if not IS_WINDOWS:
        raise NotImplementedError("DPAPI는 윈도에서만")
    import ctypes

    blob, Blob = _crypt_blob(data)
    entropy, _ = _crypt_blob(ENTROPY)
    out = Blob()
    if not ctypes.windll.crypt32.CryptProtectData(
        ctypes.byref(blob), "ieumnote", ctypes.byref(entropy), None, None, 0x01, ctypes.byref(out)
    ):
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
    if not ctypes.windll.crypt32.CryptUnprotectData(
        ctypes.byref(blob), None, ctypes.byref(entropy), None, None, 0x01, ctypes.byref(out)
    ):
        raise OSError("비밀키를 풀지 못했습니다. 이 프로필을 만든 윈도 계정으로 로그인했는지 확인하세요.")
    try:
        return ctypes.string_at(out.pbData, out.cbData)
    finally:
        ctypes.windll.kernel32.LocalFree(out.pbData)


def slugify(name: str) -> str:
    """폴더 이름으로 쓸 수 없는 글자를 '-'로 바꾼다."""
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
        self.backup_dir: str = str(meta.get("backup_dir") or "")  # 비어 있으면 학교 폴더의 backups
        self.verified: bool = True

    @property
    def slug(self) -> str:
        return self.folder.name

    @property
    def db_path(self) -> Path:
        return self.folder / "ieumnote.db"

    def save(self) -> None:
        (self.folder / "profile.json").write_text(
            json.dumps(
                {
                    "name": self.name,
                    "port": self.port,
                    "lan": self.lan,
                    "created_at": self.created_at,
                    "backup_dir": self.backup_dir,
                },
                ensure_ascii=False,
                indent=1,
            ),
            encoding="utf-8",
        )

    def secrets(self) -> dict:
        return json.loads(unprotect((self.folder / "secret.bin").read_bytes()).decode("utf-8"))

    def env(self) -> dict:
        """서버에 넘길 환경변수. 비밀키를 평문으로 다루는 곳은 여기뿐이다."""
        env = dict(os.environ)
        env.pop("DATABASE_URL", None)
        env.update(self.secrets())
        for sub in ("backups", "audio"):
            (self.folder / sub).mkdir(exist_ok=True)
        models_dir().mkdir(parents=True, exist_ok=True)
        env.update(
            {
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
            }
        )
        if dist_dir().is_dir():  # 빌드한 화면이 없으면 API만 켠다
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
    return (
        Profile(folder)
        if slug and "/" not in slug and "\\" not in slug and (folder / "profile.json").is_file()
        else None
    )


def run_backend(args: list[str], env: dict, *, timeout: int = 600) -> subprocess.CompletedProcess:
    return subprocess.run(
        [str(python_exe()), *args],
        cwd=backend_dir(),
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )


def new_folder(name: str, keys: dict) -> Profile:
    """새 프로필 폴더를 만들고 비밀키를 저장한다."""
    base = slugify(name)
    taken = {p.port for p in list_profiles()}
    folder = profiles_dir() / base
    suffix = 2
    while folder.exists():
        folder = profiles_dir() / f"{base}-{suffix}"
        suffix += 1
    folder.mkdir(parents=True)
    (folder / "secret.bin").write_bytes(protect(json.dumps(keys).encode("utf-8")))
    (folder / "profile.json").write_text(
        json.dumps(
            {
                "name": name.strip(),
                "port": free_port(taken=taken),
                "lan": False,
                "created_at": datetime.now().isoformat(timespec="seconds"),
            },
            ensure_ascii=False,
            indent=1,
        ),
        encoding="utf-8",
    )
    return Profile(folder)


def recovery_code(profile: Profile) -> str:
    """복구 코드. DATA_KEY와 같은 값이라 이것만 있으면 다른 PC에서도 DB와 백업을 열 수 있다."""
    return profile.secrets()["DATA_KEY"]


def import_profile(name: str, code: str, db_file: Path) -> Profile:
    """다른 PC에서 옮겨 온 DB와 복구 코드로 학교를 만든다. 코드가 그 DB의 키인지 먼저 확인한다."""
    code = code.strip()
    if not RECOVERY_CODE.match(code):
        raise ValueError(
            "복구 코드 모양이 아닙니다(영문, 숫자, 붙임표(-), 밑줄(_)로 43자). 적어 둔 코드를 그대로 넣어 주세요."
        )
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
        if done.returncode not in (0, 2):  # 2는 암호문이 없는 빈 DB라 키를 확인할 수 없다는 뜻
            raise RuntimeError(
                "복구 코드가 이 DB의 키가 아닙니다. 그 학교를 만들 때 적어 둔 복구 코드와 그 학교의 ieumnote.db인지 확인하세요."
            )
    except Exception:
        shutil.rmtree(profile.folder, ignore_errors=True)  # 실패하면 만들던 폴더를 지운다
        raise
    profile.verified = done.returncode == 0
    return profile


def create_profile(name: str) -> Profile:
    """새 학교를 만든다. 폴더와 비밀키를 만들고 마이그레이션을 실행한다."""
    profile = new_folder(name, {"JWT_SECRET": secrets.token_urlsafe(48), "DATA_KEY": secrets.token_urlsafe(32)})
    env = profile.env()
    done = run_backend(["-m", "alembic", "upgrade", "head"], env)
    if done.returncode != 0:
        raise RuntimeError("표를 만들지 못했습니다(alembic): " + (done.stderr or done.stdout)[-800:])
    return profile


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
    """켤 학교를 고른다. current.json에 적힌 학교, 없으면 이름순으로 첫 학교."""
    chosen = find_profile(read_current() or "")
    if chosen is not None:
        return chosen
    profiles = list_profiles()
    if not profiles:
        return None
    write_current(profiles[0].slug)
    return profiles[0]


def current_profile() -> Profile | None:
    """지금 서버가 쓰는 학교. 설치형이 아니면 None."""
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
    """서버를 종료한다. 창 없이 켠 프로세스에는 Ctrl+Break를 보낼 수 없어 SIGTERM을 직접 올린다.

    15초 안에 꺼지지 않으면 강제로 종료한다.
    """
    try:
        signal.raise_signal(signal.SIGTERM)
    except (OSError, ValueError):
        os._exit(0)
    forced = threading.Timer(15.0, lambda: os._exit(0))
    forced.daemon = True
    forced.start()


def request_stop(*, delay: float = 0.3) -> None:
    """서버를 끈다. 다시 켜지 않는다."""
    timer = threading.Timer(delay, _signal_self)
    timer.daemon = True
    timer.start()


def request_restart(slug: str, *, delay: float = 0.6) -> None:
    """서버를 다시 켠다. 부팅 스크립트가 restart.flag를 보고 다시 실행한다."""
    write_current(slug)
    home_dir().mkdir(parents=True, exist_ok=True)
    restart_flag().write_text(datetime.now().isoformat(timespec="seconds"), encoding="utf-8")
    timer = threading.Timer(delay, _signal_self)
    timer.daemon = True
    timer.start()


def lan_ip() -> str | None:
    """교내망에서 이 PC의 주소. 외부로 나가는 소켓의 출발 주소를 확인하며, 실제로 보내는 것은 없다."""
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
            probe.connect(("10.255.255.255", 1))
            return probe.getsockname()[0]
    except OSError:
        return None


def rename_current(name: str) -> None:
    """학교 이름을 바꾸면 학교 목록에도 반영한다."""
    profile = current_profile()
    cleaned = name.strip()
    if profile is not None and cleaned and profile.name != cleaned:
        profile.name = cleaned
        profile.save()


def removable_drives() -> list[dict]:
    """연결된 USB 드라이브. 예: [{'drive': 'E:', 'label': '...'}]"""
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
        if ctypes.windll.kernel32.GetDriveTypeW(root) != 2:  # DRIVE_REMOVABLE
            continue
        label = ctypes.create_unicode_buffer(261)
        ctypes.windll.kernel32.GetVolumeInformationW(root, label, 261, None, None, None, None, 0)
        found.append({"drive": f"{letter}:", "label": label.value or "USB"})
    return found


def restore_profile(name: str, data_key: str, inbak: Path) -> Profile:
    """백업 파일로 새 학교를 만든다.

    복원은 백업의 DATA_KEY를 환경변수로 받은 하위 프로세스(app.restore_profile)가 한다. 실패하면 만들던 폴더를 지운다.
    """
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
    """다음에 켤 때 지울 폴더를 적어 둔다."""
    home_dir().mkdir(parents=True, exist_ok=True)
    cleanup_file().write_text(json.dumps({"remove": slug}), encoding="utf-8")


def take_cleanup() -> str | None:
    """지우기로 한 폴더의 이름을 돌려주고 표시를 지운다."""
    try:
        slug = json.loads(cleanup_file().read_text(encoding="utf-8")).get("remove") or None
    except (OSError, ValueError):
        return None
    try:
        cleanup_file().unlink()
    except OSError:
        pass
    return slug if slug and "/" not in slug and "\\" not in slug else None
