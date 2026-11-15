"""검사 등록기 스키마 (F11, 결정 79): 등록 검사의 양식 값(기본 정보 · 보기 · 문항 · 채점 · 사용권 · 공개 범위 · 상태)과 목록, 엑셀 가져오기 결과.
모양(글자 수 · 개수 · 보기 값)은 여기서, 뜻(구간 빈틈 · 위기 규칙 · 빈 칸)은 등록할 때 services/registry.check_registration이 본다"""
from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, Field, StringConstraints

Short = Annotated[str, StringConstraints(strip_whitespace=True, max_length=40)]
Name = Annotated[str, StringConstraints(strip_whitespace=True, max_length=100)]
Line = Annotated[str, StringConstraints(strip_whitespace=True, max_length=200)]
Text = Annotated[str, StringConstraints(strip_whitespace=True, max_length=300)]


class OptionIn(BaseModel):
    value: Annotated[int, Field(ge=-100, le=100)]
    label: Short = ""


class ItemIn(BaseModel):
    text: Text = ""
    reverse: bool = False              # 역채점 — 보기 최소+최대−응답
    crisis_min: int | None = None      # 위기 문항이면 알림을 내는 최소 응답 값(보기의 값), 아니면 비움


class BandIn(BaseModel):
    min: int
    max: int
    label: Short = ""
    guidance: Annotated[str, StringConstraints(strip_whitespace=True, max_length=120)] = ""


class MissingIn(BaseModel):
    method: Literal["none", "prorate"] = "none"
    max_missing: Annotated[int, Field(ge=1, le=99)] | None = None
    source: Line = ""                  # 왜 그렇게 환산하는지 — 등록(사용 시작)엔 꼭


class LicenseIn(BaseModel):
    """사용권(결정 80): 등록할 수 있는 검사는 셋뿐 — 학교 자체 제작(own) · 사용 조건을 확인한 공개 척도(public) · 저자 · 출판사의 서면 허락(permitted).
    출판사가 파는 검사(MMPI · TCI 등)는 문항을 전산 등록할 수 없다 — 결과만 외부 검사 결과 기록(F10)에. '등록자 자격' 칸은 없다(자격은 구매 · 실시 자격이지 복제 허락이 아니다)"""
    source: Literal["own", "public", "permitted"] | None = None   # 출처 종류 — 등록(사용 시작)엔 꼭
    basis: Text = ""                   # 출처 · 사용 조건(공개 척도) 또는 허락 근거(서면 허락) — 그 둘엔 꼭, 자체 제작은 선택
    confirmed: bool = False            # 확인 문장 체크(화면 CONFIRM_TEXT)


class RegistryIn(BaseModel):
    name: Name = ""
    full_name: Line | None = None
    topic: Short | None = None
    target: Short | None = None
    minutes: Annotated[int, Field(ge=1, le=180)] | None = None
    instruction: Text = ""
    scale: Annotated[list[OptionIn], Field(max_length=10)] = []
    items: Annotated[list[ItemIn], Field(max_length=100)] = []
    bands: Annotated[list[BandIn], Field(max_length=12)] = []
    cutoff: int | None = None
    cutoff_note: Line | None = None
    missing: MissingIn = Field(default_factory=MissingIn)
    license: LicenseIn = Field(default_factory=LicenseIn)
    visibility: Literal["private", "shared"] = "private"
    status: Literal["draft", "active", "retired"] = "draft"


class ItemOut(ItemIn):
    no: int


class RegistryOut(BaseModel):
    id: str
    name: str
    full_name: str | None
    topic: str | None
    target: str | None
    minutes: int | None
    instruction: str
    scale: list[OptionIn]
    items: list[ItemOut]
    bands: list[BandIn]
    cutoff: int | None
    cutoff_note: str | None
    missing: MissingIn
    license: LicenseIn
    visibility: str
    status: str
    version: str
    owner_name: str | None
    mine: bool                         # 내가 등록한 검사인가 — 아니면 보기만
    run_count: int
    locked: bool                       # 실시 기록이 있어 문항 · 보기 · 채점을 바꿀 수 없다
    created_at: datetime


class RegistryListItem(BaseModel):
    id: str
    name: str
    topic: str | None
    item_count: int
    has_crisis_item: bool
    owner_name: str | None
    mine: bool
    visibility: str
    status: str
    run_count: int
    created_at: datetime


class BuiltinListItem(BaseModel):
    id: str
    name: str
    full_name: str | None
    topic: str | None
    target: str | None
    item_count: int
    has_crisis_item: bool
    printable: bool
    interview_sheet: bool = False  # 손으로 적는 면담 기록지를 뽑을 수 있는가 (F23-b). 검사 관리 화면의 비고에 '면담 기록지 인쇄'
    status: str


class RegistryListOut(BaseModel):
    builtin: list[BuiltinListItem]
    registered: list[RegistryListItem]


class ImportOut(BaseModel):
    """엑셀에서 읽은 양식 값 — 저장하지 않는다. 비어 있는 칸은 None · 빈 목록"""
    name: str | None
    full_name: str | None
    topic: str | None
    target: str | None
    minutes: int | None
    instruction: str | None
    scale: list[OptionIn]
    items: list[ItemIn]
    notes: list[str]
