"""테스트 공용 준비물. pytest가 이 이름(conftest.py)의 파일을 알아서 먼저 읽는다."""

# conftest.py : pytest가 테스트를 실행하기 전에 공용으로 준비해야 하는 것들을 모아 둔 곳. 예를 들어, 테스트용 DB를 만들고, FastAPI 앱이 그 DB를 쓰게 바꿔 끼우는 작업 등

import pytest
from fastapi.testclient import TestClient       # FastAPI 테스트용 클라이언트. requests와 비슷하게 생겼지만, FastAPI 앱을 직접 호출하므로 서버를 띄우지 않아도 됨
from sqlalchemy import create_engine            # SQLAlchemy에서 DB 연결을 만들 때 쓰는 객체
from sqlalchemy.orm import sessionmaker         # SQLAlchemy에서 DB 세션을 만들 때 쓰는 객체

from app.core.security import hash_password     # 비밀번호를 해시로 바꾸는 함수
from app.database import Base, get_db           # SQLAlchemy에서 DB 세션을 만드는 함수
from app.main import app                        # FastAPI 앱 객체
from app.models import Counselor                # 상담사 모델. SQLAlchemy에서 DB 테이블을 나타내는 클래스

@pytest.fixture
def client(tmp_path):   # tmp_path : pytest가 제공하는 임시 폴더. 테스트가 끝나면 자동으로 지워짐
    """테스트마다 새 임시 폴더에 빈 DB를 만들고, 앱이 그 DB를 쓰게 바꿔 끼운 TestClient."""
    # 1) 테스트 전용 DB - 개발용 ieumnote.db는 건드리지 않음
    engine = create_engine(f"sqlite:///{tmp_path / 'test.db'}", connect_args={"check_same_thread": False})  # engine : SQLAlchemy에서 DB 연결을 만들 때 쓰는 객체.
    # SQLite는 기본적으로 한 스레드만 쓰게 되어 있어서,  FastAPI처럼 여러 스레드가 쓰는 환경에서는 check_same_thread=False를 넣어야 함

    TestingSession = sessionmaker(bind=engine)  # SQLAlchemy에서 DB 세션을 만들 때 쓰는 객체. engine에 연결된 DB 세션을 만들어 줌 / bind=engine : engine에 연결된 DB 세션을 만들어 줌
    Base.metadata.create_all(bind=engine)  # DB 테이블을 만든다. ieumnote.db는 건드리지 않고, tmp_path/test.db에 새로 만듦

    # 2) 로그인해 볼 상담사 한 명
    with TestingSession() as db:
        db.add(Counselor(email="test@school.kr", name="테스트상담사", password_hash=hash_password("test-pass-1234")))  # 비밀번호를 해시로 바꿔서 DB에 넣어야 함
        db.commit()

    # 3) 앱의 get_db를 테스트 DB용으로 바꿔 끼우기
    def get_test_db():
        db = TestingSession()
        try:
            yield db
        # yield : FastAPI에서 의존성 주입을 할 때, yield를 쓰면 함수가 끝나기 전에 return처럼 값을 돌려주고, 
        # 함수가 끝나면 finally 블록이 실행됨. 즉, yield db로 DB 세션을 돌려주고, 테스트가 끝나면 finally에서 db.close()로 세션을 닫음
        finally:
            db.close()

    app.dependency_overrides[get_db] = get_test_db  # FastAPI에서 의존성 주입을 할 때, get_db 대신 get_test_db를 쓰게 바꿔 끼움
    yield TestClient(app)   # TestClient : FastAPI 테스트용 클라이언트. 여기서 테스트가 실행됨

    # 4) 뒷정리 - 바꿔 끼운 것을 되돌리고 DB 연결을 닫는다
    app.dependency_overrides.clear()
    engine.dispose()

