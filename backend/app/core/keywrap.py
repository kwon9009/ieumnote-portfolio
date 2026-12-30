"""DATA_KEY를 상담사의 비밀번호로 감싼다.

백업 파일에 함께 넣어 두면 다른 PC에서도 이메일과 비밀번호로 복원할 수 있다.
Argon2id로 비밀번호에서 키를 만들고 AES-256-GCM으로 감싼다: kw1$salt$nonce$암호문 (base64url)
비밀번호의 원문은 로그인할 때만 있으므로 그때 만들어 둔다.
"""
import base64
import binascii
import hashlib
import os

from argon2.low_level import Type, hash_secret_raw
from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

PREFIX = "kw1"
TIME_COST, MEMORY_KIB, LANES = 3, 65536, 1  # 한 번에 0.1~0.3초


def _b64(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def _raw(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def _kdf(password: str, salt: bytes) -> bytes:
    return hash_secret_raw(password.encode("utf-8"), salt, time_cost=TIME_COST, memory_cost=MEMORY_KIB, parallelism=LANES, hash_len=32, type=Type.ID)


def wrap(password: str, data_key: str) -> str:
    """DATA_KEY를 비밀번호로 감싼다."""
    salt, nonce = os.urandom(16), os.urandom(12)
    sealed = AESGCM(_kdf(password, salt)).encrypt(nonce, data_key.encode("ascii"), PREFIX.encode("ascii"))
    return "$".join((PREFIX, _b64(salt), _b64(nonce), _b64(sealed)))


def unwrap(password: str, blob: str) -> str | None:
    """비밀번호로 DATA_KEY를 푼다. 비밀번호가 틀리면 None."""
    try:
        prefix, salt, nonce, sealed = blob.split("$")
        if prefix != PREFIX:
            return None
        return AESGCM(_kdf(password, _raw(salt))).decrypt(_raw(nonce), _raw(sealed), PREFIX.encode("ascii")).decode("ascii")
    except (ValueError, InvalidTag, binascii.Error, UnicodeDecodeError):
        return None


def fingerprint(data_key: str) -> str:
    """같은 키인지 비교할 때 쓰는 16자. 키를 알아낼 수는 없다."""
    return hashlib.sha256(b"ieumnote/keywrap-fp/v1" + data_key.encode("ascii")).hexdigest()[:16]


def current_key() -> str:
    return os.environ.get("DATA_KEY", "").strip()


def stored_for(password: str) -> str | None:
    """counselors.key_wrap에 저장할 값. 앞에 키의 지문을 붙인다."""
    key = current_key()
    if not key:
        return None
    return fingerprint(key) + ":" + wrap(password, key)


def is_current(stored: str | None) -> bool:
    """지금 DATA_KEY로 감싼 값인가."""
    key = current_key()
    return bool(stored and key and stored.split(":", 1)[0] == fingerprint(key))


def blob_of(stored: str | None) -> str | None:
    """저장된 값에서 지문을 뺀 부분."""
    if not stored or ":" not in stored:
        return None
    return stored.split(":", 1)[1]
