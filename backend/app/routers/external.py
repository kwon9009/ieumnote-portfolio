"""외부 검사 결과 주소 (F10, ⑨): 밖에서 실시한 검사(MMPI-A처럼 문항을 전산에 넣을 수 없는 검사, Wee센터 심층평가)의 결과만 기록한다. 자기 학생만.

목록은 학생별 검사 이력(GET /api/students/{id}/runs의 external_results)에 함께 실린다 — 상담사는 '이 학생이 받은 검사 전부'를 한 표로 본다.
검사지 · 문항 · 결과지 파일은 받지 않는다(결정 29 ④). 지우면 되살리지 못한다 — 접속기록에는 남는다.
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

EARLIEST_ADMINISTERED_ON = date(2000, 1, 1)  # 종이 실시일과 같은 하한 — 연도 오타를 잡는다


def result_out(result: ExternalResult, recorder_name: str | None) -> dict:
    """화면용 한 건. 점수는 {scale, value}로 — 예전 모양({scale, t})이 섞여 있어도 보이게."""
    scores = [{"scale": str(one.get("scale", "")), "value": str(one.get("value", one.get("t", "")))} for one in (result.scores or [])]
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
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail="실시일은 오늘 이후일 수 없습니다.")
    if administered_on < EARLIEST_ADMINISTERED_ON:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail="실시일의 연도를 확인해 주세요. (2000년 이후)")


def _apply(result: ExternalResult, body: ExternalResultIn) -> None:
    result.test_name = body.test_name.strip()
    result.administered_at = datetime.combine(body.administered_on, time.min)  # 날만 안다 — 00:00
    result.administered_by = (body.agency or "").strip() or None
    result.scores = [{"scale": one.scale.strip(), "value": one.value.strip()} for one in body.scores]
    result.summary = (body.summary or "").strip() or None


def get_my_result(
    result_id: int,
    counselor: Annotated[Counselor, Depends(get_current_counselor)],
    db: Annotated[Session, Depends(get_db)],
) -> ExternalResult:
    """'내 학생(또는 담당 없는 학생)의 외부 검사 결과'면 돌려준다. 없거나 남의 학생 것이면 똑같이 404."""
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


@router.post("/students/{student_id}/external-results", status_code=status.HTTP_201_CREATED, response_model=ExternalResultOut)
def create_external_result(
    body: ExternalResultIn,
    student: Annotated[Student, Depends(get_my_student)],
    counselor: Annotated[Counselor, Depends(get_current_counselor)],
    db: Annotated[Session, Depends(get_db)],
):
    """새로 적는다. 담당 없는 학생이면 적는 내가 담당이 된다 (결정 17)."""
    _check_date(body.administered_on)
    claim_student(db, student, counselor)
    result = ExternalResult(student_id=student.id, recorded_by=counselor.id)
    _apply(result, body)
    db.add(result)
    db.flush()  # 번호를 받아 기록에 적는다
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
    """고친다 — 칸 전부를 다시 받는다 (양식 하나가 통째로 온다)."""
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
    """지운다. 되살리기는 없다 — 화면이 한 번 묻고, 접속기록에 남는다."""
    db.add(AuditLog(counselor_id=counselor.id, action="delete_result", target_type="result", target_id=result.id))
    db.delete(result)
    db.commit()
