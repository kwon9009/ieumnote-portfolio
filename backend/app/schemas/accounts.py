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
    needed: bool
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
    recovery_code: str | None  # 복구 코드(DATA_KEY). 첫 등록 응답에만 한 번 넣는다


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


PIN_SHAPE = re.compile(r"^[0-9]{4,6}$")


def pin_problem(pin: str) -> str | None:
    """PIN이 4~6자리 숫자인지 확인한다. 문제가 없으면 None."""
    if not PIN_SHAPE.match(pin):
        return "PIN은 숫자 4자리에서 6자리입니다."
    return None


class MyPinIn(BaseModel):
    """처음 정할 때는 current에 계정 비밀번호를 보낸다. PIN을 잊었을 때도 비밀번호로 바꿀 수 있다."""

    current: str
    pin: Annotated[str, StringConstraints(strip_whitespace=True, max_length=20)]


class PinCurrentIn(BaseModel):
    current: str
