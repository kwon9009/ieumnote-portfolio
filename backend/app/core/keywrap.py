"""열쇠(DATA_KEY)를 상담사 비밀번호로 싸기 (F16-c, 결정 86) — 백업 파일 머리에 넣어 두면 다른 PC · 다른 윈도 계정에서 '백업 파일 + 내 이메일 + 내 비밀번호'로
복원된다(복구 코드를 적어 두지 않아도). 다른 상담 도구의 '본인 계정 전용 암호화'와 같은 자리인데, 우리는 로그인 서버가 없으니 비밀번호로 싼다.

싸기: Argon2id(비밀번호, salt 16바이트 · 64MB · 3회) → 32바이트 키 → AES-256-GCM(DATA_KEY 글자 43자). 글자 하나:
  'kw1$' + salt + '$' + nonce + '$' + 암호문(모두 base64url, '=' 없음). 상담사 줄(counselors.key_wrap)엔 앞에 열쇠 지문을 붙여 둔다 — '지금 키로 싼 것인가'.
비밀번호 원문은 첫 등록 · 로그인 · 비밀번호 바꾸기 때만 잠깐 있으니 그때 싼다. 비밀번호가 약하면 백업 파일을 가진 사람이 맞혀 볼 수 있다 — 8자 규칙 + 느린 KDF.
비밀번호 · 키는 어떤 오류 문장에도 싣지 않는다."""
import base64
import binascii
import hashlib
import os

from argon2.low_level import Type, hash_secret_raw
from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

PREFIX = "kw1"
TIME_COST, MEMORY_KIB, LANES = 3, 65536, 1   # Argon2id — 한 번에 0.1~0.3초


def _b64(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def _raw(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def _kdf(password: str, salt: bytes) -> bytes:
    return hash_secret_raw(password.encode("utf-8"), salt, time_cost=TIME_COST, memory_cost=MEMORY_KIB, parallelism=LANES, hash_len=32, type=Type.ID)


def wrap(password: str, data_key: str) -> str:
    """DATA_KEY 글자를 비밀번호로 싼 글자 하나"""
    salt, nonce = os.urandom(16), os.urandom(12)
    sealed = AESGCM(_kdf(password, salt)).encrypt(nonce, data_key.encode("ascii"), PREFIX.encode("ascii"))
    return "$".join((PREFIX, _b64(salt), _b64(nonce), _b64(sealed)))


def unwrap(password: str, blob: str) -> str | None:
    """비밀번호로 푼 DATA_KEY 글자 — 비밀번호가 다르거나 글자가 상했으면 None(까닭은 가르지 않는다)"""
    try:
        prefix, salt, nonce, sealed = blob.split("$")
        if prefix != PREFIX:
            return None
        return AESGCM(_kdf(password, _raw(salt))).decrypt(_raw(nonce), _raw(sealed), PREFIX.encode("ascii")).decode("ascii")
    except (ValueError, InvalidTag, binascii.Error, UnicodeDecodeError):
        return None


def fingerprint(data_key: str) -> str:
    """열쇠 지문 16자 — 지문으로 열쇠를 알아낼 수는 없고 '같은 열쇠인가'만 가린다"""
    return hashlib.sha256(b"ieumnote/keywrap-fp/v1" + data_key.encode("ascii")).hexdigest()[:16]


def current_key() -> str:
    return os.environ.get("DATA_KEY", "").strip()


def stored_for(password: str) -> str | None:
    """counselors.key_wrap에 넣을 값 — '지문:싼 글자'. 열쇠가 없으면(시험 · 잘못된 설정) None"""
    key = current_key()
    if not key:
        return None
    return fingerprint(key) + ":" + wrap(password, key)


def is_current(stored: str | None) -> bool:
    """저장된 값이 지금 열쇠로 싼 것인가 — 아니면(없거나 키가 바뀜) 로그인 때 다시 싼다"""
    key = current_key()
    return bool(stored and key and stored.split(":", 1)[0] == fingerprint(key))


def blob_of(stored: str | None) -> str | None:
    """저장된 값에서 싼 글자만(백업 파일 머리에 넣는 것)"""
    if not stored or ":" not in stored:
        return None
    return stored.split(":", 1)[1]
