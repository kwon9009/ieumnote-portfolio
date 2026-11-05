"""축어록 (F12, 결정 23): 한 회기(상담일지)에 축어록 하나. 음성 파일을 올리면 뒤에서 변환하고, 발화 목록을 상담사가 검수해 확정한다. 직접 입력도 된다."""
from datetime import date, datetime
from typing import Annotated, Literal

from pydantic import BaseModel, Field, StringConstraints

from .student import StudentBrief

Speaker = Literal["counselor", "student", "other"]
TranscriptStatus = Literal["queued", "running", "done", "failed", "confirmed"]
Source = Literal["audio", "typed"]


class SegmentOut(BaseModel):
    """발화 하나 — 엔진이 나눈 구간(음성) 또는 직접 입력의 한 줄"""
    no: int
    start: float | None   # 초 — 직접 입력은 없음
    end: float | None
    speaker: Speaker | None   # 상담사가 검수 때 붙인다(엔진은 모른다)
    text: str
    flag: bool   # '확인 필요' — 엔진의 확신이 낮은 구간(services/stt FLAG_*)
    done: bool   # 상담사가 확인했음 — flag가 있는 구간은 done이어야 확정할 수 있다


class EngineOut(BaseModel):
    available: bool
    model: str
    reason: str | None   # 쓸 수 없을 때 할 일 한 줄


class TranscriptOut(BaseModel):
    id: int
    source: Source
    status: TranscriptStatus
    progress: int   # 0~100 (running일 때 의미)
    error: str | None   # failed일 때 까닭
    file_name: str | None   # 올린 파일 이름 — 암호 칸
    audio_available: bool   # 음성이 아직 있어 들을 수 있는가 (확정하면 지운다)
    audio_seconds: int | None
    audio_deleted_at: datetime | None
    segments: list[SegmentOut]
    flags_left: int   # 아직 확인하지 않은 '확인 필요' 수
    model_name: str | None
    transcribed_at: datetime | None
    confirmed_at: datetime | None


class NoteHeadOut(BaseModel):
    id: int
    held_at: datetime
    kind: str
    content: str   # 상세 일지 — AI 요약(F13)을 덧붙일 때 화면이 이어 붙여 보낸다
    case_id: int | None
    pre_intake: bool


class TranscriptPageOut(BaseModel):
    """축어록 화면 한 번에 — 회기 · 학생 · 녹음 동의 · 엔진 상태 · 축어록(없으면 null)"""
    note: NoteHeadOut
    session: int | None   # 학생 회기 번호 (N회기), 보호자 · 교사 · 접수 전 기록은 null
    student: StudentBrief
    recording_consent_at: date | None   # 보호자 녹음 동의일 — 없으면 올릴 수 없다(가이드 p.18)
    engine: EngineOut
    transcript: TranscriptOut | None


class TypedIn(BaseModel):
    text: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200_000)]


class SegmentIn(BaseModel):
    text: Annotated[str, StringConstraints(strip_whitespace=True, max_length=2000)]
    speaker: Speaker | None = None
    done: bool = False


class SegmentsIn(BaseModel):
    """검수 저장 — 발화 수는 그대로(순서대로 글 · 발화자 · 확인 표시만 바뀐다)"""
    segments: list[SegmentIn] = Field(max_length=5000)
