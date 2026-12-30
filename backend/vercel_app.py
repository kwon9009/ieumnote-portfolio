"""Vercel에서 체험판을 켜는 진입점.

켜질 때마다 임시 폴더에 DB를 만들고 가상 데이터를 채운다. 인스턴스끼리 저장소를 나눠 쓰지 못하므로,
방문자가 입력한 내용은 브라우저가 들고 다닌다(app/core/visitors.py).
로컬에서 켜기 (backend 폴더에서, 화면은 frontend에서 npm run build:trial):
    FRONTEND_DIST=../frontend/dist uvicorn vercel_app:app --port 8100
"""

import base64
import hmac
import os
import secrets
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
WORK = Path(tempfile.mkdtemp(prefix="ieumnote-"))


def shared_key(purpose: str) -> str:
    """모든 인스턴스가 같은 값을 갖도록 JWT_SECRET에서 키를 만든다."""
    made = hmac.digest(os.getenv("JWT_SECRET", "").encode(), purpose.encode(), "sha256")
    return base64.urlsafe_b64encode(made).rstrip(b"=").decode()


os.environ.update(
    APP_ENV="demo",
    TRIAL="1",
    DATABASE_URL=f"sqlite:///{(WORK / 'trial.db').as_posix()}",
    DATA_KEY=shared_key("ieumnote/trial/data/v1"),
    DEMO_PASSWORD=secrets.token_urlsafe(16),
    AUDIO_DIR=str(WORK / "audio"),
    STT_MODEL_DIR=str(WORK / "models"),
    BACKUP_DIR="",
)


def make_database() -> str:
    """테이블을 만들고 가상 데이터를 채운 뒤, 마이그레이션 번호를 돌려준다."""
    from alembic.config import Config
    from alembic.script import ScriptDirectory

    from alembic import command
    from app import seed

    config = Config()  # alembic.ini의 로그 설정이 서버리스 로그를 덮지 않게 한다
    config.set_main_option("script_location", str(HERE / "alembic"))
    command.upgrade(config, "head")
    seed.run()
    return ScriptDirectory.from_config(config).get_current_head()


shape = make_database()

# config가 환경변수를 읽은 뒤에 import한다
from app import seed  # noqa: E402
from app.core.visitors import VisitorMiddleware, Visitors, visitor_db  # noqa: E402
from app.database import get_db  # noqa: E402
from app.main import app  # noqa: E402

app.dependency_overrides[get_db] = visitor_db
app.add_middleware(VisitorMiddleware, visitors=Visitors(WORK / "trial.db", WORK / "visitors", shape, seed.run))
