"""검사 실시 API. 시작, 문항 조회, 응답 저장, 제출, 결과와 이력 조회."""

from datetime import date, datetime, time
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import func
from sqlalchemy.orm import Session

from ..core.clock import now_kst
from ..database import get_db
from ..deps import (
    claim_student,
    get_current_counselor,
    get_my_run,
    get_my_student,
    get_open_run,
    mine_or_unassigned,
    usable_assessments,
)
from ..models import (
    Assessment,
    AssessmentRun,
    AuditLog,
    Counselor,
    DrawingRecord,
    ExternalResult,
    RiskAlert,
    RunCode,
    Student,
)
from ..schemas.run import AnswerIn, GateIn, RunCreate, RunDetail, RunForm, RunOut, StudentRuns
from ..services.run_summary import (
    acknowledger_names,
    administered_suffix,
    alert_out,
    newest_first,
    saved_answer,
    seen_count,
    total_prorated,
)
from ..services.scoring import (
    GATE_NO,
    InvalidResponses,
    administration_modes,
    category_guidance,
    check_answer,
    check_gate_answer,
    check_item,
    counted_items,
    gate_stopped,
    is_crisis_answer,
    is_crisis_item,
    is_risk_answer,
    item_score,
    next_interview_of,
    options_of,
    score,
    scoring_method,
)
from ..services.student_rows import latest_case_of, student_brief
from .drawings import record_out as drawing_out
from .external import result_out

router = APIRouter()

# 연도를 잘못 적은 날짜를 막는다. 시작 화면 날짜 칸의 min과 같은 값
EARLIEST_ADMINISTERED_ON = date(2000, 1, 1)


def find_usable_assessment(db: Session, counselor: Counselor, assessment_id: str) -> Assessment | None:
    """이 상담사가 쓸 수 있는 검사를 찾는다. 없으면 None."""
    return usable_assessments(db, counselor).filter(Assessment.id == assessment_id).first()


def _add_alert(db: Session, run: AssessmentRun, no: int, source: str, detail: str) -> None:
    """같은 실시, 같은 문항에 같은 종류의 알림은 하나만 만든다. 커밋은 호출한 쪽에서 한다."""
    already = (
        db.query(RiskAlert)
        .filter(RiskAlert.run_id == run.id)
        .filter(RiskAlert.item_no == no)
        .filter(RiskAlert.source == source)
        .first()
    )
    if already is not None:
        return
    db.add(
        RiskAlert(
            student_id=run.student_id,
            run_id=run.id,
            item_no=no,
            source=source,
            detail=detail,
            created_at=now_kst(),
        )
    )


def add_crisis_alert(db: Session, run: AssessmentRun, no: int, value: int) -> None:
    """위기 응답 알림을 만든다.

    나중에 답을 바꿔도 알림은 지우지 않는다. 한 번이라도 위기 응답을 했다는 사실은 상담사가 알아야 하므로,
    결과 화면에서 '답 바뀜'으로 낮춰 보여 준다.
    """
    definition = run.assessment.definition
    label = next(option["label"] for option in options_of(definition, no) if option["value"] == value)
    points = f"({value}점)" if scoring_method(definition) == "sum" else ""
    _add_alert(
        db, run, no, "assessment_item", f"{run.assessment.name} {no}번 문항 {label}{points}{administered_suffix(run)}"
    )


def add_skip_alert(db: Session, run: AssessmentRun, no: int) -> None:
    """위기 문항을 건너뛰면 '확인 권장' 알림을 만든다. 그 문항에 이미 알림이 있으면 만들지 않는다."""
    if db.query(RiskAlert).filter(RiskAlert.run_id == run.id, RiskAlert.item_no == no).first() is None:
        _add_alert(
            db, run, no, "crisis_item_skipped", f"{run.assessment.name} {no}번 문항 무응답{administered_suffix(run)}"
        )


