# config.py : 환경변수 읽기, DB 연결 주소, JWT 비밀키, 로그인 유지 시간 등 설정값을 모아 둔 곳

import base64   # DATA_KEY 글자(base64url)를 키 바이트로 바꾸는 도구
import os   # 환경변수를 읽는 도구
import re   # DATA_KEY 모양 검사
from pathlib import Path   # 모델 · 음성 폴더 (F12)
from dotenv import load_dotenv  # .env 파일을 읽어서 환경변수로 올려 줌

load_dotenv()   # 부르면 config.py가 있는 곳부터 위로 올라가며 .env를 찾음 -> backend/.env를 찾아냄

DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:///./ieumnote.db")  # 두 번째 칸이 없을 때 쓸 기본값 - 주소 그대로
JWT_SECRET = os.getenv("JWT_SECRET")  # 기본값으로 두면 그게 곧 git에 올라간 비밀키가 됨

if not JWT_SECRET:
    raise RuntimeError("JWT_SECRET 환경변수가 설정되지 않았습니다. .env를 확인하거나 .env.example을 참고하여 JWT_SECRET를 설정하세요.")

if len(JWT_SECRET) < 32:
    raise RuntimeError("JWT_SECRET이 너무 짧습니다(32자 이상). .env.example에 적힌 명령으로 새로 만드세요.")


# ── F5-1: 학생 기록 칸을 암호화하는 키 (설계 문서) ──
# JWT_SECRET과 같은 명령으로 만들되 다른 값(43자 = 32바이트). 이 키는 DB와 짝이다 — DB를 옮기면 키도 같이 옮기고,
# 키를 잃으면 암호화한 칸은 다시 열 수 없다(개발 · 시연 DB는 가상 데이터라 seed로 새로 만든다). 설치형의 DPAPI · 복구 코드는 F14 — 그때 이 함수만 바뀐다
def _read_data_key(raw: str | None, jwt_secret: str) -> bytes:
    """DATA_KEY(base64url 43자) → 키 32바이트. 넣은 값은 어떤 오류 문장에도 싣지 않는다."""
    if not raw:
        raise RuntimeError("DATA_KEY 환경변수가 없습니다. 학생 기록 칸을 암호화하는 키입니다. .env.example에 적힌 명령으로 만들어 .env에 넣으세요. "
                           "이미 암호화한 DB라면 그때 쓴 키를 그대로 넣어야 합니다.")
    # 모양부터 본다 — base64 해독은 따옴표 · 공백 같은 낯선 글자를 조용히 버려서, 잘못 넣은 값이 다른 키로 풀려도 모른다
    if not re.fullmatch(r"[A-Za-z0-9_-]{43}", raw):
        raise RuntimeError("DATA_KEY 모양이 다릅니다(영문, 숫자, 붙임표(-), 밑줄(_)로 43자). .env.example에 적힌 명령으로 만든 값을 따옴표 없이 그대로 넣으세요.")
    if raw == jwt_secret:
        raise RuntimeError("DATA_KEY는 JWT_SECRET과 다른 값이어야 합니다. 같은 명령을 한 번 더 돌려 새 값을 넣으세요.")
    return base64.urlsafe_b64decode(raw + "=")  # 43자 + '=' → 32바이트


DATA_KEY = _read_data_key(os.getenv("DATA_KEY"), JWT_SECRET)

# 로그인 유지 시간(분). 상담실 PC는 여럿이 쓸 수 있어서 하루 근무 시간 정도로 짧게 설정
ACCESS_TOKEN_EXPIRE_MINUTES = int(os.getenv('ACCESS_TOKEN_EXPIRE_MINUTES', 480))    # os.getenv는 문자열을 반환하므로 int로 변환. 기본값은 480분(8시간)
# 갱신 상한(분): 비밀번호로 로그인한 지 이 시간이 지나면 일하는 중이어도 갱신하지 않고 비밀번호를 다시 받는다 — 새어 나간 토큰을 영원히 살릴 수 없게 (P5-3 검토)
SESSION_MAX_MINUTES = int(os.getenv('SESSION_MAX_MINUTES', 1440))

