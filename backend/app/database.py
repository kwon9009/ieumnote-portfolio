"""DB 연결 설정.

지금은 파일 하나짜리 SQLite(ieumnote.db)를 쓴다.
나중에 PostgreSQL로 바꿀 때는 .env 파일의 DATABASE_URL 값만 바뀌고,
아래 SQLite 전용 옵션도 함께 바꿔주면 된다.
모델·쿼리 코드는 SQLAlchemy가 알아서 맞춰준다 — 이게 ORM을 쓰는 이유.
"""
from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, sessionmaker
from .core.config import DATABASE_URL

# check_same_thread=False: FastAPI가 요청마다 다른 스레드를 쓸 수 있어서 필요한 SQLite 전용 옵션
engine = create_engine(DATABASE_URL, connect_args={"check_same_thread": False})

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
