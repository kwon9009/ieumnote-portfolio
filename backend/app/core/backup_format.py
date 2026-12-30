"""백업 파일 형식. DB 파일 전체를 AES-256-GCM으로 암호화하고, 헤더를 AAD로 묶는다.

0~7     'IEUMBAK\\0'
8       형식 버전 (1)
9       키 버전 (1)
10~17   키 표시. 풀지 않고도 지금 키로 만든 백업인지 알 수 있다
18~29   nonce
30~31   메타데이터 길이 (8192 이하)
32~     메타데이터 JSON: made, db, step, kind, bytes, school, wraps
그 뒤    암호문과 태그
"""

import json
import os
import struct
from dataclasses import dataclass

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from .config import DATA_KEY
from .crypto import derive_key

MAGIC = b"IEUMBAK\x00"
FORMAT = 1
KEY_VERSION = 1
BACKUP_KEY = derive_key(DATA_KEY, b"ieumnote/backup/v1")
KEY_ID = derive_key(DATA_KEY, b"ieumnote/backup-id/v1")[:8]
NONCE_BYTES = 12
TAG_BYTES = 16
MAX_META = 8192  # 학교 이름과 상담사마다 감싼 키(약 150자)가 들어간다
MAX_BYTES = 1 << 30  # 1GB. 암호화하는 동안 DB 크기의 5배쯤 메모리를 쓴다
_FIXED = len(MAGIC) + 2 + len(KEY_ID) + NONCE_BYTES + 2
HEAD_MAX = _FIXED + MAX_META + TAG_BYTES  # 헤더만 읽을 때의 길이
DAMAGED = "백업 파일이 손상됐습니다(끝까지 쓰이지 않았거나 바뀌었습니다)."


class BackupFileError(Exception):
    """열 수 없는 백업 파일."""


@dataclass(frozen=True)
class Head:
    key_id: bytes
    nonce: bytes
    meta: dict
    size: int  # 헤더의 길이. 암호문은 그 뒤에서 시작한다


def seal(db_bytes: bytes, meta: dict) -> bytes:
    """DB 바이트를 백업 파일 바이트로 만든다."""
    if len(db_bytes) > MAX_BYTES:
        raise BackupFileError("DB가 너무 큽니다(1GB 넘음).")
    meta_bytes = json.dumps(meta, ensure_ascii=True, sort_keys=True).encode("ascii")
    if len(meta_bytes) > MAX_META:
        raise ValueError("백업 메타가 너무 깁니다")
    nonce = os.urandom(NONCE_BYTES)
    head = MAGIC + bytes([FORMAT, KEY_VERSION]) + KEY_ID + nonce + struct.pack(">H", len(meta_bytes)) + meta_bytes
    return head + AESGCM(BACKUP_KEY).encrypt(nonce, db_bytes, head)


def read_head(blob: bytes) -> Head:
    """암호를 풀지 않고 헤더만 읽는다."""
    if len(blob) < _FIXED or not blob.startswith(MAGIC):
        raise BackupFileError("이음노트 백업 파일이 아닙니다.")
    if blob[8] > FORMAT or blob[9] > KEY_VERSION:
        raise BackupFileError("더 새 버전의 이음노트가 만든 백업입니다.")
    if blob[8] != FORMAT or blob[9] != KEY_VERSION:
        raise BackupFileError(DAMAGED)
    (meta_len,) = struct.unpack(">H", blob[30:32])
    meta = (
        _meta(blob[_FIXED : _FIXED + meta_len])
        if meta_len <= MAX_META and len(blob) >= _FIXED + meta_len + TAG_BYTES
        else None
    )
    if meta is None:
        raise BackupFileError(DAMAGED)
    return Head(key_id=blob[10:18], nonce=blob[18:30], meta=meta, size=_FIXED + meta_len)


def open_sealed(blob: bytes) -> tuple[dict, bytes]:
    """백업 파일을 풀어 (메타데이터, DB 바이트)를 돌려준다."""
    head = read_head(blob)
    if head.key_id != KEY_ID:
        raise BackupFileError("다른 키로 만든 백업입니다(키를 바꾸기 전, 다른 PC). 이 키로는 열 수 없습니다.")
    plain = _open(blob, head)
    if plain is None:
        raise BackupFileError(DAMAGED)
    return head.meta, plain


def _open(blob: bytes, head: Head) -> bytes | None:
    try:
        return AESGCM(BACKUP_KEY).decrypt(head.nonce, blob[head.size :], blob[: head.size])
    except InvalidTag:
        return None


def _meta(raw: bytes) -> dict | None:
    try:
        meta = json.loads(raw.decode("ascii"))
    except ValueError:
        return None
    return meta if isinstance(meta, dict) else None
