"""검사 실시 주소 — 시작하기, 학생 화면용 문항, 문항마다 저장, 제출. 자기 학생의 검사만 다룬다.
상담사용 결과(2-4 ③)는 다음 조각에서 더한다."""
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import or_
from sqlalchemy.orm import Session

from ..core.clock import now_kst
from ..database import get_db
from ..deps import get_current_counselor, get_open_run  # get_open_run: '내 학생의 검사'이고 아직 제출 전일 때만 (아니면 404 · 409)
from ..models import Assessment, AssessmentRun, Counselor, RiskAlert, Student
from ..schemas.run import AnswerIn, RunCreate, RunForm, RunOut
from ..services.scoring import InvalidResponses, check_answer, is_crisis_answer, score

router = APIRouter()


def find_usable_assessment(db: Session, counselor: Counselor, assessment_id: str) -> Assessment | None:
    """이 상담사가 지금 쓸 수 있는 검사: 사용 중(active)이고, 기본 제공이거나 자기가 등록한 것. 아니면 None."""
    return (
        db.query(Assessment)
        .filter(Assessment.id == assessment_id)
        .filter(Assessment.status == "active")  # 사용 중지(retired) · 작성 중(draft)인 검사는 시작할 수 없다
        .filter(or_(Assessment.owner_id.is_(None), Assessment.owner_id == counselor.id))  # 남이 등록한 검사는 쓸 수 없다
        .first()
    )


def add_crisis_alert(db: Session, run: AssessmentRun, no: int, value: int) -> None:
    """위기 응답 알림을 더한다(커밋은 부른 쪽이 응답 · 결과와 함께). 같은 실시의 같은 문항이면 한 번만.

    답을 위기 아님으로 바꿔도 이미 만든 알림은 지우지 않는다 — 위기 응답을 한 번이라도 했다는 사실은 상담사가 알아야 한다.
    """
    already = (
        db.query(RiskAlert)
        .filter(RiskAlert.run_id == run.id)
        .filter(RiskAlert.item_no == no)
        .first()
    )
    if already is not None:
        return
    definition = run.assessment.definition
    label = next(option["label"] for option in definition["scale"] if option["value"] == value)
    db.add(RiskAlert(
        student_id=run.student_id,
        run_id=run.id,
        item_no=no,
        source="assessment_item",
        detail=f"{run.assessment.name} {no}번 문항 · {label} ({value}점)",  # 예: "PHQ-A 9번 문항 · 며칠 동안 (1점)"
        created_at=now_kst(),  # 한국 시간 — 표의 기본값(DB 시계)은 UTC라 직접 넣는다
    ))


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
    """
    definition = run.assessment.definition
    return {
        "run_id": run.id,
        "instruction": definition["instruction"],
        "options": [{"value": option["value"], "label": option["label"]} for option in definition["scale"]],
        "items": [{"no": item["no"], "text": item["text"]} for item in definition["items"]],
    }


@router.put("/runs/{run_id}/answers/{no}", status_code=status.HTTP_204_NO_CONTENT)
def save_answer(
    no: int,
    answer_in: AnswerIn,
    run: Annotated[AssessmentRun, Depends(get_open_run)],
    db: Annotated[Session, Depends(get_db)],
):
    """문항 하나의 응답을 저장한다(같은 문항을 다시 보내면 바꾼다). 위기 문항에 위기 기준 이상이면 그 순간 상담사 알림.

    돌려주는 것은 언제나 204(내용 없음) — 위기든 아니든 학생 화면이 받는 답은 똑같다 (학생 화면 무반응 원칙).
    응답 저장과 알림 생성은 한 번에 커밋한다 — 둘 다 되거나 둘 다 안 된다.
    """
    definition = run.assessment.definition
    try:
        check_answer(definition, no, answer_in.value)  # 위기 판단보다 먼저 — 보기에 없는 값으로 알림이 생기면 안 된다
    except InvalidResponses as error:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(error))

    answer = {"no": no, "value": answer_in.value}
    note = (answer_in.note or "").strip()
    if note:
        answer["note"] = note
    others = [saved for saved in (run.responses or []) if saved["no"] != no]
    run.responses = sorted([*others, answer], key=lambda saved: saved["no"])  # 새 목록으로 바꿔 넣어야 JSON 칸의 변경이 DB에 반영된다

    if is_crisis_answer(definition, no, answer_in.value):  # 채점 엔진과 같은 위기 판단 (2-2)
        add_crisis_alert(db, run, no, answer_in.value)
    db.commit()


@router.post("/runs/{run_id}/submit", status_code=status.HTTP_204_NO_CONTENT)
def submit_run(
    run: Annotated[AssessmentRun, Depends(get_open_run)],
    db: Annotated[Session, Depends(get_db)],
):
    """제출: 저장된 응답을 채점 엔진(2-2)으로 채점해 결과를 남긴다. 돌려주는 것은 204 — 점수도 위기 여부도 학생 쪽으로 가지 않는다.

    결과 저장과 위기 알림은 한 번에 커밋한다. 빠진 문항이 있으면 채점하지 않고 422 (어느 문항인지 알려 준다).
    """
    try:
        result = score(run.assessment.definition, run.responses or [])
    except InvalidResponses as error:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(error))

    run.total_score = result.total
    run.band_label = result.band_label
    run.crisis_flag = result.crisis
    run.finished_at = now_kst()
    values = {saved["no"]: saved["value"] for saved in run.responses}
    for no in result.crisis_items:  # 안전망: 문항마다 저장할 때 알림이 이미 갔다면 add_crisis_alert가 건너뛴다
        add_crisis_alert(db, run, no, values[no])
    db.commit()
