# note.py는 상담일지 스키마를 정의하는 파일이고, notes.py는 상담일지 라우터를 정의하는 파일이다.

"""상담일지 쓰기/고치기/지우기(= 폐기 대기)/되살리기 주소와 나이스 분류 목록. 자기 학생의 케이스에만 접근 가능.
케이스 없는 학생의 '기록 한 줄'(F9-a2-①b, 결정 38 · 53)도 여기 — 같은 일지 표에 case_id 없이 저장되고, 접수하면 그 케이스의 '접수 전 기록'이 된다."""
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from ..core.clock import now_kst, school_year_of
from ..database import get_db
from ..deps import CASE_CLOSED, claim_student, get_current_counselor, get_my_note, get_my_open_case, get_my_open_note, get_my_student  # '내 학생의 케이스·상담일지'를 찾아 준다 (아니면 404) — 종결한 케이스면 409 (4-5)
from datetime import timedelta

from ..models import AuditLog, Case, Counselor, ScheduleItem, SessionNote, Student
from ..schemas.note import NoteCreate, NoteOut, NoteUpdate  # 상담일지 스키마
from ..services.cases import start_case
from ..services.neis import check_neis_type, neis_types

router = APIRouter()


def seat_of_the_day(student: Student, held_at) -> tuple[int, int | None, int | None]:
    """일지에 적어 둘 그날의 자리 — 학년도는 상담 일시에서(2월은 전 학년도), 학년 · 반은 그 학년도가 학생의 지금 학년도와 같을 때만 지금 자리
    (지난 학년도 일지 · 명단을 올리기 전 3월 일지는 비워 둔다 — 진급한 자리를 거짓으로 적지 않게). 이행 f2a3b4c5d6e7과 같은 규칙"""
    year = school_year_of(held_at.date())
    same = year == student.school_year
    return year, (student.grade if same else None), (student.class_no if same else None)


def new_note(note_in: NoteCreate, student: Student, counselor: Counselor, *, case_id: int | None) -> SessionNote:
    """요청 내용 + 학생 + 작성자로 일지 한 건을 만든다(아직 DB에 넣지 않음) — 케이스에 쓰는 일지와 케이스 없는 '기록 한 줄'이 같은 칸 · 같은 검사를 거친다 (F9-a2-①b).
    작성자는 요청 내용이 아니라 토큰에서(요청에서 받으면 다른 상담사가 쓴 것처럼 꾸밀 수 있다). 그날의 자리(학년도 · 학년 · 반)는 학생의 지금 자리에서 — 진급해도 지난 대장 · 나이스 줄이 바뀌지 않게 (F9-a)."""
    neis_type = note_in.neis_type or None   # 빈 글자는 비움(고치기의 ""와 같은 뜻)
    check_neis_type(note_in.kind, neis_type)   # 상담구분은 '누구와'의 나이스 목록에 있어야 한다(비워도 된다)
    school_year, grade, class_no = seat_of_the_day(student, note_in.held_at)
    return SessionNote(
        case_id=case_id,                # 어느 케이스인지: 주소에서 (get_my_open_case가 '내 것'임을 이미 확인함). 케이스 없는 기록이면 비어 있다
        student_id=student.id,          # 어느 학생인지 — 늘 적는다
        pre_intake=case_id is None,     # 케이스 없이 적은 기록 — 접수 뒤에도 '접수 전 기록'으로 남는다
        counselor_id=counselor.id,      # 누가 썼는지: 토큰에서 받음 <-> 요청 내용에서 받으면 작성자를 꾸밀 수 있다
        held_at=note_in.held_at,
        kind=note_in.kind,
        content=note_in.content,
        next_plan=note_in.next_plan,
        method=note_in.method,
        minutes=note_in.minutes,
        neis_type=neis_type,
        neis_line=note_in.neis_line or None,   # 빈 글자는 비움 — 내보낼 때 자동 문장을 쓴다
        school_year=school_year,
        grade=grade,
        class_no=class_no,
    )


@router.get("/notes/neis-types")
def read_neis_types(_counselor: Annotated[Counselor, Depends(get_current_counselor)]) -> dict:
    """나이스 분류 목록(data/neis_types.json 그대로) — 일지 칸의 '상담구분' 고르기와 방법 이름. 학생 기록이 아니라 열람 기록은 없다 (F9-a)"""
    return neis_types()