def _labels(definition: dict, no: int) -> dict[int, str]:
    """문항의 보기 값과 이름. 문항에 따로 정한 보기가 있으면 그것을 쓴다."""
    return {option["value"]: option["label"] for option in options_of(definition, no)}


def _form_item(item: dict) -> dict:
    """입력 화면에 보낼 문항. options와 followup은 있을 때만 넣는다."""
    out: dict = {"no": item["no"], "text": item["text"]}
    if item.get("options"):
        out["options"] = [{"value": option["value"], "label": option["label"]} for option in item["options"]]
    if item.get("followup"):
        out["followup"] = {"values": item["followup"]["values"], "label": item["followup"]["label"]}
    return out


def _choice_of(saved: dict) -> dict:
    """저장된 응답에서 고른 값만 꺼낸다. {"value": 2} 또는 {"skipped": True}."""
    return {"skipped": True} if saved.get("skipped") is True else {"value": saved.get("value")}


@router.post("/runs", status_code=status.HTTP_201_CREATED, response_model=RunOut)
def start_run(
    run_in: RunCreate,
    counselor: Annotated[Counselor, Depends(get_current_counselor)],
    db: Annotated[Session, Depends(get_db)],
):
    """검사를 시작한다. 담당이 없는 학생이면 시작한 상담사가 담당이 된다."""
    student = db.query(Student).filter(Student.id == run_in.student_id).filter(mine_or_unassigned(counselor)).first()
    if student is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="학생을 찾을 수 없습니다.")
    claim_student(db, student, counselor)
    assessment = find_usable_assessment(db, counselor, run_in.assessment_id)
    if assessment is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="사용할 수 있는 검사가 아닙니다.")
    allowed = administration_modes(assessment.definition)
    if ("paper" if run_in.mode == "paper" else "onscreen") not in allowed:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="이 검사는 종이(면담)로만 실시합니다."
            if run_in.mode != "paper"
            else "이 검사는 화면으로만 실시합니다.",
        )

    if run_in.mode == "paper":
        # 종이 검사는 학생이 답한 날을 실시일로 쓴다. 시각은 알 수 없어 00:00으로 둔다
        today = now_kst().date()
        administered_on = run_in.administered_on or today
        if administered_on > today:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail="실시일은 오늘 이후일 수 없습니다."
            )
        if administered_on < EARLIEST_ADMINISTERED_ON:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail="실시일의 연도를 확인해 주세요. (2000년 이후)"
            )
        started_at = datetime.combine(administered_on, time.min)
    else:
        started_at = now_kst()
    run = AssessmentRun(
        student_id=student.id,
        assessment_id=assessment.id,
        mode=run_in.mode,
        started_at=started_at,
    )
    db.add(run)
    db.commit()
    db.refresh(run)
    return run


@router.get("/runs/{run_id}/form", response_model=RunForm, response_model_exclude_unset=True)
def read_run_form(run: Annotated[AssessmentRun, Depends(get_open_run)]):
    """학생 화면에 보낼 문항. 제출한 검사면 409.

    점수 구간이나 위기 문항 표시가 학생 기기로 나가지 않도록, 정의에서 안내문과 보기, 문항만 골라 보낸다.
    """
    definition = run.assessment.definition
    on_screen = run.mode != "paper"
    # 학생에게 보일 안내문이 따로 있으면(instruction_self) 그것을 쓴다. 빈 글이면 안내문 없이 문항만 보인다
    instruction = (
        definition["instruction_self"] if on_screen and "instruction_self" in definition else definition["instruction"]
    )
    form = {
        "run_id": run.id,
        "instruction": instruction,
        "options": [{"value": option["value"], "label": option["label"]} for option in definition["scale"]],
        "items": [_form_item(item) for item in definition["items"]],
        "answers": [
            {
                "no": saved["no"],
                "value": saved.get("value"),
                "skipped": bool(saved.get("skipped")),
                "note": saved.get("note"),
            }
            for saved in run.responses or []
            if saved["no"] != GATE_NO
        ],
    }
    # 문항보다 먼저 묻는 질문. 이미 저장한 답이 있으면 함께 보낸다
    gate = definition.get("gate")
    if gate is not None:
        saved_gate = saved_answer(run, GATE_NO)
        form["gate"] = {
            "text": gate["text"],
            "continue_values": gate["continue_values"],
            "value": saved_gate["value"] if saved_gate else None,
        }
    return form


