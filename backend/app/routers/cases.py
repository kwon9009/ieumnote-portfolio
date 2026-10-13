"""케이스 상세 주소. 자신의 학생 케이스만 조회 가능"""
from typing import Annotated

from fastapi import APIRouter, Depends

from ..deps import get_my_case  # 주소의 case_id로 '내 학생의 케이스'를 찾아 준다 (아니면 404)
from ..models import Case
from ..schemas.case import CaseDetail  # 케이스 상세 스키마

router = APIRouter()


@router.get("/cases/{case_id}", response_model=CaseDetail)
def read_case(case: Annotated[Case, Depends(get_my_case)]):
    """케이스 하나와 그 학생, 상담일지(최신순). 자기 학생의 케이스가 아니면 '없다'(404)고 한다."""
    return case
