"""내장 AI 엔진. 설치 파일에 든 llama.cpp 서버(llama-server)를 자식 프로세스로 실행한다.

엔진이 켜지면 services/llm이 보는 주소를 이 엔진으로 바꾸고, 끄면 원래 설정(LLM_URL)으로 되돌린다.
모델(GGUF)은 STT_MODEL_DIR의 llm 폴더에 두고, 고른 모델은 같은 폴더의 selected.json에 적는다.
실행 파일은 LLAMA_SERVER로, 테스트용 가짜 서버는 IEUMNOTE_FAKE_ENGINE으로 지정할 수 있다.
"""

import json
import logging
import os
import subprocess
import sys
import threading
import time
import urllib.request
from pathlib import Path

from .. import profiles
from ..core.config import STT_MODEL_DIR, STT_THREADS
from . import llm

log = logging.getLogger("uvicorn.error")
IS_WINDOWS = sys.platform == "win32"
ENGINE_PORT = int(os.getenv("LLM_ENGINE_PORT", 11435))
CONTEXT = 8192
LOAD_WAIT = 180  # 초. 큰 모델과 느린 디스크를 고려한 값

# 모두 Apache-2.0. size는 내려받은 파일을 확인할 때 쓴다
LLM_MODELS = {
    "light": {
        "label": "경량",
        "desc": "빠르고 가볍습니다. 램 4GB 이상.",
        "file": "Qwen3-1.7B-Q4_K_M.gguf",
        "size": 1107409472,
        "ram": 4,
        "url": "https://huggingface.co/unsloth/Qwen3-1.7B-GGUF/resolve/main/Qwen3-1.7B-Q4_K_M.gguf",
    },
    "balanced": {
        "label": "균형",
        "desc": "한국어 정리 품질이 좋습니다(기본). 램 8GB 이상.",
        "file": "Qwen3-4B-Instruct-2507-Q4_K_M.gguf",
        "size": 2497281120,
        "ram": 8,
        "url": "https://huggingface.co/unsloth/Qwen3-4B-Instruct-2507-GGUF/resolve/main/Qwen3-4B-Instruct-2507-Q4_K_M.gguf",
    },
    "strong": {
        "label": "고성능",
        "desc": "더 정확하지만 느립니다. 램 16GB 이상.",
        "file": "Qwen3-8B-Q4_K_M.gguf",
        "size": 5027783488,
        "ram": 16,
        "url": "https://huggingface.co/Qwen/Qwen3-8B-GGUF/resolve/main/Qwen3-8B-Q4_K_M.gguf",
    },
}
STT_MODELS = {  # faster-whisper용으로 변환한 모델
    "small": {
        "label": "경량",
        "desc": "가장 빠르지만 오인식이 잦습니다. 램 4GB 이상.",
        "size": 487_000_000,
        "ram": 4,
        "repo": "Systran/faster-whisper-small",
    },
    "turbo": {
        "label": "균형",
        "desc": "한국어가 또렷합니다(기본). 램 8GB 이상.",
        "size": 1_620_000_000,
        "ram": 8,
        "repo": "mobiuslabsgmbh/faster-whisper-large-v3-turbo",
    },
    "large-v3": {
        "label": "정확",
        "desc": "시간이 오래 걸려도 정확하게. 램 16GB 이상.",
        "size": 3_090_000_000,
        "ram": 16,
        "repo": "Systran/faster-whisper-large-v3",
    },
}
DEFAULT_STT = "turbo"


def pc_ram_gb() -> float | None:
    """이 PC의 램(GB). 알 수 없으면 None."""
    try:
        if sys.platform == "win32":
            import ctypes

            class MemoryStatus(ctypes.Structure):
                _fields_ = [
                    ("dwLength", ctypes.c_ulong),
                    ("dwMemoryLoad", ctypes.c_ulong),
                    ("ullTotalPhys", ctypes.c_ulonglong),
                    ("ullAvailPhys", ctypes.c_ulonglong),
                    ("ullTotalPageFile", ctypes.c_ulonglong),
                    ("ullAvailPageFile", ctypes.c_ulonglong),
                    ("ullTotalVirtual", ctypes.c_ulonglong),
                    ("ullAvailVirtual", ctypes.c_ulonglong),
                    ("sullAvailExtendedVirtual", ctypes.c_ulonglong),
                ]

            status = MemoryStatus()
            status.dwLength = ctypes.sizeof(MemoryStatus)
            if not ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):
                return None
            total = int(status.ullTotalPhys)
        else:
            total = os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES")
    except (OSError, ValueError, AttributeError):
        return None
    return round(total / 2**30, 1) if total > 0 else None


