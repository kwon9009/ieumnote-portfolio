"""대시보드 주소 (P4 4-1) — 로그인하면 오늘 먼저 볼 것: 미확인 위기 알림 띠 · 담당 학생(위험도순) · 알림 내역 · 오늘 일정 · 메모. 내 것만."""
from datetime import datetime, time, timedelta
from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session, selectinload

from ..core.clock import now_kst
from ..database import get_db
from ..deps import get_current_counselor
from ..models import AssessmentRun, AuditLog, Case, Counselor, Memo, RiskAlert, ScheduleItem, Student
from ..schemas.dashboard import DashboardOut
from ..services.run_summary import alert_out, saved_answer
from .students import NO_CASE, RISK_ORDER  # 학생 목록(1-2)과 같은 위험도 순서

router = APIRouter()

ALERTS_SHOWN = 20  # 알림 내역은 최근 20건까지 — 전체 보기는 나중에 알림 화면에서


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

    students = (
        db.query(Student)
        .filter(Student.counselor_id == counselor.id)  # 권한 필터는 DB에서 — 처음부터 내 학생만
        .options(selectinload(Student.cases).selectinload(Case.notes))  # 케이스와 일지를 한꺼번에 (N+1 방지)
        .all()
    )
    student_ids = [student.id for student in students]

    # 검사 실시: 최근에 시작한 것부터 — 학생마다 처음 만나는 것이 '최근 검사'
    runs = (
        db.query(AssessmentRun)
        .filter(AssessmentRun.student_id.in_(student_ids))
        .options(selectinload(AssessmentRun.assessment))
        .order_by(AssessmentRun.started_at.desc(), AssessmentRun.id.desc())
        .all()
    )
    latest_run: dict[int, AssessmentRun] = {}
    for run in runs:
        latest_run.setdefault(run.student_id, run)
    runs_by_id = {run.id: run for run in runs}

    # 알림: 내 학생의 것 전부, 최근 것부터. 상태는 결과 화면과 같은 계산
    alerts = (
        db.query(RiskAlert)
        .filter(RiskAlert.student_id.in_(student_ids))
        .order_by(RiskAlert.created_at.desc(), RiskAlert.id.desc())
        .all()
    )
    code_of = {student.id: student.display_code for student in students}
    ack_ids = {alert.acknowledged_by for alert in alerts if alert.acknowledged_by is not None}
    name_of = {c.id: c.name for c in db.query(Counselor).filter(Counselor.id.in_(list(ack_ids))).all()} if ack_ids else {}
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
            "display_code": code_of[alert.student_id],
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

    # 일정: 내 것, 취소 빼고. 오늘 · 내일은 그대로 보내고, 센 것(이번 주 상담 · 재검사 예정)은 숫자만
    upcoming = (
        db.query(ScheduleItem)
        .filter(ScheduleItem.counselor_id == counselor.id, ScheduleItem.status != "cancelled")
        .filter(ScheduleItem.starts_at >= week_start)  # 이번 주 월요일부터 — 그 전 것은 어디에도 안 쓴다
        .options(selectinload(ScheduleItem.student), selectinload(ScheduleItem.assessment))
        .order_by(ScheduleItem.starts_at, ScheduleItem.id)
        .all()
    )
    two_days = [item for item in upcoming if day_start <= item.starts_at < day_start + timedelta(days=2)]
    week_sessions = sum(1 for item in upcoming
                        if item.kind in ("counseling", "guardian") and week_start <= item.starts_at < week_start + timedelta(days=7))
    retests_planned = sum(1 for item in upcoming if item.kind == "retest" and item.status == "planned" and item.starts_at >= day_start)
    next_schedule: dict[int, datetime] = {}  # 학생마다 앞으로 가장 가까운 일정
    for item in upcoming:
        if item.student_id is not None and item.status == "planned" and item.starts_at >= now:
            next_schedule.setdefault(item.student_id, item.starts_at)

    rows = []
    for student in students:
        latest_case = max(student.cases, key=lambda case: case.opened_at, default=None)
        held = [note.held_at for case in student.cases for note in case.notes]
        run = latest_run.get(student.id)
        rows.append({
            "id": student.id,
            "display_code": student.display_code,
            "grade": student.grade,
            "latest_case": latest_case,
            "latest_run": {
                "id": run.id,
                "assessment_name": run.assessment.name,
                "total_score": run.total_score,
                "max_score": run.assessment.definition["scoring"]["max_score"],
                "band_label": run.band_label,
                "started_at": run.started_at,
                "finished_at": run.finished_at,
            } if run else None,
            "last_note_at": max(held, default=None),
            "next_schedule_at": next_schedule.get(student.id),
        })
    rows.sort(key=lambda row: (RISK_ORDER[row["latest_case"].risk_level] if row["latest_case"] else NO_CASE, row["display_code"]))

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
        },
        "banner": banner,
        "students": rows,
        "alerts": alert_rows[:ALERTS_SHOWN],
        "schedule": [
            {
                "id": item.id,
                "kind": item.kind,
                "title": item.title,
                "student": item.student,
                "assessment_name": item.assessment.name if item.assessment else None,
                "starts_at": item.starts_at,
                "ends_at": item.ends_at,
                "note": item.note,
                "status": item.status,
                "source": item.source,
            }
            for item in two_days
        ],
        "memos": memos,
    }
