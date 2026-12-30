import base64
import os
import re
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:///./ieumnote.db")
JWT_SECRET = os.getenv("JWT_SECRET")  # 기본값을 두지 않고, 없으면 서버를 켜지 않는다

if not JWT_SECRET:
    raise RuntimeError(
        "JWT_SECRET 환경변수가 설정되지 않았습니다. .env를 확인하거나 .env.example을 참고하여 JWT_SECRET를 설정하세요."
    )

if len(JWT_SECRET) < 32:
    raise RuntimeError("JWT_SECRET이 너무 짧습니다(32자 이상). .env.example에 적힌 명령으로 새로 만드세요.")


# 학생 기록을 암호화하는 키. 잃어버리면 기록을 되살릴 수 없다
def _read_data_key(raw: str | None, jwt_secret: str) -> bytes:
    """base64url 43자를 32바이트 키로 바꾼다. 잘못된 값은 오류 문장에 싣지 않는다."""
    if not raw:
        raise RuntimeError(
            "DATA_KEY 환경변수가 없습니다. 학생 기록 칸을 암호화하는 키입니다. .env.example에 적힌 명령으로 만들어 .env에 넣으세요. "
            "이미 암호화한 DB라면 그때 쓴 키를 그대로 넣어야 합니다."
        )
    # b64decode는 낯선 문자를 조용히 버리므로 모양부터 확인한다
    if not re.fullmatch(r"[A-Za-z0-9_-]{43}", raw):
        raise RuntimeError(
            "DATA_KEY 모양이 다릅니다(영문, 숫자, 붙임표(-), 밑줄(_)로 43자). .env.example에 적힌 명령으로 만든 값을 따옴표 없이 그대로 넣으세요."
        )
    if raw == jwt_secret:
        raise RuntimeError("DATA_KEY는 JWT_SECRET과 다른 값이어야 합니다. 같은 명령을 한 번 더 돌려 새 값을 넣으세요.")
    return base64.urlsafe_b64decode(raw + "=")


DATA_KEY = _read_data_key(os.getenv("DATA_KEY"), JWT_SECRET)

# 상담실 PC는 여럿이 함께 쓸 수 있어 하루 근무 시간으로 잡았다
ACCESS_TOKEN_EXPIRE_MINUTES = int(os.getenv("ACCESS_TOKEN_EXPIRE_MINUTES", 480))
# 비밀번호로 로그인한 뒤 토큰을 갱신할 수 있는 최대 시간(분)
SESSION_MAX_MINUTES = int(os.getenv("SESSION_MAX_MINUTES", 1440))

# dev | demo | prod
APP_ENV = os.getenv("APP_ENV", "prod")
if APP_ENV not in ("dev", "demo", "prod"):
    raise RuntimeError(f"APP_ENV는 dev, demo, prod 중 하나여야 합니다: {APP_ENV}")
DOCS_ENABLED = APP_ENV == "dev"

# 비밀번호 없이 들어와 보는 체험판 (vercel_app.py)
TRIAL = os.getenv("TRIAL", "") == "1"
if TRIAL and APP_ENV != "demo":
    raise RuntimeError(
        "TRIAL=1은 APP_ENV=demo에서만 쓸 수 있습니다. 실제 기록이 있는 서버가 비밀번호 없이 열리지 않게 막습니다."
    )

# seed가 만드는 계정의 비밀번호. 기본값은 dev에서만 쓴다
DEMO_PASSWORD = os.getenv("DEMO_PASSWORD") or ("maum1234!" if APP_ENV == "dev" else "")

LOGIN_MAX_FAILURES = int(os.getenv("LOGIN_MAX_FAILURES", 10))
LOGIN_LOCK_MINUTES = int(os.getenv("LOGIN_LOCK_MINUTES", 15))
PIN_MAX_FAILURES = int(os.getenv("PIN_MAX_FAILURES", 5))

# 빌드한 화면의 위치. 비우면 API만 내보낸다
FRONTEND_DIST = os.getenv("FRONTEND_DIST", "")

# 비우면 DB 옆의 backups 폴더
BACKUP_DIR = os.getenv("BACKUP_DIR", "")
if any(ord(letter) < 32 for letter in BACKUP_DIR):
    raise RuntimeError(
        "BACKUP_DIR에 보이지 않는 글자가 섞였습니다. .env에서 따옴표를 빼고 적으세요(예: BACKUP_DIR=E:\\이음노트백업)."
    )

# 음성 인식 (faster-whisper)
_BACKEND_DIR = Path(__file__).resolve().parents[2]
STT_MODEL = os.getenv("STT_MODEL") or "turbo"
STT_MODEL_DIR = Path(os.getenv("STT_MODEL_DIR") or (_BACKEND_DIR / "models"))
STT_THREADS = int(os.getenv("STT_THREADS", 4))
# 올린 음성을 확정할 때까지 두는 폴더와 최대 크기(MB)
AUDIO_DIR = Path(os.getenv("AUDIO_DIR") or (_BACKEND_DIR / "audio"))
MAX_AUDIO_MB = int(os.getenv("MAX_AUDIO_MB", 200))
for _name, _value in (("STT_MODEL", STT_MODEL), ("STT_MODEL_DIR", str(STT_MODEL_DIR)), ("AUDIO_DIR", str(AUDIO_DIR))):
    if any(ord(letter) < 32 for letter in _value):
        raise RuntimeError(f"{_name}에 보이지 않는 글자가 섞였습니다. .env에서 따옴표를 빼고 적으세요.")

# AI 도우미. OpenAI 호환 서버의 주소 (Ollama, llama.cpp, vLLM)
LLM_URL = (os.getenv("LLM_URL") or "http://127.0.0.1:11434/v1").strip().rstrip("/")
LLM_MODEL = (os.getenv("LLM_MODEL") or "qwen3:4b-instruct").strip()
LLM_API_KEY = os.getenv("LLM_API_KEY", "").strip()
LLM_TIMEOUT = int(os.getenv("LLM_TIMEOUT", 600))  # CPU로 40분 축어록을 요약하는 데 4분쯤 걸린다


def check_local_url(url: str) -> None:
    """학생 기록이 밖으로 나가지 않도록 이 PC나 사설망 주소만 허용한다."""
    import ipaddress
    from urllib.parse import urlsplit

    parts = urlsplit(url)
    host = parts.hostname or ""
    if parts.scheme not in ("http", "https") or not host:
        raise RuntimeError(f"LLM_URL 모양이 잘못되었습니다: {url} (예: http://127.0.0.1:11434/v1)")
    if host == "localhost":
        return
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        raise RuntimeError(
            f"LLM_URL은 이 PC(127.0.0.1)나 교내망 IP만 쓸 수 있습니다. 도메인 이름은 받지 않습니다: {host}"
        ) from None
    if not (address.is_loopback or address.is_private or address.is_link_local):
        raise RuntimeError(
            f"LLM_URL은 이 PC(127.0.0.1)나 교내망 IP만 쓸 수 있습니다. 학생 기록이 밖으로 나가지 않게: {host}"
        )


check_local_url(LLM_URL)
