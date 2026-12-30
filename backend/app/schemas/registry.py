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
    reverse: bool = False  # 역채점
    crisis_min: int | None = None  # 위기 알림을 만드는 최소 응답 값


class BandIn(BaseModel):
    min: int
    max: int
    label: Short = ""
    guidance: Annotated[str, StringConstraints(strip_whitespace=True, max_length=120)] = ""


class MissingIn(BaseModel):
    method: Literal["none", "prorate"] = "none"
    max_missing: Annotated[int, Field(ge=1, le=99)] | None = None
    source: Line = ""  # 환산 방법의 출처


class LicenseIn(BaseModel):
    """own: 학교 자체 제작, public: 사용 조건을 확인한 공개 척도, permitted: 서면 허락."""

    source: Literal["own", "public", "permitted"] | None = None
    basis: Text = ""  # 사용 조건이나 허락의 근거
    confirmed: bool = False  # 확인 문구에 체크했는지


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
    mine: bool  # 내가 등록한 검사
    run_count: int
    locked: bool  # 실시 기록이 있어 문항과 채점을 바꿀 수 없다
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
    interview_sheet: bool = False
    status: str


class RegistryListOut(BaseModel):
    builtin: list[BuiltinListItem]
    registered: list[RegistryListItem]


class ImportOut(BaseModel):
    """엑셀에서 읽은 값. 저장하지 않는다."""

    name: str | None
    full_name: str | None
    topic: str | None
    target: str | None
    minutes: int | None
    instruction: str | None
    scale: list[OptionIn]
    items: list[ItemIn]
    notes: list[str]
