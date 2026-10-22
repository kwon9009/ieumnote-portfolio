"""검사 실시 주소 — 시작하기, 학생 화면용 문항, 문항마다 저장, 제출, 상담사용 결과, 학생별 검사 이력. 자기 학생의 검사만 다룬다."""
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from ..core.clock import now_kst
from ..database import get_db
from ..deps import get_current_counselor, get_my_run, get_my_student, get_open_run, usable_assessments  # get_open_run: '내 학생의 검사'이고 아직 제출 전일 때만 (아니면 404 · 409)
from ..models import Assessment, AssessmentRun, AuditLog, Counselor, RiskAlert, Student
from ..schemas.run import AnswerIn, RunCreate, RunDetail, RunForm, RunOut, StudentRuns
from ..services.scoring import (InvalidResponses, check_answer, check_item, is_crisis_answer, is_crisis_item, item_score,
                                score)

router = APIRouter()


def find_usable_assessment(db: Session, counselor: Counselor, assessment_id: str) -> Assessment | None:
    """이 상담사가 지금 쓸 수 있는 검사 하나 (조건은 deps.usable_assessments — 검사 목록과 같은 조건). 아니면 None."""
    return usable_assessments(db, counselor).filter(Assessment.id == assessment_id).first()


def _add_alert(db: Session, run: AssessmentRun, no: int, source: str, detail: str) -> None:
    """알림 한 줄을 더한다(커밋은 부른 쪽이 응답 · 결과와 함께). 같은 실시 · 같은 문항 · 같은 종류면 한 번만."""
    already = (
        db.query(RiskAlert)
        .filter(RiskAlert.run_id == run.id)
        .filter(RiskAlert.item_no == no)
        .filter(RiskAlert.source == source)
        .first()
    )
    if already is not None:
        return
    db.add(RiskAlert(
        student_id=run.student_id,
        run_id=run.id,
        item_no=no,
        source=source,
        detail=detail,
        created_at=now_kst(),  # 한국 시간 — 표의 기본값(DB 시계)은 UTC라 직접 넣는다
    ))


def add_crisis_alert(db: Session, run: AssessmentRun, no: int, value: int) -> None:
    """위기 응답 알림(빨강). 예: "PHQ-A 9번 문항 · 며칠 동안 (1점)".

    답을 위기 아님으로 바꿔도 지우지 않는다 — 위기 응답을 한 번이라도 했다는 사실은 상담사가 알아야 한다.
    대신 결과 화면이 응답 기록(history)을 보고 '답 바뀜'으로 낮춰 보여 준다 (2-4 ③).
    """
    label = next(option["label"] for option in run.assessment.definition["scale"] if option["value"] == value)
    _add_alert(db, run, no, "assessment_item", f"{run.assessment.name} {no}번 문항 · {label} ({value}점)")


def add_skip_alert(db: Session, run: AssessmentRun, no: int) -> None:
    """위기 문항을 건너뛰면 '확인 권장' 알림(주황) — 그 질문을 피했다는 것도 신호다 (2-4 ②-b).
    그 문항에 이미 알림이 있으면(위기 응답을 했다가 건너뛴 경우) 더하지 않는다 — 한 문항에 알림을 겹쳐 쌓지 않게."""
    if db.query(RiskAlert).filter(RiskAlert.run_id == run.id, RiskAlert.item_no == no).first() is None:
        _add_alert(db, run, no, "crisis_item_skipped", f"{run.assessment.name} {no}번 문항 · 응답하지 않음")


def _choice_of(saved: dict) -> dict:
    """저장된 응답에서 '무엇을 골랐나'만 꺼낸다 — {"value": 2} 또는 {"skipped": True}."""
    return {"skipped": True} if saved.get("skipped") is True else {"value": saved.get("value")}


