"""화면 안에서 받기 (F16-b · F16-d, 결정 85 · 87): 상담사가 명령 프롬프트 · 올라마 없이 — 음성 인식 모델과 AI 모델을 학교 설정의 버튼으로.

작업은 서버 안의 스레드 하나(종류마다 하나)로 돌고, 화면은 /api/system/state를 2초마다 봐서 진행률 · 문장을 보인다. 결과 파일에 학생 정보는 없다.
- 음성 인식: faster-whisper가 쓰는 허깅페이스 저장소를 STT_MODEL_DIR\\<이름> 에 받는다. 진행률은 받은 바이트 ÷ 대략 크기.
- AI 모델: engine.LLM_MODELS 의 GGUF 파일을 STT_MODEL_DIR\\llm 에 받고(크기 · 머리 'GGUF' 대조), 고른 모델이 없으면 그것을 고르고 엔진을 켠다(services/engine)."""
import threading
import time
import urllib.request
from pathlib import Path

from ..core.config import STT_MODEL, STT_MODEL_DIR
from . import engine, llm


class Job:
    """한 작업의 상태 — 화면이 보는 것. 한 번에 하나만 돈다(같은 종류)"""

    def __init__(self, kind: str) -> None:
        self.kind = kind
        self.running = False
        self.progress: int | None = None   # 0~100, 모르면 None
        self.message = ""
        self.error = ""
        self.done = False
        self.target = ""
        self._lock = threading.Lock()

    def snapshot(self) -> dict:
        return {"running": self.running, "progress": self.progress, "message": self.message, "error": self.error, "done": self.done, "target": self.target}

    def start(self, target, *args) -> bool:
        """스레드로 돌린다 — 이미 돌고 있으면 False"""
        with self._lock:
            if self.running:
                return False
            self.running, self.done, self.error, self.progress, self.message = True, False, "", 0, "준비 중…"
            self.target = str(args[0]) if args else ""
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
llm_job = Job("llm")


def folder_size(folder: Path) -> int:
    try:
        return sum(item.stat().st_size for item in folder.rglob("*") if item.is_file())
    except OSError:
        return 0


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


# ── 음성 인식 ──
def stt_selected() -> str:
    return engine.selected()["stt"] if engine.selected_file().is_file() else STT_MODEL


def stt_state() -> dict:
    chosen = stt_selected()
    return {"model": chosen, "ready": engine.stt_ready(chosen), "selected": chosen, "models": engine.stt_models(), "job": stt_job.snapshot()}


def stt_download(job: Job, name: str) -> None:
    row = engine.STT_MODELS.get(name)
    if row is None:
        raise ValueError(f"다운로드할 수 있는 모델이 아닙니다: {name}")
    target = STT_MODEL_DIR / name
    if (target / "model.bin").is_file():
        job.message = "이미 있습니다."
        return
    import huggingface_hub
    target.mkdir(parents=True, exist_ok=True)
    expected = row["size"]
    job.message = f"{row['label']} 모델 다운로드 중… ({expected / 2**30:.1f}GB)"
    finished = threading.Event()

    def watch() -> None:
        while not finished.wait(1.0):
            got = folder_size(target)
            job.progress = min(99, int(got * 100 / expected))
            job.message = f"{row['label']} 모델 다운로드 중… {got / 2**20:.0f}MB / 약 {expected / 2**20:.0f}MB"
    threading.Thread(target=watch, daemon=True).start()
    try:
        huggingface_hub.snapshot_download(row["repo"], local_dir=str(target), allow_patterns=["config.json", "preprocessor_config.json", "model.bin", "tokenizer.json", "vocabulary.*"])
    finally:
        finished.set()
    if not (target / "model.bin").is_file():
        raise RuntimeError("모델 파일이 다운로드되지 않았습니다. 인터넷 연결을 확인하고 다시 눌러 주세요.")
    job.message = f"{row['label']} 모델을 다운로드했습니다. 축어록에서 바로 쓸 수 있습니다."


def start_stt_download(name: str | None = None) -> bool:
    return stt_job.start(stt_download, name or stt_selected())


# ── AI 모델 · 엔진 ──
def ai_state() -> dict:
    status = llm.status()
    return {**engine.state(), "ready": bool(status["available"]), "model": status.get("model") or "", "reason": status.get("reason"), "job": llm_job.snapshot()}


def llm_download(job: Job, key: str, start_engine: bool = True) -> None:
    """start_engine: 받은 뒤 고른 모델이면 엔진을 켠다(화면). 명령(model_cli)은 False — 서버가 켜질 때 켠다"""
    row = engine.LLM_MODELS.get(key)
    if row is None:
        raise ValueError(f"다운로드할 수 있는 모델이 아닙니다: {key}")
    target = engine.model_file(key)
    if engine.model_ready(key):
        job.message = "이미 있습니다."
    else:
        job.message = f"{row['label']} 모델 다운로드 중… ({row['size'] / 2**30:.1f}GB)"
        download_file(row["url"], target, job, span=(0, 99), label=f"{row['label']} 모델")
        try:
            size = target.stat().st_size
            with open(target, "rb") as handle:
                head = handle.read(4)
        except OSError:
            size, head = 0, b""
        if size != row["size"] or head != engine.GGUF_MAGIC:
            target.unlink(missing_ok=True)
            raise RuntimeError("다운로드한 모델 파일이 온전하지 않습니다(크기, 형식). 인터넷 연결을 확인하고 다시 눌러 주세요.")
        job.message = f"{row['label']} 모델을 다운로드했습니다."
    chosen = engine.selected()
    if chosen["llm"] is None or not engine.model_ready(chosen["llm"]):
        engine.save_selected(llm=key)
    if start_engine and engine.selected()["llm"] == key and engine.selected()["engine_on"]:
        job.message += " AI 엔진을 켜는 중…"
        engine.start(key)
        for _ in range(engine.LOAD_WAIT * 2):   # 켜질 때까지 작업을 '진행 중'으로 둔다 — 켜진 뒤에 '켜는 중'이 남지 않게. 엔진이 꺼지거나 못 켜도 끝낸다
            if not engine.loading():
                break
            time.sleep(0.5)
        job.message = f"{row['label']} 모델을 다운로드했습니다. " + ("AI 엔진이 켜졌습니다." if engine.running() else (engine.last_error() or "AI 엔진이 아직 뜨지 않았습니다."))


def start_llm_download(key: str) -> bool:
    return llm_job.start(llm_download, key)
