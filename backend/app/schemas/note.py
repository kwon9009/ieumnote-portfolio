# note.py : 상담일지 스키마 정의 파일

"""상담일지 스키마"""
from datetime import datetime

from pydantic import BaseModel, Field, NaiveDatetime

class NoteOut(BaseModel):
    """상담일지 한 건."""
    id: int
    held_at: datetime   # 상담한 날짜.시각
    content: str        # 회기 내용 — 민감정보, 실서비스에선 암호화 대상
    next_plan: str | None   # 다음 회기 계획

class NoteCreate(BaseModel):
    """새 상담일지를 만들 때 받는 스키마. 케이스와 작성자는 여기서 받지 않는다 (주소와 토큰에서 정해진다)."""
    held_at: NaiveDatetime      # 상담한 날짜·시각 (필수, 한국 시간 - 끝에 Z 같은 시간대 표시가 붙으면 422 에러)
    content: str = Field(min_length=1)  # 회기 내용 — 민감정보, 실서비스에선 암호화 대상 (필수, 최소 1자 이상)
    next_plan: str | None = None   # 다음 회기 계획 (선택)

class NoteUpdate(BaseModel):
    """상담일지를 고칠 때 받는 스키마. 전부 선택 - 보낸 칸만 바뀐다. null은 '안 바꿈'으로 본다."""
    held_at: NaiveDatetime | None = None    # 상담한 날짜·시각 (한국 시간)
    content: str | None = Field(default=None, min_length=1)  # 회기 내용 — 민감정보, 실서비스에선 암호화 대상 (최소 1자 이상)
    next_plan: str | None = None   # 다음 회기 계획 (비우려면 "" 빈 글자를 보낸다)