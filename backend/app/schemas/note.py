from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, Field, NaiveDatetime, StringConstraints

# 공백만 있는 일지는 받지 않는다
Content = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
# 상담 대상. 학생, 보호자, 담임이나 교사, 기타
NoteKind = Literal["student", "guardian", "teacher", "other"]
NoteMethod = Literal["in_person", "phone", "online"]
# 분
Minutes = Annotated[int, Field(ge=1, le=600)]
# 나이스 상담내용. 비우면 내보낼 때 자동으로 만든다
NeisLine = Annotated[str, StringConstraints(strip_whitespace=True, max_length=200)]


class NoteOut(BaseModel):
    id: int
    held_at: datetime
    kind: NoteKind
    content: str
    next_plan: str | None
    method: NoteMethod
    minutes: int | None
    neis_type: str | None  # 나이스 상담구분(data/neis_types.json)
    neis_line: str | None
    case_id: int | None = None  # null이면 접수 전 기록
    schedule_id: int | None = None  # 함께 만든 일정
    pre_intake: bool = False  # 케이스 없이 적은 기록
    discarded_at: datetime | None = None
    transcript_status: str | None = None  # queued, running, done, failed, confirmed


class NoteCreate(BaseModel):
    """작성자와 케이스는 받지 않는다. 토큰과 주소에서 정한다."""

    held_at: NaiveDatetime  # 한국 시간. 시간대가 붙으면 422
    kind: NoteKind = "student"
    content: Content
    next_plan: str | None = None
    method: NoteMethod = "in_person"
    minutes: Minutes | None = None
    neis_type: str | None = None
    neis_line: NeisLine | None = None


class NoteUpdate(BaseModel):
    """보낸 칸만 바뀐다. null이면 그대로 두고, 비우려면 ""을 보낸다."""

    held_at: NaiveDatetime | None = None
    kind: NoteKind | None = None
    content: Content | None = None
    next_plan: str | None = None
    method: NoteMethod | None = None
    minutes: Minutes | None = None
    neis_type: str | None = None
    neis_line: NeisLine | None = None
