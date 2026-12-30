"""학생 기록 암호화 (AES-256-GCM).

값마다 무작위 nonce를 쓴다. '표.칸' 이름을 AAD로 묶어, 다른 칸으로 옮긴 암호문은 풀리지 않는다.
이미 저장한 값과 마이그레이션이 쓰므로 v1의 함수는 바꾸지 않는다. 키를 바꾸려면 v2를 새로 만든다.
키와 평문은 오류 문장에 싣지 않는다.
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
except ImportError:
    raise RuntimeError(
        "cryptography 패키지가 없습니다. backend 폴더에서:  .venv\\Scripts\\python.exe -m pip install -r requirements.txt"
    ) from None

from .config import DATA_KEY

PREFIX = "enc:v1:"  # 키를 바꾸면 v2로 올린다
NONCE_BYTES = 12  # GCM 권장 길이 (96비트)
TAG_BYTES = 16
_AAD_HEAD = b"ieumnote:v1:"
_BODY = re.compile(r"[A-Za-z0-9_-]+")


class DecryptError(Exception):
    """풀 수 없는 값. 키가 다르거나 값이 손상되었다."""


def derive_key(data_key: bytes, purpose: bytes) -> bytes:
    """DATA_KEY에서 용도별 키를 만든다 (HKDF-SHA256)."""
    return HKDF(algorithm=hashes.SHA256(), length=32, salt=None, info=purpose).derive(data_key)


FIELD_KEY = derive_key(DATA_KEY, b"ieumnote/field/v1")


def _aad(aad: str) -> bytes:
    # 칸 이름을 바꿔도 AAD는 그대로 둔다. 바꾸면 이미 저장한 값이 풀리지 않는다
    return _AAD_HEAD + aad.encode("ascii")


def is_token(value) -> bool:
    """암호문 모양인지 확인한다."""
    return isinstance(value, str) and value.startswith(PREFIX)


def encrypt(plaintext: bytes, aad: str, key: bytes = FIELD_KEY) -> str:
    """평문을 암호화해 'enc:v1:...' 문자열로 돌려준다."""
    nonce = os.urandom(NONCE_BYTES)
    sealed = AESGCM(key).encrypt(nonce, plaintext, _aad(aad))
    return PREFIX + base64.urlsafe_b64encode(nonce + sealed).decode("ascii").rstrip("=")


def decrypt(token, aad: str, key: bytes = FIELD_KEY) -> bytes:
    """encrypt의 반대. 풀 수 없으면 DecryptError."""
    plaintext = _open(token, aad, key)
    if plaintext is None:
        raise DecryptError(
            f"암호문을 풀 수 없습니다: {aad}. DATA_KEY가 이 DB의 키인지, 값이 바뀌지 않았는지 확인하세요"
        )
    return plaintext


def _open(token, aad: str, key: bytes) -> bytes | None:
    """풀 수 없으면 None. 예외 체인에 원래 값이 남지 않도록 여기서 끝낸다."""
    if not is_token(token):
        return None
    body = token[len(PREFIX) :]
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
    """공백을 채워 길이를 block의 배수로 맞춘다. JSON은 뒤의 공백을 무시한다."""
    return data + b" " * (-len(data) % block)


def pack(value, block: int, grow: bool = False) -> bytes:
    """짧은 값을 JSON으로 적고 block 바이트까지 채운다. 암호문 길이로 값을 알 수 없게 하기 위해서다.

    block보다 길면 ValueError. grow=True면 다음 배수까지 늘린다.
    """
    data = json.dumps(value, ensure_ascii=False).encode("utf-8")
    if len(data) > block and not grow:
        raise ValueError(f"값이 채움 크기({block}바이트)보다 깁니다. 이 칸의 채움 크기를 늘리세요")
    return pad(data, block)


def unpack(data: bytes):
    """pack의 반대."""
    return json.loads(data.decode("utf-8"))