# ── P5-1: 실행 환경 ──
# dev(개발 PC) | demo(시연 서버 — 가상 데이터, 화면에 '베타 테스트' 표시) | prod(설치형). API 문서(/docs)는 dev에서만 연다
# 비어 있으면 prod — 닫힌 쪽이 기본(/docs 닫힘 · seed 거부). 개발 PC의 .env에 APP_ENV=dev 를 적는다
APP_ENV = os.getenv("APP_ENV", "prod")
if APP_ENV not in ("dev", "demo", "prod"):
    raise RuntimeError(f"APP_ENV는 dev, demo, prod 중 하나여야 합니다: {APP_ENV}")
DOCS_ENABLED = APP_ENV == "dev"

# 체험판: 포트폴리오를 보는 누구나 비밀번호 없이 들어와 눌러 보는 판(backend/vercel_app.py). 가상 자료만 있고, 방문자가 입력한 내용은 그 사람의 브라우저가 들고 다닌다(core/visitors.py).
# 들어가는 주소는 routers/auth.enter_trial, 받지 않는 요청은 core/trial.py
TRIAL = os.getenv("TRIAL", "") == "1"
if TRIAL and APP_ENV != "demo":
    raise RuntimeError("TRIAL=1은 APP_ENV=demo에서만 쓸 수 있습니다. 실제 기록이 있는 서버가 비밀번호 없이 열리지 않게 막습니다.")

# seed가 만드는 데모 계정의 비밀번호. 기본값(maum1234!)은 개발 PC(dev)에서만 — demo · prod에선 .env에 다른 값이 없으면 seed가 거부한다
DEMO_PASSWORD = os.getenv("DEMO_PASSWORD") or ("maum1234!" if APP_ENV == "dev" else "")

# 로그인 실패 제한(무차별 대입 방지): 같은 이메일로 LOGIN_MAX_FAILURES번 틀리면 LOGIN_LOCK_MINUTES분 동안 막는다
LOGIN_MAX_FAILURES = int(os.getenv("LOGIN_MAX_FAILURES", 10))
LOGIN_LOCK_MINUTES = int(os.getenv("LOGIN_LOCK_MINUTES", 15))
# 잠금 해제 PIN(F20-b, 결정 96): 같은 잠금 표로 PIN_MAX_FAILURES번 틀리면 그 표는 끝 — 비밀번호로만 푼다
PIN_MAX_FAILURES = int(os.getenv("PIN_MAX_FAILURES", 5))

# 빌드한 화면(frontend/dist)을 FastAPI가 같이 내보낼 때의 위치. 비우면 화면은 내보내지 않는다 — 개발 PC에선 Vite가 화면을 맡는다
FRONTEND_DIST = os.getenv("FRONTEND_DIST", "")

# 백업 폴더(F5-2) — 비우면 DB 파일이 있는 폴더 아래 backups. 상대 경로는 DB 폴더 기준. 클라우드 동기화(OneDrive · Dropbox · Google Drive) · 네트워크 폴더는 거절한다.
# 적은 폴더는 미리 만들어 둔다(없으면 USB를 뺀 것으로 보고 쓰지 않는다). .env엔 따옴표 없이 — 큰따옴표 안의 \b · \t 같은 글자는 다른 글자로 바뀐다
BACKUP_DIR = os.getenv("BACKUP_DIR", "")
if any(ord(letter) < 32 for letter in BACKUP_DIR):
    raise RuntimeError("BACKUP_DIR에 보이지 않는 글자가 섞였습니다. .env에서 따옴표를 빼고 적으세요(예: BACKUP_DIR=E:\\이음노트백업).")

