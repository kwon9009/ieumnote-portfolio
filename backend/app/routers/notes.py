# note.py는 상담일지 스키마를 정의하는 파일이고, notes.py는 상담일지 라우터를 정의하는 파일이다.

"""상담일지 쓰기/고치기/지우기(= 폐기 대기)/되살리기 주소. 자기 학생의 케이스에만 접근 가능."""
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from ..core.clock import now_kst
from ..database import get_db
from ..deps import CASE_CLOSED, get_current_counselor, get_my_note, get_my_open_case, get_my_open_note  # '내 학생의 케이스·상담일지'를 찾아 준다 (아니면 404) — 종결한 케이스면 409 (4-5)
from ..models import AuditLog, Case, Counselor, SessionNote
from ..schemas.note import NoteCreate, NoteOut, NoteUpdate  # 상담일지 스키마

router = APIRouter()

@router.post("/cases/{case_id}/notes", status_code=status.HTTP_201_CREATED, response_model=NoteOut) 
# HTTP_201_CREATED: 새로 만들었음을 나타내는 상태코드 / NoteOut: 상담일지 한 건 스키마
# post : 새 상담일지를 만든다
def create_note(
    note_in: NoteCreate,  # 새 상담일지를 만들 때 받는 스키마
    case: Annotated[Case, Depends(get_my_open_case)],  # 주소의 case_id로 '내 학생의 케이스'를 찾아 준다 (아니면 404). 종결했으면 409
    counselor: Annotated[Counselor, Depends(get_current_counselor)],  # 현재 로그인한 상담사
    db: Annotated[Session, Depends(get_db)],  # DB 세션
):
    """자기 학생의 케이스에 새 상담일지를 쓴다. 작성자는 요청 내용이 아니라 토큰에서 정한다. 작성자를 요청 내용에서 받으면 다른 상담사가 쓴 것처럼 꾸밀 수 있기 때문이다."""
    note = SessionNote(
        case_id=case.id,            # 어느 케이스인지: 주소에서 (get_my_case가 '내 것'임을 이미 확인함)
        counselor_id=counselor.id,      # 누가 썼는지: 토큰에서 받음 <-> 요청 내용에서 받으면 작성자를 꾸밀 수 있다
        held_at=note_in.held_at,
        kind=note_in.kind,
        content=note_in.content,
        next_plan=note_in.next_plan,
    )
    db.add(note)
    db.commit()
    db.refresh(note)        # DB가 채운 값(id 등)을 다시 읽어 온다
    return note

@router.patch("/notes/{note_id}", response_model=NoteOut)  # patch : 상담일지를 고친다)
def update_note(
    note_in: NoteUpdate,  # 고칠 칸만 담긴 스키마
    note: Annotated[SessionNote, Depends(get_my_open_note)],  # 주소의 note_id로 '내 학생의 상담일지'를 찾아 준다 (아니면 404). 케이스를 종결했으면 409
    db: Annotated[Session, Depends(get_db)],  # DB 세션
):      # : -> 이 함수가 돌려주는 값의 타입. NoteOut 스키마를 돌려준다.
    """자기 학생의 상담일지를 고친다. 보낸 칸만 바뀌고, 안 보낸 칸은 그대로."""
    changes = note_in.model_dump(exclude_none=True)  # 값이 있는 칸만 -> 예: {'content': '고친 내용'} / exclude_none=True: None인 칸은 제외하고 dict로 바꾼다
    for field, value in changes.items():
        setattr(note, field, value)  # note.content = '고친 내용'과 같다 (setattr(객체, 속성명, 값) : 객체의 속성을 바꾼다)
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
    db.add(AuditLog(counselor_id=counselor.id, action="discard_note", target_type="note", target_id=note.id))
    db.commit()


@router.post("/notes/{note_id}/restore", response_model=NoteOut)
def restore_note(
    note: Annotated[SessionNote, Depends(get_my_note)],  # 지운 일지도 찾는다 (내 학생 것이 아니면 404)
    counselor: Annotated[Counselor, Depends(get_current_counselor)],
    db: Annotated[Session, Depends(get_db)],
):
    """지운 일지를 되살린다 (P5-5) — 원래 자리(상담 일시 순)로 돌아간다. 종결한 케이스는 409, 지운 일지가 아니면 409."""
    if note.case.status == "closed":
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=CASE_CLOSED)
    if note.discarded_at is None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="지운 일지가 아닙니다.")
    note.discarded_at = None
    db.add(AuditLog(counselor_id=counselor.id, action="restore_note", target_type="note", target_id=note.id))
    db.commit()
    db.refresh(note)
    return note