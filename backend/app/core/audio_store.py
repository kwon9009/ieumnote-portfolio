"""축어록 음성 파일 보관 (F12, 결정 23).

올린 음성은 글을 확정할 때까지만 둔다. 그동안은 DATA_KEY에서 만든 파일 키(HKDF 'ieumnote/audio/v1')로 파일을 통째 암호화해 둔다 — AES-256-GCM,
이름표(AAD)에 축어록 번호를 넣어 다른 축어록의 파일로 바꿔치기할 수 없게. 평문 음성은 디스크에 쓰지 않는다: 변환할 때 메모리에서 풀어 엔진에 넘긴다.
지울 때는 unlink뿐이다 — 덮어쓰기 삭제는 SSD에서 보장되지 않아 디스크 암호화(BitLocker)에 기댄다(3-5). 파일 이름은 축어록 번호(학생 정보 없음)."""
import os
from pathlib import Path

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from .config import AUDIO_DIR, DATA_KEY
from .crypto import NONCE_BYTES, DecryptError, derive_key

AUDIO_KEY = derive_key(DATA_KEY, b"ieumnote/audio/v1")   # 칸 암호화 키(ieumnote/field/v1)와 다른 키 — 서버가 켜질 때 한 번


def _aad(transcript_id: int) -> bytes:
    return f"ieumnote:v1:transcripts.audio:{transcript_id}".encode("ascii")


def path_for(transcript_id: int) -> Path:
    return AUDIO_DIR / f"{transcript_id}.enc"


def save(data: bytes, transcript_id: int) -> Path:
    """음성 바이트를 암호화해 둔다 — nonce 12 | 암호문 | 태그 16. 임시 파일에 쓴 뒤 바꿔 넣는다(쓰다 만 파일이 남지 않게)."""
    AUDIO_DIR.mkdir(parents=True, exist_ok=True)
    nonce = os.urandom(NONCE_BYTES)
    sealed = AESGCM(AUDIO_KEY).encrypt(nonce, data, _aad(transcript_id))
    path = path_for(transcript_id)
    temp = path.with_suffix(".tmp")
    temp.write_bytes(nonce + sealed)
    os.replace(temp, path)
    return path


def load(path: str | Path, transcript_id: int) -> bytes:
    """암호화한 파일 → 음성 바이트(메모리). 키가 다르거나 파일이 바뀌었으면 DecryptError — 원인 예외는 잇지 않는다(기록에 키 조각이 따라 나오지 않게)."""
    raw = Path(path).read_bytes()
    if len(raw) < NONCE_BYTES + 16:
        raise DecryptError(f"음성 파일이 비어 있거나 모양이 다릅니다: transcripts.audio:{transcript_id}")
    try:
        return AESGCM(AUDIO_KEY).decrypt(raw[:NONCE_BYTES], raw[NONCE_BYTES:], _aad(transcript_id))
    except InvalidTag:
        raise DecryptError(f"음성 파일을 풀 수 없습니다: transcripts.audio:{transcript_id} — DATA_KEY가 이 DB의 키인지, 파일이 바뀌지 않았는지 확인하세요") from None


def exists(path: str | Path | None) -> bool:
    return path is not None and Path(path).is_file()


def delete(path: str | Path | None) -> None:
    if path is not None:
        Path(path).unlink(missing_ok=True)
