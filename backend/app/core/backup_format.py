"""백업 파일 형식 (F5-2a) — 바이트만 다루는 함수. 파일 · DB는 모른다(app/core/backups.py가 쓴다).

파일 하나 = 헤더 + DB 파일 전체를 AES-256-GCM으로 한 번에 암호화한 것. 헤더 전체를 함께 인증해서(AAD) 헤더를 바꾸면 열리지 않는다.
  0~7    형식 표시 'IEUMBAK' + 0
  8      형식 버전 1 — 한 번에 암호화(1GB까지). 조각 형식(버전 2)을 더해도 버전 1 읽기는 지우지 않는다
  9      키 버전 1 — 백업 키 = HKDF(DATA_KEY, 'ieumnote/backup/v1'). 칸 암호화 키와 다른 용도 키
  10~17  키 표시 8바이트 = HKDF(DATA_KEY, 'ieumnote/backup-id/v1')의 앞 8바이트 — 풀지 않고 '이 키로 만든 백업인가'만 가린다
  18~29  nonce 12바이트(파일마다 새로)
  30~31  메타 길이(8192 이하)
  32~    메타 JSON(영문 · 숫자): made(한국 시각) · db(DB 파일 이름) · step(이행 단계) · kind(auto · manual · command) · bytes
         + school(학교 이름) · wraps(이메일 → 비밀번호로 싼 열쇠, core/keywrap — F16-c: 다른 PC에서 이 파일 + 비밀번호로 복원)
  그 뒤   암호문 + 태그 16바이트
키 · DB 내용은 어떤 오류 문장에도 싣지 않는다. 키를 잃어도 머리의 싼 열쇠를 상담사 비밀번호로 풀 수 있다(F16-c) — 그것도 없으면 복구 코드(DATA_KEY).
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
BACKUP_KEY = derive_key(DATA_KEY, b"ieumnote/backup/v1")       # 백업을 암호화하는 키 — 한 키는 한 용도에만(F5-1a)
KEY_ID = derive_key(DATA_KEY, b"ieumnote/backup-id/v1")[:8]     # 키 표시 — 거꾸로 키를 알아낼 수는 없고 '두 백업이 같은 키인가'만 드러난다
NONCE_BYTES = 12
TAG_BYTES = 16
MAX_META = 8192   # F16-c: 학교 이름 · 상담사마다 비밀번호로 싼 열쇠(약 150자)가 들어간다 — 2바이트 길이 칸 안
MAX_BYTES = 1 << 30   # 1GB — AES-GCM 한 번 호출은 2^31-1바이트까지, 메모리는 DB 크기의 약 5배를 잠깐 쓴다(사본 · 암호문 · 다시 읽어 풀어 보기)
_FIXED = len(MAGIC) + 2 + len(KEY_ID) + NONCE_BYTES + 2   # 메타 앞까지 32바이트
HEAD_MAX = _FIXED + MAX_META + TAG_BYTES   # 헤더만 읽을 때 넉넉한 길이(목록 · 솎기)
DAMAGED = "백업 파일이 손상됐습니다(끝까지 쓰이지 않았거나 바뀌었습니다)."


class BackupFileError(Exception):
    """열 수 없는 백업 파일 — 문장엔 까닭 한 줄만(키 · 값 없음)."""


@dataclass(frozen=True)
class Head:
    key_id: bytes
    nonce: bytes
    meta: dict
    size: int   # 헤더 바이트 수 — 암호문은 그 뒤부터, 헤더 전체가 AAD


def seal(db_bytes: bytes, meta: dict) -> bytes:
    """DB 파일 바이트 → 백업 파일 바이트. 같은 DB도 매번 다른 바이트(nonce가 새로)."""
    if len(db_bytes) > MAX_BYTES:
        raise BackupFileError("DB가 너무 큽니다(1GB 넘음).")
    meta_bytes = json.dumps(meta, ensure_ascii=True, sort_keys=True).encode("ascii")
    if len(meta_bytes) > MAX_META:
        raise ValueError("백업 메타가 너무 깁니다")
    nonce = os.urandom(NONCE_BYTES)
    head = MAGIC + bytes([FORMAT, KEY_VERSION]) + KEY_ID + nonce + struct.pack(">H", len(meta_bytes)) + meta_bytes
    return head + AESGCM(BACKUP_KEY).encrypt(nonce, db_bytes, head)


def read_head(blob: bytes) -> Head:
    """헤더만 읽는다(풀지 않음) — 목록 · 정리가 '이 키의 백업인가'를 볼 때. 메타는 풀기(태그 확인) 전엔 믿지 않는다."""
    if len(blob) < _FIXED or not blob.startswith(MAGIC):
        raise BackupFileError("이음노트 백업 파일이 아닙니다.")
    if blob[8] > FORMAT or blob[9] > KEY_VERSION:
        raise BackupFileError("더 새 버전의 이음노트가 만든 백업입니다.")
    if blob[8] != FORMAT or blob[9] != KEY_VERSION:
        raise BackupFileError(DAMAGED)
    (meta_len,) = struct.unpack(">H", blob[30:32])
    meta = _meta(blob[_FIXED:_FIXED + meta_len]) if meta_len <= MAX_META and len(blob) >= _FIXED + meta_len + TAG_BYTES else None
    if meta is None:
        raise BackupFileError(DAMAGED)
    return Head(key_id=blob[10:18], nonce=blob[18:30], meta=meta, size=_FIXED + meta_len)


def open_sealed(blob: bytes) -> tuple[dict, bytes]:
    """백업 파일 바이트 → (메타, DB 파일 바이트). 다른 키 · 손상이면 BackupFileError — 예외 체인을 만들지 않는다(F5-1 규칙)."""
    head = read_head(blob)
    if head.key_id != KEY_ID:
        raise BackupFileError("다른 키로 만든 백업입니다(키를 바꾸기 전 · 다른 PC). 이 키로는 열 수 없습니다.")
    plain = _open(blob, head)
    if plain is None:
        raise BackupFileError(DAMAGED)
    return head.meta, plain


def _open(blob: bytes, head: Head) -> bytes | None:
    try:
        return AESGCM(BACKUP_KEY).decrypt(head.nonce, blob[head.size:], blob[:head.size])
    except InvalidTag:
        return None


def _meta(raw: bytes) -> dict | None:
    try:
        meta = json.loads(raw.decode("ascii"))
    except ValueError:
        return None
    return meta if isinstance(meta, dict) else None
