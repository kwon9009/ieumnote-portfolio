"""학교 설정 스키마 (F14-a, 결정 78): 학교 공용 설정(이름 · Wee 설치 구분 · 2학기 시작일 · 교시 시각)과 내 나이스 값(상담분류 · 상담사소속).
보기는 가이드 p.129 [서식 3]의 값(결정 75). 뜻 검사(달력 · 차례)는 services/settings.check_school"""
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
    """직인 그림의 사실 (F25-q, 결정 157). 그림 바이트는 GET /settings/seal 이 따로 준다"""
    content_type: str
    size: int                      # 바이트
    uploaded_at: datetime
    uploaded_by: str | None        # 올린 상담사 이름


class SealUseIn(BaseModel):
    """직인 그림을 넣어 인쇄한다는 기록 한 줄. 서류 이름은 접속기록의 덧붙임에 그대로 남는다"""
    document: DocumentName


class SchoolSettingsOut(BaseModel):
    name: str
    wee: str
    second_term_from: str
    periods: list[str]
    updated_at: datetime | None
    updated_by: str | None         # 마지막으로 고친 상담사 이름
    seal: SealOut | None = None    # 올려 둔 직인 그림. 없으면 None(처음 상태)


class MySettingsIn(BaseModel):
    neis_category: Literal["전문상담", "순회상담"]
    neis_affiliation: Affiliation   # 가이드 예시: 전문상담교사 · 전문상담사 · 임상심리사 — 그 밖은 직접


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