GGUF_MAGIC = b"GGUF"


def llm_dir() -> Path:
    return STT_MODEL_DIR / "llm"


def selected_file() -> Path:
    return STT_MODEL_DIR / "selected.json"


def exe() -> Path | None:
    """엔진 실행 파일의 경로. 없으면 None."""
    forced = os.environ.get("LLAMA_SERVER")
    if forced:
        path = Path(forced)
        return path if path.is_file() else None
    candidate = profiles.root_dir() / "llama" / ("llama-server.exe" if IS_WINDOWS else "llama-server")
    return candidate if candidate.is_file() else None


def fake() -> Path | None:
    """테스트용 가짜 엔진(파이썬 파일)."""
    forced = os.environ.get("IEUMNOTE_FAKE_ENGINE")
    return Path(forced) if forced and Path(forced).is_file() else None


def bundled() -> bool:
    return exe() is not None or fake() is not None


def selected() -> dict:
    """{'llm': 키 또는 None, 'stt': 이름, 'engine_on': bool}"""
    found = {"llm": None, "stt": DEFAULT_STT, "engine_on": True}
    try:
        raw = json.loads(selected_file().read_text(encoding="utf-8"))
        if isinstance(raw, dict):
            found.update({key: raw[key] for key in found if key in raw})
    except (OSError, ValueError):
        pass
    if found["llm"] not in LLM_MODELS:
        found["llm"] = None
    if found["stt"] not in STT_MODELS:
        found["stt"] = DEFAULT_STT
    return found


def save_selected(**changes) -> dict:
    current = selected()
    current.update(changes)
    STT_MODEL_DIR.mkdir(parents=True, exist_ok=True)
    selected_file().write_text(json.dumps(current, ensure_ascii=False), encoding="utf-8")
    return current


def model_file(key: str) -> Path:
    return llm_dir() / LLM_MODELS[key]["file"]


def model_ready(key: str) -> bool:
    path = model_file(key)
    try:
        return path.is_file() and path.stat().st_size == LLM_MODELS[key]["size"]
    except OSError:
        return False


def llm_models() -> list[dict]:
    chosen = selected()["llm"]
    return [
        {
            "key": key,
            "label": row["label"],
            "desc": row["desc"],
            "size": row["size"],
            "ram": row["ram"],
            "file": row["file"],
            "ready": model_ready(key),
            "selected": key == chosen,
        }
        for key, row in LLM_MODELS.items()
    ]


def stt_ready(name: str) -> bool:
    return (STT_MODEL_DIR / name / "model.bin").is_file()


def stt_models() -> list[dict]:
    chosen = selected()["stt"]
    return [
        {
            "key": name,
            "label": row["label"],
            "desc": row["desc"],
            "size": row["size"],
            "ram": row["ram"],
            "ready": stt_ready(name),
            "selected": name == chosen,
        }
        for name, row in STT_MODELS.items()
    ]


class _State:
    def __init__(self) -> None:
        self.process: subprocess.Popen | None = None
        self.key: str | None = None
        self.port: int | None = None
        self.loading = False
        self.error = ""
        self.job_handle = None
        self.lock = threading.Lock()


_state = _State()


def port() -> int:
    """엔진의 포트. 켜져 있지 않으면 기본값."""
    return _state.port or ENGINE_PORT


def pick_port() -> int:
    """빈 포트를 고른다. 다른 프로그램이 같은 포트로 llama-server를 띄우는 경우가 있다."""
    return profiles.free_port(start=ENGINE_PORT)


def url() -> str:
    return f"http://127.0.0.1:{port()}/v1"


def alias(key: str) -> str:
    return "ieumnote-" + key


def command(key: str) -> list[str]:
    """엔진을 실행하는 명령."""
    stub = fake()
    if stub is not None:
        return [sys.executable, str(stub), str(port()), alias(key)]
    return [
        str(exe()),
        "-m",
        str(model_file(key)),
        "--host",
        "127.0.0.1",
        "--port",
        str(port()),
        "-c",
        str(CONTEXT),
        "-t",
        str(STT_THREADS),
        # Qwen3의 생각 모드를 끈다
        "--jinja",
        "--reasoning-budget",
        "0",
        "--chat-template-kwargs",
        '{"enable_thinking":false}',
        "--no-webui",
        "-a",
        alias(key),
    ]


