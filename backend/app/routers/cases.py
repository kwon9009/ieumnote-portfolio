"""상담(케이스) 주소: 상세, 시작, 고치기(위험도 · 사례개념화), 종결. 자신의 학생 것만. 화면은 '케이스' 대신 '상담'이라 부른다(결정 65)."""
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..core.clock import now_kst
from ..database import get_db
from ..deps import claim_student, get_current_counselor, get_my_case, get_my_student  # get_my_case: 주소의 case_id로 '내 학생의 케이스'를 찾아 준다 (아니면 404)
from ..models import AuditLog, Case, Counselor, Student
from ..schemas.case import CaseCreate, CaseDetail, CaseUpdate
from ..services.cases import start_case
from ..services.cases import start_case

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
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="이미 상담이 진행 중입니다.")
    claim_student(db, student, counselor)  # 담당 없는 학생이면 시작하는 내가 담당이 된다 (결정 17)
    try:
        case = start_case(db, student)  # 고유번호 자동, 접수 전 기록이 붙는다 (결정 65)
    except IntegrityError:  # 같은 순간 둘 — 위의 검사와 삽입 사이 틈을 DB의 '학생당 진행 중 하나' 인덱스가 막는다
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
    """위험도 · 상태 · 요약 고치기 (4-5). 보낸 칸만 바뀐다. 상태를 closed로 보내면 종결 — 종결 시각을 서버가 찍는다.
    종결한 케이스는 고칠 수 없다(409) — 다시 온 학생은 새로 접수한다(위). 내 학생의 케이스가 아니면 404(의존성)."""
    if case.status == "closed":
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="종결한 상담은 수정할 수 없습니다. 새 상담일지를 쓰면 새 상담이 시작됩니다.")
    changes = body.model_dump(exclude_unset=True)
    if changes.get("risk_level") is not None:
        case.risk_level = changes["risk_level"]
    if changes.get("summary") is not None:
        case.summary = changes["summary"] or None  # ""는 비우기
    if "formulation" in changes:  # 사례개념화 (결정 65) — 보낸 묶음을 통째로, 빈 칸은 빼고. 전부 비면 NULL
        filled = {key: value for key, value in (body.formulation.model_dump() if body.formulation else {}).items() if value}
        case.formulation = filled or None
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
