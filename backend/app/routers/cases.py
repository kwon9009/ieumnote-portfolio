"""케이스 주소: 상세 · 접수 · 고치기(위험도 · 상태) · 종결. 자신의 학생 케이스만."""
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..core.clock import now_kst
from ..database import get_db
from ..deps import claim_student, get_current_counselor, get_my_case, get_my_student  # get_my_case: 주소의 case_id로 '내 학생의 케이스'를 찾아 준다 (아니면 404)
from ..models import AuditLog, Case, Counselor, SessionNote, Student
from ..schemas.case import CaseCreate, CaseDetail, CaseUpdate

router = APIRouter()


@router.post("/students/{student_id}/cases", status_code=status.HTTP_201_CREATED, response_model=CaseDetail)
def open_case(
    body: CaseCreate,
    student: Annotated[Student, Depends(get_my_student)],  # 내 학생이 아니면 404 — 있다는 것도 알려 주지 않는다
    counselor: Annotated[Counselor, Depends(get_current_counselor)],
    db: Annotated[Session, Depends(get_db)],
):
    """접수 (4-5): 이 학생의 새 케이스를 연다. 진행 중(open · monitoring)인 케이스가 있으면 409 — 케이스는 한 번에 하나.
    종결한 케이스만 있는 학생(다시 온 학생)은 새 케이스로 — 옛 일지는 옛 케이스에 그대로 남는다. 접수 시각 · 위험도(일반) · 상태(진행 중)는 서버가 정한다.
    케이스 없이 적어 둔 기록(F9-a2-①b, 결정 53)은 이 케이스의 '접수 전 기록'이 된다."""
    if any(case.status != "closed" for case in student.cases):
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="진행 중인 케이스가 있습니다.")
    claim_student(db, student, counselor)  # 담당 없는 학생이면 접수하는 내가 담당이 된다 (결정 17)
    case = Case(student_id=student.id, opened_at=now_kst(), status="open", risk_level="none", summary=body.summary or None)
    db.add(case)
    try:
        db.flush()  # 케이스 번호 발급 — 기록에 적으려고
    except IntegrityError:  # 같은 순간 접수가 둘 — 위의 검사와 삽입 사이 틈을 DB의 '학생당 진행 중 하나' 인덱스가 막는다
        db.rollback()
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="진행 중인 케이스가 있습니다.")
    # 케이스 없이 적어 둔 이 학생의 기록 한 줄(지운 것까지)을 이 케이스에 붙인다 — pre_intake가 남아 '접수 전 기록'으로 보이고 회기를 세지 않는다 (F9-a2-①b, 결정 53)
    db.query(SessionNote).filter(SessionNote.student_id == student.id, SessionNote.case_id.is_(None)).update({"case_id": case.id}, synchronize_session=False)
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
    """위험도 · 상태 · 요약 고치기 (4-5). 보낸 칸만 바뀐다. 상태를 closed로 보내면 종결 — 종결 시각을 서버가 찍는다.
    종결한 케이스는 고칠 수 없다(409) — 다시 온 학생은 새로 접수한다(위). 내 학생의 케이스가 아니면 404(의존성)."""
    if case.status == "closed":
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="종결한 케이스는 고칠 수 없습니다. 다시 온 학생은 새로 접수하세요.")
    changes = body.model_dump(exclude_unset=True)
    if changes.get("risk_level") is not None:
        case.risk_level = changes["risk_level"]
    if changes.get("summary") is not None:
        case.summary = changes["summary"] or None  # ""는 비우기
    closing = changes.get("status") == "closed"
    if closing:
        case.status = "closed"
        case.closed_at = now_kst()  # 한국 시간 — 접수 시각과 같은 기준
    elif changes.get("status") is not None:
        case.status = changes["status"]
    db.add(AuditLog(counselor_id=counselor.id, action="close_case" if closing else "update_case", target_type="case", target_id=case.id))
    db.commit()
    db.refresh(case)
    return case


@router.get("/cases/{case_id}", response_model=CaseDetail)
def read_case(
    case: Annotated[Case, Depends(get_my_case)],
    counselor: Annotated[Counselor, Depends(get_current_counselor)],  # 같은 요청 안에서는 한 번만 실행된다 (get_my_case가 이미 부른 것을 다시 씀)
    db: Annotated[Session, Depends(get_db)],
):
    """케이스 하나와 그 학생, 상담일지(최신순). 자기 학생의 케이스가 아니면 '없다'(404)고 한다.

    열었으면 열람 기록을 한 줄 남긴다 — 누가 · 언제 · 어느 케이스를. 404면 여기까지 오지 않으니 기록도 없다.
    """
    db.add(AuditLog(counselor_id=counselor.id, action="view_case", target_type="case", target_id=case.id))      # 열람 기록 추가
    db.commit()
    return case
