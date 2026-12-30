"""홈 화면 메모 API."""

from typing import Annotated

from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from ..core.clock import now_kst
from ..database import get_db
from ..deps import get_current_counselor, get_my_memo
from ..models import Counselor, Memo
from ..schemas.memo import MemoCreate, MemoOut, MemoUpdate

router = APIRouter()


@router.post("/memos", status_code=status.HTTP_201_CREATED, response_model=MemoOut)
def create_memo(
    memo_in: MemoCreate,
    counselor: Annotated[Counselor, Depends(get_current_counselor)],
    db: Annotated[Session, Depends(get_db)],
):
    """메모를 추가한다."""
    memo = Memo(counselor_id=counselor.id, content=memo_in.content)
    db.add(memo)
    db.commit()
    db.refresh(memo)
    return memo


@router.patch("/memos/{memo_id}", response_model=MemoOut)
def update_memo(
    memo_in: MemoUpdate,
    memo: Annotated[Memo, Depends(get_my_memo)],
    db: Annotated[Session, Depends(get_db)],
):
    """메모를 고치거나 완료 표시를 바꾼다. 보낸 칸만 바뀐다."""
    if memo_in.content is not None:
        memo.content = memo_in.content
    if memo_in.done is not None:
        memo.done_at = now_kst() if memo_in.done else None
    db.commit()
    db.refresh(memo)
    return memo


@router.delete("/memos/{memo_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_memo(
    memo: Annotated[Memo, Depends(get_my_memo)],
    db: Annotated[Session, Depends(get_db)],
):
    """메모를 지운다."""
    db.delete(memo)
    db.commit()
