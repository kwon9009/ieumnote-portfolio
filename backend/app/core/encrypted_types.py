"""학생 기록 칸의 암호화 타입 (F5-1b) — crypto.py의 함수를 SQLAlchemy 칸 타입으로 감쌌다.

모델(models.py)의 칸이 이 타입을 쓰면 저장할 때 암호화하고 읽을 때 푼다. 라우터 · 서비스 코드는 그대로이고, 읽으면 늘 원래 값
(글자 · 목록 · True/False · 숫자 · None)이 나온다.
- EncryptedText: 자유 글(일지 · 다음 계획 · 케이스 요약 · 메모 · 일정 이름 · 일정 메모 · 외부 검사 요약). 비어 있음(None)은 NULL 그대로.
- EncryptedJSON: 검사 응답 · 외부 검사 점수. 비어 있음은 NULL 그대로 — 빈 실시 지우기가 SQL로 'responses IS NULL'을 본다(routers/runs.py).
  256바이트 단위로 뒤에 공백을 채운다 — 암호문 길이로 건너뛴 문항 수 · 덧붙인 말이 덜 드러나게(줄일 뿐 다 막지는 못한다).
- EncryptedValue: 값이 몇 가지뿐인 칸(위험도 · 관심군 · 자살위험 · 위기 여부 · 총점 · 수준 이름 · 알림 내용, 결정 32).
  None까지 암호화하고 길이를 맞춘다 — NULL이나 암호문 길이로 '관심군 아님' · '2점 응답'이 드러나지 않게.

지키는 규칙:
- DB 값이 NULL이면 None. 'enc:v1:'로 시작하지 않는 값은 DecryptError — 평문이 섞인 DB를 조용히 읽지 않는다(서버 시작 검사가 먼저 막는다, app/check_encryption.py).
- SQL에서 이 칸으로 거르거나 정렬하면 바로 TypeError — 암호문은 같은 값도 매번 달라서 'concern_group == "priority"'가 오류 없이 늘 0명이 된다.
  자유 글 · JSON 칸의 비어 있음(.is_(None) · .is_not(None))만 된다. 거르기 · 정렬 · 세기 · 통계는 읽은 뒤 파이썬에서.
- 한 문장으로 여러 줄을 고치지 않는다(Query.update · update().values()) — 값이 한 번만 암호화돼 모든 줄에 같은 암호문이 들어가고,
  같은 값끼리 묶여 보인다(결정 32가 막으려던 노출). 객체마다 고치거나, 줄마다 값을 주는 session.execute(update(모델), [{"id": …, 칸: …}, …])로.
  (기본 설정의 일괄 고치기는 SQLAlchemy 안쪽의 비교에 걸려 TypeError가 난다 — synchronize_session=False로 피해 가지 않는다)
- 오류 문장엔 칸 이름(표.칸)과 타입 이름만 — 값은 싣지 않는다. 풀린 뒤의 오류도 예외 체인 없이 새로 올린다(체인에 평문이 실린다).
- 칸 이름표(aad)는 나중에 칸 이름을 바꿔도 그대로 둔다 — 바꾸면 이미 저장한 값이 풀리지 않는다.
- should_evaluate_none은 켜지 않는다 — 켜면 ORM이 값 칸의 None을 타입에 넘기지 않고 NULL로 넣는다.
"""
import json

from sqlalchemy import Text
from sqlalchemy.sql import operators
from sqlalchemy.sql.elements import Null
from sqlalchemy.types import TypeDecorator

from . import crypto

JSON_BLOCK = 256   # 검사 응답(문항 9개 ≈ 450바이트)을 이 단위로 채운다
_UNREADABLE = object()   # 풀린 값을 읽지 못했다는 표시 — 어떤 칸의 값 타입과도 같지 않다


