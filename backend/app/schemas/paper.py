from typing import Literal

from pydantic import BaseModel


class SheetMarker(BaseModel):
    """마커 하나. 화면이 6×6 격자를 그대로 그린다(1이 검정)."""

    id: int
    x: float  # mm, 왼쪽 위
    y: float
    size: float
    bits: list[list[int]]


class SheetOption(BaseModel):
    """x는 동그라미의 중심(mm)."""

    value: int
    label: str
    x: float


class SheetItem(BaseModel):
    """y는 줄의 중심(mm)."""

    no: int
    text: str
    y: float


class SheetLayout(BaseModel):
    """검사지의 배치표. 단위는 mm."""

    assessment_id: str
    name: str
    title: str
    instruction: str
    footer: str  # 출처와 검사지 버전
    page_width: float
    page_height: float
    markers: list[SheetMarker]
    options: list[SheetOption]
    bubble_radius: float
    text_x: float
    text_width: float
    header_top: float
    header_height: float
    row_height: float
    row_top: float
    items: list[SheetItem]
    template_version: int


class InterviewSheetOption(BaseModel):
    label: str
    followup: str | None = None  # 이 보기를 골랐을 때 덧붙여 적는 질문


class InterviewSheetItem(BaseModel):
    no: int
    text: str
    options: list[InterviewSheetOption]


class InterviewSheet(BaseModel):
    """면담 검사지에 찍을 내용."""

    assessment_id: str
    title: str
    gate: str  # 번호 없이 먼저 묻는 질문
    gate_options: list[str]
    gate_note: str  # 어느 답일 때 아래 문항에 답하는지
    items: list[InterviewSheetItem]
    source: str


class ScanAnswer(BaseModel):
    """read: 하나만 표시, blank: 표시 없음, unclear: 둘 이상 표시."""

    no: int
    value: int | None
    status: Literal["read", "blank", "unclear"]
    fills: list[float]  # 보기마다 칠해진 비율


class ScanMark(BaseModel):
    """편 사진에서 동그라미의 위치(픽셀)."""

    no: int
    value: int
    x: float
    y: float
    r: float


class ScanResult(BaseModel):
    """사진 판독 결과. 저장하지 않고 화면에 채우기만 한다."""

    assessment_id: str
    answers: list[ScanAnswer]
    image: str  # 평평하게 편 검사지(JPEG, base64)
    width: int
    height: int
    marks: list[ScanMark]
