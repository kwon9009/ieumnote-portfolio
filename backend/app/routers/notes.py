# note.py는 상담일지 스키마를 정의하는 파일이고, notes.py는 상담일지 라우터를 정의하는 파일이다.

"""상담일지 쓰기/고치기/지우기 주소. 자기 학생의 케이스에만 접근 가능."""
from typing import Annotated

from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from ..database import get_db
from ..deps import get_current_counselor, get_my_open_case, get_my_open_note  # '내 학생의 케이스·상담일지'를 찾아 준다 (아니면 404) — 종결한 케이스면 409 (4-5)
from ..models import Case, Counselor, SessionNote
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
def delete_note(
    note: Annotated[SessionNote, Depends(get_my_open_note)],  # 주소의 note_id로 '내 학생의 상담일지'를 찾아 준다 (아니면 404). 케이스를 종결했으면 409
    db: Annotated[Session, Depends(get_db)],  # DB 세션
):
    """자기 학생의 상담일지를 지운다. 지운 뒤에는 돌려줄 내용이 없으니 204 (MVP 때 진짜 삭제 - DEV_FLOW 결정 4단계)"""
    db.delete(note)
    db.commit()