def _keep_answer(run: AssessmentRun, no: int, choice: dict, note: str) -> None:
    """응답을 목록에 넣는다. 같은 번호가 있으면 바꾸고, 바뀌기 전 답은 history에 남긴다."""
    previous = next((saved for saved in (run.responses or []) if saved["no"] == no), None)
    answer = {"no": no, **choice}
    if previous is not None and _choice_of(previous) == choice:
        answer["at"] = previous.get("at")
        history = previous.get("history", [])
    else:
        answer["at"] = now_kst().isoformat()
        history = [*previous.get("history", []), {**_choice_of(previous), "at": previous.get("at")}] if previous else []
    if history:
        answer["history"] = history
    if note:
        answer["note"] = note
    others = [saved for saved in (run.responses or []) if saved["no"] != no]
    # JSON 칸은 새 목록을 넣어야 변경이 감지된다
    run.responses = sorted([*others, answer], key=lambda saved: saved["no"])


@router.put("/runs/{run_id}/gate", status_code=status.HTTP_204_NO_CONTENT)
def save_gate(
    gate_in: GateIn,
    run: Annotated[AssessmentRun, Depends(get_open_run)],
    db: Annotated[Session, Depends(get_db)],
):
    """먼저 묻는 질문의 응답을 저장한다.

    답에 따라 문항을 묻지 않고 제출하기도 하는데, 그 실시도 지우지 않고 기록으로 남긴다.
    """
    try:
        check_gate_answer(run.assessment.definition, gate_in.value)
    except InvalidResponses as error:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(error))
    _keep_answer(run, GATE_NO, {"value": gate_in.value}, "")
    db.commit()


@router.put("/runs/{run_id}/answers/{no}", status_code=status.HTTP_204_NO_CONTENT)
def save_answer(
    no: int,
    answer_in: AnswerIn,
    run: Annotated[AssessmentRun, Depends(get_open_run)],
    db: Annotated[Session, Depends(get_db)],
):
    """문항 하나의 응답을 저장한다. 같은 문항을 다시 보내면 바꾸고, 바뀌기 전 답은 history에 남긴다.

    위기 응답이면 바로 상담사 알림을 만든다. 응답과 알림은 한 번에 커밋한다.
    학생 화면이 달라지지 않도록 위기 여부와 상관없이 항상 204를 돌려준다.
    """
    definition = run.assessment.definition
    try:
        if answer_in.skipped:
            check_item(definition, no)
        else:
            # 보기에 없는 값으로 알림이 생기지 않도록 먼저 검사한다
            check_answer(definition, no, answer_in.value)
    except InvalidResponses as error:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(error))

    choice = {"skipped": True} if answer_in.skipped else {"value": answer_in.value}
    _keep_answer(run, no, choice, (answer_in.note or "").strip())

    if answer_in.skipped:
        if is_crisis_item(definition, no):
            add_skip_alert(db, run, no)
    elif is_crisis_answer(definition, no, answer_in.value):
        add_crisis_alert(db, run, no, answer_in.value)
    db.commit()


