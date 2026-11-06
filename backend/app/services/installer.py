"""화면 안에서 받기 · 설치 (F16-b, 결정 85): 상담사가 명령 프롬프트를 열지 않게 — 음성 인식 모델과 AI 도우미(Ollama + 모델)를 학교 설정의 버튼으로.

작업은 서버 안의 스레드 하나(종류마다 하나)로 돌고, 화면은 /api/system/state를 2초마다 봐서 진행률 · 문장을 보인다. 결과 파일에 학생 정보는 없다.
- 음성 인식: faster-whisper가 쓰는 허깅페이스 저장소를 STT_MODEL_DIR\\<이름> 에 받는다(stt_download와 같은 자리). 진행률은 받은 바이트 ÷ 대략 크기.
- AI 도우미: Ollama가 없으면 설치 파일(OllamaSetup.exe)을 받아 서명(Authenticode)을 확인한 뒤 조용히 설치(/VERYSILENT) → 켜질 때까지 기다림 → 모델 받기(/api/pull, 진행률).
  설치 파일 주소는 OLLAMA_SETUP_URL(기본 ollama.com/download/OllamaSetup.exe — 늘 최신). 서명이 Valid가 아니면 설치하지 않는다."""
import json
import os
import subprocess
import sys
import threading
import time
import urllib.request
from pathlib import Path

from ..core.config import LLM_MODEL, LLM_URL, STT_MODEL, STT_MODEL_DIR
from .. import profiles
from . import llm

IS_WINDOWS = sys.platform == "win32"
OLLAMA_SETUP_URL = os.getenv("OLLAMA_SETUP_URL") or "https://ollama.com/download/OllamaSetup.exe"
STT_REPOS = {"turbo": "mobiuslabsgmbh/faster-whisper-large-v3-turbo", "large-v3-turbo": "mobiuslabsgmbh/faster-whisper-large-v3-turbo",
             "small": "Systran/faster-whisper-small", "medium": "Systran/faster-whisper-medium"}
STT_SIZES = {"turbo": 1_620_000_000, "large-v3-turbo": 1_620_000_000, "small": 487_000_000, "medium": 1_530_000_000}   # 진행률용 대략 크기(바이트)
STT_PATTERNS = ["config.json", "preprocessor_config.json", "model.bin", "tokenizer.json", "vocabulary.*"]


class Job:
    """한 작업의 상태 — 화면이 보는 것. 한 번에 하나만 돈다(같은 종류)"""

    def __init__(self, kind: str) -> None:
        self.kind = kind
        self.running = False
        self.progress: int | None = None   # 0~100, 모르면 None
        self.message = ""
        self.error = ""
        self.done = False
        self._lock = threading.Lock()

    def snapshot(self) -> dict:
        return {"running": self.running, "progress": self.progress, "message": self.message, "error": self.error, "done": self.done}

    def start(self, target, *args) -> bool:
        """스레드로 돌린다 — 이미 돌고 있으면 False"""
        with self._lock:
            if self.running:
                return False
            self.running, self.done, self.error, self.progress, self.message = True, False, "", 0, "준비 중…"
        threading.Thread(target=self._run, args=(target, *args), daemon=True, name=f"installer-{self.kind}").start()
        return True

    def _run(self, target, *args) -> None:
        try:
            target(self, *args)
            self.progress, self.done = 100, True
        except Exception as error:   # 화면에 문장 한 줄 — 내용은 상담사가 할 일
            self.error = str(error)[:300] or "알 수 없는 오류"
            self.message = ""
        finally:
            self.running = False


stt_job = Job("stt")
ai_job = Job("ai")


# ── 음성 인식 ──
def stt_model_dir(name: str | None = None) -> Path:
    return STT_MODEL_DIR / (name or STT_MODEL)


def stt_ready(name: str | None = None) -> bool:
    return (stt_model_dir(name) / "model.bin").is_file()


def stt_state() -> dict:
    return {"model": STT_MODEL, "ready": stt_ready(), "job": stt_job.snapshot()}


