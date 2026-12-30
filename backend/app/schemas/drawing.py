from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, Field, model_validator

Kind = Literal["htp", "kfd"]
# HTP: combined(한 장에 모두), separate(한 장씩), KFD: single
Layout = Literal["combined", "separate", "single"]
Part = Literal["combined", "house", "tree", "person1", "person2", "family"]

LAYOUTS: dict[str, tuple[str, ...]] = {"htp": ("combined", "separate"), "kfd": ("single",)}
# 사후질문은 종이 수와 상관없이 그림 대상마다 묻는다
INQUIRY_PARTS: dict[str, tuple[str, ...]] = {"htp": ("house", "tree", "person1", "person2"), "kfd": ("family",)}
# 그림 이미지는 종이마다 한 장
IMAGE_PARTS: dict[str, tuple[str, ...]] = {"combined": ("combined",), "separate": ("house", "tree", "person1", "person2"), "single": ("family",)}
TEXT_MAX = 4000


class DrawingRecordIn(BaseModel):
    """검사 종류(kind)는 고칠 때 바꿀 수 없다."""
    kind: Kind
    tested_on: date
    minutes: int | None = Field(default=None, ge=1, le=600)  # 분
    layout: Layout
    inquiry: dict[str, str] = Field(default_factory=dict)  # {그림 대상: 질문과 답}
    observation: str | None = Field(default=None, max_length=TEXT_MAX)  # 그린 순서, 지운 곳, 머뭇거린 곳 등
    opinion: str | None = Field(default=None, max_length=TEXT_MAX)

    @model_validator(mode="after")
    def check_parts(self):
        if self.layout not in LAYOUTS[self.kind]:
            raise ValueError(f"{self.kind.upper()}에는 없는 그림 방식입니다: {self.layout}")
        for part, text in self.inquiry.items():
            if part not in INQUIRY_PARTS[self.kind]:
                raise ValueError(f"{self.kind.upper()}에는 없는 그림입니다: {part}")
            if len(text) > TEXT_MAX:
                raise ValueError(f"{part}: 사후질문 기록은 {TEXT_MAX}자까지입니다.")
        return self


class DrawingImageOut(BaseModel):
    """그림의 정보. 이미지는 /api/drawing-images/{id}에서 따로 받는다."""
    id: int
    part: str
    content_type: str
    size: int  # 바이트
    created_at: datetime


class DrawingRecordOut(BaseModel):
    id: int
    student_id: int
    kind: str
    tested_on: date
    minutes: int | None
    layout: str
    inquiry: dict[str, str]
    observation: str | None
    opinion: str | None
    images: list[DrawingImageOut]
    recorded_by_name: str | None
    created_at: datetime
    updated_at: datetime | None
