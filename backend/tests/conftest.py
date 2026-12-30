"""테스트에 함께 쓰는 fixture."""

import os
import secrets
import tempfile
from pathlib import Path

# 앱을 import하기 전에 넣어야 config가 읽는다. 개발 PC의 .env보다 우선한다
os.environ["DATA_KEY"] = secrets.token_urlsafe(32)
# 개발용 DB와 백업 폴더를 건드리지 않게 한다. 테스트는 저마다 임시 DB를 쓴다
_GUARD_DB = Path(tempfile.mkdtemp(prefix="ieumnote-test-")) / "must-not-be-used.db"
os.environ["DATABASE_URL"] = f"sqlite:///{_GUARD_DB.as_posix()}"
os.environ["BACKUP_DIR"] = ""

from datetime import datetime

import pytest
from fastapi.testclient import TestClient
from sample_interview import ASSESSMENTS_DIR
from sqlalchemy.orm import sessionmaker

from app.core import login_guard, pin_guard, restore_mark
from app.core.clock import current_school_year
from app.core.security import hash_password
from app.database import Base, get_db, make_engine
from app.main import app
from app.models import Case, Counselor, SessionNote, Student
from app.services.builtin_assessments import sync_builtin_assessments

# Argon2는 느리게 만든 해시라 한 번만 계산한다
TEST_PASSWORD_HASH = hash_password("test-pass-1234")


@pytest.fixture(scope="session", autouse=True)
def nothing_used_the_app_db():
    """모든 테스트가 끝난 뒤, 앱의 기본 DB에 연결한 테스트가 없었는지 확인한다."""
    yield
    assert not _GUARD_DB.exists(), "테스트가 앱의 기본 DB를 열었습니다"


@pytest.fixture(autouse=True)
def fresh_login_guard():
    """로그인 실패 기록은 메모리에 있어서 테스트마다 비운다."""
    login_guard._failures.clear()
    login_guard._records.clear()
    yield
    login_guard._failures.clear()
    login_guard._records.clear()


@pytest.fixture(autouse=True)
def fresh_pin_guard():
    """PIN 실패 기록도 비운다. 테스트 DB마다 상담사 번호가 1부터라 다음 테스트로 이어질 수 있다."""
    pin_guard.reset()
    yield
    pin_guard.reset()


@pytest.fixture(autouse=True)
def fresh_restore_mark():
    """서버를 켤 때 읽어 둔 복구 표시도 비운다."""
    restore_mark.current = None
    yield
    restore_mark.current = None


def add_test_data(db):
    """상담사 2명과 학생 6명, 상담일지 3건.

    test@school.kr
        2-1-07 강하루  위기, 진행 중
        3-2-12 서도담  주의, 진행 중
        1-2-09 임시우  관찰, 모니터링
        3-3-21 류한결  케이스 2개(위기, 정상 모두 종결)
        2-3-11 정우주  케이스 없음
    other@school.kr
        1-1-02 문소율  위기, 진행 중
    """
    me = Counselor(email="test@school.kr", name="테스트상담사", password_hash=TEST_PASSWORD_HASH)
    other = Counselor(email="other@school.kr", name="다른상담사", password_hash=TEST_PASSWORD_HASH)
    db.add_all([me, other])
    db.flush()

    def student(seat, name, counselor):  # seat는 '2-1-07' 형식
        grade, class_no, number = (int(part) for part in seat.split("-"))
        s = Student(
            name=name,
            school_year=current_school_year(),
            grade=grade,
            class_no=class_no,
            number=number,
            counselor_id=counselor.id,
        )
        db.add(s)
        db.flush()
        return s

    def case(s, risk, status, opened, closed=None):
        c = Case(
            student_id=s.id,
            risk_level=risk,
            status=status,
            opened_at=datetime.fromisoformat(opened),
            closed_at=datetime.fromisoformat(closed) if closed else None,
        )
        db.add(c)
        db.flush()
        return c

    a07_case = case(student("2-1-07", "강하루", me), "crisis", "open", "2026-05-12")
    case(student("3-2-12", "서도담", me), "elevated", "open", "2026-06-10")
    case(student("1-2-09", "임시우", me), "watch", "monitoring", "2026-05-20")
    c21 = student("3-3-21", "류한결", me)
    case(c21, "crisis", "closed", "2026-01-10", "2026-02-20 15:00")
    case(c21, "none", "closed", "2026-03-05", "2026-07-18 15:00")  # 목록에는 최근 케이스가 나온다
    student("2-3-11", "정우주", me)
    case(student("1-1-02", "문소율", other), "crisis", "open", "2026-04-02")

    # 정렬을 확인하려고 날짜를 섞어 넣는다
    for held in ("2026-05-12 14:00", "2026-08-12 14:00", "2026-06-30 14:00"):
        db.add(
            SessionNote(
                case_id=a07_case.id,
                student_id=a07_case.student_id,
                counselor_id=me.id,
                held_at=datetime.fromisoformat(held),
                content=f"{held} 상담 기록",
            )
        )
    db.commit()


@pytest.fixture
def client(tmp_path):
    """임시 폴더의 테스트 DB를 쓰는 TestClient."""
    engine = make_engine(f"sqlite:///{tmp_path / 'test.db'}")
    TestingSession = sessionmaker(bind=engine, autoflush=False)
    Base.metadata.create_all(bind=engine)

    with TestingSession() as db:
        add_test_data(db)

    def get_test_db():
        db = TestingSession()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = get_test_db

    yield TestClient(app)

    app.dependency_overrides.clear()
    engine.dispose()


@pytest.fixture
def login_as(client):
    """로그인하고 Authorization 헤더를 돌려준다."""

    def _login_as(email):
        response = client.post("/api/auth/login", data={"username": email, "password": "test-pass-1234"})
        assert response.status_code == 200, response.text
        return {"Authorization": f"Bearer {response.json()['access_token']}"}

    return _login_as


@pytest.fixture
def db(client, tmp_path):
    """테스트 DB를 직접 읽는 세션. client가 DB를 먼저 만들어야 한다."""
    engine = make_engine(f"sqlite:///{tmp_path / 'test.db'}")
    session = sessionmaker(bind=engine)()
    yield session
    session.close()
    engine.dispose()


@pytest.fixture
def builtin_assessments(db):
    """기본 제공 검사를 넣는다."""
    sync_builtin_assessments(db)
    db.commit()


@pytest.fixture
def sample_assessments(db):
    """기본 제공 검사와 예시 면담 검사를 넣는다."""
    sync_builtin_assessments(db, ASSESSMENTS_DIR)
    db.commit()
