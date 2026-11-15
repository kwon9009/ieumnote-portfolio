"""종이 검사지 스키마 (F8): 인쇄 배치표 · 사진 읽기 결과"""
from typing import Literal

from pydantic import BaseModel


class SheetMarker(BaseModel):
    """귀퉁이 표식 하나 — 화면이 6×6 격자를 그대로 그린다 (1 = 검정)."""
    id: int
    x: float  # mm, 왼쪽 위
    y: float
    size: float
    bits: list[list[int]]


class SheetOption(BaseModel):
    """보기 하나와 그 동그라미 열의 가운데 x (mm)."""
    value: int
    label: str
    x: float


class SheetItem(BaseModel):
    """문항 하나와 그 줄의 가운데 y (mm)."""
    no: int
    text: str
    y: float


class SheetLayout(BaseModel):
    """인쇄 배치표 — 숫자는 모두 mm. 화면은 이 표대로 그리고 서버는 이 표대로 읽는다."""
    assessment_id: str
    name: str
    title: str
    instruction: str
    footer: str  # 출처 + 검사지 버전 (결정 29)
    page_width: float
    page_height: float
    markers: list[SheetMarker]
    options: list[SheetOption]
    bubble_radius: float
    text_x: float
    text_width: float
    header_top: float  # 보기 이름 줄(값 + 이름)의 위쪽 — 가장 길게 접히는 보기 이름만큼 높다 (F18-e)
    header_height: float
    row_height: float  # 문항 줄 높이 — 한 검사지 안에서는 모두 같다. 문항이 길어 두세 줄로 접히면 그만큼 높다 (F18-e)
    row_top: float  # 첫 문항 줄의 위쪽 — 지시문 · 보기 이름이 길면 내려간다 (F18-d · e). 화면은 items의 y로 그리므로 참고값
    items: list[SheetItem]
    template_version: int


class InterviewSheetOption(BaseModel):
    label: str
    followup: str | None = None  # 이 보기를 골랐을 때 덧붙여 적는 말의 물음(P4의 '어떤 방법을 생각했습니까?'). 없으면 None


class InterviewSheetItem(BaseModel):
    no: int
    text: str
    options: list[InterviewSheetOption]


class InterviewSheet(BaseModel):
    """면담 검사지 (F23-b, F23-e): 학생이 직접 답하거나 상담사가 묻고 적는 종이. 화면이 이대로 그려 인쇄한다."""
    assessment_id: str
    title: str
    gate: str  # 번호 없이 먼저 묻는 질문
    gate_options: list[str]
    gate_note: str  # 먼저 묻는 질문 아래 한 줄: 어느 답일 때 아래 문항에 답하는가
    items: list[InterviewSheetItem]
    source: str  # 출처와 저작권 줄


class ScanAnswer(BaseModel):
    """사진에서 읽은 문항 하나. read = 하나만 표시됨 / blank = 표시 없음 / unclear = 둘 이상 — 뒤의 둘은 상담사가 본다."""
    no: int
    value: int | None
    status: Literal["read", "blank", "unclear"]
    fills: list[float]  # 보기마다 칠해진 비율 — 확인할 때 참고


class ScanMark(BaseModel):
    """편 사진 위 동그라미 자리(픽셀) — 화면이 읽은 표시를 그 위에 그린다."""
    no: int
    value: int
    x: float
    y: float
    r: float


class ScanResult(BaseModel):
    """사진 읽기 결과. 저장된 것은 없다 — 화면이 미리 채우고, 상담사가 확인한 뒤 평소대로 저장한다."""
    assessment_id: str
    answers: list[ScanAnswer]
    image: str  # 평면으로 편 검사지 JPEG(base64)
    width: int
    height: int
    marks: list[ScanMark]
