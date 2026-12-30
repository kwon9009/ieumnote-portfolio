from datetime import timedelta

from sqlalchemy.orm import sessionmaker

from app import demo_pack
from app.core.clock import now_kst
from app.models import AssessmentRun, Case, Counselor, RiskAlert, ScheduleItem, SessionNote, Student
from app.services.builtin_assessments import sync_builtin_assessments
from app.services.neis import types_for
from app.services.scoring import score


def test_pack_adds_without_wiping(client, db, login_as):
    sync_builtin_assessments(db)
    before = {
        name: db.query(model).count()
        for name, model in (("students", Student), ("cases", Case), ("notes", SessionNote), ("runs", AssessmentRun))
    }
    other = db.query(Counselor).filter(Counselor.email == "other@school.kr").one()
    made = demo_pack.add_pack(db, other, students=10, rng_seed=1)
    made_again = demo_pack.add_pack(db, other, students=10, rng_seed=2)
    db.commit()
    assert made["students"] == 10
    assert made_again["students"] == 10
    assert made["cases"] >= 1
    assert made["notes"] >= made["cases"] * 2
    assert made["runs"] >= made["cases"]
    assert made["alerts"] >= 1
    assert made_again["alerts"] >= 1
    assert db.query(Student).count() == before["students"] + 20
    assert db.query(Case).count() >= before["cases"] + 1
    seats = [(s.school_year, s.grade, s.class_no, s.number) for s in db.query(Student)]
    assert len(seats) == len(set(seats))
    numbers = [c.case_no for c in db.query(Case) if c.case_no]
    assert len(numbers) == len(set(numbers))
    mine = db.query(Student).filter(Student.counselor_id == other.id).all()
    assert len(mine) == 21
    assert all(not s.name.isascii() for s in mine)
    for note in db.query(SessionNote).join(Student).filter(Student.counselor_id == other.id):
        assert note.neis_type is None or note.neis_type in types_for(note.kind)
        assert note.student.name not in note.content
        assert note.content.endswith(".")
    for run in db.query(AssessmentRun).join(Student).filter(Student.counselor_id == other.id):
        again = score(run.assessment.definition, run.responses)
        assert run.total_score == again.total
        assert run.band_label == again.band_label
        assert run.crisis_flag == again.crisis
    alerts = db.query(RiskAlert).join(Student).filter(Student.counselor_id == other.id).all()
    assert alerts
    assert all(a.item_no == 9 and a.run.assessment_id == "phq_a" for a in alerts)
    assert any(a.acknowledged_at is None for a in alerts)
    assert db.query(ScheduleItem).filter(ScheduleItem.counselor_id == other.id).count() >= 6

    headers = login_as("other@school.kr")
    assert len(client.get("/api/students", headers=headers).json()) >= 20
    assert client.get("/api/dashboard", headers=headers).status_code == 200
    student_id = client.get("/api/students", headers=headers).json()[0]["id"]
    week = f"/api/schedule?from={(now_kst() - timedelta(days=7)).date()}&to={(now_kst() + timedelta(days=7)).date()}"
    for path in (f"/api/students/{student_id}", "/api/alerts/pending", week):
        assert client.get(path, headers=headers).status_code == 200, path


def test_pack_joins_the_classes_that_have_a_roster(client, db):
    from app import seed

    sync_builtin_assessments(db)
    me, other = (
        db.query(Counselor).filter(Counselor.email == email).one() for email in ("test@school.kr", "other@school.kr")
    )
    seed.add_demo_school(db, me, now_kst().date())
    classes = {
        (grade, class_no): size
        for grade, sizes in seed.DEMO_CLASS_SIZES.items()
        for class_no, size in enumerate(sizes, start=1)
    }
    before = {s.id for s in db.query(Student)}

    made = demo_pack.add_pack(db, other, students=30, rng_seed=3)
    db.commit()

    added = [s for s in db.query(Student) if s.id not in before]
    assert made["students"] == len(added) == 30
    assert all(s.counselor_id == other.id for s in added)
    assert all((s.grade, s.class_no) in classes and s.number > classes[(s.grade, s.class_no)] for s in added)
    seats = [(s.grade, s.class_no, s.number) for s in db.query(Student)]
    assert len(seats) == len(set(seats))
    assert {(grade, class_no) for grade, class_no, _ in seats} == set(classes)


def test_cli(db, monkeypatch, capsys):
    monkeypatch.setattr(demo_pack, "SessionLocal", sessionmaker(bind=db.get_bind()))
    assert demo_pack.main(["nobody@school.kr"]) == 2
    assert "없는 상담사" in capsys.readouterr().out
    assert demo_pack.main(["other@school.kr", "--students", "0"]) == 2
    assert demo_pack.main([" Other@school.kr ", "--students", "3", "--seed", "5"]) == 0
    assert "학생 3" in capsys.readouterr().out
    assert (
        db.query(Student)
        .filter(Student.counselor_id == db.query(Counselor).filter(Counselor.email == "other@school.kr").one().id)
        .count()
        == 4
    )
