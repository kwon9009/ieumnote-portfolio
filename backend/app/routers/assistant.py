"""AI 도우미 API. 상담일지 초안과 축어록 요약.

모델은 이 PC에서 실행하고 학생 이름은 가려서 넘긴다. 만든 글은 저장하지 않는다.
"""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from ..database import get_db
from ..deps import get_current_counselor
from ..models import AuditLog, Case, Counselor, SessionNote, Student, Transcript
from ..schemas.assistant import AssistantStatusOut, DraftIn, DraftOut, SummaryOut
from ..services import assistant, llm
from ..services.llm import LLMError
from .transcripts import my_transcript, session_number

router = APIRouter()


def require_engine() -> None:
    engine = llm.status()
    if not engine["available"]:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=engine["reason"])


def failed(error: LLMError) -> HTTPException:
    message = str(error)
    code = status.HTTP_409_CONFLICT if message.startswith("다른 AI 작업") else status.HTTP_502_BAD_GATEWAY
    return HTTPException(status_code=code, detail=message)


@router.get("/assistant/status", response_model=AssistantStatusOut)
def read_status(_counselor: Annotated[Counselor, Depends(get_current_counselor)]):
    return llm.status()


def resolve_target(db: Session, counselor: Counselor, body: DraftIn) -> tuple[Student, SessionNote | None]:
    """note_id, case_id, student_id로 누구의 초안인지 찾는다. 내 학생이 아니면 404."""
    if body.note_id is not None:
        note = (
            db.query(SessionNote)
            .join(SessionNote.student)
            .filter(SessionNote.id == body.note_id, Student.counselor_id == counselor.id)
            .first()
        )
        if note is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="상담일지를 찾을 수 없습니다.")
        return note.student, note
    if body.case_id is not None:
        case = (
            db.query(Case)
            .join(Case.student)
            .filter(Case.id == body.case_id, Student.counselor_id == counselor.id)
            .first()
        )
        if case is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="상담을 찾을 수 없습니다.")
        return case.student, None
    if body.student_id is not None:
        student = db.query(Student).filter(Student.id == body.student_id, Student.counselor_id == counselor.id).first()
        if student is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="학생을 찾을 수 없습니다.")
        return student, None
    raise HTTPException(
        status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail="누구의 일지인지(학생, 상담, 일지) 알 수 없습니다."
    )


def student_history(db: Session, student: Student, *, exclude_id: int | None) -> list[tuple[SessionNote, int | None]]:
    """학생의 상담일지(최신순)와 회기 번호."""
    rows = (
        db.query(SessionNote)
        .filter(
            SessionNote.student_id == student.id, SessionNote.discarded_at.is_(None), SessionNote.pre_intake.is_(False)
        )
        .order_by(SessionNote.held_at.desc(), SessionNote.id.desc())
        .all()
    )
    return [(note, session_number(db, note)) for note in rows if note.id != exclude_id]


@router.post("/assistant/draft", response_model=DraftOut)
def draft_note(
    body: DraftIn,
    counselor: Annotated[Counselor, Depends(get_current_counselor)],
    db: Annotated[Session, Depends(get_db)],
):
    """메모와 확정한 축어록으로 일지 초안을 만든다. 메모가 너무 짧으면 내용을 지어내기 쉬워 만들지 않는다."""
    student, note = resolve_target(db, counselor, body)
    transcript = note.transcript if note is not None else None
    has_transcript = transcript is not None and transcript.status == "confirmed" and bool(transcript.segments)
    if len(body.memo) < assistant.MEMO_MIN and not has_transcript:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="상세 일지 칸에 이번 회기 메모를 몇 줄 적은 뒤 초안을 요청하세요. AI는 적은 것을 정리할 뿐 새 사실을 만들지 않습니다.",
        )
    require_engine()
    # 회기 번호를 셀 때만 쓴다. 지난 기록을 함께 넘기면 그 내용이 이번 초안에 섞인다
    history = student_history(db, student, exclude_id=note.id if note is not None else None)
    if note is not None:
        session = session_number(db, note)
    else:
        open_case = (
            next((row for row in student.cases if row.status != "closed"), None) if body.kind == "student" else None
        )
        session = (
            (sum(1 for past, number in history if number is not None and past.case_id == open_case.id) + 1)
            if open_case is not None
            else None
        )
    try:
        result = assistant.draft(
            student=student,
            memo=body.memo,
            kind=body.kind,
            neis_type=body.neis_type,
            session=session,
            transcript=transcript if has_transcript else None,
        )
    except LLMError as error:
        raise failed(error) from None
    db.add(
        AuditLog(
            counselor_id=counselor.id,
            action="ai_draft",
            target_type="student",
            target_id=student.id,
            detail=f"note {note.id if note else 'new'} memo {len(body.memo)}자 {result['model']} {result['seconds']}s",
        )
    )
    db.commit()
    return result


@router.post("/transcripts/{transcript_id}/summary", response_model=SummaryOut)
def summarize_transcript(
    transcript: Annotated[Transcript, Depends(my_transcript)],
    counselor: Annotated[Counselor, Depends(get_current_counselor)],
    db: Annotated[Session, Depends(get_db)],
):
    """확정한 축어록을 요약한다. 확정 전이면 409."""
    if transcript.status != "confirmed" or not transcript.segments:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="검수를 마치고 확정한 축어록만 요약할 수 있습니다."
        )
    require_engine()
    note = transcript.note
    try:
        result = assistant.summary(
            student=note.student, transcript=transcript, session=session_number(db, note), kind=note.kind
        )
    except LLMError as error:
        raise failed(error) from None
    db.add(
        AuditLog(
            counselor_id=counselor.id,
            action="ai_summary",
            target_type="transcript",
            target_id=transcript.id,
            detail=f"{len(transcript.segments)}줄 {result['model']} {result['seconds']}s",
        )
    )
    db.commit()
    return result
