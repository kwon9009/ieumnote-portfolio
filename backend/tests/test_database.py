"""DB 연결 설정 시험 (P5 점검 1): SQLite 외래 키 검사가 켜져 있다."""
import pytest
from sqlalchemy.exc import IntegrityError

from sqlalchemy import delete

from app.core.clock import now_kst
from app.models import AssessmentRun, Student
from app.services.builtin_assessments import sync_builtin_assessments


def test_a_row_pointing_at_a_missing_parent_is_refused(db):
    """없는 학생(9999)을 가리키는 검사 실시는 들어가지 않는다 — SQLite 기본값(검사 안 함)이면 조용히 들어갔다."""
    sync_builtin_assessments(db)
    db.commit()
    db.add(AssessmentRun(student_id=9999, assessment_id="phq_a", mode="onscreen", started_at=now_kst()))

    with pytest.raises(IntegrityError):
        db.commit()
    db.rollback()


def test_a_parent_with_children_cannot_be_deleted(db):
    """케이스가 있는 학생을 지우면 DB가 막는다 — 코드가 실수해도 자식(케이스 · 일지)이 고아가 되지 않는다."""
    with pytest.raises(IntegrityError, match="FOREIGN KEY"):  # DELETE 문으로 — ORM의 db.delete()는 자식의 student_id를 NULL로 바꾸려다 NOT NULL에 먼저 걸려 외래 키 검사와 무관하게 실패한다
        db.execute(delete(Student).where(Student.display_code == "중2-A-07"))  # conftest: 케이스와 일지가 있는 학생
    db.rollback()
