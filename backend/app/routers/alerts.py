"""위기 알림 API. 확인 처리, 새 알림 확인(폴링), 알림 목록."""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import and_, or_
from sqlalchemy.orm import Session, selectinload

from ..core import backups
from ..core.clock import now_kst
from ..database import get_db
from ..deps import get_current_counselor, get_my_alert
from ..models import AssessmentRun, AuditLog, Counselor, RiskAlert, Student
from ..schemas.alert import AlertAckOut, AlertListOut, PendingAlertsOut
from ..services.run_summary import acknowledger_names, alert_row, level_of
from ..services.student_rows import latest_case_of

router = APIRouter()

ALERTS_PAGE = 20


@router.post("/alerts/{alert_id}/ack", response_model=AlertAckOut)
def acknowledge_alert(
    alert: Annotated[RiskAlert, Depends(get_my_alert)],
    counselor: Annotated[Counselor, Depends(get_current_counselor)],
    db: Annotated[Session, Depends(get_db)],
):
    """알림을 확인 처리한다. 이미 확인한 알림이면 처음 확인한 사람과 시각을 그대로 둔다."""
    already = alert.acknowledged_at is not None
    if not already:
        alert.acknowledged_by = counselor.id
        alert.acknowledged_at = now_kst()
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
    """확인하지 않은 알림의 수. 화면이 몇 초마다 부르므로 열람 기록은 남기지 않는다."""
    unacked = (
        db.query(RiskAlert)
        .join(RiskAlert.student)
        .filter(Student.counselor_id == counselor.id, RiskAlert.acknowledged_at.is_(None))
        # 상태를 계산하려면 검사 정의가 필요하다
        .options(selectinload(RiskAlert.run).selectinload(AssessmentRun.assessment))
        .order_by(RiskAlert.created_at.desc(), RiskAlert.id.desc())
        .all()
    )
    crisis = [alert for alert in unacked if level_of(alert) == "crisis"]
    return {
        "unacked": len(unacked),
        "crisis_unacked": len(crisis),
        "newest_crisis_id": crisis[0].id if crisis else None,
        "newest_unacked_id": unacked[0].id if unacked else None,
        "backup_attention": backups.attention(backups.database_file(db.connection())),
    }


@router.get("/alerts", response_model=AlertListOut)
def list_alerts(
    counselor: Annotated[Counselor, Depends(get_current_counselor)],
    db: Annotated[Session, Depends(get_db)],
    before: Annotated[int | None, Query(ge=1)] = None,
):
    """알림 목록. 확인하지 않은 알림 전부와 확인한 알림 최근 20건을 준다.

    before에 마지막 알림 번호를 보내면 그보다 오래된 알림을 이어서 준다.
    만든 시각이 같은 알림이 있을 수 있어 (시각, 번호)로 자른다.
    """
    mine = (
        db.query(RiskAlert)
        .join(RiskAlert.student)
        .filter(Student.counselor_id == counselor.id)
        .options(
            selectinload(RiskAlert.student).selectinload(Student.cases),
            selectinload(RiskAlert.run).selectinload(AssessmentRun.assessment),
        )
    )
    newest = (RiskAlert.created_at.desc(), RiskAlert.id.desc())
    unacked = [] if before is not None else mine.filter(RiskAlert.acknowledged_at.is_(None)).order_by(*newest).all()

    acked = mine.filter(RiskAlert.acknowledged_at.is_not(None))
    if before is not None:
        cursor = db.get(RiskAlert, before)
        if cursor is None or cursor.student.counselor_id != counselor.id:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="알림을 찾을 수 없습니다.")
        acked = acked.filter(
            or_(
                RiskAlert.created_at < cursor.created_at,
                and_(RiskAlert.created_at == cursor.created_at, RiskAlert.id < cursor.id),
            )
        )
    # 한 건 더 조회해서 다음 페이지가 있는지 확인한다
    page = acked.order_by(*newest).limit(ALERTS_PAGE + 1).all()
    more = len(page) > ALERTS_PAGE
    page = page[:ALERTS_PAGE]

    names = acknowledger_names(db, unacked + page)

    def row(alert: RiskAlert) -> dict:
        case = latest_case_of(alert.student)
        return alert_row(alert, alert.student, case.id if case else None, alert.run, names.get(alert.acknowledged_by))

    # 커밋하면 조회한 객체가 만료되므로 응답을 먼저 만든다
    out = {"unacked": [row(alert) for alert in unacked], "acked": [row(alert) for alert in page], "more": more}
    db.add(AuditLog(counselor_id=counselor.id, action="view_alerts", target_type="counselor", target_id=counselor.id))
    db.commit()
    return out
