"""외부 검사 결과 API.

MMPI-A처럼 프로그램에 문항을 넣을 수 없는 검사나 외부 기관에서 받은 검사의 결과만 기록한다.
"""

from datetime import date, datetime, time
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from ..core.clock import now_kst
from ..database import get_db
from ..deps import claim_student, get_current_counselor, get_my_student, mine_or_unassigned
from ..models import AuditLog, Counselor, ExternalResult, Student
from ..schemas.external import ExternalResultIn, ExternalResultOut

router = APIRouter()

EARLIEST_ADMINISTERED_ON = date(2000, 1, 1)


def result_out(result: ExternalResult, recorder_name: str | None) -> dict:
    """화면에 보낼 결과. 예전에 저장한 {scale, t} 모양도 {scale, value}로 맞춘다."""
    scores = [
        {"scale": str(one.get("scale", "")), "value": str(one.get("value", one.get("t", "")))}
        for one in (result.scores or [])
    ]
    return {
        "id": result.id,
        "student_id": result.student_id,
        "test_name": result.test_name,
        "administered_on": result.administered_at.date(),
        "agency": result.administered_by,
        "scores": scores,
        "summary": result.summary,
        "recorded_by_name": recorder_name,
        "created_at": result.created_at,
    }


def _check_date(administered_on: date) -> None:
    today = now_kst().date()
    if administered_on > today:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail="실시일은 오늘 이후일 수 없습니다."
        )
    if administered_on < EARLIEST_ADMINISTERED_ON:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail="실시일의 연도를 확인해 주세요. (2000년 이후)"
        )


def _apply(result: ExternalResult, body: ExternalResultIn) -> None:
    result.test_name = body.test_name.strip()
    result.administered_at = datetime.combine(body.administered_on, time.min)
    result.administered_by = (body.agency or "").strip() or None
    result.scores = [{"scale": one.scale.strip(), "value": one.value.strip()} for one in body.scores]
    result.summary = (body.summary or "").strip() or None


def get_my_result(
    result_id: int,
    counselor: Annotated[Counselor, Depends(get_current_counselor)],
    db: Annotated[Session, Depends(get_db)],
) -> ExternalResult:
    """내 학생이나 담당이 없는 학생의 외부 검사 결과면 돌려준다."""
    result = (
        db.query(ExternalResult)
        .join(Student, Student.id == ExternalResult.student_id)
        .filter(ExternalResult.id == result_id)
        .filter(mine_or_unassigned(counselor))
        .first()
    )
    if result is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="외부 검사 결과를 찾을 수 없습니다.")
    return result


@router.post(
    "/students/{student_id}/external-results", status_code=status.HTTP_201_CREATED, response_model=ExternalResultOut
)
def create_external_result(
    body: ExternalResultIn,
    student: Annotated[Student, Depends(get_my_student)],
    counselor: Annotated[Counselor, Depends(get_current_counselor)],
    db: Annotated[Session, Depends(get_db)],
):
    """외부 검사 결과를 기록한다."""
    _check_date(body.administered_on)
    claim_student(db, student, counselor)
    result = ExternalResult(student_id=student.id, recorded_by=counselor.id)
    _apply(result, body)
    db.add(result)
    db.flush()
    db.add(AuditLog(counselor_id=counselor.id, action="create_result", target_type="result", target_id=result.id))
    db.commit()
    db.refresh(result)
    return result_out(result, counselor.name)


@router.patch("/external-results/{result_id}", response_model=ExternalResultOut)
def update_external_result(
    body: ExternalResultIn,
    result: Annotated[ExternalResult, Depends(get_my_result)],
    counselor: Annotated[Counselor, Depends(get_current_counselor)],
    db: Annotated[Session, Depends(get_db)],
):
    """외부 검사 결과를 고친다. 모든 칸을 다시 받는다."""
    _check_date(body.administered_on)
    _apply(result, body)
    db.add(AuditLog(counselor_id=counselor.id, action="update_result", target_type="result", target_id=result.id))
    db.commit()
    db.refresh(result)
    recorder = db.get(Counselor, result.recorded_by)
    return result_out(result, recorder.name if recorder else None)


@router.delete("/external-results/{result_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_external_result(
    result: Annotated[ExternalResult, Depends(get_my_result)],
    counselor: Annotated[Counselor, Depends(get_current_counselor)],
    db: Annotated[Session, Depends(get_db)],
):
    """외부 검사 결과를 지운다."""
    db.add(AuditLog(counselor_id=counselor.id, action="delete_result", target_type="result", target_id=result.id))
    db.delete(result)
    db.commit()
