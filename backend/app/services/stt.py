"""축어록 음성 인식 (F12, 결정 23): 상담 음성 파일을 이 PC 안에서 글로 옮긴다 — faster-whisper(CTranslate2 Whisper, CPU · int8), 외부 전송 없음.

흐름: 올리기(routers/transcripts — 녹음 동의가 있어야) → 암호화해 두고 줄에 넣음(enqueue) → 작업 스레드 하나가 차례로 변환(run) → 발화 목록(segments, 암호 칸)과
'확인 필요' 표시(엔진의 확신이 낮은 구간) → 상담사 검수 → 확정하면 음성 삭제. 서버가 꺼져 멈춘 변환은 켤 때 다시 줄에(requeue_pending).
엔진 · 모델은 처음 변환할 때 한 번 올린다(서버 시작은 기다리지 않는다). 패키지 · 모델이 없으면 올리기부터 503 — status()가 까닭을 준다.
시험은 ENGINE을 가짜로 바꾸고 INLINE=True로 그 자리에서 돌린다(작업 스레드 · 서버 DB를 쓰지 않는다)."""
import importlib.util
import io
import logging
import queue
import re
import threading
import time
from datetime import datetime
from pathlib import Path

from sqlalchemy.orm import Session

from ..core import audio_store
from ..core.clock import now_kst
from ..core.config import STT_MODEL, STT_MODEL_DIR, STT_THREADS, TRIAL
from ..core.crypto import DecryptError
from ..models import Transcript

log = logging.getLogger("uvicorn.error")

SPEAKERS = ("counselor", "student", "other")   # 발화자 — 상담사 · 학생 · 그 밖(보호자 · 담임). 엔진은 누가 말했는지 모른다(화자 분리 없음) — 검수 때 상담사가 붙인다
LANGUAGE = "ko"
# '확인 필요' 기준 — 엔진이 낸 확신 값. 평균 로그확률이 낮거나(잘 안 들림), 말이 없을 확률이 높거나(잡음을 글로 만듦), 같은 말이 반복되면(환각) 표시
FLAG_LOGPROB = -0.8
FLAG_NO_SPEECH = 0.6
FLAG_COMPRESSION = 2.4
MAX_SEGMENTS = 5000
MAX_SEGMENT_CHARS = 2000
MAX_TYPED_CHARS = 200_000
_TYPED_SPEAKER = re.compile(r"^\s*(상담사|상담자|상|학생|내담자|내|보호자|기타)\s*[:：]\s*")
_TYPED_SPEAKER_KEY = {"상담사": "counselor", "상담자": "counselor", "상": "counselor", "학생": "student", "내담자": "student", "내": "student", "보호자": "other", "기타": "other"}

INLINE = False   # 시험용: 줄에 넣지 않고 그 자리에서(요청의 세션으로) 변환한다


class EngineError(Exception):
    """엔진을 쓸 수 없는 까닭 — 화면에 그대로 보여 줄 한국어 문장"""


def current_model() -> str:
    """쓰는 모델 이름 — 학교 설정에서 고른 것(selected.json, F16-d)이 있으면 그것, 없으면 .env의 STT_MODEL"""
    from . import engine
    try:
        if engine.selected_file().is_file():
            return engine.selected()["stt"]
    except OSError:
        pass
    return STT_MODEL


def model_path() -> Path | None:
    """모델 폴더 — 이름이 절대 경로면 그 폴더, 아니면 STT_MODEL_DIR 아래 이름 폴더. model.bin이 있어야 모델이다."""
    name = current_model()
    candidate = Path(name)
    if candidate.is_absolute():
        return candidate if (candidate / "model.bin").is_file() else None
    inside = STT_MODEL_DIR / name
    return inside if (inside / "model.bin").is_file() else None


def status() -> dict:
    """화면 · 올리기가 보는 엔진 상태 — available이 거짓이면 reason에 할 일 한 줄(패키지 설치 · 모델 받기)"""
    if TRIAL:   # 체험판에는 음성 인식 패키지(약 270MB)와 모델을 넣지 않았다
        return {"available": False, "model": current_model(), "reason": "체험판에는 음성 인식을 넣지 않았습니다. 직접 입력으로 축어록을 써 볼 수 있습니다."}
    # 패키지가 있는지 찾아보기만 한다(0.3ms). 전에는 여기서 불러와(import) 보았는데, 딸린 모듈 수백 개를 디스크에서 읽느라
    # 서버를 켜고 축어록 화면을 처음 열 때 6초를 넘긴 적이 있다(2026-12-30, e2e/icons.mjs). 불러오는 일은 변환을 시작할 때 한다(_load)
    if importlib.util.find_spec("faster_whisper") is None:
        return {"available": False, "model": current_model(),
                "reason": "음성 인식 패키지(faster-whisper)가 설치되지 않았습니다. backend 폴더에서 .venv\\Scripts\\python.exe -m pip install -r requirements-stt.txt 를 실행하세요."}
    if model_path() is None:
        return {"available": False, "model": current_model(),
                "reason": f"음성 인식 모델({current_model()})이 아직 없습니다. 설정의 음성 인식에서 모델을 다운로드하세요(개발 PC는 python -m app.stt_download)."}
    return {"available": True, "model": current_model(), "reason": None}


