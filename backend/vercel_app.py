"""체험판 서버의 입구: Vercel 같은 서버리스에서 FastAPI 앱을 켠다.

서버리스는 요청이 오면 켜지고 한동안 조용하면 꺼진다. 바쁘면 여러 대가 켜진다. 쓸 수 있는 자리는 임시 폴더뿐이고, 서버끼리 나눠 쓰지 못하고, 꺼지면 사라진다.
그래서 켜질 때마다 임시 폴더에 DB를 새로 만들어 가상 학교의 자료를 채우고, 방문자가 오면 그 DB를 복사해 따로 준다.
방문자가 입력한 내용은 그 사람의 브라우저가 들고 다니므로, 다음 요청이 다른 서버로 가도 이어진다(app/core/visitors.py).

환경변수는 앱을 들여오기 전에 정한다(app/core/config.py가 들여오는 순간에 읽는다).
- JWT_SECRET : 반드시 직접 넣는다. 서버가 여럿 켜지거나 꺼졌다 켜져도 같은 값이어야 방문자의 로그인과 자료가 이어진다
- DATA_KEY : JWT_SECRET에서 만든다. 한 서버가 암호화한 방문자의 자료를 다른 서버도 풀 수 있어야 한다
- DEMO_PASSWORD : 켜질 때마다 새로 만든다. 체험판은 비밀번호로 들어오지 않는다(POST /api/auth/trial)

내 PC에서 켜 보기(backend 폴더에서, 화면은 frontend에서 npm run build:trial 한 것):
    FRONTEND_DIST=../frontend/dist uvicorn vercel_app:app --port 8100
"""
import base64
import hmac
import os
import secrets
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
WORK = Path(tempfile.mkdtemp(prefix="ieumnote-"))   # 켜질 때마다 새 폴더


def shared_key(purpose: str) -> str:
    """어느 서버에서나 같은 값이 나오는 키(43자). JWT_SECRET을 모르면 알아낼 수 없다"""
    made = hmac.digest(os.getenv("JWT_SECRET", "").encode(), purpose.encode(), "sha256")
    return base64.urlsafe_b64encode(made).rstrip(b"=").decode()


os.environ.update(
    APP_ENV="demo", TRIAL="1",
    DATABASE_URL=f"sqlite:///{(WORK / 'trial.db').as_posix()}",
    DATA_KEY=shared_key("ieumnote/trial/data/v1"), DEMO_PASSWORD=secrets.token_urlsafe(16),
    AUDIO_DIR=str(WORK / "audio"), STT_MODEL_DIR=str(WORK / "models"), BACKUP_DIR="",
)


def make_database() -> str:
    """표를 만들고 가상 자료를 채운다. 가상 자료의 날짜는 오늘을 기준으로 하므로 미리 만들어 두지 않고 켜질 때 만든다. 표 구조의 이행 번호를 돌려준다"""
    from alembic import command
    from alembic.config import Config
    from alembic.script import ScriptDirectory

    from app import seed

    config = Config()   # alembic.ini를 읽지 않는다: 그 파일의 로그 설정이 서버리스의 로그를 덮는다
    config.set_main_option("script_location", str(HERE / "alembic"))
    command.upgrade(config, "head")
    seed.run()
    return ScriptDirectory.from_config(config).get_current_head()


shape = make_database()

# 표와 자료가 준비된 뒤에 들여온다
from app import seed  # noqa: E402
from app.core.visitors import VisitorMiddleware, Visitors, visitor_db  # noqa: E402
from app.database import get_db  # noqa: E402
from app.main import app  # noqa: E402

app.dependency_overrides[get_db] = visitor_db   # 라우터는 그대로 두고, DB 세션을 여는 곳만 방문자의 DB로 바꾼다
app.add_middleware(VisitorMiddleware, visitors=Visitors(WORK / "trial.db", WORK / "visitors", shape, seed.run))
