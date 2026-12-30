"""검사 실시의 요약. 결과 화면과 검사 이력, 홈이 같은 계산을 쓰도록 모아 두었다."""

from typing import Any

from sqlalchemy import func
from sqlalchemy.orm import Session

from ..core.clock import now_kst
from ..models import AssessmentRun, Counselor, RiskAlert, Student
from .scoring import GATE_NO, is_crisis_answer


def newest_first() -> tuple:
    """최근순으로 정렬하는 조건.

    종이 검사는 시각이 00:00이라 날짜로 먼저 비교하고, 같은 날이면 나중에 만든 것을 앞에 둔다.
    """
    return (func.date(AssessmentRun.started_at).desc(), AssessmentRun.id.desc())


def administered_suffix(run: AssessmentRun) -> str:
    """종이 검사의 알림에 붙이는 실시일. 예: ', 종이(실시 10월 22일)'

    입력한 날과 학생이 답한 날이 다를 수 있어 함께 보여 준다.
    """
    if run.mode != "paper":
        return ""
    when = run.started_at
    year = f"{when.year}년 " if when.year != now_kst().year else ""
    return f", 종이(실시 {year}{when.month}월 {when.day}일)"


def saved_answer(run: AssessmentRun, no: int | None) -> dict[str, Any] | None:
    """문항에 저장된 응답. 없으면 None."""
    return next((entry for entry in (run.responses or []) if entry["no"] == no), None)


def seen_count(run: AssessmentRun) -> int:
    """답했거나 건너뛴 문항 수. 먼저 묻는 질문은 세지 않는다."""
    return len([entry for entry in (run.responses or []) if entry["no"] != GATE_NO])


def total_prorated(run: AssessmentRun) -> bool:
    """비례 환산한 총점인지. 건너뛴 문항이 있는데 총점이 있으면 환산한 것이다."""
    return run.total_score is not None and any(entry.get("skipped") is True for entry in (run.responses or []))


def alert_out(definition: dict[str, Any], alert: RiskAlert, saved: dict[str, Any] | None) -> dict[str, Any]:
    """알림과 지금 상태. 알림은 지우지 않으므로 문항의 지금 답을 보고 상태를 정한다.

    - 위기 응답: 지금도 위기 응답이면 crisis, 답을 바꿨거나 건너뛰었으면 check
    - 위기 문항을 건너뜀: 항상 check
    """
    if alert.source == "assessment_item":
        answer_changed = (
            saved is None
            or saved.get("skipped") is True
            or not is_crisis_answer(definition, alert.item_no, saved["value"])
        )
    elif alert.source == "crisis_item_skipped":
        answer_changed = saved is not None and saved.get("skipped") is not True
    else:
        answer_changed = False
    return {
        "id": alert.id,
        "item_no": alert.item_no,
        "source": alert.source,
        "level": "crisis" if alert.source == "assessment_item" and not answer_changed else "check",
        "answer_changed": answer_changed,
        "detail": alert.detail,
        "created_at": alert.created_at,
        "acknowledged_by": alert.acknowledged_by,
        "acknowledged_at": alert.acknowledged_at,
    }


def alert_row(
    alert: RiskAlert, student: Student, case_id: int | None, run: AssessmentRun | None, acknowledged_by_name: str | None
) -> dict[str, Any]:
    """홈과 알림 창에 보이는 알림 한 줄."""
    if run is not None:
        state = alert_out(run.assessment.definition, alert, saved_answer(run, alert.item_no))
        level, answer_changed = state["level"], state["answer_changed"]
    else:  # 검사와 상관없는 알림은 아직 만들지 않는다
        level, answer_changed = "crisis", False
    return {
        "id": alert.id,
        "student_id": alert.student_id,
        "display_code": student.display_code,
        "name": student.name,
        "case_id": case_id,
        "run_id": alert.run_id,
        "item_no": alert.item_no,
        "source": alert.source,
        "level": level,
        "answer_changed": answer_changed,
        "detail": alert.detail,
        "created_at": alert.created_at,
        "acknowledged_by_name": acknowledged_by_name,
        "acknowledged_at": alert.acknowledged_at,
    }


def level_of(alert: RiskAlert) -> str:
    """알림의 지금 상태."""
    run = alert.run
    if run is None:
        return "crisis"
    return alert_out(run.assessment.definition, alert, saved_answer(run, alert.item_no))["level"]


def acknowledger_names(db: Session, alerts: list[RiskAlert]) -> dict[int, str]:
    """{상담사 id: 이름}. 알림을 확인한 상담사를 화면에 보일 때 쓴다."""
    ids = {alert.acknowledged_by for alert in alerts if alert.acknowledged_by is not None}
    if not ids:
        return {}
    return {counselor.id: counselor.name for counselor in db.query(Counselor).filter(Counselor.id.in_(list(ids))).all()}