@router.post("/cases/{case_id}/notes", status_code=status.HTTP_201_CREATED, response_model=NoteOut)
# HTTP_201_CREATED: 새로 만들었음을 나타내는 상태코드 / NoteOut: 상담일지 한 건 스키마
# post : 새 상담일지를 만든다
def create_note(
    note_in: NoteCreate,  # 새 상담일지를 만들 때 받는 스키마
    case: Annotated[Case, Depends(get_my_open_case)],  # 주소의 case_id로 '내 학생의 케이스'를 찾아 준다 (아니면 404). 종결했으면 409
    counselor: Annotated[Counselor, Depends(get_current_counselor)],  # 현재 로그인한 상담사
    db: Annotated[Session, Depends(get_db)],  # DB 세션
):
    """자기 학생의 케이스에 새 상담일지를 쓴다. 작성자는 요청 내용이 아니라 토큰에서 정한다(new_note). 케이스 없는 학생은 아래 create_student_note."""
    note = new_note(note_in, case.student, counselor, case_id=case.id)
    note.schedule = schedule_for(note, counselor)   # 일정 = 일지 한 벌 (결정 64)
    db.add(note)
    db.commit()
    db.refresh(note)        # DB가 채운 값(id 등)을 다시 읽어 온다
    return note


def schedule_for(note: SessionNote, counselor: Counselor) -> ScheduleItem:
    """일지에 짝이 되는 완료 일정 (결정 64, 다른 상담 도구처럼 일정과 일지가 한 벌): 일시 · 관계 · 길이는 일지 것. 달력과 일정 목록에 그 상담이 보인다"""
    return ScheduleItem(counselor_id=counselor.id, student_id=note.student_id, kind="student", relation=note.kind, starts_at=note.held_at,
                        ends_at=note.held_at + timedelta(minutes=note.minutes) if note.minutes else None, status="done", done_at=now_kst(), source="manual")


@router.get("/students/{student_id}/notes", response_model=list[NoteOut])
def list_student_notes(
    student: Annotated[Student, Depends(get_my_student)],  # 내 학생 또는 담당 없는 학생 — 남의 학생 · 없는 학생은 404
    counselor: Annotated[Counselor, Depends(get_current_counselor)],
    db: Annotated[Session, Depends(get_db)],
):
    """케이스 없이 적은 '기록 한 줄' (F9-a2-①b, 결정 53) — 살아 있는 것만, 최근 것부터. 케이스에 붙은 일지는 케이스 상세(read_case)가 보여 준다.
    내용이 실리므로 열람 기록 한 줄(list_notes). 남의 학생 · 없는 학생은 404 — 기록도 없다."""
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
    student: Annotated[Student, Depends(get_my_student)],  # 내 학생 또는 담당 없는 학생 — 남의 학생이면 404(있다는 것도 알려 주지 않는다)
    counselor: Annotated[Counselor, Depends(get_current_counselor)],
    db: Annotated[Session, Depends(get_db)],
):
    """케이스 없는 학생의 '기록 한 줄' (F9-a2-①b, 결정 38 · 53): 담임 상의 · 보호자 전화 · 복도에서 잠깐 — 케이스를 열 일은 아니지만 나이스 줄은 되는 기록.
    케이스를 만들지 않고 저장하고, 나중에 접수하면 그 케이스의 '접수 전 기록'으로 붙는다(cases.open_case). 진행 중 케이스가 있으면 409 — 일지는 케이스 화면에 쓴다.
    담당 없는 학생이면 적는 내가 담당이 된다(결정 17 — 접수 · 검사 · 일정과 같은 첫 행동). 칸 검사(상담구분 짝 · 길이)는 케이스 일지와 같다(new_note)."""
    if any(case.status != "closed" for case in student.cases):
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="상담이 진행 중인 학생입니다. 상담일지는 그 학생의 상담 화면에서 씁니다.")
    note = new_note(note_in, student, counselor, case_id=None)   # 422는 담당이 되기 전에
    note.schedule = schedule_for(note, counselor)
    claim_student(db, student, counselor)
    if note.kind == "student":   # 학생과 한 첫 상담이 곧 상담 시작 (결정 65, 접수 단계 없음) — 보호자 · 교사 · 기타 기록은 접수 전 기록으로 남는다
        case = start_case(db, student, note.held_at)
        note.case_id, note.pre_intake = case.id, False
        db.add(AuditLog(counselor_id=counselor.id, action="open_case", target_type="case", target_id=case.id))
    db.add(note)
    db.commit()
    db.refresh(note)
    return note