def folder_size(folder: Path) -> int:
    try:
        return sum(item.stat().st_size for item in folder.rglob("*") if item.is_file())
    except OSError:
        return 0


def stt_download(job: Job, name: str) -> None:
    repo = STT_REPOS.get(name)
    if repo is None:
        raise ValueError(f"받을 수 있는 모델이 아닙니다: {name} (turbo · small · medium)")
    target = stt_model_dir(name)
    if (target / "model.bin").is_file():
        job.message = "이미 있습니다."
        return
    import huggingface_hub
    target.mkdir(parents=True, exist_ok=True)
    expected = STT_SIZES.get(name, 1_000_000_000)
    job.message = f"{name} 모델을 받는 중… ({expected / 2**30:.1f}GB)"
    finished = threading.Event()

    def watch() -> None:
        while not finished.wait(1.0):
            got = folder_size(target)
            job.progress = min(99, int(got * 100 / expected))
            job.message = f"{name} 모델을 받는 중… {got / 2**20:.0f}MB / 약 {expected / 2**20:.0f}MB"
    threading.Thread(target=watch, daemon=True).start()
    try:
        huggingface_hub.snapshot_download(repo, local_dir=str(target), allow_patterns=STT_PATTERNS)
    finally:
        finished.set()
    if not (target / "model.bin").is_file():
        raise RuntimeError("모델 파일이 받아지지 않았습니다. 인터넷 연결을 확인하고 다시 눌러 주세요.")
    job.message = f"{name} 모델을 받았습니다. 축어록에서 바로 쓸 수 있습니다."


def start_stt_download(name: str | None = None) -> bool:
    return stt_job.start(stt_download, name or STT_MODEL)


# ── AI 도우미(Ollama) ──
def ollama_base() -> str:
    """LLM_URL(…/v1)에서 Ollama 자체 주소(…)를 — /api/tags · /api/pull 은 /v1 밖에 있다"""
    return LLM_URL[:-3] if LLM_URL.endswith("/v1") else LLM_URL


def ollama_reachable(timeout: float = 2.0) -> bool:
    try:
        with urllib.request.urlopen(ollama_base() + "/api/tags", timeout=timeout) as response:
            return response.status == 200
    except Exception:
        return False


def ai_state() -> dict:
    engine = llm.status()
    return {"installed": ollama_reachable(), "ready": bool(engine["available"]), "model": LLM_MODEL, "reason": engine.get("reason"), "job": ai_job.snapshot()}


def download_file(url: str, target: Path, job: Job, *, span: tuple[int, int], label: str) -> Path:
    """큰 파일을 받으며 진행률(span 구간) — 다 받은 뒤에 제 이름으로 옮긴다"""
    target.parent.mkdir(parents=True, exist_ok=True)
    partial = target.with_suffix(target.suffix + ".part")
    request = urllib.request.Request(url, headers={"User-Agent": "ieumnote-installer"})
    with urllib.request.urlopen(request, timeout=60) as response, open(partial, "wb") as out:
        total = int(response.headers.get("Content-Length") or 0)
        got = 0
        while True:
            chunk = response.read(1024 * 256)
            if not chunk:
                break
            out.write(chunk)
            got += len(chunk)
            if total:
                job.progress = span[0] + int((span[1] - span[0]) * got / total)
                job.message = f"{label} {got / 2**20:.0f}MB / {total / 2**20:.0f}MB"
            else:
                job.message = f"{label} {got / 2**20:.0f}MB"
    partial.replace(target)
    return target


def signature_valid(path: Path) -> tuple[bool, str]:
    """윈도 Authenticode 서명 확인 — Valid가 아니면 설치하지 않는다(받은 파일이 바뀌었거나 다른 파일). 윈도가 아니면 확인할 수 없다(거짓)"""
    if not IS_WINDOWS:
        return False, "윈도에서만 확인할 수 있습니다."
    script = f"$s = Get-AuthenticodeSignature -LiteralPath '{str(path).replace(chr(39), chr(39) * 2)}'; Write-Output $s.Status; Write-Output $s.SignerCertificate.Subject"
    done = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-Command", script], capture_output=True, text=True, encoding="utf-8", errors="replace",
                          timeout=120, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    lines = [line.strip() for line in done.stdout.splitlines() if line.strip()]
    status_line = lines[0] if lines else ""
    subject = lines[1] if len(lines) > 1 else ""
    return status_line == "Valid", subject


