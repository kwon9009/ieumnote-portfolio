"""SQLAlchemy 암호화 타입. 모델의 칸에 지정하면 저장할 때 암호화하고 읽을 때 복호화한다.

- 암호문은 같은 값도 매번 달라서 SQL로 비교하거나 정렬할 수 없다. 시도하면 TypeError를 낸다.
- 한 문장으로 여러 줄을 고치지 않는다(Query.update). 모든 줄에 같은 암호문이 들어간다.
- 암호문이 아닌 값을 읽으면 DecryptError. 평문이 섞인 DB를 조용히 읽지 않는다.
- 오류 문장에는 칸 이름만 싣고 값은 싣지 않는다.
"""

import json

from sqlalchemy import Text
from sqlalchemy.sql import operators
from sqlalchemy.sql.elements import Null
from sqlalchemy.types import TypeDecorator

from . import crypto

JSON_BLOCK = 256  # 응답 JSON을 이 단위로 채워 길이가 드러나지 않게 한다
_UNREADABLE = object()


class _NoSqlCompare(TypeDecorator.Comparator):
    """암호화한 칸을 SQL에서 비교하거나 정렬하면 TypeError."""

    __slots__ = ()

    def operate(self, op, *other, **kwargs):
        if (
            self.type.allow_is_null
            and op in (operators.is_, operators.is_not)
            and len(other) == 1
            and (other[0] is None or isinstance(other[0], Null))
        ):
            return super().operate(op, *other, **kwargs)
        raise TypeError(self.type.refuse_message())

    def reverse_operate(self, op, other, **kwargs):
        raise TypeError(self.type.refuse_message())


class EncryptedType(TypeDecorator):
    """암호화 타입의 공통 부모."""

    impl = Text
    cache_ok = True  # SQLAlchemy는 상속한 값을 인정하지 않아 클래스마다 적는다
    allow_is_null = True  # SQL에서 IS NULL로 찾을 수 있는가
    comparator_factory = _NoSqlCompare

    def __init__(self, aad: str):
        super().__init__()  # 인자를 넘기면 Text(length)로 해석된다
        self.aad = aad  # SQLAlchemy가 타입을 복사할 수 있도록 인자와 이름을 같게 둔다

    def refuse_message(self) -> str:
        return (
            f"암호 칸({self.aad})은 SQL 식에 쓸 수 없습니다(거르기, 정렬, 한 문장으로 여러 줄 고치기). 암호문은 같은 값도 매번 다릅니다. "
            "읽은 뒤 파이썬에서 거르고, 고칠 땐 객체마다 고치세요(비어 있음만 .is_(None))."
        )

    def process_bind_param(self, value, dialect):
        if value is None:
            return None
        return crypto.encrypt(self.to_bytes(value), self.aad)

    def process_result_value(self, value, dialect):
        if value is None:
            return None
        return self.from_bytes(crypto.decrypt(value, self.aad))

    def unreadable(self) -> crypto.DecryptError:
        return crypto.DecryptError(f"풀린 값의 모양이 이 칸과 다릅니다: {self.aad}")


class EncryptedText(EncryptedType):
    """글자 칸."""

    cache_ok = True

    def to_bytes(self, value) -> bytes:
        if not isinstance(value, str):
            raise TypeError(f"{self.aad}: 글자(str)만 넣을 수 있습니다. 받은 것: {type(value).__name__}")
        return value.encode("utf-8")

    def from_bytes(self, data: bytes) -> str:
        try:
            return data.decode("utf-8")
        except UnicodeDecodeError:
            pass
        raise self.unreadable()


class EncryptedJSON(EncryptedType):
    """JSON 칸. block 단위로 채워 암호화한다."""

    cache_ok = True
    hashable = False

    def __init__(self, aad: str, block: int = JSON_BLOCK):
        super().__init__(aad)
        self.block = block

    def to_bytes(self, value) -> bytes:
        return crypto.pad(json.dumps(value).encode("utf-8"), self.block)

    def from_bytes(self, data: bytes):
        try:
            return json.loads(data.decode("utf-8"))
        except ValueError:  # 예외에 평문이 실려 있어 블록 밖에서 새로 올린다
            pass
        raise self.unreadable()


class EncryptedBytes(EncryptedType):
    """파일 칸."""

    cache_ok = True
    hashable = False

    def to_bytes(self, value) -> bytes:
        if not isinstance(value, (bytes, bytearray, memoryview)):
            raise TypeError(f"{self.aad}: 바이트(bytes)만 넣을 수 있습니다. 받은 것: {type(value).__name__}")
        return bytes(value)

    def from_bytes(self, data: bytes) -> bytes:
        return data


class EncryptedValue(EncryptedType):
    """값이 몇 가지뿐인 칸(위험도, 총점 등).

    일정한 길이로 채우고 None도 암호화해서, NULL이나 암호문 길이로 값을 알 수 없게 한다.
    """

    cache_ok = True
    allow_is_null = False

    def __init__(self, aad: str, value_type: type, block: int = 16, nullable: bool = True, grow: bool = False):
        super().__init__(aad)
        self.value_type = value_type  # python_type은 TypeEngine에 이미 있는 이름이다
        self.block = block
        self.nullable = nullable
        self.grow = grow

    def refuse_message(self) -> str:
        return (
            f"암호 칸({self.aad})은 SQL 식에 쓸 수 없습니다(거르기, 정렬, 한 문장으로 여러 줄 고치기). 비어 있음(None)까지 암호문이라 "
            "IS NULL로도 찾을 수 없습니다. 읽은 뒤 파이썬에서 거르고, 고칠 땐 객체마다 고치세요."
        )

    def process_bind_param(self, value, dialect):
        if value is None and not self.nullable:
            raise TypeError(f"{self.aad}: 비울 수 없는 칸입니다(None)")
        if value is not None and type(value) is not self.value_type:
            raise TypeError(
                f"{self.aad}: {self.value_type.__name__} 값만 넣을 수 있습니다. 받은 것: {type(value).__name__}"
            )
        return crypto.encrypt(crypto.pack(value, self.block, grow=self.grow), self.aad)

    def from_bytes(self, data: bytes):
        try:
            value = crypto.unpack(data)
        except ValueError:
            value = _UNREADABLE
        if (value is None and self.nullable) or type(value) is self.value_type:
            return value
        raise self.unreadable()
