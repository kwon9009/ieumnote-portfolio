"""seed 안전장치 (P5-1): 설치형(prod) DB는 비우지 않고, demo · prod에선 기본 데모 비밀번호를 거부한다 — 표를 건드리기 전에 멈춘다.
측정용 가상 학생 --bulk (F4-1): 개발 PC에서만, 빈 자리에만, 같은 수면 같은 데이터, 홈의 띠 · 오늘은 데모 그대로."""
from datetime import date, datetime, timedelta

import pytest
from sqlalchemy.orm import sessionmaker

from app import seed
from app.core.clock import now_kst
from app.database import Base, make_engine
from app.models import AssessmentRun, Counselor, RiskAlert, ScheduleItem, SessionNote, Student
from app.services.builtin_assessments import sync_builtin_assessments


@pytest.fixture(autouse=True)
def never_touch_the_db(monkeypatch):
    """안전장치가 안 걸리면 개발 DB를 지우게 되므로, 세션 공장 자체를 막아 둔다."""
    def refuse():
        raise AssertionError("seed가 DB를 건드렸다 — 안전장치가 먼저 멈춰야 한다")
    monkeypatch.setattr(seed, "SessionLocal", refuse)


def test_seed_refuses_a_production_db(monkeypatch):
    monkeypatch.setattr(seed, "APP_ENV", "prod")
    monkeypatch.setattr(seed, "DEMO_PASSWORD", "something-else")
    monkeypatch.delenv("SEED_FORCE", raising=False)
    with pytest.raises(SystemExit, match="prod"):
        seed.run()


@pytest.mark.parametrize("password", ["maum1234!", ""])
def test_seed_refuses_the_default_password_outside_dev(monkeypatch, password):
    monkeypatch.setattr(seed, "APP_ENV", "demo")
    monkeypatch.setattr(seed, "DEMO_PASSWORD", password)
    with pytest.raises(SystemExit, match="DEMO_PASSWORD"):
        seed.run()


@pytest.mark.parametrize("bulk", [-1, seed.BULK_MAX + 1])
def test_seed_bulk_refuses_a_count_out_of_range(monkeypatch, bulk):
    monkeypatch.setattr(seed, "APP_ENV", "dev")
    with pytest.raises(SystemExit, match="--bulk"):
        seed.run(bulk)


def test_seed_bulk_runs_only_on_a_dev_pc(monkeypatch):
    """측정용 가상 학생은 개발 PC에서만 — 시연 서버(demo)에 섞이면 시연 화면이 달라진다."""
    monkeypatch.setattr(seed, "APP_ENV", "demo")
    monkeypatch.setattr(seed, "DEMO_PASSWORD", "something-else")
    with pytest.raises(SystemExit, match="APP_ENV=dev"):
        seed.run(600)


def test_bulk_school_fills_empty_seats_and_keeps_the_demo_home(client, login_as, db):
    """600명: 있는 학생 자리는 건너뛰고 빈 자리에만. 위기 알림은 모두 확인함이라 홈 띠는 그대로이고 미확인은 '확인 권장' 8건뿐,
    검사는 사흘 전보다 앞 · 일정은 모레부터. 홈 표는 담당 학생 전부(시험 데이터 5 + 담당 몫)."""
    sync_builtin_assessments(db)  # 채점에 검사 정의가 필요하다 — conftest DB에는 검사가 없다
    me, other = (db.query(Counselor).filter_by(email=email).one() for email in ("test@school.kr", "other@school.kr"))
    today = now_kst().date()

    made = seed.add_bulk_school(db, me, other, 600, today)
    db.commit()
    home = client.get("/api/dashboard", headers=login_as("test@school.kr")).json()

    assert made["owner"] + made["other"] + made["none"] == 600 and db.query(Student).count() == 6 + 600
    assert len(home["students"]) == 5 + made["owner"] and home["banner"] is None
    assert home["counts"]["unacked_alerts"] == made["check_alerts"] == 8
    assert {alert.source for alert in db.query(RiskAlert).filter(RiskAlert.acknowledged_at.is_(None))} == {"crisis_item_skipped"}
    assert max(run.started_at.date() for run in db.query(AssessmentRun)) <= today - timedelta(days=3)
    assert min(item.starts_at.date() for item in db.query(ScheduleItem)) >= today + timedelta(days=2)


