"""상담 케이스 만들기. 따로 접수하는 단계 없이, 학생과 한 첫 상담일지가 케이스를 연다."""

from datetime import datetime

from sqlalchemy.orm import Session

from ..core.clock import now_kst, school_year_of
from ..models import Case, SessionNote, Student


def next_case_no(db: Session, when: datetime) -> str:
    """고유번호. 예: 2026-001"""
    prefix = f"{school_year_of(when.date())}-"
    last = db.query(Case.case_no).filter(Case.case_no.like(prefix + "%")).order_by(Case.case_no.desc()).first()
    seq = int(last[0].split("-")[1]) + 1 if last and last[0] else 1
    return f"{prefix}{seq:03d}"


def start_case(db: Session, student: Student, opened_at: datetime | None = None) -> Case:
    """케이스를 연다. 케이스 없이 적어 둔 기록은 이 케이스에 붙인다.

    진행 중인 케이스가 있는지는 호출한 쪽에서 확인한다. 놓치더라도 DB 인덱스가 막는다.
    """
    opened = opened_at or now_kst()
    case = Case(
        student_id=student.id, opened_at=opened, status="open", risk_level="none", case_no=next_case_no(db, opened)
    )
    db.add(case)
    db.flush()
    db.query(SessionNote).filter(SessionNote.student_id == student.id, SessionNote.case_id.is_(None)).update(
        {"case_id": case.id}, synchronize_session=False
    )
    return case