@router.post("/runs/{run_id}/submit", status_code=status.HTTP_204_NO_CONTENT)
def submit_run(
    run: Annotated[AssessmentRun, Depends(get_open_run)],
    db: Annotated[Session, Depends(get_db)],
):
    """저장된 응답을 채점하고 제출 처리한다. 아직 답하지 않은 문항이 있으면 422.

    건너뛴 문항이 있으면 총점과 구간은 비워 둔다. 점수와 위기 여부는 응답에 넣지 않는다.
    """
    definition = run.assessment.definition
    try:
        result = score(definition, run.responses or [])
    except InvalidResponses as error:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(error))

    run.total_score = result.total
    run.band_label = result.band_label
    run.crisis_flag = result.crisis
    run.finished_at = now_kst()
    values = {saved["no"]: saved["value"] for saved in run.responses if not saved.get("skipped")}
    for no in result.crisis_items:  # 응답을 저장할 때 만든 알림은 다시 만들지 않는다
        add_crisis_alert(db, run, no, values[no])
    for no in result.skipped_items:
        if is_crisis_item(definition, no):
            add_skip_alert(db, run, no)
    db.commit()


def _past_choice_out(labels: dict[int, str], old: dict) -> dict:
    """바뀌기 전 답 하나."""
    skipped = old.get("skipped") is True
    return {
        "value": None if skipped else old.get("value"),
        "label": None if skipped else labels.get(old.get("value")),
        "skipped": skipped,
        "at": old.get("at"),
    }


def _item_out(definition: dict, labels: dict[int, str], item: dict, saved: dict | None, counted: set[int]) -> dict:
    """결과 화면의 문항 한 줄. counted는 점수가 총점에 들어간 문항 번호."""
    answered = saved is not None and saved.get("skipped") is not True
    if saved is None:
        status_ = "unanswered"
    else:
        status_ = "answered" if answered else "skipped"
    return {
        "no": item["no"],
        "text": item["text"],
        "crisis_item": is_crisis_item(definition, item["no"]),
        "status": status_,
        "value": saved["value"] if answered else None,
        "label": labels.get(saved["value"]) if answered else None,
        "score": item_score(definition, item["no"], saved["value"])
        if answered and scoring_method(definition) == "sum"
        else None,
        "group": item.get("group"),  # 묶음 이름. 이름이 같은 문항끼리는 가장 높은 점수 하나만 총점에 들어간다
        "counted": item["no"] in counted,
        "risk": answered and is_risk_answer(definition, item["no"], saved["value"]),
        "note": saved.get("note") if saved else None,
        "answered_at": saved.get("at") if saved else None,
        "history": [_past_choice_out(labels, old) for old in saved.get("history", [])] if saved else [],
    }


def _gate_out(definition: dict, saved: dict | None, finished: bool) -> dict | None:
    """결과 화면에 보일 '먼저 묻는 질문'의 응답. 그런 질문이 없는 검사면 None."""
    gate = definition.get("gate")
    if gate is None or (saved is None and finished):
        return None
    labels = {option["value"]: option["label"] for option in definition["scale"]}
    return {
        "text": gate["text"],
        "status": "answered" if saved is not None else "unanswered",
        "value": saved["value"] if saved else None,
        "label": labels.get(saved["value"]) if saved else None,
        "answered_at": saved.get("at") if saved else None,
        "history": [_past_choice_out(labels, old) for old in saved.get("history", [])] if saved else [],
    }


def _next_interview(db: Session, counselor: Counselor, run: AssessmentRun, alert: dict) -> dict | None:
    """위기 응답 뒤에 이어서 할 면담 검사.

    위기 규칙에 next_interview가 있고, 응답이 그대로이고, 이 상담사가 그 검사를 쓸 수 있을 때만 준다.
    이미 그 면담을 했으면 가장 최근 결과를 함께 준다.
    """
    if alert["source"] != "assessment_item" or alert["level"] != "crisis":
        return None
    target_id = next_interview_of(run.assessment.definition, alert["item_no"])
    target = find_usable_assessment(db, counselor, target_id) if target_id is not None else None
    if target is None:
        return None
    done = (
        db.query(AssessmentRun)
        .filter(
            AssessmentRun.student_id == run.student_id,
            AssessmentRun.assessment_id == target.id,
            AssessmentRun.finished_at.is_not(None),
        )
        # 종이 검사는 시각이 00:00이라 날짜로만 비교한다
        .filter(func.date(AssessmentRun.started_at) >= run.started_at.date().isoformat())
        .order_by(*newest_first())
        .first()
    )
    return {
        "assessment_id": target.id,
        "name": target.name,
        "run_id": done.id if done else None,
        "band_label": done.band_label if done else None,
        "administered_on": done.started_at.date() if done else None,
    }


