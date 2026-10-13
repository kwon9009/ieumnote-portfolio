"""학생 목록 주소. 로그인한 상담사의 학생만, 위험도가 높은 순서로."""
from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session, selectinload

from ..database import get_db
from ..deps import get_current_counselor
from ..models import Counselor, Student
from ..schemas.student import StudentListItem

router = APIRouter()

# 위험도 순서표: 숫자가 작을수록 위로. 케이스가 없는 학생은 맨 아래
RISK_ORDER = {"crisis": 0, "elevated": 1, "watch": 2, "none": 3}
NO_CASE = 4

@router.get("/students", response_model=list[StudentListItem])
def list_students(
    counselor: Annotated[Counselor, Depends(get_current_counselor)],
    db: Annotated[Session, Depends(get_db)],
):
    """내 담당 학생 목록. 가장 최근 케이스를 붙이고, 위험도가 높은 순서로 돌려준다."""
    students = (
        db.query(Student)
        .filter(Student.counselor_id == counselor.id)   # 권한 필터는 DB에서 - 처음부터 내 학생만
        .options(selectinload(Student.cases))  # 학생들의 케이스를 한꺼번에 미리 불러온다 (N+1 문제 방지)
        .all()
    )

    rows = []
    for student in students:
        # 가장 최근에 연 케이스 (종결 포함). 케이스가 하나도 없으면 None
        latest = max(student.cases, key=lambda case: case.opened_at, default=None)
        rows.append({
            "id": student.id,
            "display_code": student.display_code,
            "grade": student.grade,
            "latest_case": latest,
        })

    def sort_key(row):
        """정렬 기준: 1. 위험도 순서표 숫자 / 2. 같으면 학생 코드순."""
        case = row["latest_case"]
        risk = RISK_ORDER[case.risk_level] if case else NO_CASE
        return (risk, row["display_code"])

    return sorted(rows, key=sort_key)
