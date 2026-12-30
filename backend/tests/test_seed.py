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
    """DB를 지우는 코드까지 가지 못하게 막는다."""

    def refuse():
        raise AssertionError("DB를 열기 전에 거절해야 한다")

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
    monkeypatch.setattr(seed, "APP_ENV", "demo")
    monkeypatch.setattr(seed, "DEMO_PASSWORD", "something-else")
    with pytest.raises(SystemExit, match="APP_ENV=dev"):
        seed.run(600)


def test_bulk_school_fills_empty_seats_and_keeps_the_demo_home(client, login_as, db):
    sync_builtin_assessments(db)
    me, other = (db.query(Counselor).filter_by(email=email).one() for email in ("test@school.kr", "other@school.kr"))
    today = now_kst().date()

    made = seed.add_bulk_school(db, me, other, 600, today)
    db.commit()
    home = client.get("/api/dashboard", headers=login_as("test@school.kr")).json()

    assert made["owner"] + made["other"] + made["none"] == 600
    assert db.query(Student).count() == 6 + 600
    assert len(home["students"]) == 5 + made["owner"]
    assert home["banner"] is None
    assert home["counts"]["unacked_alerts"] == made["check_alerts"] == 8
    assert {alert.source for alert in db.query(RiskAlert).filter(RiskAlert.acknowledged_at.is_(None))} == {
        "crisis_item_skipped"
    }
    assert max(run.started_at.date() for run in db.query(AssessmentRun)) <= today - timedelta(days=3)
    assert min(item.starts_at.date() for item in db.query(ScheduleItem)) >= today + timedelta(days=2)


@pytest.mark.parametrize("clock", ["00:05", "09:11", "09:12", "18:00"])
def test_nothing_in_the_sample_happened_in_the_future(tmp_path, monkeypatch, clock):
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
    """상담사 둘이 있는 DB에 가상 학생 40명을 넣는다."""
    engine = make_engine(f"sqlite:///{path}")
    Base.metadata.create_all(bind=engine)
    with sessionmaker(bind=engine)() as db:
        sync_builtin_assessments(db)
        owner, other = (
            Counselor(email="a@school.kr", name="가", password_hash="-"),
            Counselor(email="b@school.kr", name="나", password_hash="-"),
        )
        db.add_all([owner, other])
        db.flush()
        seed.add_bulk_school(db, owner, other, 40, date(2026, 10, 28))
        db.commit()
        rows = [
            (s.display_code, s.name, s.counselor_id, s.concern_group, s.consent_at)
            for s in db.query(Student).order_by(Student.id)
        ]
    engine.dispose()
    return rows


def test_bulk_school_is_the_same_for_the_same_count(tmp_path):
    assert bulk_rows(tmp_path / "one.db") == bulk_rows(tmp_path / "two.db")


def test_demo_school_fills_the_class_lists_and_keeps_the_home_as_it_was(client, login_as, db):
    sync_builtin_assessments(db)
    db.commit()
    me = db.query(Counselor).filter_by(email="test@school.kr").one()
    today = now_kst().date()
    before = client.get("/api/dashboard", headers=login_as("test@school.kr")).json()
    mine_before = db.query(Student).filter(Student.counselor_id == me.id).count()
    last_item = max((item.id for item in db.query(ScheduleItem)), default=0)

    made = seed.add_demo_school(db, me, today)
    db.commit()
    home = client.get("/api/dashboard", headers=login_as("test@school.kr")).json()

    seats = sum(sum(sizes) for sizes in seed.DEMO_CLASS_SIZES.values())
    assert made["seats"] == seats == db.query(Student).count()
    assert made["cases"] == 4
    assert db.query(Student).filter(Student.counselor_id == me.id).count() == mine_before + made["joined"]
    runs = db.query(AssessmentRun).filter(AssessmentRun.mode == "class").all()
    assert len(runs) == made["joined"]
    assert all(run.session_id is not None and run.finished_at.date() < today for run in runs)
    assert (home["banner"], home["counts"]["unacked_alerts"]) == (before["banner"], before["counts"]["unacked_alerts"])
    assert len(home["students"]) == len(before["students"]) + made["joined"]
    assert min(
        item.starts_at.date() for item in db.query(ScheduleItem).filter(ScheduleItem.id > last_item)
    ) >= today + timedelta(days=3)
    theirs = client.get("/api/students/roster", headers=login_as("other@school.kr")).json()
    assert len(theirs) == seats - mine_before - made["joined"]
    assert all(row["is_mine"] or row["counselor_name"] is None for row in theirs)
