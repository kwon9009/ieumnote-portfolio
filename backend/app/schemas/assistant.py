from typing import Annotated

from pydantic import BaseModel, StringConstraints

from .note import NoteKind


class AssistantStatusOut(BaseModel):
    available: bool
    model: str
    reason: str | None
    label: str | None  # 내장 모델의 이름(경량, 균형, 고성능)


class DraftIn(BaseModel):
    """note_id(고치는 일지), case_id, student_id(새 일지) 중 하나로 대상을 정한다."""

    student_id: int | None = None
    case_id: int | None = None
    note_id: int | None = None
    memo: Annotated[str, StringConstraints(strip_whitespace=True, max_length=20_000)] = ""
    kind: NoteKind = "student"
    neis_type: str | None = None


class DraftOut(BaseModel):
    content: str
    neis_line: str
    sources: list[str]  # 초안에 쓴 자료
    warnings: list[str]  # 진단명이 섞였을 때의 안내
    model: str
    seconds: float


class SummaryOut(BaseModel):
    summary: str
    sources: list[str]
    warnings: list[str]
    model: str
    seconds: float
