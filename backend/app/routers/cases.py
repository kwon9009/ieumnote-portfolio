"""케이스 상세 주소. 자신의 학생 케이스만 조회 가능"""
from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from ..database import get_db
from ..deps import get_current_counselor, get_my_case  # get_my_case: 주소의 case_id로 '내 학생의 케이스'를 찾아 준다 (아니면 404)
from ..models import AuditLog, Case, Counselor
from ..schemas.case import CaseDetail  # 케이스 상세 스키마

router = APIRouter()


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
