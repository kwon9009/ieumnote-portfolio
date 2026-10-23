"""위기 알림 주소 (P4 4-2) — 확인 처리와 '새 알림이 있나' 폴링. 자기 학생의 알림만 다룬다."""
from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session, selectinload

from ..core.clock import now_kst
from ..database import get_db
from ..deps import get_current_counselor, get_my_alert  # get_my_alert: 주소의 alert_id가 '내 학생의 알림'일 때만 (아니면 404)
from ..models import AssessmentRun, Counselor, RiskAlert, Student
from ..schemas.alert import AlertAckOut, PendingAlertsOut
from ..services.run_summary import level_of

router = APIRouter()


@router.post("/alerts/{alert_id}/ack", response_model=AlertAckOut)
def acknowledge_alert(
    alert: Annotated[RiskAlert, Depends(get_my_alert)],
    counselor: Annotated[Counselor, Depends(get_current_counselor)],
    db: Annotated[Session, Depends(get_db)],
):
    """확인 처리: 누가 · 언제 확인했는지 남긴다 (설계 원칙 '사람의 확인 행위를 데이터로').
    이미 확인된 알림은 그대로 둔다 — 처음 본 사람과 시각이 기록이다. 알림은 지우지 않는다 (2-4 ②).
    """
    already = alert.acknowledged_at is not None
    if not already:
        alert.acknowledged_by = counselor.id
        alert.acknowledged_at = now_kst()  # 한국 시간 — 알림 생성 시각과 같은 기준
        db.commit()
    who = counselor if alert.acknowledged_by == counselor.id else db.get(Counselor, alert.acknowledged_by)
    return {
        "id": alert.id,
        "acknowledged_by": alert.acknowledged_by,
        "acknowledged_by_name": who.name if who else "상담사",
        "acknowledged_at": alert.acknowledged_at,
        "already_acknowledged": already,
    }


@router.get("/alerts/pending", response_model=PendingAlertsOut)
def pending_alerts(
    counselor: Annotated[Counselor, Depends(get_current_counselor)],
    db: Annotated[Session, Depends(get_db)],
):
    """아직 확인하지 않은 내 학생의 알림 수. 대시보드가 몇 초마다 부른다 — 수와 번호만 주고 열람 기록은 남기지 않는다
    (내용은 대시보드를 다시 받을 때 본다, 그때 열람 기록이 남는다). '위기' 상태는 결과 화면과 같은 계산(level_of)."""
    unacked = (
        db.query(RiskAlert)
        .join(RiskAlert.student)
        .filter(Student.counselor_id == counselor.id, RiskAlert.acknowledged_at.is_(None))  # 권한 필터는 DB에서
        .options(selectinload(RiskAlert.run).selectinload(AssessmentRun.assessment))  # 상태 계산에 정의가 필요하다
        .order_by(RiskAlert.created_at.desc(), RiskAlert.id.desc())
        .all()
    )
    crisis = [alert for alert in unacked if level_of(alert) == "crisis"]
    return {
        "unacked": len(unacked),
        "crisis_unacked": len(crisis),
        "newest_crisis_id": crisis[0].id if crisis else None,
        "newest_unacked_id": unacked[0].id if unacked else None,
    }
