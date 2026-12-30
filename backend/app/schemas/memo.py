from datetime import datetime
from typing import Annotated

from pydantic import BaseModel, StringConstraints

MemoContent = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]


class MemoOut(BaseModel):
    id: int
    content: str
    done_at: datetime | None  # null이면 아직 끝내지 않은 메모
    created_at: datetime


class MemoCreate(BaseModel):
    content: MemoContent


class MemoUpdate(BaseModel):
    """done이 true면 지금 시각으로 완료 처리하고, false면 되돌린다."""

    content: MemoContent | None = None
    done: bool | None = None
