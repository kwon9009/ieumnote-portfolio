"""검사 목록 API."""
from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from ..database import get_db
from ..deps import get_current_counselor, usable_assessments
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
    """쓸 수 있는 검사 목록. 기본 제공 검사가 먼저 나온다."""
    assessments = (
        usable_assessments(db, counselor)
        .order_by(Assessment.owner_id.is_not(None), Assessment.name)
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
            "printable": is_printable(assessment.definition),
            "interview": assessment.definition.get("interview") is True,
            "supervised": is_supervised(assessment.definition),
            "interview_sheet": has_interview_sheet(assessment.definition),
            "source": assessment.definition.get("print_source") or assessment.license_note,
            "modes": administration_modes(assessment.definition),
        }
        for assessment in assessments
    ]
