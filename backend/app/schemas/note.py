"""상담일지 스키마"""
from datetime import datetime

from pydantic import BaseModel

class NoteOut(BaseModel):
    """상담일지 한 건."""
    id: int
    held_at: datetime   # 상담한 날짜.시각
    content: str        # 회기 내용 — 민감정보, 실서비스에선 암호화 대상
    next_plan: str | None   # 다음 회기 계획