@pytest.mark.parametrize("clock", ["00:05", "09:11", "09:12", "18:00"])
def test_nothing_in_the_sample_happened_in_the_future(tmp_path, monkeypatch, clock):
    """체험판은 서버가 켜지는 때마다 자료를 채운다(vercel_app.py). 새벽에 채워도 아직 오지 않은 시각의 검사와 알림이 없고, 홈의 위기 띠에 뜰 알림은 늘 하나 있다"""
    moment = datetime.fromisoformat(f"2026-12-30 {clock}")
    engine = make_engine(f"sqlite:///{tmp_path / 'seed.db'}")
    Base.metadata.create_all(bind=engine)
    monkeypatch.setattr(seed, "SessionLocal", sessionmaker(bind=engine))
    monkeypatch.setattr(seed, "APP_ENV", "demo")
    monkeypatch.setattr(seed, "DEMO_PASSWORD", "something-else")
    monkeypatch.setattr(seed, "now_kst", lambda: moment)
    seed.run()
    with sessionmaker(bind=engine)() as db:
        assert max(run.finished_at for run in db.query(AssessmentRun)) <= moment
        assert max(alert.created_at for alert in db.query(RiskAlert)) <= moment
        assert max(note.held_at for note in db.query(SessionNote)) <= moment
        assert db.query(RiskAlert).filter(RiskAlert.acknowledged_at.is_(None)).count() == 1
    engine.dispose()


def bulk_rows(path) -> list[tuple]:
    """빈 DB(상담사 둘)에 가상 학생 40명을 넣고 학생 줄을 돌려준다."""
    engine = make_engine(f"sqlite:///{path}")
    Base.metadata.create_all(bind=engine)
    with sessionmaker(bind=engine)() as db:
        sync_builtin_assessments(db)
        owner, other = Counselor(email="a@school.kr", name="가", password_hash="-"), Counselor(email="b@school.kr", name="나", password_hash="-")
        db.add_all([owner, other])
        db.flush()
        seed.add_bulk_school(db, owner, other, 40, date(2026, 10, 28))
        db.commit()
        rows = [(s.display_code, s.name, s.counselor_id, s.concern_group, s.consent_at) for s in db.query(Student).order_by(Student.id)]
    engine.dispose()
    return rows


def test_bulk_school_is_the_same_for_the_same_count(tmp_path):
    """같은 수면 같은 데이터 — 화면을 손질하기 전과 뒤를 같은 학교로 잴 수 있게."""
    assert bulk_rows(tmp_path / "one.db") == bulk_rows(tmp_path / "two.db")


def test_demo_school_fills_the_class_lists_and_keeps_the_home_as_it_was(client, login_as, db):
    """시연 학교 (F25-j): 반 명단은 빈 자리에만 넣고, 학급 실시에 참여한 학생은 그 상담사의 담당이 된다.
    위기 알림은 확인함이고 새 일정은 사흘 뒤부터라 홈의 위기 띠와 미확인 수는 그대로다. 다른 계정의 명단에는 그 학생들이 없다."""
    sync_builtin_assessments(db)
    db.commit()  # 아래의 홈 요청이 접속기록을 쓴다. 열어 둔 쓰기가 있으면 잠긴다
    me = db.query(Counselor).filter_by(email="test@school.kr").one()
    today = now_kst().date()
    before = client.get("/api/dashboard", headers=login_as("test@school.kr")).json()
    mine_before = db.query(Student).filter(Student.counselor_id == me.id).count()
    last_item = max((item.id for item in db.query(ScheduleItem)), default=0)

    made = seed.add_demo_school(db, me, today)
    db.commit()
    home = client.get("/api/dashboard", headers=login_as("test@school.kr")).json()

    seats = sum(sum(sizes) for sizes in seed.DEMO_CLASS_SIZES.values())
    assert made["seats"] == seats == db.query(Student).count() and made["cases"] == 4  # 있던 학생 여섯은 모두 그 반 안의 자리다
    assert db.query(Student).filter(Student.counselor_id == me.id).count() == mine_before + made["joined"]
    runs = db.query(AssessmentRun).filter(AssessmentRun.mode == "class").all()
    assert len(runs) == made["joined"] and all(run.session_id is not None and run.finished_at.date() < today for run in runs)
    assert (home["banner"], home["counts"]["unacked_alerts"]) == (before["banner"], before["counts"]["unacked_alerts"])
    assert len(home["students"]) == len(before["students"]) + made["joined"]
    assert min(item.starts_at.date() for item in db.query(ScheduleItem).filter(ScheduleItem.id > last_item)) >= today + timedelta(days=3)
    theirs = client.get("/api/students/roster", headers=login_as("other@school.kr")).json()
    assert len(theirs) == seats - mine_before - made["joined"] and all(row["is_mine"] or row["counselor_name"] is None for row in theirs)
