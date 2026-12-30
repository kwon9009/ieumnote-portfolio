"""DB 연결."""

from sqlalchemy import create_engine, event
from sqlalchemy.orm import DeclarativeBase, sessionmaker

from .core.config import DATABASE_URL


def make_engine(url: str):
    """SQLite는 연결할 때마다 외래 키 검사와 secure_delete를 켠다."""
    is_sqlite = url.startswith("sqlite")
    engine = create_engine(url, connect_args={"check_same_thread": False} if is_sqlite else {}, hide_parameters=True)
    if is_sqlite:

        @event.listens_for(engine, "connect")
        def sqlite_pragmas(dbapi_connection, _record):
            dbapi_connection.execute("PRAGMA foreign_keys=ON")
            dbapi_connection.execute("PRAGMA secure_delete=ON")

    return engine


engine = make_engine(DATABASE_URL)

SessionLocal = sessionmaker(bind=engine, autoflush=False)


class Base(DeclarativeBase):
    pass


def get_db():
    """요청마다 세션을 열고, 응답이 나가면 닫는다."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
