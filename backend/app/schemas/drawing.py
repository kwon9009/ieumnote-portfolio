"""그림검사 기록 스키마 (F18-d, 결정 90): HTP(집 · 나무 · 사람) · KFD(동적 가족화)는 채점할 문항이 없다 — 실시 정보 · 사후질문의 질문과 답 · 관찰 · 소견을 적고, 그림 이미지는 따로 올린다."""
from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, Field, model_validator

Kind = Literal["htp", "kfd"]
Layout = Literal["combined", "separate", "single"]  # HTP: combined(통합형 — 한 장에 집 · 나무 · 사람) · separate(개별형 — 장마다) / KFD: single(한 장)
Part = Literal["combined", "house", "tree", "person1", "person2", "family"]  # 그림 한 장 · 사후질문 한 묶음이 가리키는 대상

LAYOUTS: dict[str, tuple[str, ...]] = {"htp": ("combined", "separate"), "kfd": ("single",)}
INQUIRY_PARTS: dict[str, tuple[str, ...]] = {"htp": ("house", "tree", "person1", "person2"), "kfd": ("family",)}  # 사후질문은 종이 수와 상관없이 그림 대상마다
IMAGE_PARTS: dict[str, tuple[str, ...]] = {"combined": ("combined",), "separate": ("house", "tree", "person1", "person2"), "single": ("family",)}  # 그림 이미지는 종이마다 한 장
TEXT_MAX = 4000


class DrawingRecordIn(BaseModel):
    """새로 적기 · 고치기에 받는 내용. 실시일은 오늘 이후 · 2000년 전이면 서버가 422. 고칠 때 검사 종류(kind)는 바꿀 수 없다."""
    kind: Kind
    tested_on: date
    minutes: int | None = Field(default=None, ge=1, le=600)  # 걸린 시간(분) — 비워도 된다
    layout: Layout
    inquiry: dict[str, str] = Field(default_factory=dict)  # 그림 대상 → 질문과 답(자유 글). 예: {"house": "이 집에는 누가 사나요? – 우리 가족이요."}
    observation: str | None = Field(default=None, max_length=TEXT_MAX)  # 그린 순서 · 지운 곳 · 머뭇거린 곳 · 그리면서 한 말
    opinion: str | None = Field(default=None, max_length=TEXT_MAX)  # 상담사 소견 — 진단명 · 단정은 쓰지 않는다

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
    """붙인 그림 한 장의 정보 — 바이트는 GET /api/drawing-images/{id}로 따로 받는다(<img>는 토큰을 못 보내므로 화면이 받아서 blob으로)."""
    id: int
    part: str
    content_type: str
    size: int  # 바이트
    created_at: datetime


class DrawingRecordOut(BaseModel):
    """한 건 — 검사 이력 표의 한 줄과 고치기 창이 쓴다. 그림은 정보만(바이트 없음)."""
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
    recorded_by_name: str | None  # 기록한 상담사 이름
    created_at: datetime
    updated_at: datetime | None
