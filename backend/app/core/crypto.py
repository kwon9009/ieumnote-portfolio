"""학생 기록 칸 암호화 (F5-1).

값 하나를 AES-256-GCM으로 'enc:v1:<base64url>' 글자로 바꾸고 되돌리는 함수만 둔다. SQLAlchemy는 모른다 — 칸 타입은 F5-1b에서 이 함수를 감싼다.
- 키: DATA_KEY(config)에서 용도별 키를 HKDF로 한 번 만든다(칸 암호화 = 'ieumnote/field/v1'). 백업(F5-2)은 다른 이름으로 다른 키를 만든다 — 한 키는 한 용도에만.
- nonce(한 번 쓰는 번호): 매번 무작위 12바이트. 같은 키로 nonce를 다시 쓰면 GCM의 보안이 깨진다 [확인] cryptography 문서(AESGCM).
- AAD(함께 인증하는 이름표) = b'ieumnote:v1:' + '표.칸' — 값을 다른 칸으로 옮겨 붙이면 풀리지 않고, 형식 · 버전 머리도 함께 인증된다.
  행 번호는 넣지 않는다(새 행은 저장 전에 번호가 없다) — 같은 칸의 다른 행으로 옮긴 값은 풀린다. 그러니 칸 암호화는 'DB 파일이 복사 · 도난돼도 읽히지 않게'
  하는 장치이고, 파일을 고칠 수 있는 사람을 막는 장치는 아니다(그쪽은 파일 권한 · BitLocker).
- 키 · 값은 어떤 오류 문장에도 싣지 않는다. 풀 수 없으면 DecryptError(칸 이름만).
- v1 함수(encrypt · decrypt · pad · pack · unpack)는 지우거나 모양을 바꾸지 않는다 — 칸 암호화 이행(alembic e1f2a3b4c5d6)과 이미 저장한 값이 쓴다. 키를 바꾸는 v2는 새 함수로.
"""
import base64
import binascii
import json
import os
import re

try:
    from cryptography.exceptions import InvalidTag
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    from cryptography.hazmat.primitives.kdf.hkdf import HKDF
except ImportError:  # pip 설치를 건너뛰었을 때 처음 보는 문장이 이것이어야 한다
    raise RuntimeError("cryptography 패키지가 없습니다 — backend 폴더에서:  .venv\\Scripts\\python.exe -m pip install -r requirements.txt") from None

from .config import DATA_KEY

PREFIX = "enc:v1:"   # 형식 · 키 버전. 키를 바꾸면 v2 — 머리를 보고 키를 고른다(여러 키를 차례로 시도하지 않는다: GCM은 '이 키로 만든 값'임을 묶어 주지 않는다)
NONCE_BYTES = 12     # NIST 권장 96비트 [확인] cryptography 문서(AESGCM)
TAG_BYTES = 16       # GCM 인증 태그 — 값이나 키가 다르면 여기서 걸린다
_AAD_HEAD = b"ieumnote:v1:"
_BODY = re.compile(r"[A-Za-z0-9_-]+")   # base64url 글자('=' 없이)


class DecryptError(Exception):
    """풀 수 없는 값 — 키가 다르거나, 값이 바뀌었거나, 모양이 다르다. 메시지엔 칸 이름(AAD)만 싣는다.
    ValueError의 하위로 두지 않는다 — 입력 검사용 'except ValueError'가 복호화 실패를 조용히 삼키지 않게"""


def derive_key(data_key: bytes, purpose: bytes) -> bytes:
    """DATA_KEY에서 용도별 키 32바이트를 만든다(HKDF-SHA256). 같은 입력이면 늘 같은 키"""
    return HKDF(algorithm=hashes.SHA256(), length=32, salt=None, info=purpose).derive(data_key)


FIELD_KEY = derive_key(DATA_KEY, b"ieumnote/field/v1")   # 칸 암호화용 — 서버가 켜질 때 한 번 만든다


def _aad(aad: str) -> bytes:
    # 칸 이름표는 영문(예: 'session_notes.content'). 나중에 칸 이름을 바꿔도 이름표는 그대로 둔다 — 바꾸면 옛 값이 풀리지 않는다
    return _AAD_HEAD + aad.encode("ascii")


