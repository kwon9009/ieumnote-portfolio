"""상담일지 API.

케이스가 없는 학생의 짧은 기록도 같은 테이블에 case_id 없이 저장하고, 상담을 시작하면 그 케이스에 붙인다.
"""

from datetime import timedelta
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from ..core.clock import now_kst, school_year_of
from ..database import get_db
from ..deps import (
    CASE_CLOSED,
    claim_student,
    get_current_counselor,
    get_my_note,
    get_my_open_case,
    get_my_open_note,
    get_my_student,
)
from ..models import AuditLog, Case, Counselor, ScheduleItem, SessionNote, Student
from ..schemas.note import NoteCreate, NoteOut, NoteUpdate
from ..services.cases import start_case
from ..services.neis import check_neis_type, neis_types

router = APIRouter()


def seat_of_the_day(student: Student, held_at) -> tuple[int, int | None, int | None]:
    """상담한 날의 학년도와 학년, 반.

    학생의 지금 학년도와 다르면 학년과 반은 비운다. 진급한 뒤의 반을 지난 상담에 적지 않기 위해서다.
    """
    year = school_year_of(held_at.date())
    same = year == student.school_year
    return year, (student.grade if same else None), (student.class_no if same else None)


def new_note(note_in: NoteCreate, student: Student, counselor: Counselor, *, case_id: int | None) -> SessionNote:
    """상담일지를 만든다. 작성자는 요청 본문이 아니라 로그인한 상담사로 정한다."""
    neis_type = note_in.neis_type or None
    check_neis_type(note_in.kind, neis_type)
    school_year, grade, class_no = seat_of_the_day(student, note_in.held_at)
    return SessionNote(
        case_id=case_id,
        student_id=student.id,
        pre_intake=case_id is None,  # 상담을 시작한 뒤에도 '접수 전 기록'으로 보인다
        counselor_id=counselor.id,
        held_at=note_in.held_at,
        kind=note_in.kind,
        content=note_in.content,
        next_plan=note_in.next_plan,
        method=note_in.method,
        minutes=note_in.minutes,
        neis_type=neis_type,
        neis_line=note_in.neis_line or None,
        school_year=school_year,
        grade=grade,
        class_no=class_no,
    )


@router.get("/notes/neis-types")
def read_neis_types(_counselor: Annotated[Counselor, Depends(get_current_counselor)]) -> dict:
    """나이스 상담 분류 목록."""
    return neis_types()


@router.post("/cases/{case_id}/notes", status_code=status.HTTP_201_CREATED, response_model=NoteOut)
def create_note(
    note_in: NoteCreate,
    case: Annotated[Case, Depends(get_my_open_case)],
    counselor: Annotated[Counselor, Depends(get_current_counselor)],
    db: Annotated[Session, Depends(get_db)],
):
    """케이스에 상담일지를 쓴다."""
    note = new_note(note_in, case.student, counselor, case_id=case.id)
    note.schedule = schedule_for(note, counselor)
    db.add(note)
    db.commit()
    db.refresh(note)
    return note


def schedule_for(note: SessionNote, counselor: Counselor) -> ScheduleItem:
    """일지와 짝이 되는 완료 일정. 달력에 그 상담이 보이게 한다."""
    return ScheduleItem(
        counselor_id=counselor.id,
        student_id=note.student_id,
        kind="student",
        relation=note.kind,
        starts_at=note.held_at,
        ends_at=note.held_at + timedelta(minutes=note.minutes) if note.minutes else None,
        status="done",
        done_at=now_kst(),
        source="manual",
    )


@router.get("/students/{student_id}/notes", response_model=list[NoteOut])
def list_student_notes(
    student: Annotated[Student, Depends(get_my_student)],
    counselor: Annotated[Counselor, Depends(get_current_counselor)],
    db: Annotated[Session, Depends(get_db)],
):
    """케이스 없이 적은 기록(최근 것부터). 열람 기록을 남긴다."""
    notes = (
        db.query(SessionNote)
        .filter(SessionNote.student_id == student.id, SessionNote.case_id.is_(None), SessionNote.discarded_at.is_(None))
        .order_by(SessionNote.held_at.desc(), SessionNote.id.desc())
        .all()
    )
    db.add(AuditLog(counselor_id=counselor.id, action="list_notes", target_type="student", target_id=student.id))
    db.commit()
    return notes


