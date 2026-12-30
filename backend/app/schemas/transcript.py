from datetime import date, datetime
from typing import Annotated, Literal

from pydantic import BaseModel, Field, StringConstraints

from .student import StudentBrief

Speaker = Literal["counselor", "student", "other"]
TranscriptStatus = Literal["queued", "running", "done", "failed", "confirmed"]
Source = Literal["audio", "typed"]


class SegmentOut(BaseModel):
    no: int
    start: float | None  # 초. 직접 입력한 발화는 null
    end: float | None
    speaker: Speaker | None  # 검수할 때 상담사가 고른다
    text: str
    flag: bool  # 확신이 낮아 확인이 필요한 구간(services/stt.py)
    done: bool  # 상담사가 확인했는지


class EngineOut(BaseModel):
    available: bool
    model: str
    reason: str | None


class TranscriptOut(BaseModel):
    id: int
    source: Source
    status: TranscriptStatus
    progress: int  # 0~100 (running일 때 의미)
    error: str | None
    file_name: str | None
    audio_available: bool  # 확정하면 음성을 지운다
    audio_seconds: int | None
    audio_deleted_at: datetime | None
    segments: list[SegmentOut]
    flags_left: int
    model_name: str | None
    transcribed_at: datetime | None
    confirmed_at: datetime | None


class NoteHeadOut(BaseModel):
    id: int
    held_at: datetime
    kind: str
    content: str
    case_id: int | None
    pre_intake: bool


class TranscriptPageOut(BaseModel):
    note: NoteHeadOut
    session: int | None  # 학생 상담의 회기 번호
    student: StudentBrief
    recording_consent_at: date | None  # 보호자 녹음 동의일. null이면 음성을 올릴 수 없다
    engine: EngineOut
    transcript: TranscriptOut | None


class TypedIn(BaseModel):
    text: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200_000)]


class SegmentIn(BaseModel):
    text: Annotated[str, StringConstraints(strip_whitespace=True, max_length=2000)]
    speaker: Speaker | None = None
    done: bool = False


class SegmentsIn(BaseModel):
    """발화의 개수와 순서는 바꿀 수 없다."""
    segments: list[SegmentIn] = Field(max_length=5000)
