"""축어록 음성 파일 보관.

축어록을 확정할 때까지만 암호화해서 두고, 변환할 때는 메모리에서 푼다.
AAD에 축어록 번호를 넣어 다른 축어록의 파일로 바꿔치기할 수 없다.
"""

import os
from pathlib import Path

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from .config import AUDIO_DIR, DATA_KEY
from .crypto import NONCE_BYTES, DecryptError, derive_key

AUDIO_KEY = derive_key(DATA_KEY, b"ieumnote/audio/v1")


def _aad(transcript_id: int) -> bytes:
    return f"ieumnote:v1:transcripts.audio:{transcript_id}".encode("ascii")


def path_for(transcript_id: int) -> Path:
    return AUDIO_DIR / f"{transcript_id}.enc"


def save(data: bytes, transcript_id: int) -> Path:
    """음성을 암호화해 저장한다."""
    AUDIO_DIR.mkdir(parents=True, exist_ok=True)
    nonce = os.urandom(NONCE_BYTES)
    sealed = AESGCM(AUDIO_KEY).encrypt(nonce, data, _aad(transcript_id))
    path = path_for(transcript_id)
    temp = path.with_suffix(".tmp")
    temp.write_bytes(nonce + sealed)
    os.replace(temp, path)
    return path


def load(path: str | Path, transcript_id: int) -> bytes:
    """음성을 복호화해 메모리로 읽는다."""
    raw = Path(path).read_bytes()
    if len(raw) < NONCE_BYTES + 16:
        raise DecryptError(f"음성 파일이 비어 있거나 모양이 다릅니다: transcripts.audio:{transcript_id}")
    try:
        return AESGCM(AUDIO_KEY).decrypt(raw[:NONCE_BYTES], raw[NONCE_BYTES:], _aad(transcript_id))
    except InvalidTag:
        raise DecryptError(
            f"음성 파일을 풀 수 없습니다: transcripts.audio:{transcript_id}. DATA_KEY가 이 DB의 키인지, 파일이 바뀌지 않았는지 확인하세요"
        ) from None


def exists(path: str | Path | None) -> bool:
    return path is not None and Path(path).is_file()


def delete(path: str | Path | None) -> None:
    if path is not None:
        Path(path).unlink(missing_ok=True)