def is_up(timeout: float = 2.0) -> bool:
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port()}/health", timeout=timeout) as response:
            return response.status == 200
    except Exception:
        return False


def _bind_job(process: subprocess.Popen):
    """Windows 잡 오브젝트에 묶는다. 서버가 강제 종료돼도 엔진이 함께 끝난다."""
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


def start(key: str | None = None, *, wait: bool = False) -> None:
    """엔진을 켠다. 모델을 다 올리면 services/llm의 주소를 이 엔진으로 바꾼다."""
    key = key or selected()["llm"]
    if key is None or not bundled():
        return
    if not model_ready(key) and fake() is None:
        _state.error = "모델 파일이 없습니다."
        return
    with _state.lock:
        if _state.process is not None and _state.process.poll() is None and _state.key == key:
            return
        stop()
        _state.port = pick_port()
        log_file = open(llm_dir() / "engine.log", "a", encoding="utf-8") if llm_dir().is_dir() else subprocess.DEVNULL
        flags = subprocess.CREATE_NO_WINDOW if IS_WINDOWS else 0
        try:
            env = dict(os.environ)
            if not IS_WINDOWS and exe() is not None:  # 리눅스에서는 실행 파일 옆의 .so를 찾게 한다
                env["LD_LIBRARY_PATH"] = str(exe().parent) + (
                    ":" + env["LD_LIBRARY_PATH"] if env.get("LD_LIBRARY_PATH") else ""
                )
            _state.process = subprocess.Popen(
                command(key), stdout=log_file, stderr=subprocess.STDOUT, creationflags=flags, close_fds=True, env=env
            )
        except OSError as error:
            _state.error = "AI 엔진을 켜지 못했습니다: " + type(error).__name__
            _state.process = _state.port = None
            return
        _state.key, _state.loading, _state.error = key, True, ""
        _state.job_handle = _bind_job(_state.process)
    worker = threading.Thread(target=_wait_ready, args=(key,), daemon=True, name="engine-wait")
    worker.start()
    if wait:
        worker.join(LOAD_WAIT + 5)


def _wait_ready(key: str) -> None:
    for _ in range(LOAD_WAIT * 2):
        process = _state.process
        if process is None or process.poll() is not None:
            _state.loading = False
            _state.error = "AI 엔진이 바로 꺼졌습니다. 램이 모자라면 더 가벼운 모델을 고르세요(engine.log)."
            return
        if is_up():
            llm.use(url(), alias(key))
            _state.loading = False
            log.info("AI 엔진을 켰습니다: %s", LLM_MODELS[key]["file"])
            return
        time.sleep(0.5)
    _state.loading = False
    _state.error = "AI 엔진이 제때 뜨지 않았습니다."
    stop()


def stop() -> None:
    process = _state.process
    if process is not None and process.poll() is None:
        try:
            process.terminate()
            process.wait(timeout=10)
        except Exception:
            process.kill()
    _state.process, _state.key, _state.port, _state.loading = None, None, None, False
    llm.use_default()


def running() -> bool:
    return _state.process is not None and _state.process.poll() is None and not _state.loading


def loading() -> bool:
    return _state.loading


def last_error() -> str:
    return _state.error


def state() -> dict:
    chosen = selected()
    return {
        "bundled": bundled(),
        "running": running(),
        "loading": _state.loading,
        "error": _state.error,
        "selected": chosen["llm"],
        "engine_on": chosen["engine_on"],
        "models": llm_models(),
    }


def autostart() -> None:
    """서버를 켤 때 부른다. 모델이 있고 엔진을 켜 두기로 했으면 백그라운드에서 켠다."""
    chosen = selected()
    if bundled() and chosen["engine_on"] and chosen["llm"] and (model_ready(chosen["llm"]) or fake() is not None):
        start(chosen["llm"])


def select_llm(key: str) -> None:
    """모델을 고른다. 엔진을 켜 두기로 했으면 그 모델로 다시 켠다."""
    chosen = save_selected(llm=key)
    if chosen["engine_on"]:
        start(key)


def remove_llm(key: str) -> None:
    if _state.key == key:
        stop()
    chosen = selected()
    if chosen["llm"] == key:
        save_selected(llm=None)
    try:
        model_file(key).unlink(missing_ok=True)
    except OSError:
        pass