@router.get("/runs/{run_id}", response_model=RunDetail)
def read_run(
    run: Annotated[AssessmentRun, Depends(get_my_run)],
    counselor: Annotated[Counselor, Depends(get_current_counselor)],
    db: Annotated[Session, Depends(get_db)],
):
    """상담사가 보는 검사 결과. 제출 전이면 지금까지의 응답을 보여 준다. 열람 기록을 남긴다."""
    definition = run.assessment.definition
    scoring = definition["scoring"]
    summed = scoring_method(definition) == "sum"
    saved = {entry["no"]: entry for entry in (run.responses or [])}
    item_scores = (
        {
            no: item_score(definition, no, entry["value"])
            for no, entry in saved.items()
            if entry.get("skipped") is not True
        }
        if summed
        else {}
    )
    counted = set(counted_items(definition, item_scores)) if summed else set()
    if summed:
        band = next((band for band in scoring["bands"] if band["label"] == run.band_label), None)
        guidance = band.get("guidance") if band else None
    else:
        guidance = category_guidance(definition, run.band_label)
    alerts = db.query(RiskAlert).filter(RiskAlert.run_id == run.id).order_by(RiskAlert.created_at, RiskAlert.id).all()
    names = acknowledger_names(db, alerts)
    latest_case = latest_case_of(run.student)
    result = {
        "id": run.id,
        "student": {**student_brief(run.student), "case_id": latest_case.id if latest_case else None},
        "assessment": {
            "id": run.assessment.id,
            "name": run.assessment.name,
            "full_name": definition.get("full_name"),
            "version": run.assessment.version,
            "cutoff": scoring.get("cutoff"),
            "scoring": "sum" if summed else "category",
            "source": definition.get("print_source") or run.assessment.license_note,
        },
        "mode": run.mode,
        "started_at": run.started_at,
        "finished_at": run.finished_at,
        "total_score": run.total_score,
        "max_score": scoring.get("max_score"),
        "total_prorated": total_prorated(run),
        "band_label": run.band_label,
        "band_guidance": guidance,
        "cutoff_note": scoring.get("cutoff_note") or scoring.get("basis_note"),
        "crisis_flag": run.crisis_flag,
        "items": [
            _item_out(definition, _labels(definition, item["no"]), item, saved.get(item["no"]), counted)
            for item in definition["items"]
        ],
        "gate": _gate_out(definition, saved.get(GATE_NO), run.finished_at is not None),
        "stopped": gate_stopped(definition, run.responses),
        "alerts": [
            {
                **alert_out(definition, alert, saved.get(alert.item_no)),
                "acknowledged_by_name": names.get(alert.acknowledged_by),
            }
            for alert in alerts
        ],
    }
    for alert in result["alerts"]:
        alert["next_interview"] = _next_interview(db, counselor, run, alert)
    db.add(AuditLog(counselor_id=counselor.id, action="view_run", target_type="run", target_id=run.id))
    db.commit()
    return result