def is_token(value) -> bool:
    """이 모듈이 만든 암호문 모양인가('enc:v1:'로 시작하는 글자)"""
    return isinstance(value, str) and value.startswith(PREFIX)


def encrypt(plaintext: bytes, aad: str, key: bytes = FIELD_KEY) -> str:
    """평문 바이트 → 'enc:v1:' + base64url(nonce 12 | 암호문 | 태그 16), '='는 뺀다. 같은 평문도 매번 다른 글자가 된다(nonce가 다르다)"""
    nonce = os.urandom(NONCE_BYTES)
    sealed = AESGCM(key).encrypt(nonce, plaintext, _aad(aad))   # 객체는 부를 때마다 만든다(몇 µs) — 여러 요청이 한 객체를 함께 쓰는지 따질 필요가 없게
    return PREFIX + base64.urlsafe_b64encode(nonce + sealed).decode("ascii").rstrip("=")


def decrypt(token, aad: str, key: bytes = FIELD_KEY) -> bytes:
    """encrypt의 반대. 풀 수 없으면 DecryptError — 원인 예외를 이어 붙이지 않는다(오류 기록에 평문 · 키 조각이 따라 나오지 않게)"""
    plaintext = _open(token, aad, key)
    if plaintext is None:
        raise DecryptError(f"암호문을 풀 수 없습니다: {aad} — DATA_KEY가 이 DB의 키인지, 값이 바뀌지 않았는지 확인하세요")
    return plaintext


def _open(token, aad: str, key: bytes) -> bytes | None:
    """풀면 평문, 못 풀면 None. 예외는 이 안에서 끝낸다 — decrypt가 바깥에서 새 예외를 올려 예외 체인이 생기지 않게"""
    if not is_token(token):
        return None
    body = token[len(PREFIX):]
    if not _BODY.fullmatch(body) or len(body) % 4 == 1:
        return None
    try:
        raw = base64.urlsafe_b64decode(body + "=" * (-len(body) % 4))
        if len(raw) < NONCE_BYTES + TAG_BYTES:
            return None
        return AESGCM(key).decrypt(raw[:NONCE_BYTES], raw[NONCE_BYTES:], _aad(aad))
    except (InvalidTag, binascii.Error):
        return None


def pad(data: bytes, block: int) -> bytes:
    """뒤에 공백을 채워 길이를 block의 배수로 — JSON 글자에만 쓴다(JSON은 뒤 공백을 무시하므로 풀면 같은 값)"""
    return data + b" " * (-len(data) % block)


def pack(value, block: int, grow: bool = False) -> bytes:
    """짧은 값(위험도 · 관심군 · 자살위험 · 총점 등, 결정 32)을 JSON 글자로 적고 공백으로 block 바이트까지 채운다 — 암호문 길이로 값을 알 수 없게.
    JSON이라 풀면 원래 타입이 그대로 나온다(true → True, 12 → 12, null → None).
    block보다 길면: grow=False는 ValueError(값이 정해진 칸 — 조용히 늘리면 길이가 값을 다시 드러낸다), grow=True는 block의 다음 배수까지
    (수준 이름 · 알림 내용처럼 등록 검사에서 길어질 수 있는 글 — 위기 응답 저장이 실패하는 것보다 길이가 드러나는 편이 낫다). 오류 문장에 값은 싣지 않는다"""
    data = json.dumps(value, ensure_ascii=False).encode("utf-8")
    if len(data) > block and not grow:
        raise ValueError(f"값이 채움 크기({block}바이트)보다 깁니다 — 이 칸의 채움 크기를 늘리세요")
    return pad(data, block)


def unpack(data: bytes):
    """pack의 반대 — 뒤의 공백은 JSON이 무시한다. 실패하면 JSON 예외가 나는데 그 예외엔 평문이 들어 있다 —
    부르는 쪽(칸 타입 · 이행)이 예외 체인 없이 DecryptError로 바꿔 올린다"""
    return json.loads(data.decode("utf-8"))