@router.patch("/notes/{note_id}", response_model=NoteOut)  # patch : 상담일지를 고친다)
def update_note(
    note_in: NoteUpdate,  # 고칠 칸만 담긴 스키마
    note: Annotated[SessionNote, Depends(get_my_open_note)],  # 주소의 note_id로 '내 학생의 상담일지'를 찾아 준다 (아니면 404). 케이스를 종결했으면 409
    db: Annotated[Session, Depends(get_db)],  # DB 세션
):      # : -> 이 함수가 돌려주는 값의 타입. NoteOut 스키마를 돌려준다.
    """자기 학생의 상담일지를 고친다. 보낸 칸만 바뀌고, 안 보낸 칸은 그대로. 상담구분 · 한 줄은 ""를 보내면 비워진다.
    '누구와'를 바꾸면 상담구분이 새 목록에 맞아야 한다(화면이 함께 보낸다) — 맞지 않으면 422, 아무것도 바뀌지 않는다."""
    changes = note_in.model_dump(exclude_none=True)  # 값이 있는 칸만 -> 예: {'content': '고친 내용'} / exclude_none=True: None인 칸은 제외하고 dict로 바꾼다
    for field in ("neis_type", "neis_line"):
        if changes.get(field) == "":
            changes[field] = None   # 비우기
    kind_after, type_after = changes.get("kind", note.kind), changes.get("neis_type", note.neis_type)
    if kind_after != note.kind or type_after != note.neis_type:   # 바뀐 뒤의 짝으로 본다 — 그대로인 옛 값은 다시 묻지 않는다(목록이 바뀐 해에도 내용은 고칠 수 있게)
        check_neis_type(kind_after, type_after)
    if "held_at" in changes:   # 상담 일시를 옮기면 그날의 자리도 그 날짜 기준으로
        changes["school_year"], changes["grade"], changes["class_no"] = seat_of_the_day(note.student, changes["held_at"])
    for field, value in changes.items():
        setattr(note, field, value)  # note.content = '고친 내용'과 같다 (setattr(객체, 속성명, 값) : 객체의 속성을 바꾼다)
    if note.schedule is not None:   # 짝이 되는 일정도 따라간다 (결정 64): 일시 · 관계 · 길이
        note.schedule.starts_at = note.held_at
        note.schedule.relation = note.kind
        note.schedule.ends_at = note.held_at + timedelta(minutes=note.minutes) if note.minutes else None
    db.commit()
    db.refresh(note)  # DB가 채운 값(id 등)을 다시 읽어 온다
    return note

@router.delete("/notes/{note_id}", status_code=status.HTTP_204_NO_CONTENT)  # http_204_no_content: 성공했지만 돌려줄 내용이 없음을 나타내는 상태코드
def discard_note(
    note: Annotated[SessionNote, Depends(get_my_open_note)],  # 주소의 note_id로 '내 학생의 상담일지'를 찾아 준다 (아니면 404). 케이스를 종결했거나 이미 지운 일지면 409
    counselor: Annotated[Counselor, Depends(get_current_counselor)],
    db: Annotated[Session, Depends(get_db)],  # DB 세션
):
    """자기 학생의 상담일지를 지운다 = 폐기 대기로 옮긴다 (P5-5, 결정 4). 목록에서 빠지고 케이스의 '지운 일지'에 남아 되살릴 수 있다 — 진짜 지우는 주소는 없다(공공기록물법 제27조: 폐기는 학교 기록물 절차)."""
    note.discarded_at = now_kst()
    if note.schedule is not None:   # 일지를 지우면 짝이 되는 일정도 숨긴다 (결정 64) — 되살리면 다시 완료로
        note.schedule.status = "cancelled"
        note.schedule.done_at = None
    db.add(AuditLog(counselor_id=counselor.id, action="discard_note", target_type="note", target_id=note.id))
    db.commit()


@router.post("/notes/{note_id}/restore", response_model=NoteOut)
def restore_note(
    note: Annotated[SessionNote, Depends(get_my_note)],  # 지운 일지도 찾는다 (내 학생 것이 아니면 404)
    counselor: Annotated[Counselor, Depends(get_current_counselor)],
    db: Annotated[Session, Depends(get_db)],
):
    """지운 일지를 되살린다 (P5-5) — 원래 자리(상담 일시 순)로 돌아간다. 종결한 케이스는 409, 지운 일지가 아니면 409. 케이스 없는 기록(F9-a2-①b)은 종결이 없다."""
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
