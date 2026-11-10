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


PIN_SHAPE = re.compile(r"^[0-9]{4,6}$")


def pin_problem(pin: str) -> str | None:
    """잠금 해제 PIN의 모양 (F20-b, 결정 96): 숫자 4~6자리. 같은 숫자만(1111)이나 이어지는 숫자(1234, 4321)는 안 된다. 문제가 없으면 None.
    규칙 검사는 주소에서 하고 문장을 그대로 422로 보낸다 — 화면이 칸 아래에 그 문장을 보이도록."""
    if not PIN_SHAPE.match(pin):
        return "PIN은 숫자 4자리에서 6자리입니다."
    if len(set(pin)) == 1:
        return "같은 숫자만으로는 PIN을 만들 수 없습니다."
    digits = [int(ch) for ch in pin]
    steps = {b - a for a, b in zip(digits, digits[1:])}
    if steps == {1} or steps == {-1}:
        return "1234처럼 이어지는 숫자로는 PIN을 만들 수 없습니다."
    return None


class MyPinIn(BaseModel):
    """내 PIN 정하기 · 바꾸기 — 지금 비밀번호로 본인 확인."""
    password: str
    pin: Annotated[str, StringConstraints(strip_whitespace=True, max_length=20)]


class PasswordOnlyIn(BaseModel):
    """PIN 없애기 — 지금 비밀번호만."""
    password: str
