"""메모(대시보드 체크 목록) 스키마 (P4 4-1)."""
from datetime import datetime
from typing import Annotated

from pydantic import BaseModel, StringConstraints

# 메모 내용: 앞뒤 공백을 지운 뒤 1~500자
MemoContent = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]


class MemoOut(BaseModel):
    """메모 한 줄. 상담사 자신의 것만 오간다."""
    id: int
    content: str
    done_at: datetime | None  # 비어 있으면 아직 안 함
    created_at: datetime


class MemoCreate(BaseModel):
    content: MemoContent


class MemoUpdate(BaseModel):
    """보낸 칸만 바뀐다. done: true면 지금 시각으로 끝남, false면 다시 '아직'으로."""
    content: MemoContent | None = None
    done: bool | None = None
