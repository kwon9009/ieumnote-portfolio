"""테스트 공용 준비물. pytest가 이 이름(conftest.py)의 파일을 알아서 먼저 읽는다.

테스트를 실행하기 전에 공용으로 준비해야 하는 것들을 모아 둔 곳.
예) 테스트용 DB를 만들고 데이터를 넣은 뒤, FastAPI 앱이 그 DB를 쓰게 바꿔 끼우는 작업
"""
import os
import secrets
import tempfile
from pathlib import Path

# 시험은 늘 무작위 칸 암호화 키로 — 앱을 불러오기(import) 전에 넣어야 config가 읽는다. .env의 값보다 앞선다(load_dotenv는 이미 있는 값을 덮지 않는다).
# 개발 PC의 진짜 키(.env)는 시험이 쓰지 않는다 (F5-1). Alembic 이행 시험의 하위 프로세스도 이 값을 물려받는다
os.environ["DATA_KEY"] = secrets.token_urlsafe(32)
# 테스트가 개발 DB · 백업 폴더를 건드리지 않게 (F5-2): 앱의 기본 DB 주소를 '쓰면 안 되는' 임시 파일로 바꿔 둔다(테스트는 저마다 임시 DB를 쓰고,
# 끝에 그 파일이 생기지 않았는지 본다). 백업 폴더 설정은 비운다 — .env에 USB 폴더를 적어 두어도 테스트 파일이 거기로 가지 않게
_GUARD_DB = Path(tempfile.mkdtemp(prefix="ieumnote-test-")) / "must-not-be-used.db"
os.environ["DATABASE_URL"] = f"sqlite:///{_GUARD_DB.as_posix()}"
os.environ["BACKUP_DIR"] = ""

from datetime import datetime                   # 케이스를 연 날짜(opened_at)를 만들 때 사용

import pytest
from fastapi.testclient import TestClient       # FastAPI 테스트용 클라이언트. 앱을 직접 호출하므로 서버를 띄우지 않아도 됨
from sqlalchemy.orm import sessionmaker         # DB 세션을 찍어 내는 틀을 만드는 도구

from app.core import login_guard                # 로그인 실패 · 접속기록 상한(메모리) — 시험마다 비운다
from app.core import pin_guard                  # PIN 실패 기록(메모리, F20-b · F20-c) — 시험마다 비운다
from app.core import restore_mark               # 복구 표시(메모리, F5-2c) — 시험마다 비운다
from app.core.clock import current_school_year  # 학생의 학년도 — 올해 학년도로 넣어야 전교생 찾기(올해만) 시험이 해를 넘겨도 산다
from app.core.security import hash_password     # 비밀번호를 해시로 바꾸는 함수
from app.database import Base, get_db, make_engine  # Base: 모든 테이블 모델의 뿌리 / get_db: 요청마다 DB 세션을 빌려주는 의존성 / make_engine: 외래 키 검사가 켜진 엔진
from app.main import app                        # FastAPI 앱 객체
from app.models import Case, Counselor, SessionNote, Student  # 테이블 모델 (DB의 표 하나 = 클래스 하나)

# 테스트 상담사 공통 비밀번호의 해시.
# Argon2는 일부러 느려서(1-1 ①), 테스트마다 다시 만들지 않고 이 파일을 읽을 때 한 번만 만든다
TEST_PASSWORD_HASH = hash_password("test-pass-1234")


@pytest.fixture(scope="session", autouse=True)
def nothing_used_the_app_db():
    """테스트가 모두 끝났을 때: 앱의 기본 DB(가짜 주소)가 생기지 않았다 — 어떤 테스트도 개발 DB로 가는 길(모듈 엔진)을 타지 않았다"""
    yield
    assert not _GUARD_DB.exists(), "테스트가 앱의 기본 DB 엔진을 썼습니다 — 개발 DB에 쓸 뻔했습니다"