def ollama_app_exe() -> Path | None:
    base = os.environ.get("LOCALAPPDATA")
    if not base:
        return None
    candidate = Path(base) / "Programs" / "Ollama" / "ollama app.exe"
    return candidate if candidate.is_file() else None


def wait_reachable(seconds: int) -> bool:
    for _ in range(seconds):
        if ollama_reachable():
            return True
        time.sleep(1)
    return False


def install_ollama(job: Job) -> None:
    """설치 파일 받기 → 서명 확인 → 조용히 설치 → 켜질 때까지"""
    job.message = "Ollama 설치 파일을 받는 중…"
    setup = download_file(OLLAMA_SETUP_URL, profiles.downloads_dir() / "OllamaSetup.exe", job, span=(0, 40), label="Ollama 설치 파일")
    job.message = "설치 파일 서명 확인 중…"
    ok, subject = signature_valid(setup)
    if not ok:
        setup.unlink(missing_ok=True)
        raise RuntimeError("Ollama 설치 파일의 서명을 확인하지 못해 설치하지 않았습니다. 인터넷 연결을 확인하고 다시 눌러 주세요. 계속 그러면 ollama.com 에서 직접 설치하세요.")
    job.message = f"Ollama 설치 중… ({subject[:60]})"
    job.progress = 42
    done = subprocess.run([str(setup), "/VERYSILENT", "/NORESTART", "/SP-", "/SUPPRESSMSGBOXES"], timeout=1200, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    if done.returncode != 0:
        raise RuntimeError(f"Ollama 설치가 끝나지 않았습니다(코드 {done.returncode}). ollama.com 에서 직접 설치한 뒤 다시 눌러 주세요.")
    job.message = "Ollama 켜는 중…"
    job.progress = 48
    if not wait_reachable(60):
        app = ollama_app_exe()
        if app is not None:
            subprocess.Popen([str(app)], creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0), close_fds=True)
        if not wait_reachable(60):
            raise RuntimeError("Ollama가 켜지지 않습니다. 시작 메뉴에서 Ollama를 한 번 실행한 뒤 다시 눌러 주세요.")


def pull_model(job: Job, name: str) -> None:
    """Ollama에 모델 받기(/api/pull, 줄마다 진행 상태) — 2.5GB"""
    job.message = f"{name} 모델을 받는 중…"
    request = urllib.request.Request(ollama_base() + "/api/pull", data=json.dumps({"model": name, "stream": True}).encode("utf-8"), headers={"Content-Type": "application/json"}, method="POST")
    with urllib.request.urlopen(request, timeout=120) as response:
        for raw in response:
            try:
                row = json.loads(raw.decode("utf-8"))
            except ValueError:
                continue
            if row.get("error"):
                raise RuntimeError("모델을 받지 못했습니다: " + str(row["error"])[:200])
            total, completed = row.get("total") or 0, row.get("completed") or 0
            if total:
                job.progress = 50 + int(49 * completed / total)
                job.message = f"{name} 모델을 받는 중… {completed / 2**20:.0f}MB / {total / 2**20:.0f}MB"
            else:
                job.message = f"{name}: {row.get('status', '')}"[:120]


def ai_install(job: Job) -> None:
    if not ollama_reachable():
        install_ollama(job)
    job.progress = max(job.progress or 0, 50)
    if not llm.status()["available"]:
        pull_model(job, LLM_MODEL)
    if not llm.status()["available"]:
        raise RuntimeError(llm.status().get("reason") or "AI 도우미가 아직 준비되지 않았습니다.")
    job.message = "AI 도우미가 준비되었습니다."


def start_ai_install() -> bool:
    return ai_job.start(ai_install)
