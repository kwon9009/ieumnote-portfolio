"""검사 실시 주소 — 시작하기, 학생 화면용 문항, 문항마다 저장, 제출, 상담사용 결과, 학생별 검사 이력. 자기 학생의 검사만 다룬다."""
from datetime import date, datetime, time
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import func
from sqlalchemy.orm import Session

from ..core.clock import now_kst
from ..database import get_db
from ..deps import claim_student, get_current_counselor, get_my_run, get_my_student, get_open_run, mine_or_unassigned, usable_assessments  # get_open_run: '내 학생의 검사'이고 아직 제출 전일 때만 (아니면 404 · 409)
from ..models import Assessment, AssessmentRun, AuditLog, Counselor, DrawingRecord, ExternalResult, RiskAlert, RunCode, Student
from ..services.scoring import administration_modes
from ..schemas.run import AnswerIn, GateIn, RunCreate, RunDetail, RunForm, RunOut, StudentRuns
from ..services.run_summary import (acknowledger_names, administered_suffix, alert_out, newest_first, saved_answer, seen_count,
                                    total_prorated)  # 결과와 이력, 대시보드가 같이 쓰는 요약 계산
from ..services.student_rows import latest_case_of, student_brief
from .drawings import record_out as drawing_out  # 그림검사 기록 한 건을 화면용으로 (F18-d)
from .external import result_out  # 외부 검사 결과 한 건을 화면용으로 (F10)
from ..services.scoring import (GATE_NO, InvalidResponses, category_guidance, check_answer, check_gate_answer, check_item, counted_items, gate_stopped,
                                is_crisis_answer, is_crisis_item, is_risk_answer, item_score, next_interview_of, options_of, score, scoring_method)

router = APIRouter()

EARLIEST_ADMINISTERED_ON = date(2000, 1, 1)  # 종이 실시일의 하한 — 연도 오타(2026 → 0226)를 잡는다. 시작 화면 날짜 칸의 min과 같은 값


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
    """위기 응답 알림(빨강). 예: "PHQ-A 9번 문항 며칠 동안(1점)".

    답을 위기 아님으로 바꿔도 지우지 않는다 — 위기 응답을 한 번이라도 했다는 사실은 상담사가 알아야 한다.
    대신 결과 화면이 응답 기록(history)을 보고 '답 바뀜'으로 낮춰 보여 준다 (2-4 ③).
    """
    definition = run.assessment.definition
    label = next(option["label"] for option in options_of(definition, no) if option["value"] == value)  # 그 문항의 보기 이름 (F23-a)
    points = f"({value}점)" if scoring_method(definition) == "sum" else ""  # 위험 구분 채점은 점수가 없어 보기 이름만 적는다
    _add_alert(db, run, no, "assessment_item", f"{run.assessment.name} {no}번 문항 {label}{points}{administered_suffix(run)}")


def add_skip_alert(db: Session, run: AssessmentRun, no: int) -> None:
    """위기 문항을 건너뛰면 '확인 권장' 알림(주황) — 그 질문을 피했다는 것도 신호다 (2-4 ②-b).
    그 문항에 이미 알림이 있으면(위기 응답을 했다가 건너뛴 경우) 더하지 않는다 — 한 문항에 알림을 겹쳐 쌓지 않게."""
    if db.query(RiskAlert).filter(RiskAlert.run_id == run.id, RiskAlert.item_no == no).first() is None:
        _add_alert(db, run, no, "crisis_item_skipped", f"{run.assessment.name} {no}번 문항 무응답{administered_suffix(run)}")


def _labels(definition: dict, no: int) -> dict[int, str]:
    """문항의 보기 값마다의 이름. 문항만의 보기가 있으면 그것으로 (F23-a)."""
    return {option["value"]: option["label"] for option in options_of(definition, no)}


