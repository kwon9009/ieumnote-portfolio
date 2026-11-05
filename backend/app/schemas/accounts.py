"""첫 등록 · 상담사 계정 (F16, 결정 85): 설치 직후 브라우저에서 첫 상담사를 등록하고, 그 뒤 계정은 학교 설정에서 관리자가 더한다."""
import re
from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, StringConstraints, field_validator

EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
Password = Annotated[str, StringConstraints(min_length=8, max_length=200)]
Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=50)]
Role = Literal["counselor", "admin"]


def check_email(value: str) -> str:
    value = value.strip().lower()
    if not EMAIL.match(value):
        raise ValueError("이메일 모양이 아닙니다.")
    return value


class SetupStateOut(BaseModel):
    needed: bool   # 상담사가 하나도 없다 — 첫 등록 화면으로
    school: str


class SetupIn(BaseModel):
    school_name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=60)]
    email: str
    name: Name
    password: Password

    @field_validator("email")
    @classmethod
    def email_shape(cls, value: str) -> str:
        return check_email(value)


class SetupOut(BaseModel):
    ok: bool
    recovery_code: str | None   # 설치형의 복구 코드(DATA_KEY) — 첫 등록 응답에 한 번만 싣는다


class CounselorRow(BaseModel):
    id: int
    email: str
    name: str
    role: str
    created_at: datetime | None


class CounselorCreateIn(BaseModel):
    email: str
    name: Name
    role: Role = "counselor"
    password: Password

    @field_validator("email")
    @classmethod
    def email_shape(cls, value: str) -> str:
        return check_email(value)


class PasswordIn(BaseModel):
    password: Password


class MyPasswordIn(BaseModel):
    current: str
    password: Password
