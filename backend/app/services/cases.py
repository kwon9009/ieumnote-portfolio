"""상담 시작 (결정 65, 다른 상담 도구와 같다): 접수 단계 없이 학생과 한 첫 상담일지가 상담(케이스)을 연다. 고유번호는 학년도-순번."""
from datetime import datetime

from sqlalchemy.orm import Session

from ..core.clock import now_kst, school_year_of
from ..models import Case, SessionNote, Student


def next_case_no(db: Session, when: datetime) -> str:
    """고유번호 '2026-001' — 상담을 시작한 날의 학년도와 그 학년도의 순번. 마지막 번호 다음"""
    prefix = f"{school_year_of(when.date())}-"
    last = db.query(Case.case_no).filter(Case.case_no.like(prefix + "%")).order_by(Case.case_no.desc()).first()
    seq = int(last[0].split("-")[1]) + 1 if last and last[0] else 1
    return f"{prefix}{seq:03d}"


def start_case(db: Session, student: Student, opened_at: datetime | None = None) -> Case:
    """새 상담(케이스)을 연다 — 진행 중, 위험도 일반, 고유번호 자동. 케이스 없이 적어 둔 기록(접수 전 기록)은 이 상담에 붙는다.
    진행 중 상담이 있는지는 부르는 쪽이 먼저 본다(DB의 '학생당 진행 중 하나' 인덱스가 마지막 안전장치). commit은 부르는 쪽이."""
    opened = opened_at or now_kst()
    case = Case(student_id=student.id, opened_at=opened, status="open", risk_level="none", case_no=next_case_no(db, opened))
    db.add(case)
    db.flush()  # 번호 발급 — 기록과 일지에 적으려고
    db.query(SessionNote).filter(SessionNote.student_id == student.id, SessionNote.case_id.is_(None)).update({"case_id": case.id}, synchronize_session=False)
    return case