@router.post("/students/{student_id}/notes", status_code=status.HTTP_201_CREATED, response_model=NoteOut)
def create_student_note(
    note_in: NoteCreate,
    student: Annotated[Student, Depends(get_my_student)],
    counselor: Annotated[Counselor, Depends(get_current_counselor)],
    db: Annotated[Session, Depends(get_db)],
):
    """케이스가 없는 학생의 기록을 남긴다(보호자 전화, 담임 상담 등). 진행 중인 케이스가 있으면 409."""
    if any(case.status != "closed" for case in student.cases):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="상담이 진행 중인 학생입니다. 상담일지는 그 학생의 상담 화면에서 씁니다.",
        )
    note = new_note(note_in, student, counselor, case_id=None)  # 담당으로 바꾸기 전에 값부터 검사한다
    note.schedule = schedule_for(note, counselor)
    claim_student(db, student, counselor)
    if note.kind == "student":  # 학생과 한 첫 상담이면 바로 케이스를 연다
        case = start_case(db, student, note.held_at)
        note.case_id, note.pre_intake = case.id, False
        db.add(AuditLog(counselor_id=counselor.id, action="open_case", target_type="case", target_id=case.id))
    db.add(note)
    db.commit()
    db.refresh(note)
    return note


@router.patch("/notes/{note_id}", response_model=NoteOut)
def update_note(
    note_in: NoteUpdate,
    note: Annotated[SessionNote, Depends(get_my_open_note)],
    db: Annotated[Session, Depends(get_db)],
):
    """상담일지를 고친다. 보낸 칸만 바뀌고, 상담구분과 한 줄 요약은 빈 글자를 보내면 비워진다."""
    changes = note_in.model_dump(exclude_none=True)
    for field in ("neis_type", "neis_line"):
        if changes.get(field) == "":
            changes[field] = None
    kind_after, type_after = changes.get("kind", note.kind), changes.get("neis_type", note.neis_type)
    # 관계나 상담구분이 바뀔 때만 검사한다. 분류 목록이 바뀐 뒤에도 예전 일지의 내용은 고칠 수 있어야 한다
    if kind_after != note.kind or type_after != note.neis_type:
        check_neis_type(kind_after, type_after)
    if "held_at" in changes:  # 상담 일시를 옮기면 그날의 학년도와 반도 다시 정한다
        changes["school_year"], changes["grade"], changes["class_no"] = seat_of_the_day(
            note.student, changes["held_at"]
        )
    for field, value in changes.items():
        setattr(note, field, value)
    if note.schedule is not None:
        note.schedule.starts_at = note.held_at
        note.schedule.relation = note.kind
        note.schedule.ends_at = note.held_at + timedelta(minutes=note.minutes) if note.minutes else None
    db.commit()
    db.refresh(note)
    return note


@router.delete("/notes/{note_id}", status_code=status.HTTP_204_NO_CONTENT)
def discard_note(
    note: Annotated[SessionNote, Depends(get_my_open_note)],
    counselor: Annotated[Counselor, Depends(get_current_counselor)],
    db: Annotated[Session, Depends(get_db)],
):
    """상담일지를 지운다. 폐기 대기로 옮기는 것이라 되살릴 수 있다.

    상담 기록은 학교의 기록물 폐기 절차를 거쳐야 하므로(공공기록물법 제27조) 완전히 지우는 API는 두지 않았다.
    """
    note.discarded_at = now_kst()
    if note.schedule is not None:  # 짝이 되는 일정도 숨긴다. 되살리면 다시 완료가 된다
        note.schedule.status = "cancelled"
        note.schedule.done_at = None
    db.add(AuditLog(counselor_id=counselor.id, action="discard_note", target_type="note", target_id=note.id))
    db.commit()


@router.post("/notes/{note_id}/restore", response_model=NoteOut)
def restore_note(
    note: Annotated[SessionNote, Depends(get_my_note)],
    counselor: Annotated[Counselor, Depends(get_current_counselor)],
    db: Annotated[Session, Depends(get_db)],
):
    """지운 상담일지를 되살린다. 종결한 케이스면 409."""
    if note.case is not None and note.case.status == "closed":
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=CASE_CLOSED)
    if note.discarded_at is None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="삭제한 일지가 아닙니다.")
    note.discarded_at = None
    if note.schedule is not None:
        note.schedule.status = "done"
        note.schedule.done_at = now_kst()
    db.add(AuditLog(counselor_id=counselor.id, action="restore_note", target_type="note", target_id=note.id))
    db.commit()
    db.refresh(note)
    return note
