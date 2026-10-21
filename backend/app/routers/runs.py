"""검사 실시 주소 — 시작하기, 학생 화면용 문항. 자기 학생의 검사만 다룬다.
제출 · 채점(2-4 ②)과 상담사용 결과(2-4 ③)는 다음 조각에서 더한다."""
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import or_
from sqlalchemy.orm import Session

from ..core.clock import now_kst
from ..database import get_db
from ..deps import get_current_counselor, get_my_run  # get_my_run: 주소의 run_id로 '내 학생의 검사 실시'를 찾아 준다 (아니면 404)
from ..models import Assessment, AssessmentRun, Counselor, Student
from ..schemas.run import RunCreate, RunForm, RunOut

router = APIRouter()


def find_usable_assessment(db: Session, counselor: Counselor, assessment_id: str) -> Assessment | None:
    """이 상담사가 지금 쓸 수 있는 검사: 사용 중(active)이고, 기본 제공이거나 자기가 등록한 것. 아니면 None."""
    return (
        db.query(Assessment)
        .filter(Assessment.id == assessment_id)
        .filter(Assessment.status == "active")  # 사용 중지(retired) · 작성 중(draft)인 검사는 시작할 수 없다
        .filter(or_(Assessment.owner_id.is_(None), Assessment.owner_id == counselor.id))  # 남이 등록한 검사는 쓸 수 없다
        .first()
    )


@router.post("/runs", status_code=status.HTTP_201_CREATED, response_model=RunOut)
def start_run(
    run_in: RunCreate,
    counselor: Annotated[Counselor, Depends(get_current_counselor)],
    db: Annotated[Session, Depends(get_db)],
):
    """내 학생에게 검사를 하나 시작한다. 응답 · 점수는 비어 있고, 제출하면 채워진다 (2-4 ②)."""
    student = (
        db.query(Student)
        .filter(Student.id == run_in.student_id)
        .filter(Student.counselor_id == counselor.id)  # 권한 필터는 DB에서 - 내 학생일 때만 찾아진다
        .first()
    )
    if student is None:  # 없는 학생이든 남의 학생이든 똑같이 404
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="학생을 찾을 수 없습니다.")
    assessment = find_usable_assessment(db, counselor, run_in.assessment_id)
    if assessment is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="사용할 수 있는 검사가 아닙니다.")

    run = AssessmentRun(
        student_id=student.id,
        assessment_id=assessment.id,
        mode=run_in.mode,
        started_at=now_kst(),  # 시작 시각은 서버가 정한다 (한국 시간)
    )
    db.add(run)
    db.commit()
    db.refresh(run)  # DB가 채운 값(id 등)을 다시 읽어 온다
    return run


@router.get("/runs/{run_id}/form", response_model=RunForm)
def read_run_form(run: Annotated[AssessmentRun, Depends(get_my_run)]):
    """학생 화면용 문항. 정의를 통째로 넘기지 않고, 안내문 · 보기 · 문항 글만 골라 새로 만든다.

    검사 이름 · 점수 구간 · 위기 규칙 · 위기 문항 표시 · 상담사 안내는 학생 화면에 갈 이유가 없다.
    데이터가 가지 않으면 화면 코드가 실수로 반응할 일도 없다 (DEV_FLOW 2-4 '학생 화면 무반응 원칙').
    """
    definition = run.assessment.definition
    return {
        "run_id": run.id,
        "instruction": definition["instruction"],
        "options": [{"value": option["value"], "label": option["label"]} for option in definition["scale"]],
        "items": [{"no": item["no"], "text": item["text"]} for item in definition["items"]],
    }
