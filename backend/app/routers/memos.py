"""메모 주소 (P4 4-1) — 대시보드 체크 목록. 자기 메모만 쓰고 · 고치고 · 끝내고 · 지운다."""
from typing import Annotated

from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from ..core.clock import now_kst
from ..database import get_db
from ..deps import get_current_counselor, get_my_memo  # get_my_memo: 주소의 memo_id가 내 메모일 때만 (아니면 404)
from ..models import Counselor, Memo
from ..schemas.memo import MemoCreate, MemoOut, MemoUpdate

router = APIRouter()


@router.post("/memos", status_code=status.HTTP_201_CREATED, response_model=MemoOut)
def create_memo(
    memo_in: MemoCreate,
    counselor: Annotated[Counselor, Depends(get_current_counselor)],
    db: Annotated[Session, Depends(get_db)],
):
    """메모 한 줄을 더한다. 주인은 토큰에서 정한다."""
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
    """내용을 고치거나 끝냄 표시를 바꾼다. done: true → 지금 시각(한국 시간), false → 다시 '아직'. 안 보낸 칸은 그대로."""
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
    """메모를 지운다 (진짜 삭제 — 개인 체크 목록이라 기록으로 남길 이유가 없다)."""
    db.delete(memo)
    db.commit()
