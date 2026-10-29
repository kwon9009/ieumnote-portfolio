"""DB 연결 설정.

지금은 파일 하나짜리 SQLite(ieumnote.db)를 쓴다.
나중에 PostgreSQL로 바꿀 때는 .env 파일의 DATABASE_URL 값만 바뀌고,
아래 SQLite 전용 옵션도 함께 바꿔주면 된다.
모델·쿼리 코드는 SQLAlchemy가 알아서 맞춰준다 — 이게 ORM을 쓰는 이유.
"""
from sqlalchemy import create_engine, event
from sqlalchemy.orm import DeclarativeBase, sessionmaker
from .core.config import DATABASE_URL


def make_engine(url: str):
    """DB 엔진 하나. SQLite면 연결마다 외래 키 검사와 '지운 글 덮어쓰기'를 켠다 (P5 점검 1 · F5-1).

    SQLite는 외래 키 검사가 기본으로 꺼져 있어서, 없는 학생을 가리키는 검사 실시 같은 줄이 조용히 들어갈 수 있었다.
    secure_delete: 지우거나 고친 줄의 옛 글자를 파일 빈 곳에 남기지 않고 0으로 덮는다 — 지운 메모 · 고친 일지의 옛 글이 DB 파일에 남지 않게.
    PRAGMA는 연결마다 켜야 해서(DB 설정이 아니라 연결 설정) 엔진의 'connect' 사건에 건다. 시험용 DB도 이 함수로 만든다(conftest).
    check_same_thread=False: FastAPI가 요청마다 다른 스레드를 쓸 수 있어서 필요한 SQLite 전용 옵션.
    hide_parameters=True: SQL 오류 문장 · 로그에 넣은 값(학생 글)을 싣지 않는다 — 저장 중 오류 하나로 일지가 서버 기록에 남지 않게 (F5-1).
    대신 개발 중 오류에서도 값이 안 보인다.
    """
    is_sqlite = url.startswith("sqlite")
    engine = create_engine(url, connect_args={"check_same_thread": False} if is_sqlite else {}, hide_parameters=True)
    if is_sqlite:
        @event.listens_for(engine, "connect")
        def sqlite_pragmas(dbapi_connection, _record):
            dbapi_connection.execute("PRAGMA foreign_keys=ON")
            dbapi_connection.execute("PRAGMA secure_delete=ON")
    return engine


engine = make_engine(DATABASE_URL)

# 요청 하나가 쓸 DB 세션을 찍어내는 공장
SessionLocal = sessionmaker(bind=engine, autoflush=False)


class Base(DeclarativeBase):
    """모든 테이블 모델이 상속하는 뿌리 클래스."""


def get_db():
    """FastAPI 의존성: 요청이 들어오면 세션을 열고, 응답이 나가면 반드시 닫는다."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
