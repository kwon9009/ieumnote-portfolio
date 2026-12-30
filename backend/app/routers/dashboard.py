"""홈 화면 API."""

from datetime import datetime, time, timedelta
from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session, selectinload

from ..core.clock import now_kst
from ..database import get_db
from ..deps import get_current_counselor
from ..models import AuditLog, Counselor, Memo, RiskAlert, ScheduleItem
from ..schemas.dashboard import DashboardOut
from ..schemas.schedule import STUDENT_KINDS
from ..services.run_summary import acknowledger_names, alert_row
from ..services.schedules import schedule_out
from ..services.student_rows import band_counts, build_student_rows

router = APIRouter()

ALERTS_SHOWN = 20
OVERDUE_DAYS = 14  # 이보다 오래된 예정 일정은 홈에 보이지 않는다


@router.get("/dashboard", response_model=DashboardOut)
def read_dashboard(
    counselor: Annotated[Counselor, Depends(get_current_counselor)],
    db: Annotated[Session, Depends(get_db)],
):
    """홈 화면의 자료. 위기 알림, 담당 학생(위험도순), 일정, 메모.

    학생의 점수가 포함되므로 열람 기록을 남긴다.
    """
    now = now_kst()
    today = now.date()
    day_start = datetime.combine(today, time.min)

    table = build_student_rows(db, counselor, now)
    students, runs_by_id = table.students, table.runs_by_id
    student_ids = [student.id for student in students]
    case_of = {row["id"]: (row["latest_case"].id if row["latest_case"] else None) for row in table.rows}

    alerts = (
        db.query(RiskAlert)
        .filter(RiskAlert.student_id.in_(student_ids))
        .order_by(RiskAlert.created_at.desc(), RiskAlert.id.desc())
        .all()
    )
    student_of = {student.id: student for student in students}
    name_of = acknowledger_names(db, alerts)
    alert_rows = [
        alert_row(
            alert,
            student_of[alert.student_id],
            case_of.get(alert.student_id),
            runs_by_id.get(alert.run_id),
            name_of.get(alert.acknowledged_by),
        )
        for alert in alerts
    ]
    # 화면 맨 위에는 확인하지 않은 위기 알림만 띄운다
    unacked_crisis = [row for row in alert_rows if row["acknowledged_at"] is None and row["level"] == "crisis"]
    banner = {"alert": unacked_crisis[0], "more": len(unacked_crisis) - 1} if unacked_crisis else None

    since = day_start - timedelta(days=OVERDUE_DAYS)
    upcoming = (
        db.query(ScheduleItem)
        .filter(ScheduleItem.counselor_id == counselor.id, ScheduleItem.status != "cancelled")
        .filter(ScheduleItem.starts_at >= since)
        .options(
            selectinload(ScheduleItem.student), selectinload(ScheduleItem.assessment), selectinload(ScheduleItem.log)
        )
        .order_by(ScheduleItem.starts_at, ScheduleItem.id)
        .all()
    )
    two_days = [item for item in upcoming if day_start <= item.starts_at < day_start + timedelta(days=2)]
    later = [item for item in upcoming if item.starts_at >= day_start + timedelta(days=2)]
    # 지났는데 아직 예정인 일정. 오늘 완료한 것은 되돌릴 수 있게 함께 보여 준다
    overdue = [
        item
        for item in upcoming
        if item.kind in STUDENT_KINDS
        and item.starts_at < day_start
        and (
            item.status == "planned"
            or (item.status == "done" and item.done_at is not None and item.done_at >= day_start)
        )
    ]
    memos = db.query(Memo).filter(Memo.counselor_id == counselor.id).all()
    # 끝내지 않은 메모(오래된 순), 끝낸 메모(최근 순)
    memos.sort(
        key=lambda memo: (
            memo.done_at is not None,
            memo.created_at if memo.done_at is None else -memo.done_at.timestamp(),
            memo.id,
        )
    )

    # 커밋하면 조회한 객체가 만료돼 줄마다 다시 조회하므로, 응답을 먼저 만들고 열람 기록을 남긴다
    out = DashboardOut.model_validate(
        {
            "today": today,
            "counts": {
                "unacked_alerts": sum(1 for row in alert_rows if row["acknowledged_at"] is None),
                # 폴링한 값과 비교할 때 쓴다
                "newest_unacked_id": next((row["id"] for row in alert_rows if row["acknowledged_at"] is None), None),
                **band_counts(table.rows),
            },
            "banner": banner,
            "students": table.rows,
            "alerts": alert_rows[:ALERTS_SHOWN],
            "overdue": [schedule_out(item) for item in overdue],
            "schedule": [schedule_out(item) for item in two_days],
            "later": [schedule_out(item) for item in later],
            "memos": memos,
        },
        from_attributes=True,
    )
    db.add(
        AuditLog(counselor_id=counselor.id, action="view_dashboard", target_type="counselor", target_id=counselor.id)
    )
    db.commit()
    return out