def _form_item(item: dict) -> dict:
    """입력 화면용 문항 한 줄: 번호와 글. 문항만의 보기(options)와 덧붙여 적는 말의 물음(followup)은 있을 때만 싣는다 (F23-a, 종이 면담 전용 검사)."""
    out: dict = {"no": item["no"], "text": item["text"]}
    if item.get("options"):
        out["options"] = [{"value": option["value"], "label": option["label"]} for option in item["options"]]
    if item.get("followup"):
        out["followup"] = {"values": item["followup"]["values"], "label": item["followup"]["label"]}
    return out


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
        .filter(mine_or_unassigned(counselor))  # 권한 필터는 DB에서 - 내 학생 또는 담당 없는 학생일 때만 찾아진다 (결정 17)
        .first()
    )
    if student is None:  # 없는 학생이든 남의 학생이든 똑같이 404
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="학생을 찾을 수 없습니다.")
    claim_student(db, student, counselor)  # 담당 없는 학생이면 검사를 시작하는 내가 담당이 된다 — 아래 commit에 같이 실린다
    assessment = find_usable_assessment(db, counselor, run_in.assessment_id)
    if assessment is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="사용할 수 있는 검사가 아닙니다.")
    allowed = administration_modes(assessment.definition)   # 허용 실시 방식 (F18-c, 결정 89) — 화면 대신 종이로만 하는 검사가 있다
    if ("paper" if run_in.mode == "paper" else "onscreen") not in allowed:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                            detail="이 검사는 종이(면담)로만 실시합니다." if run_in.mode != "paper" else "이 검사는 화면으로만 실시합니다.")

    if run_in.mode == "paper":
        # 종이 입력(4-2-b): 학생이 답한 날을 실시일로 — 시각은 모르니 00:00. 입력(채점)한 시각은 제출 때 finished_at에 남는다
        today = now_kst().date()
        administered_on = run_in.administered_on or today
        if administered_on > today:
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail="실시일은 오늘 이후일 수 없습니다.")
        if administered_on < EARLIEST_ADMINISTERED_ON:
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail="실시일의 연도를 확인해 주세요. (2000년 이후)")
        started_at = datetime.combine(administered_on, time.min)
    else:
        started_at = now_kst()  # 화면 실시: 시작 시각은 서버가 정한다 (한국 시간)
    run = AssessmentRun(
        student_id=student.id,
        assessment_id=assessment.id,
        mode=run_in.mode,
        started_at=started_at,
    )
    db.add(run)
    db.commit()
    db.refresh(run)  # DB가 채운 값(id 등)을 다시 읽어 온다
    return run


@router.get("/runs/{run_id}/form", response_model=RunForm, response_model_exclude_unset=True)  # exclude_unset: 문항만의 보기와 덧붙이는 말이 없는 문항은 번호와 글만 나간다(F23-a)
def read_run_form(run: Annotated[AssessmentRun, Depends(get_open_run)]):
    """학생 화면용 문항. 정의를 통째로 넘기지 않고, 안내문 · 보기 · 문항 글만 골라 새로 만든다. 제출한 검사면 409.

    검사 이름 · 점수 구간 · 위기 규칙 · 위기 문항 표시 · 상담사 안내는 학생 화면에 갈 이유가 없다.
    데이터가 가지 않으면 화면 코드가 실수로 반응할 일도 없다 (DEV_FLOW 2-4 '학생 화면 무반응 원칙').
    이미 저장한 답도 함께 준다 — 새로고침하거나 뒤로 갔다 와도 이어서 열 수 있게 (2-5 ②-b). 학생이 고른 것 그대로만.
    """
    definition = run.assessment.definition
    on_screen = run.mode != "paper"
    # 화면 실시의 학생 화면에는 학생에게 하는 말을 보인다 (F23-e): 정의에 instruction_self가 있으면 그것을(빈 글이면 안내문 없이 문항만), 없으면 instruction을
    instruction = definition["instruction_self"] if on_screen and "instruction_self" in definition else definition["instruction"]
    form = {
        "run_id": run.id,
        "instruction": instruction,
        "options": [{"value": option["value"], "label": option["label"]} for option in definition["scale"]],
        "items": [_form_item(item) for item in definition["items"]],
        "answers": [
            {"no": saved["no"], "value": saved.get("value"), "skipped": bool(saved.get("skipped")), "note": saved.get("note")}
            for saved in run.responses or [] if saved["no"] != GATE_NO  # 먼저 묻는 질문의 응답은 아래 gate에 따로 싣는다
        ],
    }
    # 먼저 묻는 질문 (F23-e): 문항보다 먼저 묻는다. 화면 실시의 학생 화면과 종이 응답 입력 화면이 함께 쓴다. 이미 저장한 답이 있으면 같이 준다(이어서 열 때).
    # 이어서 묻는 값이 아니면 문항을 묻지 않고 제출한다. 그 실시도 기록으로 남는다
    gate = definition.get("gate")
    if gate is not None:
        saved_gate = saved_answer(run, GATE_NO)
        form["gate"] = {"text": gate["text"], "continue_values": gate["continue_values"], "value": saved_gate["value"] if saved_gate else None}
    return form


