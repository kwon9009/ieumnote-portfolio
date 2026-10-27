"""대시보드 주소 (P4 4-1) — 로그인하면 오늘 먼저 볼 것: 미확인 위기 알림 띠 · 담당 학생(위험도순) · 알림 내역 · 오늘 일정 · 메모. 내 것만."""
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
from ..services.run_summary import acknowledger_names, alert_out, saved_answer
from ..services.schedules import schedule_out
from ..services.student_rows import build_student_rows  # 담당 학생 표는 학생 목록과 같은 계산 (4-4)

router = APIRouter()

ALERTS_SHOWN = 20  # 알림 내역은 최근 20건까지 — 전체 보기는 나중에 알림 화면에서
OVERDUE_DAYS = 14  # 지난 예정 일정은 2주까지만 보인다 — 그보다 오래된 것은 조용히 빠진다 (4-7)


@router.get("/dashboard", response_model=DashboardOut)
def read_dashboard(
    counselor: Annotated[Counselor, Depends(get_current_counselor)],
    db: Annotated[Session, Depends(get_db)],
):
    """오늘의 대시보드. 모든 묶음이 '내 학생 · 내 일정 · 내 메모'다 — 권한 필터는 DB에서.

    열면 열람 기록 한 줄(view_dashboard) — 담당 학생 전원의 점수가 한 화면에 나오므로 (1-6과 같은 원칙).
    """
    now = now_kst()
    today = now.date()
    day_start = datetime.combine(today, time.min)
    week_start = day_start - timedelta(days=today.weekday())  # 이번 주 월요일 0시

    table = build_student_rows(db, counselor, now)  # 담당 학생 표 — 학생 목록과 같은 줄 (services/student_rows)
    students, runs_by_id = table.students, table.runs_by_id
    student_ids = [student.id for student in students]
    case_of = {row["id"]: (row["latest_case"].id if row["latest_case"] else None) for row in table.rows}  # 알림 → 케이스 링크

    # 알림: 내 학생의 것 전부, 최근 것부터. 상태는 결과 화면과 같은 계산
    alerts = (
        db.query(RiskAlert)
        .filter(RiskAlert.student_id.in_(student_ids))
        .order_by(RiskAlert.created_at.desc(), RiskAlert.id.desc())
        .all()
    )
    student_of = {student.id: student for student in students}  # 알림 줄의 학생 코드 · 이름
    name_of = acknowledger_names(db, alerts)  # 확인한 상담사 이름
    alert_rows = []
    for alert in alerts:
        run = runs_by_id.get(alert.run_id)
        if run is not None:
            state = alert_out(run.assessment.definition, alert, saved_answer(run, alert.item_no))
            level, answer_changed = state["level"], state["answer_changed"]
        else:  # 검사 밖의 신호(P3 키워드 감지 등)는 아직 없다 — 오면 '위기'로 보여 준다
            level, answer_changed = "crisis", False
        alert_rows.append({
            "id": alert.id,
            "student_id": alert.student_id,
            "display_code": student_of[alert.student_id].display_code,
            "name": student_of[alert.student_id].name,
            "case_id": case_of.get(alert.student_id),
            "run_id": alert.run_id,
            "item_no": alert.item_no,
            "source": alert.source,
            "level": level,
            "answer_changed": answer_changed,
            "detail": alert.detail,
            "created_at": alert.created_at,
            "acknowledged_by_name": name_of.get(alert.acknowledged_by),
            "acknowledged_at": alert.acknowledged_at,
        })
    # 맨 위 띠: 아직 확인하지 않은 '위기' 상태 알림만 (확인 권장은 목록에서)
    unacked_crisis = [row for row in alert_rows if row["acknowledged_at"] is None and row["level"] == "crisis"]
    banner = {"alert": unacked_crisis[0], "more": len(unacked_crisis) - 1} if unacked_crisis else None

    # 일정: 내 것, 취소 빼고. 지난 일정(아래), 오늘 · 내일(홈은 오늘만 줄로 · 내일은 수만), 모레부터(홈은 이번 주 남은 수만) — F1.
    # 센 것(이번 주 상담 · 재검사 예정)은 숫자만
    since = min(week_start, day_start - timedelta(days=OVERDUE_DAYS))
    upcoming = (
        db.query(ScheduleItem)
        .filter(ScheduleItem.counselor_id == counselor.id, ScheduleItem.status != "cancelled")
        .filter(ScheduleItem.starts_at >= since)  # 이번 주 월요일 또는 2주 전부터 — 그 전 것은 어디에도 안 쓴다
        .options(selectinload(ScheduleItem.student), selectinload(ScheduleItem.assessment))
        .order_by(ScheduleItem.starts_at, ScheduleItem.id)
        .all()
    )
    two_days = [item for item in upcoming if day_start <= item.starts_at < day_start + timedelta(days=2)]
    later = [item for item in upcoming if item.starts_at >= day_start + timedelta(days=2)]  # 모레부터 전부 — 홈은 '이번 주 남은 일정' 수만 센다 (F1)
    # 지난 일정: 지났는데 아직 '예정'인 학생 일정 — 일지 · 검사 · 완료 · 취소할 것. 오늘 완료한 것도 흐리게 남긴다(되돌리기, F1 — 피드백 ⑪): 사라지지 않게
    overdue = [item for item in upcoming
               if item.kind in STUDENT_KINDS and item.starts_at < day_start
               and (item.status == "planned" or (item.status == "done" and item.done_at is not None and item.done_at >= day_start))]
    week_sessions = sum(1 for item in upcoming
                        if item.kind in ("counseling", "guardian") and week_start <= item.starts_at < week_start + timedelta(days=7))
    retests_planned = sum(1 for item in upcoming if item.kind == "retest" and item.status == "planned" and item.starts_at >= day_start)
    memos = db.query(Memo).filter(Memo.counselor_id == counselor.id).all()
    # 아직 안 한 것부터(오래된 순) — 그다음 끝낸 것(최근에 끝낸 순)
    memos.sort(key=lambda memo: (memo.done_at is not None, memo.created_at if memo.done_at is None else -memo.done_at.timestamp(), memo.id))

    db.add(AuditLog(counselor_id=counselor.id, action="view_dashboard", target_type="counselor", target_id=counselor.id))  # 열람 기록
    db.commit()
    return {
        "today": today,
        "counts": {
            "students": len(students),
            "open_cases": sum(1 for student in students for case in student.cases if case.status != "closed"),
            "week_sessions": week_sessions,
            "retests_planned": retests_planned,
            "unacked_alerts": sum(1 for row in alert_rows if row["acknowledged_at"] is None),  # 20건 너머까지 센다
            "newest_unacked_id": next((row["id"] for row in alert_rows if row["acknowledged_at"] is None), None),  # 폴링 비교용
        },
        "banner": banner,
        "students": table.rows,
        "alerts": alert_rows[:ALERTS_SHOWN],
        "overdue": [schedule_out(item) for item in overdue],
        "schedule": [schedule_out(item) for item in two_days],  # 일정 주소와 같은 모양 (services/schedules)
        "later": [schedule_out(item) for item in later],
        "memos": memos,
    }