class WhisperEngine:
    """faster-whisper를 감싼다 — 모델은 처음 쓸 때 한 번 올리고(수 초, turbo 1.6GB) 그대로 둔다. CPU · int8 · 스레드 STT_THREADS."""

    def __init__(self) -> None:
        self._model = None
        self._name = ""
        self._lock = threading.Lock()

    def reset(self) -> None:
        """고른 모델이 바뀌었다(F16-d) — 다음 변환 때 새로 올린다"""
        with self._lock:
            self._model, self._name = None, ""

    def _load(self):
        with self._lock:
            name = current_model()
            if self._model is None or self._name != name:
                path = model_path()
                if path is None:
                    raise EngineError(status()["reason"])
                from faster_whisper import WhisperModel
                started = time.monotonic()
                self._model = WhisperModel(str(path), device="cpu", compute_type="int8", cpu_threads=STT_THREADS, local_files_only=True)
                self._name = name
                log.info("음성 인식 모델을 올렸습니다: %s (%.1f초)", name, time.monotonic() - started)
            return self._model

    def transcribe(self, audio: bytes, on_progress) -> tuple[list[dict], float]:
        """음성 바이트 → (발화 목록, 길이(초)). 발화마다 on_progress(0~99)를 부른다. 평문은 메모리(BytesIO)에만."""
        model = self._load()
        segments, info = model.transcribe(io.BytesIO(audio), language=LANGUAGE, beam_size=5, vad_filter=True, condition_on_previous_text=False)
        duration = float(info.duration or 0)
        rows: list[dict] = []
        for segment in segments:
            text = segment.text.strip()
            if not text:
                continue
            flagged = segment.avg_logprob < FLAG_LOGPROB or segment.no_speech_prob > FLAG_NO_SPEECH or segment.compression_ratio > FLAG_COMPRESSION
            rows.append({"no": len(rows) + 1, "start": round(float(segment.start), 1), "end": round(float(segment.end), 1), "speaker": None,
                         "text": text[:MAX_SEGMENT_CHARS], "flag": bool(flagged), "done": False})
            if duration > 0:
                on_progress(min(99, int(segment.end / duration * 100)))
            if len(rows) >= MAX_SEGMENTS:
                break
        return rows, duration


ENGINE = WhisperEngine()   # 시험은 이것을 가짜로 바꾼다


def typed_segments(text: str) -> list[dict]:
    """직접 입력(결정 23 '직접 입력 경로도 유지'): 줄마다 발화 하나. '상담사:' · '학생:' 같은 머리가 있으면 발화자로 읽고 뗀다. 빈 줄은 건너뛴다."""
    rows: list[dict] = []
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        speaker = None
        found = _TYPED_SPEAKER.match(line)
        if found:
            speaker = _TYPED_SPEAKER_KEY[found.group(1)]
            line = line[found.end():].strip()
            if not line:
                continue
        rows.append({"no": len(rows) + 1, "start": None, "end": None, "speaker": speaker, "text": line[:MAX_SEGMENT_CHARS], "flag": False, "done": False})
        if len(rows) >= MAX_SEGMENTS:
            break
    return rows


def flags_left(segments: list[dict] | None) -> int:
    """아직 확인하지 않은 '확인 필요' 구간 수 — 0이어야 확정할 수 있다"""
    return sum(1 for row in segments or [] if row.get("flag") and not row.get("done"))


# ── 작업 줄과 스레드 ──
_queue: "queue.Queue[int]" = queue.Queue()
_worker: threading.Thread | None = None
_worker_lock = threading.Lock()


def enqueue(transcript_id: int, db: Session) -> None:
    """요청 안에서 부른다(줄은 commit 뒤에 넣는다 — 작업 스레드가 줄을 읽을 때 DB에 있어야 한다). 시험(INLINE)은 그 자리에서 같은 세션으로."""
    if INLINE:
        run(db, transcript_id)
    else:
        _queue.put(transcript_id)


def start_worker() -> None:
    """작업 스레드 하나 — 서버가 켜질 때(main.lifespan). 변환은 차례로 하나씩(CPU를 다 쓰지 않게)."""
    global _worker
    with _worker_lock:
        if _worker is None or not _worker.is_alive():
            _worker = threading.Thread(target=_loop, name="stt-worker", daemon=True)
            _worker.start()


def _loop() -> None:
    while True:
        transcript_id = _queue.get()
        try:
            process(transcript_id)
        except Exception:   # 한 건이 터져도 스레드는 산다 — 다음 건을 받는다
            log.exception("축어록 변환 중 처리하지 못한 오류: 축어록 %s", transcript_id)
        finally:
            _queue.task_done()