@pytest.fixture(autouse=True)
def fresh_login_guard():
    """로그인 실패 기록 · 접속지별 실패 기록 상한은 프로세스 메모리에 남으므로 시험마다 비운다 (test_auth · test_audit_access)."""
    login_guard._failures.clear()
    login_guard._records.clear()
    yield
    login_guard._failures.clear()
    login_guard._records.clear()


@pytest.fixture(autouse=True)
def fresh_pin_guard():
    """PIN 실패 기록(메모리)을 시험마다 비운다 (F20-c) — 시험 DB마다 상담사 번호가 1부터라 'change:1'이 다음 시험으로 새지 않게."""
    pin_guard.reset()
    yield
    pin_guard.reset()


@pytest.fixture(autouse=True)
def fresh_restore_mark():
    """복구 표시(F5-2c)는 서버가 켜질 때(lifespan) 프로세스 메모리에 읽어 두므로 시험마다 비운다 — 앞 시험이 켠 서버의 값으로 뒤 시험의 요청을 거절하지 않게"""
    restore_mark.current = None
    yield
    restore_mark.current = None


def add_test_data(db):
    """테스트 데이터: 상담사 2명, 학생 6명, 상담일지 3건.

    test@school.kr (테스트상담사)
      2-1-07 강하루  위기 · 진행 중
      3-2-12 서도담  주의 · 진행 중
      1-2-09 임시우  관찰 · 모니터링
      3-3-21 류한결  케이스 2개 — 예전 '위기'(종결), 최근 '정상'(종결) → 목록엔 최근 것
      2-3-11 정우주  케이스 없음
    other@school.kr (다른상담사)
      1-1-02 문소율  위기 · 진행 중
    """
    me = Counselor(email="test@school.kr", name="테스트상담사", password_hash=TEST_PASSWORD_HASH)
    other = Counselor(email="other@school.kr", name="다른상담사", password_hash=TEST_PASSWORD_HASH)  # "남의 학생은 안 보인다"를 확인하려면 2명 필요
    db.add_all([me, other])
    db.flush()  # 상담사 id 발급 (학생의 counselor_id로 써야 하므로) — seed.py와 같은 이유

    def student(seat, name, counselor):  # 학생 한 명을 넣고 돌려주는 도우미 (seed.py와 같은 모양). seat = '2-1-07' (학년-반-번호), 학년도는 올해
        grade, class_no, number = (int(part) for part in seat.split("-"))
        s = Student(name=name, school_year=current_school_year(), grade=grade, class_no=class_no, number=number, counselor_id=counselor.id)
        db.add(s)
        db.flush()  # 학생 id 발급 (케이스의 student_id로 써야 하므로)
        return s

    def case(s, risk, status, opened, closed=None):  # 케이스 하나를 넣고 돌려주는 도우미. 종결한 케이스는 종결 시각도
        c = Case(student_id=s.id, risk_level=risk, status=status, opened_at=datetime.fromisoformat(opened),
                 closed_at=datetime.fromisoformat(closed) if closed else None)
        db.add(c)
        db.flush()  # 케이스 id 발급 (상담일지의 case_id로 써야 하므로)
        return c

    a07_case = case(student("2-1-07", "강하루", me), "crisis", "open", "2026-05-12")
    case(student("3-2-12", "서도담", me), "elevated", "open", "2026-06-10")
    case(student("1-2-09", "임시우", me), "watch", "monitoring", "2026-05-20")
    c21 = student("3-3-21", "류한결", me)
    case(c21, "crisis", "closed", "2026-01-10", "2026-02-20 15:00")  # 예전 케이스
    case(c21, "none", "closed", "2026-03-05", "2026-07-18 15:00")    # 최근 케이스 → 목록엔 이것이 나와야 함
    student("2-3-11", "정우주", me)                    # 케이스 없는 학생
    case(student("1-1-02", "문소율", other), "crisis", "open", "2026-04-02")

    # 2-1-07 케이스의 상담일지 3건 — 최신순 정렬을 확인하려고 일부러 날짜를 섞어서 넣는다
    for held in ("2026-05-12 14:00", "2026-08-12 14:00", "2026-06-30 14:00"):
        db.add(SessionNote(case_id=a07_case.id, student_id=a07_case.student_id, counselor_id=me.id,
                           held_at=datetime.fromisoformat(held), content=f"{held} 상담 기록"))
    db.commit()


