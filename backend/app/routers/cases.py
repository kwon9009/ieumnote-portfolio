"""케이스 상세 주소. 자신의 학생 케이스만 조회 가능"""
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from ..database import get_db
from ..deps import get_current_counselor    # 로그인한 상담사만 접근 가능
from ..models import Case, Counselor, Student   # 모델 정의
from ..schemas.case import CaseDetail   # 케이스 상세 스키마

router = APIRouter()

@router.get("/cases/{case_id}", response_model=CaseDetail)
def read_case(
    case_id: int,
    counselor: Annotated[Counselor, Depends(get_current_counselor)],
    db: Annotated[Session, Depends(get_db)],
):
    """케이스 하나와 그 학생, 상담일지(최신순). 자기 학생의 케이스가 아니면 '없다'(404)고 한다."""
    case = (
        db.query(Case)
        .join(Case.student)     # 케이스에 그 학생을 이어 붙여서
        .filter(Case.id == case_id)
        .filter(Student.counselor_id == counselor.id)  # 권한 필터는 DB에서 - 자기 학생의 케이스일 때만 조회되도록
        .first()
    )

    # 없는 케이스든 다른 케이스든 똑같이 404 Not Found를 돌려준다. (권한 없음과 구분하지 않는다)
    if case is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Case not found")

    return case