def process(transcript_id: int) -> None:
    """작업 스레드에서 — 자기 세션으로"""
    from ..database import SessionLocal   # 모듈 맨 위에서 가져오지 않는다 — 시험이 이 모듈을 올릴 때 서버 DB에 붙지 않게
    db = SessionLocal()
    try:
        run(db, transcript_id)
    finally:
        db.close()


def run(db: Session, transcript_id: int) -> None:
    """변환 한 건: queued → running(진행률) → done(발화 · 길이 · 모델 · 시각) 또는 failed(까닭 한 줄). 음성은 여기서 지우지 않는다 — 확정할 때(결정 23)."""
    transcript = db.get(Transcript, transcript_id)
    if transcript is None or transcript.status != "queued" or transcript.audio_path is None:
        return
    transcript.status, transcript.progress, transcript.error = "running", 0, None
    db.commit()
    last = {"progress": 0, "at": time.monotonic()}

    def on_progress(progress: int) -> None:   # 5%마다 · 2초에 한 번만 DB에 — 화면이 3초마다 묻는다
        if progress - last["progress"] >= 5 and time.monotonic() - last["at"] >= 2:
            last["progress"], last["at"] = progress, time.monotonic()
            transcript.progress = progress
            db.commit()

    started = time.monotonic()
    try:
        audio = audio_store.load(transcript.audio_path, transcript.id)
        rows, duration = ENGINE.transcribe(audio, on_progress)
    except Exception as error:   # 어떤 오류든 축어록은 failed — 문장엔 음성 · 글 조각을 싣지 않는다
        transcript.status, transcript.progress, transcript.error = "failed", 0, plain_reason(error)
        db.commit()
        log.warning("축어록 변환 실패: 축어록 %s (%s)", transcript_id, type(error).__name__)
        return
    transcript.segments = rows
    transcript.audio_seconds = int(duration) if duration else None
    transcript.model_name = current_model()
    transcript.status, transcript.progress, transcript.error = "done", 100, None
    transcript.transcribed_at = now_kst()
    db.commit()
    log.info("축어록 변환 끝: 축어록 %s, 발화 %d, %.0f초 음성을 %.0f초에", transcript_id, len(rows), duration, time.monotonic() - started)


def plain_reason(error: Exception) -> str:
    """실패 까닭을 상담사가 할 일이 보이는 한 줄로 — 엔진 · 패키지 문장(EngineError), 못 읽는 파일, 키 문제, 그 밖"""
    if isinstance(error, EngineError):
        return str(error)[:200]
    if isinstance(error, DecryptError):
        return "음성 파일을 풀 수 없습니다. DATA_KEY가 이 DB의 키인지 확인한 뒤 다시 업로드해 주세요."
    name = type(error).__name__
    module = type(error).__module__ or ""
    if module.startswith("av") or name in ("InvalidDataError", "FFmpegError", "ValueError", "EOFError"):
        return "음성 파일을 읽지 못했습니다. m4a, mp3, wav 녹음 파일인지 확인한 뒤 다시 업로드해 주세요."
    if isinstance(error, MemoryError):
        return "메모리가 모자라 변환하지 못했습니다. 다른 프로그램을 닫거나 파일을 나눠 업로드해 주세요."
    return "변환 중 오류가 났습니다. 다시 시도하고, 반복되면 서버 기록을 확인해 주세요."


def requeue_pending(db: Session) -> int:
    """서버를 켤 때(main.lifespan): 줄에 있었거나 변환 중이던 축어록을 다시 줄에 — 음성 파일이 남아 있을 때만. 없으면 failed로(다시 올려야 한다). 다시 넣은 수를 돌려준다."""
    count = 0
    for transcript in db.query(Transcript).filter(Transcript.status.in_(("queued", "running"))).order_by(Transcript.id).all():
        if audio_store.exists(transcript.audio_path):
            transcript.status, transcript.progress, transcript.error = "queued", 0, None
            _queue.put(transcript.id)
            count += 1
        else:
            transcript.status, transcript.error = "failed", "서버가 꺼져 변환이 멈췄고 음성 파일이 없습니다. 다시 업로드해 주세요."
    db.commit()
    if count:
        log.info("멈췄던 축어록 변환 %d건을 다시 줄에 넣었습니다", count)
    return count


def seconds_text(seconds: int | None) -> str:
    """41분 12초 — 화면 · 기록용"""
    if seconds is None:
        return ""
    minutes, rest = divmod(int(seconds), 60)
    return f"{minutes}분 {rest}초" if minutes else f"{rest}초"


def stamp(value: datetime | None) -> str | None:
    return value.isoformat(timespec="seconds") if value is not None else None


def reset() -> None:
    """학교 설정에서 음성 인식 모델을 바꿨다 — 올린 모델을 내린다(다음 변환 때 고른 것을 올린다)"""
    ENGINE.reset()