def _keep_answer(run: AssessmentRun, no: int, choice: dict, note: str) -> None:
    """응답 하나를 응답 목록에 넣는다. 같은 번호가 있으면 바꾸고, 바뀌기 전 답은 기록(history)에 남긴다. 커밋은 부른 쪽이 한다.
    문항의 응답(save_answer)과 먼저 묻는 질문의 응답(save_gate, 번호 0)이 같이 쓴다."""
    previous = next((saved for saved in (run.responses or []) if saved["no"] == no), None)
    answer = {"no": no, **choice}
    if previous is not None and _choice_of(previous) == choice:
        answer["at"] = previous.get("at")  # 같은 답을 다시 보냄(한 줄만 고친 경우 등): 고른 시각은 처음 그대로
        history = previous.get("history", [])
    else:
        answer["at"] = now_kst().isoformat()  # 이 답을 고른 시각 (한국 시간). 문항별로 걸린 시간을 볼 수 있다
        history = [*previous.get("history", []), {**_choice_of(previous), "at": previous.get("at")}] if previous else []
    if history:
        answer["history"] = history  # 바뀌기 전 답들: 종이 검사지의 '지운 흔적'
    if note:
        answer["note"] = note
    others = [saved for saved in (run.responses or []) if saved["no"] != no]
    run.responses = sorted([*others, answer], key=lambda saved: saved["no"])  # 새 목록으로 바꿔 넣어야 JSON 칸의 변경이 DB에 반영된다


@router.put("/runs/{run_id}/gate", status_code=status.HTTP_204_NO_CONTENT)
def save_gate(
    gate_in: GateIn,
    run: Annotated[AssessmentRun, Depends(get_open_run)],
    db: Annotated[Session, Depends(get_db)],
):
    """먼저 묻는 질문의 응답을 저장한다 (F23-e, P4 Screener의 "자신을 실제로 해치려는 생각을 한 적이 있습니까?"). 다시 보내면 바꾸고 바뀌기 전 답은 기록에 남는다.
    이어서 묻는 보기가 아니면 화면은 문항을 묻지 않고 제출한다. 그 실시도 지우지 않고 기록으로 남긴다(요구 사항 2026-11-16):
    학생이 그날 '아니요'라고 답했다는 것을 나중에 볼 수 있어야 한다. 돌려주는 것은 204뿐이다(학생 화면 무반응 원칙)."""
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
    _keep_answer(run, no, choice, (answer_in.note or "").strip())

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
    먼저 묻는 질문에서 마친 실시(F23-e)는 문항 응답이 없어도 제출된다. 총점과 구분 없이 그 응답을 적은 말이 결과로 남는다.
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


