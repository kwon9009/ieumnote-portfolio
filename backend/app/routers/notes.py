"""상담일지 쓰기/고치기/지우기 주소. 자기 학생의 케이스에만 접근 가능."""
from typing import Annotated

from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from ..database import get_db
from ..deps import get_current_counselor, get_my_case  # 주소의 case_id로 '내 학생의 케이스'를 찾아 준다 (아니면 404)
from ..models import Case, Counselor, SessionNote
from ..schemas.note import NoteCreate, NoteOut  # 상담일지 스키마

router = APIRouter()

@router.post("/cases/{case_id}/notes", status_code=status.HTTP_201_CREATED, response_model=NoteOut)     # HTTP_201_CREATED: 새로 만들었음을 나타내는 상태코드 / NoteOut: 상담일지 한 건 스키마
def create_note(
    note_in: NoteCreate,  # 새 상담일지를 만들 때 받는 스키마
    case: Annotated[Case, Depends(get_my_case)],  # 주소의 case_id로 '내 학생의 케이스'를 찾아 준다 (아니면 404)
    counselor: Annotated[Counselor, Depends(get_current_counselor)],  # 현재 로그인한 상담사
    db: Session = Depends(get_db),  # DB 세션
):
    """자기 학생의 케이스에 새 상담일지를 쓴다. 작성자는 요청 내용이 아니라 토큰에서 정한다. 작성자를 요청 내용에서 받으면 다른 상담사가 쓴 것처럼 꾸밀 수 있기 때문이다."""
    note = SessionNote(
        case_id=case.id,            # 어느 케이스인지: 주소에서 (get_my_case가 '내 것'임을 이미 확인함)
        counselor_id=counselor.id,      # 누가 썼는지: 토큰에서 받음 <-> 요청 내용에서 받으면 작성자를 꾸밀 수 있다
        held_at=note_in.held_at,
        content=note_in.content,
        next_plan=note_in.next_plan,
    )
    db.add(note)
    db.commit()
    db.refresh(note)        # DB가 채운 값(id 등)을 다시 읽어 온다
    return note
