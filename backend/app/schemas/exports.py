"""실적 내보내기 스키마 (F9-b): 나이스 업로드 파일의 줄 · 선택 값 · '올렸음' 표시"""
from datetime import date, datetime
from typing import Annotated

from pydantic import BaseModel, Field, StringConstraints

Value = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=30)]


class NeisRowOut(BaseModel):
    """화면의 나이스 줄 하나 — 파일의 열이 될 값과 상태(채울 까닭 · 올린 날). 학생 이름은 상담사 화면에만, 파일엔 없다"""
    key: str                      # "note:12" · "schedule:7" — '올렸음' 표시에 쓴다
    held_at: datetime
    who: str                      # 학생 본인 · 보호자 · 교사 · 프로그램 · 행정 업무
    student_label: str | None     # '2-1-07 강하루' 또는 일정 제목
    category: str | None
    group: str | None
    neis_type: str | None
    headcount: int | None
    school_year: int
    grade: int | None
    gender: str | None
    title: str | None             # '20261029_1' — 파일을 한 번 만들면 고정
    line: str | None              # 적은 한 줄 또는 자동 문장
    auto: bool
    minutes: int | None
    method: str
    uploaded_at: datetime | None
    issues: list[str]             # 비어 있으면 올릴 줄. 아니면 채울 까닭(상담구분 · 걸린 시간 · 중분류 · 상담인원 · 한 줄에 이름)
    case_id: int | None = None
    student_id: int | None = None
    note_id: int | None = None
    schedule_id: int | None = None


class NeisListOut(BaseModel):
    rows: list[NeisRowOut]
    ready: int                    # 파일에 들어갈 줄
    fill: int                     # 채울 줄
    uploaded: int                 # 이미 올린 줄(기간 보기에서)


class NeisValues(BaseModel):
    """처음 한 번 고르는 값 셋 — 학교마다 달라 화면이 기억한다(F14 학교 프로필로 옮긴다). 기본값은 다른 상담 도구 · 가이드 예시"""
    category: Value = "Wee클래스"
    wee: Value = "Y"
    affiliation: Value = "전문상담교사"


class NeisFileIn(BaseModel):
    start: date | None = None
    end: date | None = None
    pending: bool = True          # 아직 안 올린 줄만
    values: NeisValues = Field(default_factory=NeisValues)


class UploadedIn(BaseModel):
    keys: Annotated[list[str], Field(min_length=1, max_length=2000)]
    uploaded: bool = True         # False = 올림 취소


class UploadedOut(BaseModel):
    updated: int