@router.post("/runs", status_code=status.HTTP_201_CREATED, response_model=RunOut)
def start_run(
    run_in: RunCreate,
    counselor: Annotated[Counselor, Depends(get_current_counselor)],
    db: Annotated[Session, Depends(get_db)],
):
    """내 학생에게 검사를 하나 시작한다. 응답 · 점수는 비어 있고, 문항마다 저장한 뒤 제출하면 채워진다."""
    student = (
        db.query(Student)
        .filter(Student.id == run_in.student_id)
        .filter(Student.counselor_id == counselor.id)  # 권한 필터는 DB에서 - 내 학생일 때만 찾아진다
        .first()
    )
    if student is None:  # 없는 학생이든 남의 학생이든 똑같이 404
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="학생을 찾을 수 없습니다.")
    assessment = find_usable_assessment(db, counselor, run_in.assessment_id)
    if assessment is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="사용할 수 있는 검사가 아닙니다.")

    run = AssessmentRun(
        student_id=student.id,
        assessment_id=assessment.id,
        mode=run_in.mode,
        started_at=now_kst(),  # 시작 시각은 서버가 정한다 (한국 시간)
    )
    db.add(run)
    db.commit()
    db.refresh(run)  # DB가 채운 값(id 등)을 다시 읽어 온다
    return run


@router.get("/runs/{run_id}/form", response_model=RunForm)
def read_run_form(run: Annotated[AssessmentRun, Depends(get_open_run)]):
    """학생 화면용 문항. 정의를 통째로 넘기지 않고, 안내문 · 보기 · 문항 글만 골라 새로 만든다. 제출한 검사면 409.

    검사 이름 · 점수 구간 · 위기 규칙 · 위기 문항 표시 · 상담사 안내는 학생 화면에 갈 이유가 없다.
    데이터가 가지 않으면 화면 코드가 실수로 반응할 일도 없다 (DEV_FLOW 2-4 '학생 화면 무반응 원칙').
    이미 저장한 답도 함께 준다 — 새로고침하거나 뒤로 갔다 와도 이어서 열 수 있게 (2-5 ②-b). 학생이 고른 것 그대로만.
    """
    definition = run.assessment.definition
    return {
        "run_id": run.id,
        "instruction": definition["instruction"],
        "options": [{"value": option["value"], "label": option["label"]} for option in definition["scale"]],
        "items": [{"no": item["no"], "text": item["text"]} for item in definition["items"]],
        "answers": [
            {"no": saved["no"], "value": saved.get("value"), "skipped": bool(saved.get("skipped")), "note": saved.get("note")}
            for saved in run.responses or []
        ],
    }


@router.put("/runs/{run_id}/answers/{no}", status_code=status.HTTP_204_NO_CONTENT)
def save_answer(
    no: int,
    answer_in: AnswerIn,
    run: Annotated[AssessmentRun, Depends(get_open_run)],
    db: Annotated[Session, Depends(get_db)],
):
    """문항 하나의 응답(고른 보기 또는 건너뛰기)을 저장한다. 같은 문항을 다시 보내면 바꾸고, 바뀌기 전 답은 기록(history)에 남긴다.
    위기 문항에 위기 기준 이상이면 그 순간 상담사 알림(빨강), 위기 문항을 건너뛰면 '확인 권장'(주황).

    돌려주는 것은 언제나 204(내용 없음) — 위기든 아니든 학생 화면이 받는 답은 똑같다 (학생 화면 무반응 원칙).
    응답 저장과 알림 생성은 한 번에 커밋한다 — 둘 다 되거나 둘 다 안 된다.
    """
    definition = run.assessment.definition
    try:
        if answer_in.skipped:
            check_item(definition, no)
        else:
            check_answer(definition, no, answer_in.value)  # 위기 판단보다 먼저 — 보기에 없는 값으로 알림이 생기면 안 된다
    except InvalidResponses as error:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(error))

    choice = {"skipped": True} if answer_in.skipped else {"value": answer_in.value}  # 이번에 고른 것
    previous = next((saved for saved in (run.responses or []) if saved["no"] == no), None)
    answer = {"no": no, **choice}
    if previous is not None and _choice_of(previous) == choice:
        answer["at"] = previous.get("at")  # 같은 답을 다시 보냄(한 줄만 고친 경우 등) — 고른 시각은 처음 그대로
        history = previous.get("history", [])
    else:
        answer["at"] = now_kst().isoformat()  # 이 답을 고른 시각 (한국 시간) — 문항별로 걸린 시간을 볼 수 있다
        history = [*previous.get("history", []), {**_choice_of(previous), "at": previous.get("at")}] if previous else []
    if history:
        answer["history"] = history  # 바뀌기 전 답들 — 종이 검사지의 '지운 흔적'
    note = (answer_in.note or "").strip()
    if note:
        answer["note"] = note
    others = [saved for saved in (run.responses or []) if saved["no"] != no]
    run.responses = sorted([*others, answer], key=lambda saved: saved["no"])  # 새 목록으로 바꿔 넣어야 JSON 칸의 변경이 DB에 반영된다

    if answer_in.skipped:
        if is_crisis_item(definition, no):
            add_skip_alert(db, run, no)
    elif is_crisis_answer(definition, no, answer_in.value):  # 채점 엔진과 같은 위기 판단 (2-2)
        add_crisis_alert(db, run, no, answer_in.value)
    db.commit()


