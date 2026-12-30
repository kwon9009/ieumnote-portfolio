"""상담 케이스 API. 시작, 조회, 위험도와 사례개념화 수정, 종결."""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..core.clock import now_kst
from ..database import get_db
from ..deps import claim_student, get_current_counselor, get_my_case, get_my_student
from ..models import AuditLog, Case, Counselor, Student
from ..schemas.case import CaseCreate, CaseDetail, CaseUpdate
from ..services.cases import start_case

router = APIRouter()


@router.post("/students/{student_id}/cases", status_code=status.HTTP_201_CREATED, response_model=CaseDetail)
def open_case(
    body: CaseCreate,
    student: Annotated[Student, Depends(get_my_student)],
    counselor: Annotated[Counselor, Depends(get_current_counselor)],
    db: Annotated[Session, Depends(get_db)],
):
    """새 케이스를 연다. 진행 중인 케이스가 있으면 409."""
    if any(case.status != "closed" for case in student.cases):
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="이미 상담이 진행 중입니다.")
    claim_student(db, student, counselor)
    try:
        case = start_case(db, student)
    except IntegrityError:  # 동시에 두 번 요청한 경우. '학생마다 진행 중 하나' 인덱스가 막는다
        db.rollback()
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="이미 상담이 진행 중입니다.")
    case.summary = body.summary or None
    db.add(AuditLog(counselor_id=counselor.id, action="open_case", target_type="case", target_id=case.id))
    db.commit()
    db.refresh(case)
    return case


@router.patch("/cases/{case_id}", response_model=CaseDetail)
def update_case(
    body: CaseUpdate,
    case: Annotated[Case, Depends(get_my_case)],
    counselor: Annotated[Counselor, Depends(get_current_counselor)],
    db: Annotated[Session, Depends(get_db)],
):
    """케이스를 고친다. 보낸 칸만 바뀐다. status를 closed로 보내면 종결하고, 종결한 케이스는 고칠 수 없다(409)."""
    if case.status == "closed":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="종결한 상담은 수정할 수 없습니다. 새 상담일지를 쓰면 새 상담이 시작됩니다.",
        )
    changes = body.model_dump(exclude_unset=True)
    if changes.get("risk_level") is not None:
        case.risk_level = changes["risk_level"]
    if changes.get("summary") is not None:
        case.summary = changes["summary"] or None
    if "formulation" in changes:  # 빈 칸은 빼고 저장한다. 모두 비었으면 NULL
        filled = {
            key: value for key, value in (body.formulation.model_dump() if body.formulation else {}).items() if value
        }
        case.formulation = filled or None
    closing = changes.get("status") == "closed"
    if closing:
        case.status = "closed"
        case.closed_at = now_kst()
    elif changes.get("status") is not None:
        case.status = changes["status"]
    db.add(
        AuditLog(
            counselor_id=counselor.id,
            action="close_case" if closing else "update_case",
            target_type="case",
            target_id=case.id,
        )
    )
    db.commit()
    db.refresh(case)
    return case


@router.get("/cases/{case_id}", response_model=CaseDetail)
def read_case(
    case: Annotated[Case, Depends(get_my_case)],
    counselor: Annotated[Counselor, Depends(get_current_counselor)],
    db: Annotated[Session, Depends(get_db)],
):
    """케이스와 학생 정보, 상담일지(최신순). 열람 기록을 남긴다."""
    db.add(AuditLog(counselor_id=counselor.id, action="view_case", target_type="case", target_id=case.id))
    db.commit()
    return case
