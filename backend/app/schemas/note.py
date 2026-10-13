"""상담일지 스키마"""
from datetime import datetime

from pydantic import BaseModel, Field

class NoteOut(BaseModel):
    """상담일지 한 건."""
    id: int
    held_at: datetime   # 상담한 날짜.시각
    content: str        # 회기 내용 — 민감정보, 실서비스에선 암호화 대상
    next_plan: str | None   # 다음 회기 계획

class NoteCreate(BaseModel):
    """새 상담일지를 만들 때 받는 스키마. 케이스와 작성자는 여기서 받지 않는다 (주소와 토큰에서 정해진다)."""
    held_at: datetime       # 상담한 날짜·시각 (필수)
    content: str = Field(min_length=1)  # 회기 내용 — 민감정보, 실서비스에선 암호화 대상 (필수, 최소 1자 이상)
    next_plan: str | None = None   # 다음 회기 계획 (선택)