@router.get("/students/{student_id}/runs", response_model=StudentRuns)
def list_student_runs(
    student: Annotated[Student, Depends(get_my_student)],
    counselor: Annotated[Counselor, Depends(get_current_counselor)],
    db: Annotated[Session, Depends(get_db)],
):
    """학생별 검사 이력. 외부 검사 결과와 그림검사 기록도 함께 준다. 열람 기록을 남긴다."""
    runs = db.query(AssessmentRun).filter(AssessmentRun.student_id == student.id).order_by(*newest_first()).all()
    alerts_by_run: dict[int, list[RiskAlert]] = {run.id: [] for run in runs}
    for alert in db.query(RiskAlert).filter(RiskAlert.run_id.in_(list(alerts_by_run))).all():
        alerts_by_run[alert.run_id].append(alert)

    rows = []
    for run in runs:
        definition = run.assessment.definition
        alerts = [alert_out(definition, alert, saved_answer(run, alert.item_no)) for alert in alerts_by_run[run.id]]
        levels = {alert["level"] for alert in alerts}
        rows.append(
            {
                "id": run.id,
                "assessment": {
                    "id": run.assessment.id,
                    "name": run.assessment.name,
                    "full_name": definition.get("full_name"),
                    "version": run.assessment.version,
                    "cutoff": definition["scoring"].get("cutoff"),
                    "scoring": "category" if scoring_method(definition) == "category" else "sum",
                    "source": definition.get("print_source") or run.assessment.license_note,
                },
                "mode": run.mode,
                "started_at": run.started_at,
                "finished_at": run.finished_at,
                "total_score": run.total_score,
                "max_score": definition["scoring"].get("max_score"),
                "total_prorated": total_prorated(run),
                "band_label": run.band_label,
                "crisis_flag": run.crisis_flag,
                "alert_level": "crisis" if "crisis" in levels else ("check" if levels else None),
                "alert_items": sorted({alert["item_no"] for alert in alerts if alert["item_no"] is not None}),
                "seen_count": seen_count(run),
                "item_count": len(definition["items"]),
            }
        )
    outside = (
        db.query(ExternalResult)
        .filter(ExternalResult.student_id == student.id)
        .order_by(ExternalResult.administered_at.desc(), ExternalResult.id.desc())
        .all()
    )
    drawings = (
        db.query(DrawingRecord)
        .filter(DrawingRecord.student_id == student.id)
        .order_by(DrawingRecord.tested_on.desc(), DrawingRecord.id.desc())
        .all()
    )
    recorders = {one.recorded_by for one in outside} | {one.counselor_id for one in drawings}
    names = (
        {row.id: row.name for row in db.query(Counselor).filter(Counselor.id.in_(recorders)).all()} if recorders else {}
    )
    db.add(AuditLog(counselor_id=counselor.id, action="list_runs", target_type="student", target_id=student.id))
    db.commit()
    latest = latest_case_of(student)
    return {
        "student": {**student_brief(student), "case_id": latest.id if latest else None},
        "runs": rows,
        "external_results": [result_out(one, names.get(one.recorded_by)) for one in outside],
        "drawing_records": [drawing_out(one, names.get(one.counselor_id)) for one in drawings],
    }


@router.delete("/runs/{run_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_run(
    run: Annotated[AssessmentRun, Depends(get_open_run)],
    counselor: Annotated[Counselor, Depends(get_current_counselor)],
    db: Annotated[Session, Depends(get_db)],
):
    """잘못 시작한 실시를 지운다. 응답이 하나라도 저장됐거나 알림이 있으면 409.

    확인하고 지우는 사이에 학생 기기가 답을 저장할 수 있어서, 조건 검사와 삭제를 SQL 한 문장으로 한다.
    """
    # run_codes가 이 실시를 참조하므로 먼저 지운다
    db.query(RunCode).filter(RunCode.run_id == run.id).delete(synchronize_session=False)
    deleted = (
        db.query(AssessmentRun)
        .filter(AssessmentRun.id == run.id, AssessmentRun.finished_at.is_(None), AssessmentRun.responses.is_(None))
        .filter(~db.query(RiskAlert.id).filter(RiskAlert.run_id == run.id).exists())
        .delete(synchronize_session=False)
    )
    if deleted == 0:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="답이 저장된 검사는 삭제할 수 없습니다. 이어서 입력하거나 그대로 두세요.",
        )
    db.add(AuditLog(counselor_id=counselor.id, action="delete_run", target_type="run", target_id=run.id))
    db.commit()
