"""홈과 학생 목록, 알림 창의 SQL 수가 학생 수에 따라 늘지 않는지 확인한다(N+1).

접속기록을 커밋한 뒤에 응답을 만들면 만료된 객체를 한 줄씩 다시 읽게 된다.
"""

from datetime import timedelta

import pytest
from sqlalchemy import event
from sqlalchemy.engine import Engine

from app.core.clock import current_school_year, now_kst
from app.models import AssessmentRun, Case, Counselor, Memo, RiskAlert, ScheduleItem, SessionNote, Student
from app.services.builtin_assessments import sync_builtin_assessments


def count_queries(client, path: str, headers: dict) -> int:
    """요청 하나가 실행한 SQL의 수."""
    statements = []

    def on_execute(conn, cursor, statement, parameters, context, executemany):
        statements.append(statement)

    event.listen(Engine, "before_cursor_execute", on_execute)
    try:
        assert client.get(path, headers=headers).status_code == 200
    finally:
        event.remove(Engine, "before_cursor_execute", on_execute)
    return len(statements)


def add_students(db, count: int, first: int) -> None:
    """케이스, 일지, 일정, 검사, 알림이 있는 학생을 count명 넣는다(3학년 9반 first번부터)."""
    me = db.query(Counselor).filter_by(email="test@school.kr").one()
    now = now_kst().replace(microsecond=0)
    for number in range(first, first + count):
        student = Student(
            name=f"측정{number}",
            school_year=current_school_year(),
            grade=3,
            class_no=9,
            number=number,
            counselor_id=me.id,
        )
        db.add(student)
        db.flush()
        case = Case(student_id=student.id, risk_level="watch", status="open", opened_at=now - timedelta(days=30))
        run = AssessmentRun(
            student_id=student.id,
            assessment_id="phq_a",
            mode="onscreen",
            started_at=now - timedelta(days=3),
            responses=[{"no": 9, "skipped": True}],
        )
        db.add_all([case, run])
        db.flush()
        db.add_all(
            [
                SessionNote(case_id=case.id, counselor_id=me.id, held_at=now - timedelta(days=7), content="기록"),
                ScheduleItem(
                    counselor_id=me.id,
                    student_id=student.id,
                    kind="student",
                    relation="student",
                    starts_at=now + timedelta(days=3),
                    status="planned",
                ),
                RiskAlert(
                    student_id=student.id,
                    run_id=run.id,
                    item_no=9,
                    source="crisis_item_skipped",
                    detail="무응답",
                    created_at=now - timedelta(days=3),
                ),
                Memo(counselor_id=me.id, content=f"메모 {number}"),
            ]
        )
    db.commit()


@pytest.mark.parametrize("path", ["/api/dashboard", "/api/students", "/api/alerts"])
def test_query_count_does_not_grow_with_students(client, login_as, db, path):
    sync_builtin_assessments(db)
    add_students(db, 1, first=1)
    me = login_as("test@school.kr")
    before = count_queries(client, path, me)
    add_students(db, 5, first=2)

    assert count_queries(client, path, me) == before


@pytest.mark.parametrize("path", ["/api/dashboard", "/api/students"])
def test_query_count_does_not_grow_with_roster_students(client, login_as, db, path):
    def add_free(count: int, first: int) -> None:
        for number in range(first, first + count):
            db.add(
                Student(
                    name=f"담당없음{number}",
                    school_year=current_school_year(),
                    grade=3,
                    class_no=8,
                    number=number,
                    counselor_id=None,
                    concern_group="general",
                )
            )
        db.commit()

    add_free(1, first=1)
    me = login_as("test@school.kr")
    before = count_queries(client, path, me)
    add_free(5, first=2)

    assert count_queries(client, path, me) == before
