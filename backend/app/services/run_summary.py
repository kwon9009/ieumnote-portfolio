"""검사 실시를 요약해 보여 주는 계산 — 결과 화면(2-4 ③) · 학생별 이력(2-5 ③-b) · 대시보드(4-1)가 같이 쓴다.

한 곳에 두는 이유: 알림의 '지금 상태'와 '환산 여부'를 화면마다 따로 계산하면 목록은 '위기'인데 결과는 '확인 권장'처럼 다르게 말할 수 있다.
"""
from typing import Any

from sqlalchemy import func
from sqlalchemy.orm import Session

from ..core.clock import now_kst
from ..models import AssessmentRun, Counselor, RiskAlert, Student
from .scoring import GATE_NO, is_crisis_answer


def newest_first() -> tuple:
    """검사 실시의 '최근순' — 실시일(날짜)이 늦은 것부터, 같은 날이면 나중에 만든 것이 위. 이력(2-5 ③-b) · 대시보드 '최근 검사'(4-1)가 같이 쓴다.
    날짜까지만 비교하는 이유: 종이 입력의 시작 시각은 실시일 00:00이라(4-2-b) 시각으로 비교하면 같은 날의 화면 실시보다 늘 뒤로 밀린다."""
    return (func.date(AssessmentRun.started_at).desc(), AssessmentRun.id.desc())


def administered_suffix(run: AssessmentRun) -> str:
    """종이 입력이면 알림 글 끝에 붙이는 실시일 — ", 종이(실시 10월 22일)". 알림 시각(입력한 때)과 학생이 답한 날의 시차가 한 줄에 보이게 (4-2-b).
    해를 넘겨 입력하면 연도도 — 화면의 dateText와 같은 규칙('12월 28일'만 있으면 앞으로 올 날처럼 읽힌다). 화면 실시엔 아무것도 붙지 않는다."""
    if run.mode != "paper":
        return ""
    when = run.started_at
    year = f"{when.year}년 " if when.year != now_kst().year else ""
    return f", 종이(실시 {year}{when.month}월 {when.day}일)"


def saved_answer(run: AssessmentRun, no: int | None) -> dict[str, Any] | None:
    """그 문항에 저장된 응답 (없으면 None)."""
    return next((entry for entry in (run.responses or []) if entry["no"] == no), None)


def seen_count(run: AssessmentRun) -> int:
    """답했거나 건너뛴 문항 수. 먼저 묻는 질문의 응답(번호 0, F23-e)은 문항이 아니라서 세지 않는다."""
    return len([entry for entry in (run.responses or []) if entry["no"] != GATE_NO])


def total_prorated(run: AssessmentRun) -> bool:
    """건너뛴 문항이 있는데 총점이 있으면 비례 환산한 총점이다 (채점 엔진의 무응답 규칙, 2-4 ②-c)."""
    return run.total_score is not None and any(entry.get("skipped") is True for entry in (run.responses or []))


def alert_out(definition: dict[str, Any], alert: RiskAlert, saved: dict[str, Any] | None) -> dict[str, Any]:
    """알림 한 줄과 지금 상태. 알림은 지우지 않는 대신, 그 문항의 지금 답을 보고 상태를 정한다 (2-4 ②-b의 history 덕분에 칸이 따로 필요 없다).
    - 위기 응답 알림: 지금 답도 위기 기준 이상이면 'crisis', 낮췄거나 건너뛰었으면 '답 바뀜 · check'
    - 위기 문항 건너뜀 알림: 언제나 'check'(확인 권장). 나중에 답했으면 '답 바뀜'
    """
    if alert.source == "assessment_item":
        answer_changed = (saved is None or saved.get("skipped") is True
                          or not is_crisis_answer(definition, alert.item_no, saved["value"]))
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


def alert_row(alert: RiskAlert, student: Student, case_id: int | None, run: AssessmentRun | None, acknowledged_by_name: str | None) -> dict[str, Any]:
    """알림 한 줄 (schemas/alert.AlertRowOut) — 홈 알림 내역(4-1)과 머리말 알림 창(F2)이 같은 줄을 쓴다. 상태는 결과 화면과 같은 계산(alert_out)."""
    if run is not None:
        state = alert_out(run.assessment.definition, alert, saved_answer(run, alert.item_no))
        level, answer_changed = state["level"], state["answer_changed"]
    else:  # 검사 밖의 신호(P3 키워드 감지 등)는 아직 없다 — 오면 '위기'로 보여 준다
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
    """알림의 지금 상태 하나만 — 실시가 있으면 그 문항의 지금 답으로(alert_out), 검사 밖의 알림(P3 키워드 감지 등)은 '위기'."""
    run = alert.run
    if run is None:
        return "crisis"
    return alert_out(run.assessment.definition, alert, saved_answer(run, alert.item_no))["level"]


def acknowledger_names(db: Session, alerts: list[RiskAlert]) -> dict[int, str]:
    """확인한 상담사 번호 → 이름. 화면에 '김서연 확인'이라고 쓰려고 (알림 표엔 번호만 있다)."""
    ids = {alert.acknowledged_by for alert in alerts if alert.acknowledged_by is not None}
    if not ids:
        return {}
    return {counselor.id: counselor.name for counselor in db.query(Counselor).filter(Counselor.id.in_(list(ids))).all()}
