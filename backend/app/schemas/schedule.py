from datetime import date, datetime
from typing import Annotated, Literal

from pydantic import BaseModel, Field, NaiveDatetime, StringConstraints, model_validator

from .student import StudentBrief

ScheduleKind = Literal["student", "program", "admin", "other"]  # 내담자별, 프로그램별, 행정 업무, 기타
Relation = Literal["student", "guardian", "teacher", "other"]  # SessionNote.kind와 같은 값
Title = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
Note = Annotated[str, StringConstraints(strip_whitespace=True, max_length=200)]
STUDENT_KINDS = ("student",)  # 학생을 골라야 하는 유형


class ScheduleItemOut(BaseModel):
    id: int
    kind: str  # student | program | admin | other
    relation: str | None
    title: str | None
    student: StudentBrief | None
    assessment_name: str | None
    assessment_id: str | None
    starts_at: datetime
    ends_at: datetime | None
    note: str | None
    status: str  # planned | done | cancelled
    source: str  # manual | retest_rule
    done_at: datetime | None
    # 학생이 없는 일정의 나이스 분류
    neis_group: str | None
    neis_type: str | None
    minutes: int | None
    headcount: int | None
    neis_line: str | None
    note_id: int | None = None  # 함께 쓴 상담일지


Minutes = Annotated[int, Field(ge=1, le=600)]  # 분
NeisLine = Annotated[str, StringConstraints(strip_whitespace=True, max_length=200)]
Content = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]


class LogCreate(BaseModel):
    """일정과 함께 쓰는 상담일지. 일시와 관계는 일정의 값을 쓴다."""

    content: Content
    next_plan: str | None = None
    method: Literal["in_person", "phone", "online"] = "in_person"
    minutes: Minutes | None = None
    neis_type: str | None = None
    neis_line: NeisLine | None = None


class ScheduleCreate(BaseModel):
    kind: ScheduleKind
    relation: Relation | None = None  # 비우면 학생 본인
    starts_at: NaiveDatetime  # 한국 시간. 시간대가 붙으면 422
    minutes: Minutes | None = None
    student_id: int | None = None
    title: Title | None = None
    assessment_id: str | None = None
    note: Note | None = None
    log: LogCreate | None = None  # 함께 보내면 완료된 일정이 된다

    @model_validator(mode="after")
    def student_or_title(self) -> "ScheduleCreate":
        """내담자별 일정에는 학생이, 나머지에는 일정명이 있어야 한다."""
        if self.kind == "student":
            if self.student_id is None:
                raise ValueError("학생을 골라 주세요.")
            if self.relation is None:
                self.relation = "student"
        else:
            if self.student_id is None and self.title is None:
                raise ValueError("학생이나 제목 중 하나는 있어야 합니다.")
            if self.relation is not None:
                raise ValueError("관계는 내담자별 일정에만 둡니다.")
            if self.log is not None:
                raise ValueError("상담일지는 내담자별 일정에만 함께 씁니다.")
        return self


Headcount = Annotated[int, Field(ge=1, le=2000)]


class ScheduleUpdate(BaseModel):
    """보낸 칸만 바뀐다."""

    status: Literal["planned", "done", "cancelled"] | None = None
    relation: Relation | None = None
    starts_at: NaiveDatetime | None = None
    note: Note | None = None  # 비우려면 ""
    # 학생이 없는 일정에만 적는다
    neis_group: str | None = None
    neis_type: str | None = None
    minutes: Minutes | None = None
    headcount: Headcount | None = None
    neis_line: NeisLine | None = None


class HolidayOut(BaseModel):
    date: date
    name: str