@router.post("/runs/{run_id}/submit", status_code=status.HTTP_204_NO_CONTENT)
def submit_run(
    run: Annotated[AssessmentRun, Depends(get_open_run)],
    db: Annotated[Session, Depends(get_db)],
):
    """제출: 저장된 응답을 채점 엔진(2-2)으로 채점해 결과를 남긴다. 돌려주는 것은 204 — 점수도 위기 여부도 학생 쪽으로 가지 않는다.

    결과 저장과 위기 알림은 한 번에 커밋한다. 모든 문항이 '답함' 또는 '건너뜀'이어야 하고, 아직 안 본 문항이 있으면 422.
    건너뛴 문항이 있으면 총점 · 구간은 비워 둔다(산출 불가) — 채점 엔진 규칙.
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
    for no in result.crisis_items:  # 안전망: 문항마다 저장할 때 알림이 이미 갔다면 알아서 건너뛴다
        add_crisis_alert(db, run, no, values[no])
    for no in result.skipped_items:  # 안전망: 건너뛴 위기 문항도 마찬가지
        if is_crisis_item(definition, no):
            add_skip_alert(db, run, no)
    db.commit()


def _past_choice_out(labels: dict[int, str], old: dict) -> dict:
    """바뀌기 전 답 하나를 화면용으로 — 보기 이름을 붙인다."""
    skipped = old.get("skipped") is True
    return {
        "value": None if skipped else old.get("value"),
        "label": None if skipped else labels.get(old.get("value")),
        "skipped": skipped,
        "at": old.get("at"),
    }


def _item_out(definition: dict, labels: dict[int, str], item: dict, saved: dict | None) -> dict:
    """결과 화면의 문항 한 줄: 답함 · 건너뜀 · 아직 안 봄, 보기 이름 · 점수, 한 줄, 고른 시각, 바뀌기 전 답들."""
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
        "score": item_score(definition, item["no"], saved["value"]) if answered else None,  # 채점 엔진과 같은 문항 점수
        "note": saved.get("note") if saved else None,
        "answered_at": saved.get("at") if saved else None,
        "history": [_past_choice_out(labels, old) for old in saved.get("history", [])] if saved else [],
    }


def _alert_out(definition: dict, alert: RiskAlert, saved: dict | None) -> dict:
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


def _total_prorated(run: AssessmentRun) -> bool:
    """건너뛴 문항이 있는데 총점이 있으면 비례 환산한 총점이다 (채점 엔진의 무응답 규칙, 2-4 ②-c). 결과 · 이력이 같이 쓴다."""
    return run.total_score is not None and any(entry.get("skipped") is True for entry in (run.responses or []))


@router.get("/runs/{run_id}", response_model=RunDetail)
def read_run(
    run: Annotated[AssessmentRun, Depends(get_my_run)],
    counselor: Annotated[Counselor, Depends(get_current_counselor)],  # 같은 요청 안에서는 한 번만 실행된다 (get_my_run이 이미 부른 것을 다시 씀)
    db: Annotated[Session, Depends(get_db)],
):
    """상담사용 결과 — 문항별 응답 · 점수 · 한 줄 · 바뀐 기록, 총점(환산 여부) · 구간 · 안내, 위기 알림과 지금 상태.
    제출 전이어도 볼 수 있다(지금까지의 응답 — 진행 중에 온 위기 알림을 확인할 때). 자기 학생의 검사가 아니면 404.

    열면 열람 기록을 한 줄 남긴다(view_run) — 검사 결과도 민감정보라서 (1-6과 같은 원칙). 404면 여기까지 오지 않으니 기록도 없다.
    """
    definition = run.assessment.definition
    labels = {option["value"]: option["label"] for option in definition["scale"]}
    saved = {entry["no"]: entry for entry in (run.responses or [])}
    band = next((band for band in definition["scoring"]["bands"] if band["label"] == run.band_label), None)
    alerts = db.query(RiskAlert).filter(RiskAlert.run_id == run.id).order_by(RiskAlert.created_at, RiskAlert.id).all()
    result = {
        "id": run.id,
        "student": {"id": run.student.id, "display_code": run.student.display_code, "grade": run.student.grade},
        "assessment": {"id": run.assessment.id, "name": run.assessment.name,
                       "full_name": definition.get("full_name"), "version": run.assessment.version},
        "mode": run.mode,
        "started_at": run.started_at,
        "finished_at": run.finished_at,
        "total_score": run.total_score,
        "max_score": definition["scoring"]["max_score"],
        "total_prorated": _total_prorated(run),
        "band_label": run.band_label,
        "band_guidance": band.get("guidance") if band else None,
        "cutoff_note": definition["scoring"].get("cutoff_note"),
        "crisis_flag": run.crisis_flag,
        "items": [_item_out(definition, labels, item, saved.get(item["no"])) for item in definition["items"]],
        "alerts": [_alert_out(definition, alert, saved.get(alert.item_no)) for alert in alerts],
    }
    db.add(AuditLog(counselor_id=counselor.id, action="view_run", target_type="run", target_id=run.id))  # 열람 기록
    db.commit()
    return result


@router.get("/students/{student_id}/runs", response_model=StudentRuns)
def list_student_runs(
    student: Annotated[Student, Depends(get_my_student)],
    counselor: Annotated[Counselor, Depends(get_current_counselor)],
    db: Annotated[Session, Depends(get_db)],
):
    """학생별 검사 이력 — 최근에 시작한 것부터. 줄마다 총점 · 구간 · 환산 여부 · 알림의 지금 상태 · 어디까지 했는지.
    알림 상태는 결과(read_run)와 같은 함수(_alert_out)로 정한다 — 목록과 결과가 다르게 말하는 일이 없게.

    점수 요약도 민감정보라 열람 기록을 남긴다(list_runs). 남의 학생 · 없는 학생이면 404이고 기록도 없다.
    """
    runs = (
        db.query(AssessmentRun)
        .filter(AssessmentRun.student_id == student.id)
        .order_by(AssessmentRun.started_at.desc(), AssessmentRun.id.desc())  # 같은 시각이면 나중에 만든 것이 위로
        .all()
    )
    alerts_by_run: dict[int, list[RiskAlert]] = {run.id: [] for run in runs}
    for alert in db.query(RiskAlert).filter(RiskAlert.run_id.in_(list(alerts_by_run))).all():  # 알림은 한 번에 불러와 실시별로 나눈다
        alerts_by_run[alert.run_id].append(alert)

    rows = []
    for run in runs:
        definition = run.assessment.definition
        saved = {entry["no"]: entry for entry in (run.responses or [])}
        alerts = [_alert_out(definition, alert, saved.get(alert.item_no)) for alert in alerts_by_run[run.id]]
        levels = {alert["level"] for alert in alerts}
        rows.append({
            "id": run.id,
            "assessment": {"id": run.assessment.id, "name": run.assessment.name,
                           "full_name": definition.get("full_name"), "version": run.assessment.version},
            "mode": run.mode,
            "started_at": run.started_at,
            "finished_at": run.finished_at,
            "total_score": run.total_score,
            "max_score": definition["scoring"]["max_score"],
            "total_prorated": _total_prorated(run),
            "band_label": run.band_label,
            "crisis_flag": run.crisis_flag,
            "alert_level": "crisis" if "crisis" in levels else ("check" if levels else None),  # 위기 > 확인 권장 > 없음
            "alert_items": sorted({alert["item_no"] for alert in alerts if alert["item_no"] is not None}),
            "seen_count": len(saved),
            "item_count": len(definition["items"]),
        })
    db.add(AuditLog(counselor_id=counselor.id, action="list_runs", target_type="student", target_id=student.id))  # 열람 기록
    db.commit()
    return {"student": {"id": student.id, "display_code": student.display_code, "grade": student.grade}, "runs": rows}