class _NoSqlCompare(TypeDecorator.Comparator):
    """암호 칸을 SQL 식(==, in_, like, 정렬 desc() …)에 쓰면 TypeError. 자유 글 · JSON 칸의 '비어 있음'만 된다."""
    __slots__ = ()

    def operate(self, op, *other, **kwargs):
        if (self.type.allow_is_null and op in (operators.is_, operators.is_not)
                and len(other) == 1 and (other[0] is None or isinstance(other[0], Null))):
            return super().operate(op, *other, **kwargs)
        raise TypeError(self.type.refuse_message())

    def reverse_operate(self, op, other, **kwargs):
        raise TypeError(self.type.refuse_message())


class EncryptedType(TypeDecorator):
    """암호 칸의 공통 부모 — env.py(alembic check)와 점검(app/check_encryption.py)이 이 부모로 암호 칸을 찾는다.
    DB에는 늘 글자('enc:v1:…')로 저장한다. 칸의 DB 선언(VARCHAR · BOOLEAN · JSON …)은 이행 때 그대로 두었다(이행 e1f2a3b4c5d6 머리말)."""
    impl = Text
    cache_ok = True               # 클래스마다 적는다 — SQLAlchemy는 물려받은 값을 세지 않는다(빠지면 경고와 함께 문장 캐시가 꺼진다)
    allow_is_null = True          # SQL에서 '비어 있음'을 물을 수 있는가 — None을 NULL로 두는 칸만
    comparator_factory = _NoSqlCompare

    def __init__(self, aad: str):
        super().__init__()        # 인자를 넘기지 않는다 — 넘기면 Text(aad)가 된다
        self.aad = aad            # 칸 이름표(AAD, '표.칸'). __init__ 인자와 같은 이름이어야 문장 캐시 · 타입 복사에 들어간다

    def refuse_message(self) -> str:
        return (f"암호 칸({self.aad})은 SQL 식에 쓸 수 없습니다(거르기 · 정렬 · 한 문장으로 여러 줄 고치기) — 암호문은 같은 값도 매번 다릅니다. "
                "읽은 뒤 파이썬에서 거르고, 고칠 땐 객체마다 고치세요(비어 있음만 .is_(None)).")

    def process_bind_param(self, value, dialect):
        if value is None:
            return None
        return crypto.encrypt(self.to_bytes(value), self.aad)

    def process_result_value(self, value, dialect):
        if value is None:
            return None
        return self.from_bytes(crypto.decrypt(value, self.aad))   # 머리 없는 값 · 다른 키 · 바뀐 값은 여기서 DecryptError

    def unreadable(self) -> crypto.DecryptError:
        return crypto.DecryptError(f"풀린 값의 모양이 이 칸과 다릅니다: {self.aad}")


class EncryptedText(EncryptedType):
    """자유 글 칸 — 글자를 UTF-8로 암호화. 길이는 채우지 않는다(암호문 길이 ≈ 글 길이 — 설계 문서 '남는 노출')."""
    cache_ok = True

    def to_bytes(self, value) -> bytes:
        if not isinstance(value, str):
            raise TypeError(f"{self.aad}: 글자(str)만 넣을 수 있습니다 — 받은 것: {type(value).__name__}")
        return value.encode("utf-8")

    def from_bytes(self, data: bytes) -> str:
        try:
            return data.decode("utf-8")
        except UnicodeDecodeError:
            pass
        raise self.unreadable()


class EncryptedJSON(EncryptedType):
    """목록 · 사전 칸 — 옛 JSON 칸과 같은 글자(json.dumps 기본값)를 block 단위로 채워 암호화. 이행 · 되돌리기가 글자 그대로 오간다."""
    cache_ok = True
    hashable = False              # 목록은 해시가 안 된다 — JSON 타입과 같게(ORM이 결과를 추릴 때 본다)

    def __init__(self, aad: str, block: int = JSON_BLOCK):
        super().__init__(aad)
        self.block = block

    def to_bytes(self, value) -> bytes:
        return crypto.pad(json.dumps(value).encode("utf-8"), self.block)   # JSON이 못 적는 값이면 json의 TypeError(타입 이름만 싣는다)

    def from_bytes(self, data: bytes):
        try:
            return json.loads(data.decode("utf-8"))   # 뒤에 채운 공백은 JSON이 무시한다
        except ValueError:   # JSON · UTF-8 오류 둘 다 — 그 예외엔 평문이 실려 있어 블록 밖에서 새로 올린다
            pass
        raise self.unreadable()


