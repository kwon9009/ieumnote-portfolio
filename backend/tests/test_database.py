import pytest
from sqlalchemy.exc import IntegrityError

from sqlalchemy import delete

from app.core.clock import now_kst
from app.models import AssessmentRun, Student
from app.services.builtin_assessments import sync_builtin_assessments


def test_a_row_pointing_at_a_missing_parent_is_refused(db):
    sync_builtin_assessments(db)
    db.commit()
    db.add(AssessmentRun(student_id=9999, assessment_id="phq_a", mode="onscreen", started_at=now_kst()))

    with pytest.raises(IntegrityError):
        db.commit()
    db.rollback()


def test_a_parent_with_children_cannot_be_deleted(db):
    with pytest.raises(IntegrityError, match="FOREIGN KEY"):
        db.execute(delete(Student).where(Student.name == "강하루"))
    db.rollback()
