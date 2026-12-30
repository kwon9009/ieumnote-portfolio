from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field


class SessionCreate(BaseModel):
    """student_ids를 비우면 반 전체를 대상으로 한다."""

    assessment_id: str
    grade: int = Field(ge=1, le=6)
    class_no: int = Field(ge=1, le=50)
    student_ids: list[int] | None = Field(default=None, max_length=200)


class SessionRow(BaseModel):
    number: int
    name: str
    student_id: int
    run_id: int | None
    status: Literal["none", "joined", "done"]
    seen_count: int
    total_score: int | None  # 제출한 학생만
    band_label: str | None


class SessionOut(BaseModel):
    id: int
    code: str
    assessment_id: str
    assessment_name: str
    school_year: int
    grade: int
    class_no: int
    label: str  # "2학년 1반". 일부만 고른 세션이면 "2학년 1반 3명"
    expires_at: datetime
    closed_at: datetime | None
    item_count: int
    rows: list[SessionRow]
    joined: int  # 답하는 중이거나 제출한 학생 수
    done: int


class SessionBrief(BaseModel):
    id: int
    label: str
    assessment_name: str
    code: str
    done: int
    total: int


class JoinIn(BaseModel):
    number: int = Field(ge=1, le=99)
