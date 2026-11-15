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
    risk: bool  # 위험 응답인가: 원판 양식의 음영 칸. 기록지에서 회색 바탕으로 찍힌다
    followup: str | None = None  # 이 보기를 골랐을 때 덧붙여 적는 말의 물음(P4의 '어떻게요?'). 없으면 None


class InterviewSheetItem(BaseModel):
    no: int
    text: str
    options: list[InterviewSheetOption]


class InterviewSheetRow(BaseModel):
    label: str  # 위험 구분의 이름
    cells: list[str]  # 열마다의 글. 빈 글이면 빈 칸(원판의 Higher 줄 첫 칸)


class InterviewSheetTable(BaseModel):
    head: str  # 첫 열의 이름
    group: str  # 나머지 열을 묶는 이름
    columns: list[str]
    rows: list[InterviewSheetRow]


class InterviewSheet(BaseModel):
    """면담 기록지 (F23-b): 상담사가 종이로 뽑아 학생에게 묻고 손으로 적는 양식. 화면이 이대로 그려 인쇄한다."""
    assessment_id: str
    title: str
    gate: str  # 번호 없이 먼저 묻는 질문
    gate_options: list[str]
    gate_note: str  # 먼저 묻는 질문 아래 한 줄: 어느 답일 때 아래 질문을 묻는가
    questions_title: str
    items: list[InterviewSheetItem]
    table: InterviewSheetTable
    shade_note: str  # 회색 바탕의 뜻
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