def _item_out(definition: dict, labels: dict[int, str], item: dict, saved: dict | None, counted: set[int]) -> dict:
    """결과 화면의 문항 한 줄: 답함 · 건너뜀 · 아직 안 봄, 보기 이름 · 점수, 한 줄, 고른 시각, 바뀌기 전 답들.
    counted: 총점에 점수가 들어간 문항 번호(F19-b). 묶음(group)에서는 가장 높은 점수의 진술 하나만이고, 화면은 나머지 줄의 점수를 괄호로 보인다."""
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
        "score": item_score(definition, item["no"], saved["value"]) if answered and scoring_method(definition) == "sum" else None,  # 채점 엔진과 같은 문항 점수. 위험 구분 채점(F23-a)은 문항 점수가 없다
        "group": item.get("group"),  # 묶음 이름: 같은 이름끼리 채점 단위 하나 (CATS-2 9번의 진술 넷 등). 보통 검사는 없음
        "counted": item["no"] in counted,  # 이 줄의 점수가 총점에 들어갔는가 (답하지 않은 줄은 거짓)
        "risk": answered and is_risk_answer(definition, item["no"], saved["value"]),  # 위험 구분을 올리는 응답 (F23-a)
        "note": saved.get("note") if saved else None,
        "answered_at": saved.get("at") if saved else None,
        "history": [_past_choice_out(labels, old) for old in saved.get("history", [])] if saved else [],
    }