class EncryptedBytes(EncryptedType):
    """파일 바이트 칸(그림검사 이미지, F18-d) — 바이트를 그대로 암호화해 글자(base64url)로 둔다. 길이는 채우지 않는다(암호문 길이 ≈ 파일 크기).
    표 안에 두는 까닭: 백업(F5-2 · F16-c)이 DB 파일만 싸므로 표 밖 파일은 복원에 따라오지 않는다 — 음성(축어록)은 확정 뒤 지우는 임시 파일이라 표 밖이어도 됐다."""
    cache_ok = True
    hashable = False

    def to_bytes(self, value) -> bytes:
        if not isinstance(value, (bytes, bytearray, memoryview)):
            raise TypeError(f"{self.aad}: 바이트(bytes)만 넣을 수 있습니다 — 받은 것: {type(value).__name__}")
        return bytes(value)

    def from_bytes(self, data: bytes) -> bytes:
        return data


class EncryptedValue(EncryptedType):
    """값이 몇 가지뿐인 칸(결정 32) — JSON으로 적어 block 바이트로 채운 뒤 암호화(crypto.pack). 풀면 원래 타입 그대로(true → True, 12 → 12, null → None).
    - value_type: 넣을 때 · 읽을 때 type(값) is value_type을 본다 — bool은 int의 하위라 isinstance로는 못 가린다(조용한 고장: 0/1 · '0' 글자)
    - nullable=False: None을 넣으면 TypeError, 풀린 값이 None이면 DecryptError — 암호문엔 DB의 NOT NULL이 듣지 않아 여기서 지킨다
    - grow: block을 넘는 값 — False면 저장 거절(값이 정해진 칸), True면 다음 배수로(crypto.pack)
    """
    cache_ok = True
    allow_is_null = False         # None도 암호문이라 SQL의 IS NULL로 찾을 수 없다

    def __init__(self, aad: str, value_type: type, block: int = 16, nullable: bool = True, grow: bool = False):
        super().__init__(aad)
        self.value_type = value_type   # python_type이라는 이름은 쓸 수 없다(TypeEngine에 같은 이름의 속성이 있다)
        self.block = block
        self.nullable = nullable
        self.grow = grow

    def refuse_message(self) -> str:
        return (f"암호 칸({self.aad})은 SQL 식에 쓸 수 없습니다(거르기 · 정렬 · 한 문장으로 여러 줄 고치기) — 비어 있음(None)까지 암호문이라 "
                "IS NULL로도 찾을 수 없습니다. 읽은 뒤 파이썬에서 거르고, 고칠 땐 객체마다 고치세요.")

    def process_bind_param(self, value, dialect):
        if value is None and not self.nullable:
            raise TypeError(f"{self.aad}: 비울 수 없는 칸입니다(None)")
        if value is not None and type(value) is not self.value_type:
            raise TypeError(f"{self.aad}: {self.value_type.__name__} 값만 넣을 수 있습니다 — 받은 것: {type(value).__name__}")
        return crypto.encrypt(crypto.pack(value, self.block, grow=self.grow), self.aad)

    def from_bytes(self, data: bytes):
        try:
            value = crypto.unpack(data)
        except ValueError:   # JSON · UTF-8 오류 — 블록 밖에서 새로 올린다
            value = _UNREADABLE
        if (value is None and self.nullable) or type(value) is self.value_type:
            return value
        raise self.unreadable()