@pytest.fixture
def client(tmp_path):   # tmp_path : pytest가 테스트마다 새로 만들어 주는 빈 임시 폴더 (오래된 건 pytest가 알아서 정리)
    """테스트마다 새 임시 폴더에 테스트 DB를 만들고, 앱이 그 DB를 쓰게 바꿔 끼운 TestClient."""
    # 1) 테스트 전용 DB - 개발용 ieumnote.db는 건드리지 않음
    # SQLite는 기본적으로 연결을 만든 스레드에서만 쓰게 되어 있어서,
    # FastAPI처럼 여러 스레드가 쓰는 환경에서는 check_same_thread=False를 넣어야 함
    engine = make_engine(f"sqlite:///{tmp_path / 'test.db'}")  # 운영과 같은 엔진 설정 (외래 키 검사 켜짐, check_same_thread=False)
    TestingSession = sessionmaker(bind=engine, autoflush=False)  # 이 engine(테스트 DB)에 연결된 세션을 찍어 내는 틀 — 운영(database.SessionLocal)과 같은 설정
    Base.metadata.create_all(bind=engine)       # 테이블 만들기. ieumnote.db가 아니라 tmp_path/test.db에 새로 만듦

    # 2) 테스트 데이터 넣기 (상담사 2명, 학생 6명 — 위의 add_test_data 참고)
    with TestingSession() as db:
        add_test_data(db)

    # 3) 앱의 get_db를 테스트 DB용으로 바꿔 끼우기
    # yield db : 요청 하나를 처리하는 동안 세션을 빌려주고, 응답이 끝나면 finally에서 닫는다 (요청마다 한 번씩)
    def get_test_db():
        db = TestingSession()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = get_test_db  # 앱이 get_db를 찾을 때 get_test_db를 대신 쓰게 바꿔 끼움

    # TestClient를 테스트 함수에 넘겨주고, 테스트 함수가 끝날 때까지 여기서 기다린다 → 끝나면 아래 뒷정리 실행
    yield TestClient(app)

    # 4) 뒷정리 - 바꿔 끼운 것을 되돌리고 DB 연결을 닫는다
    app.dependency_overrides.clear()
    engine.dispose()  # 테스트 DB 파일을 붙잡고 있는 연결을 모두 닫음

@pytest.fixture
def login_as(client):
    """이메일 -> 로그인 후 Authorization 헤더를 만들어 돌려준다. 테스트에서 login_as("test@school.kr")처럼 쓰면 된다."""
    def _login_as(email):
        response = client.post("/api/auth/login", data={"username": email, "password": "test-pass-1234"})
        assert response.status_code == 200, response.text   # 로그인이 실패하면 서버가 보낸 이유를 같이 보여 준다.
        return {"Authorization": f"Bearer {response.json()['access_token']}"}
    return _login_as

@pytest.fixture
def db(client, tmp_path):
    """테스트 DB를 직접 들여다볼 때 쓰는 세션. client가 만든 바로 그 파일(tmp_path/test.db)에 연결한다.
    client를 먼저 받는 이유: client가 DB 파일과 테스트 데이터를 만든 다음이어야 하므로."""
    engine = make_engine(f"sqlite:///{tmp_path / 'test.db'}")       # 테스트 DB 파일에 연결 (외래 키 검사 켜짐)
    session = sessionmaker(bind=engine)()                           # 세션을 찍어 내고
    yield session                                                   # 테스트 함수에 넘겨 준 뒤, 테스트가 끝나면 아래 finally에서 닫는다
    session.close()                                                 # 테스트가 끝나면 세션을 닫는다
    engine.dispose()                                                # 테스트 DB 파일을 붙잡고 있는 연결을 모두 닫는다
    