def _gate_out(definition: dict, saved: dict | None, finished: bool) -> dict | None:
    """결과 화면의 먼저 묻는 질문 한 줄 (F23-e): 질문 글, 고른 보기, 고른 시각, 바뀌기 전 답들. 그런 질문이 없는 검사는 None.
    이 응답을 저장하기 전(F23-e 전)에 채점한 실시에는 응답이 없다. 그때는 '예'라고 답한 학생만 입력했으므로 줄을 보이지 않는다(None)."""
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
    """위기 응답 알림 뒤에 이어서 할 면담 검사 (F23-c). 셋이 모두 맞을 때만 준다: 그 문항의 위기 규칙에 면담 검사가 적혀 있다(PHQ-A와 PHQ-9의 9번에 P4 Screener),
    위기 응답이 그대로다(건너뛰었거나 답을 낮춘 알림이 아니다), 이 상담사가 그 검사를 쓸 수 있다.
    이 검사의 실시일 뒤에 그 학생에게 그 면담을 이미 채점까지 했으면 가장 최근 것을 같이 준다. 화면은 '검사 시작' 대신 그 결과로 가는 링크를 보인다."""
    if alert["source"] != "assessment_item" or alert["level"] != "crisis":
        return None
    target_id = next_interview_of(run.assessment.definition, alert["item_no"])
    target = find_usable_assessment(db, counselor, target_id) if target_id is not None else None
    if target is None:
        return None
    done = (
        db.query(AssessmentRun)
        .filter(AssessmentRun.student_id == run.student_id, AssessmentRun.assessment_id == target.id, AssessmentRun.finished_at.is_not(None))
        .filter(func.date(AssessmentRun.started_at) >= run.started_at.date().isoformat())  # 실시일끼리 비교한다(종이 실시의 시각은 00:00이다)
        .order_by(*newest_first())
        .first()
    )
    return {"assessment_id": target.id, "name": target.name, "run_id": done.id if done else None,
            "band_label": done.band_label if done else None, "administered_on": done.started_at.date() if done else None}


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
    scoring = definition["scoring"]
    summed = scoring_method(definition) == "sum"  # 위험 구분 채점(F23-a)이면 거짓: 총점, 점수 범위, 문항 점수가 없다
    saved = {entry["no"]: entry for entry in (run.responses or [])}
    # 총점에 들어간 줄(F19-b): 묶음(CATS-2 9번 등)은 가장 높은 점수의 진술 하나만. 채점 엔진과 같은 규칙(counted_items)이라 총점과 어긋나지 않는다
    item_scores = {no: item_score(definition, no, entry["value"]) for no, entry in saved.items() if entry.get("skipped") is not True} if summed else {}
    counted = set(counted_items(definition, item_scores)) if summed else set()
    if summed:
        band = next((band for band in scoring["bands"] if band["label"] == run.band_label), None)
        guidance = band.get("guidance") if band else None
    else:
        guidance = category_guidance(definition, run.band_label)  # 위험 구분의 안내 글
    alerts = db.query(RiskAlert).filter(RiskAlert.run_id == run.id).order_by(RiskAlert.created_at, RiskAlert.id).all()
    names = acknowledger_names(db, alerts)  # 확인한 상담사 이름 (4-2)
    latest_case = latest_case_of(run.student)  # 머리의 학생 코드 → 케이스 링크 (4-4). 케이스가 없으면 학생 화면으로
    result = {
        "id": run.id,
        "student": {**student_brief(run.student), "case_id": latest_case.id if latest_case else None},
        "assessment": {"id": run.assessment.id, "name": run.assessment.name,
                       "full_name": definition.get("full_name"), "version": run.assessment.version,
                           "cutoff": scoring.get("cutoff"), "scoring": "sum" if summed else "category",
                           "source": definition.get("print_source") or run.assessment.license_note},
        "mode": run.mode,
        "started_at": run.started_at,
        "finished_at": run.finished_at,
        "total_score": run.total_score,
        "max_score": scoring.get("max_score"),
        "total_prorated": total_prorated(run),
        "band_label": run.band_label,
        "band_guidance": guidance,
        "cutoff_note": scoring.get("cutoff_note") or scoring.get("basis_note"),  # basis_note: 위험 구분 채점의 근거와 한계 한 줄 (F23-a)
        "crisis_flag": run.crisis_flag,
        "items": [_item_out(definition, _labels(definition, item["no"]), item, saved.get(item["no"]), counted) for item in definition["items"]],
        "gate": _gate_out(definition, saved.get(GATE_NO), run.finished_at is not None),  # 먼저 묻는 질문과 그 응답 (F23-e)
        "stopped": gate_stopped(definition, run.responses),  # 그 질문에서 마친 실시인가: 문항을 묻지 않았다
        "alerts": [{**alert_out(definition, alert, saved.get(alert.item_no)), "acknowledged_by_name": names.get(alert.acknowledged_by)}
                   for alert in alerts],
    }
    for alert in result["alerts"]:
        alert["next_interview"] = _next_interview(db, counselor, run, alert)  # 위기 응답 뒤에 이어서 할 면담 (F23-c)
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
    알림 상태는 결과(read_run) · 대시보드와 같은 함수(services/run_summary.alert_out)로 정한다 — 목록과 결과가 다르게 말하는 일이 없게.

    점수 요약도 민감정보라 열람 기록을 남긴다(list_runs). 남의 학생 · 없는 학생이면 404이고 기록도 없다.
    """
    runs = (
        db.query(AssessmentRun)
        .filter(AssessmentRun.student_id == student.id)
        .order_by(*newest_first())  # 실시일 → 같은 날이면 나중에 만든 것 (대시보드 '최근 검사'와 같은 순서)
        .all()
    )
    alerts_by_run: dict[int, list[RiskAlert]] = {run.id: [] for run in runs}
    for alert in db.query(RiskAlert).filter(RiskAlert.run_id.in_(list(alerts_by_run))).all():  # 알림은 한 번에 불러와 실시별로 나눈다
        alerts_by_run[alert.run_id].append(alert)

    rows = []
    for run in runs:
        definition = run.assessment.definition
        alerts = [alert_out(definition, alert, saved_answer(run, alert.item_no)) for alert in alerts_by_run[run.id]]
        levels = {alert["level"] for alert in alerts}
        rows.append({
            "id": run.id,
            "assessment": {"id": run.assessment.id, "name": run.assessment.name,
                           "full_name": definition.get("full_name"), "version": run.assessment.version,
                           "cutoff": definition["scoring"].get("cutoff"),
                           "scoring": "category" if scoring_method(definition) == "category" else "sum",
                           "source": definition.get("print_source") or run.assessment.license_note},
            "mode": run.mode,
            "started_at": run.started_at,
            "finished_at": run.finished_at,
            "total_score": run.total_score,
            "max_score": definition["scoring"].get("max_score"),
            "total_prorated": total_prorated(run),
            "band_label": run.band_label,
            "crisis_flag": run.crisis_flag,
            "alert_level": "crisis" if "crisis" in levels else ("check" if levels else None),  # 위기 > 확인 권장 > 없음
            "alert_items": sorted({alert["item_no"] for alert in alerts if alert["item_no"] is not None}),
            "seen_count": seen_count(run),
            "item_count": len(definition["items"]),
        })
    # 밖에서 실시한 검사의 결과(F10)도 같은 응답에 — 최근 실시일 먼저. 기록한 상담사 이름은 한 번에 찾는다
    outside = db.query(ExternalResult).filter(ExternalResult.student_id == student.id).order_by(ExternalResult.administered_at.desc(), ExternalResult.id.desc()).all()
    drawings = db.query(DrawingRecord).filter(DrawingRecord.student_id == student.id).order_by(DrawingRecord.tested_on.desc(), DrawingRecord.id.desc()).all()  # 그림검사 기록(F18-d)도
    recorders = {one.recorded_by for one in outside} | {one.counselor_id for one in drawings}
    names = {row.id: row.name for row in db.query(Counselor).filter(Counselor.id.in_(recorders)).all()} if recorders else {}
    db.add(AuditLog(counselor_id=counselor.id, action="list_runs", target_type="student", target_id=student.id))  # 열람 기록 — 외부 검사 결과도 이 한 번에
    db.commit()
    latest = latest_case_of(student)  # 있으면 학생 화면이 케이스 화면으로 보낸다 (4-5)
    return {"student": {**student_brief(student), "case_id": latest.id if latest else None}, "runs": rows,
            "external_results": [result_out(one, names.get(one.recorded_by)) for one in outside],
            "drawing_records": [drawing_out(one, names.get(one.counselor_id)) for one in drawings]}


@router.delete("/runs/{run_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_run(
    run: Annotated[AssessmentRun, Depends(get_open_run)],  # 내 학생의 검사이고 제출 전일 때만 (아니면 404 · 409 "이미 제출한 검사입니다.")
    counselor: Annotated[Counselor, Depends(get_current_counselor)],
    db: Annotated[Session, Depends(get_db)],
):
    """잘못 시작한 실시 지우기 (4-2-c, 결정 14) — 학생의 답이 하나도 저장되지 않은 '빈 실시'만. 종이 · 화면 같은 규칙.

    빈 실시는 상담사가 잘못 누른 흔적이지 기록이 아니다. 답이 하나라도 저장됐으면(건너뛴 답도 답) 학생의 기록이라 지우지 않는다(409) —
    이어서 입력 · 실시하거나 그대로 둔다. 알림이 붙어 있어도 지우지 않는다(알림은 지우지 않는다, 2-4 ②).
    지운 사실은 열람 기록에 delete_run으로 남긴다 — 실시 번호는 사라져도 '누가 · 언제 · 어느 번호를' 지웠는지는 남는다
    (지운 번호는 다시 쓰지 않는다 — models.AssessmentRun의 sqlite_autoincrement).

    검사와 삭제를 SQL 한 문장으로 한다: 조회한 뒤 DELETE 전에 다른 요청(학생 화면의 PUT /answers)이 답을 저장하면 조건에 걸려 0행 — 지워지지 않는다.
    빈 실시의 responses는 NULL(시작할 때 채우지 않는다)이고, 답을 저장하면 늘 비어 있지 않은 목록이 된다.
    """
    # 코드 줄을 먼저 지운다 (F22-e 리뷰에서 찾은 500): '다른 기기에서 실시'나 학급 실시로 만든 코드(run_codes)가 이 실시를 가리키고 있으면
    # 실시를 지울 때 외래 키에 걸린다. 실시가 사라지면 코드는 쓸 곳이 없으니 함께 지운다. 아래 조건에 걸려 실시를 못 지우면 rollback이 코드 줄도 되살린다
    db.query(RunCode).filter(RunCode.run_id == run.id).delete(synchronize_session=False)
    deleted = (
        db.query(AssessmentRun)
        .filter(AssessmentRun.id == run.id, AssessmentRun.finished_at.is_(None), AssessmentRun.responses.is_(None))
        .filter(~db.query(RiskAlert.id).filter(RiskAlert.run_id == run.id).exists())  # 알림이 붙어 있으면 지우지 않는다
        .delete(synchronize_session=False)
    )
    if deleted == 0:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="답이 저장된 검사는 삭제할 수 없습니다. 이어서 입력하거나 그대로 두세요.")
    db.add(AuditLog(counselor_id=counselor.id, action="delete_run", target_type="run", target_id=run.id))
    db.commit()
