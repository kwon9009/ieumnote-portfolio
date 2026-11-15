"""검사 목록 주소 — 검사 시작 화면(2-5 ①)이 고를 수 있는 검사들."""
from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from ..database import get_db
from ..deps import get_current_counselor, usable_assessments  # usable_assessments: '지금 쓸 수 있는 검사' 조건 (검사 시작과 같은 조건)
from ..models import Assessment, Counselor
from ..schemas.assessment import AssessmentListItem
from ..services.paper import has_interview_sheet, is_printable
from ..services.scoring import administration_modes, is_crisis_item, is_supervised

router = APIRouter()


@router.get("/assessments", response_model=list[AssessmentListItem])
def list_assessments(
    counselor: Annotated[Counselor, Depends(get_current_counselor)],
    db: Annotated[Session, Depends(get_db)],
):
    """내가 지금 쓸 수 있는 검사 목록: 사용 중인 기본 제공 검사, 그다음 내가 등록한 검사 — 각각 이름순."""
    assessments = (
        usable_assessments(db, counselor)
        .order_by(Assessment.owner_id.is_not(None), Assessment.name)  # 기본 제공(owner_id 없음)이 먼저
        .all()
    )
    return [
        {
            "id": assessment.id,
            "name": assessment.name,
            "full_name": assessment.definition.get("full_name"),
            "topic": assessment.definition.get("topic"),
            "item_count": len(assessment.definition["items"]),
            "minutes": assessment.definition.get("minutes"),
            "has_crisis_item": any(is_crisis_item(assessment.definition, item["no"]) for item in assessment.definition["items"]),
            "builtin": assessment.owner_id is None,
            "printable": is_printable(assessment.definition),  # 인쇄용 검사지가 있는가 (F8) — 종이 실시 줄의 '검사지 인쇄'
            "interview": assessment.definition.get("interview") is True,  # 면담형 검사 (F23-a)
            "supervised": is_supervised(assessment.definition),  # 상담사 옆에서만 실시하는 검사 (F23-e): 다른 기기 줄이 흐려지고 학급 실시 목록에서 빠진다
            "interview_sheet": has_interview_sheet(assessment.definition),  # 면담 검사지가 있는가 (F23-b): 검사 시작 화면의 '검사지 인쇄'
            "source": assessment.definition.get("print_source") or assessment.license_note,  # 출처 · 사용 조건 한 줄 (F18-b) — 고른 검사 아래 작은 글자
            "modes": administration_modes(assessment.definition),  # 허용 실시 방식 (F18-c)
        }
        for assessment in assessments
    ]
