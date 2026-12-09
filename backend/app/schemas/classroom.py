"""학급 실시 스키마 (F7): 세션 열기 · 세션 상태(출석번호별 진행) · 학생 PC의 번호 고르기"""
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field


class SessionCreate(BaseModel):
    """세션 열기: 검사와 반. 학년도는 올해. 반의 일부만 실시하려면 그 학생들의 번호(id)를 함께 보낸다 (F25-i)."""
    assessment_id: str
    grade: int = Field(ge=1, le=6)
    class_no: int = Field(ge=1, le=50)
    student_ids: list[int] | None = Field(default=None, max_length=200)  # 비우면 반 전체


class SessionRow(BaseModel):
    """출석번호 한 줄 — 상담사 화면의 진행 현황."""
    number: int
    name: str
    student_id: int
    run_id: int | None  # 참여했으면 그 실시
    status: Literal["none", "joined", "done", "other"]  # 안 함 · 답하는 중 · 제출 · 다른 선생님 담당(참여 못 함)
    seen_count: int
    total_score: int | None  # 제출한 줄만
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
    joined: int  # 참여(답하는 중 + 제출)
    done: int


class SessionBrief(BaseModel):
    """검사 시작 화면의 '진행 중인 학급 실시' 한 줄."""
    id: int
    label: str
    assessment_name: str
    code: str
    done: int
    total: int


class JoinIn(BaseModel):
    """학생 PC: 출석번호."""
    number: int = Field(ge=1, le=99)
