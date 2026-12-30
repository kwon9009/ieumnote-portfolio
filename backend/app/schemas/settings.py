from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, Field, StringConstraints

Name = Annotated[str, StringConstraints(strip_whitespace=True, max_length=60)]
MonthDay = Annotated[str, StringConstraints(pattern=r"^\d\d-\d\d$")]
Clock = Annotated[str, StringConstraints(pattern=r"^\d\d:\d\d$")]
Affiliation = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=30)]
DocumentName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=60)]


class SchoolSettingsIn(BaseModel):
    name: Name = ""
    wee: Literal["Wee클래스", "Wee센터"] = "Wee클래스"
    second_term_from: MonthDay = "09-01"
    periods: Annotated[list[Clock], Field(min_length=1, max_length=10)]


class SealOut(BaseModel):
    """직인 그림의 정보. 그림은 GET /settings/seal에서 받는다."""

    content_type: str
    size: int  # 바이트
    uploaded_at: datetime
    uploaded_by: str | None


class SealUseIn(BaseModel):
    """직인을 넣어 인쇄한 서류의 이름."""

    document: DocumentName


class SchoolSettingsOut(BaseModel):
    name: str
    wee: str
    second_term_from: str
    periods: list[str]
    updated_at: datetime | None
    updated_by: str | None
    seal: SealOut | None = None


class MySettingsIn(BaseModel):
    neis_category: Literal["전문상담", "순회상담"]
    neis_affiliation: Affiliation


class MySettingsOut(BaseModel):
    neis_category: str
    neis_affiliation: str


class SettingsOptionsOut(BaseModel):
    category: list[str]
    wee: list[str]
    affiliation: list[str]


class SettingsOut(BaseModel):
    school: SchoolSettingsOut
    me: MySettingsOut
    options: SettingsOptionsOut
