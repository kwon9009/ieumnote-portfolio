"""학생 목록 주소. 로그인한 상담사의 학생만, 위험도가 높은 순서로 — 홈의 담당 학생 표와 같은 줄(최근 케이스 · 최근 검사 · 최근 상담 · 다음 일정)."""
from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from ..core.clock import now_kst
from ..database import get_db
from ..deps import get_current_counselor
from ..models import AuditLog, Counselor
from ..schemas.student import StudentListItem
from ..services.student_rows import NO_CASE, RISK_ORDER, build_student_rows  # noqa: F401 — RISK_ORDER · NO_CASE는 예전부터 여기서 가져다 쓴다

router = APIRouter()


@router.get("/students", response_model=list[StudentListItem])
def list_students(
    counselor: Annotated[Counselor, Depends(get_current_counselor)],
    db: Annotated[Session, Depends(get_db)],
):
    """내 담당 학생 목록 — 홈의 담당 학생 표와 같은 줄(services/student_rows), 위험도순.

    담당 학생 전원의 점수가 한 화면에 나오므로 열람 기록 한 줄(list_students) — 홈(view_dashboard)과 같은 원칙 (4-4).
    검사 시작 화면도 학생 고르기에 이 주소를 쓰므로 그 화면을 열 때도 한 줄 남는다 — 점수는 안 그리지만 응답엔 실려 간다('열람 = 서버가 내준 횟수').
    점수 없는 가벼운 목록 주소는 P5 점검 목록과 같이 미룸.
    """
    rows = build_student_rows(db, counselor, now_kst()).rows
    db.add(AuditLog(counselor_id=counselor.id, action="list_students", target_type="counselor", target_id=counselor.id))
    db.commit()
    return rows