# ── F12 축어록: 음성 인식(faster-whisper, 이 PC의 CPU) ──
# STT_MODEL: 모델 이름(turbo · small · medium …) 또는 모델 폴더의 절대 경로. 기본 turbo(large-v3-turbo, 약 1.6GB) — 한국어 오인식이 small보다 뚜렷이 적고
# 40분 녹음을 4스레드로 16분쯤(small은 0.5GB · 7분쯤이지만 '개학'을 '계약'으로 듣는 식의 오류가 잦다 — 2026-11-05 실측). 모델은 STT_MODEL_DIR 아래 이름 폴더에:
#   .venv\Scripts\python.exe -m app.stt_download   (인터넷이 없는 PC는 받은 폴더를 복사)
_BACKEND_DIR = Path(__file__).resolve().parents[2]
STT_MODEL = os.getenv("STT_MODEL") or "turbo"
STT_MODEL_DIR = Path(os.getenv("STT_MODEL_DIR") or (_BACKEND_DIR / "models"))
STT_THREADS = int(os.getenv("STT_THREADS", 4))   # 변환에 쓰는 CPU 스레드 — 상담실 PC가 멈추지 않게 4(코어가 더 있어도)
# 올린 음성(암호문)을 확정할 때까지 두는 폴더와 파일 크기 상한(MB). 45분 m4a는 40MB쯤, wav는 그 10배라 긴 wav는 m4a · mp3로
AUDIO_DIR = Path(os.getenv("AUDIO_DIR") or (_BACKEND_DIR / "audio"))
MAX_AUDIO_MB = int(os.getenv("MAX_AUDIO_MB", 200))
for _name, _value in (("STT_MODEL", STT_MODEL), ("STT_MODEL_DIR", str(STT_MODEL_DIR)), ("AUDIO_DIR", str(AUDIO_DIR))):
    if any(ord(letter) < 32 for letter in _value):
        raise RuntimeError(f"{_name}에 보이지 않는 글자가 섞였습니다. .env에서 따옴표를 빼고 적으세요.")

# ── F13 AI 도우미: 이 PC(또는 교내망)에서 도는 OpenAI 호환 서버 — Ollama 기본(http://127.0.0.1:11434/v1), 교내망 vLLM도 같은 모양 ──
# 학생 기록을 만지는 AI는 전부 로컬(결정 21): 주소는 이 PC(127.0.0.1 · localhost)나 사설망 IP(10. · 172.16~31. · 192.168.)만 받고,
# 그 밖의 주소(공개 인터넷 · 도메인 이름)는 서버가 켜지지 않는다. 모델 이름은 Ollama의 이름(qwen3:4b-instruct — Apache-2.0, 2.5GB, 생각 모드 없음). 바꾸려면 .env에 LLM_MODEL
# 하이브리드 qwen3:4b는 쓰지 않는다 — Ollama의 OpenAI 호환 주소로는 생각 모드가 꺼지지 않아 답 대신 생각만 쓰다 끝난다(2026-11-05 실측, 네 가지 끄기 옵션 모두 무시됨)
LLM_URL = (os.getenv("LLM_URL") or "http://127.0.0.1:11434/v1").strip().rstrip("/")
LLM_MODEL = (os.getenv("LLM_MODEL") or "qwen3:4b-instruct").strip()
LLM_API_KEY = os.getenv("LLM_API_KEY", "").strip()   # Ollama는 비워 둔다. 키가 있는 사설 서버(vLLM --api-key)만
LLM_TIMEOUT = int(os.getenv("LLM_TIMEOUT", 600))   # 한 번 만드는 데 기다리는 상한(초) — CPU만 4스레드(Xeon W-2235)로 40분 축어록 요약이 248초(2026-11-05 실측), 느린 PC는 더


def check_local_url(url: str) -> None:
    """LLM_URL이 이 PC · 사설망 주소인지 — 아니면 RuntimeError(서버가 켜지지 않는다). 도메인 이름은 어디로 가는지 알 수 없어 localhost만 받는다."""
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
        raise RuntimeError(f"LLM_URL은 이 PC(127.0.0.1)나 교내망 IP만 쓸 수 있습니다. 도메인 이름은 받지 않습니다: {host}") from None
    if not (address.is_loopback or address.is_private or address.is_link_local):
        raise RuntimeError(f"LLM_URL은 이 PC(127.0.0.1)나 교내망 IP만 쓸 수 있습니다. 학생 기록이 밖으로 나가지 않게: {host}")


check_local_url(LLM_URL)
