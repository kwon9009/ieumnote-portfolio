# note.py : 상담일지 스키마 정의 파일

"""상담일지 스키마"""
from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, NaiveDatetime, StringConstraints

# 회기 내용: 앞뒤 공백을 지운 뒤 한 글자 이상 — 공백만 친 일지("   ")가 저장되지 않게 (2026-10-22 재검토)
Content = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
# 일지 구분 (4-10, 결정 18): 학생 회기 · 보호자 상담 — 보호자 통화도 같은 케이스의 일지로 남기되 회기로 세지 않는다
NoteKind = Literal["student", "guardian"]

class NoteOut(BaseModel):
    """상담일지 한 건."""
    id: int
    held_at: datetime   # 상담한 날짜.시각
    kind: NoteKind      # 학생 회기 · 보호자 상담 (4-10)
    content: str        # 회기 내용 — 민감정보, DB에선 암호화(F5-1b)
    next_plan: str | None   # 다음 회기 계획
    discarded_at: datetime | None = None  # 지운 시각 — 살아 있는 일지는 null, 케이스의 '지운 일지' 목록에서만 값이 있다 (P5-5)

class NoteCreate(BaseModel):
    """새 상담일지를 만들 때 받는 스키마. 케이스와 작성자는 여기서 받지 않는다 (주소와 토큰에서 정해진다)."""
    held_at: NaiveDatetime      # 상담한 날짜·시각 (필수, 한국 시간 - 끝에 Z 같은 시간대 표시가 붙으면 422 에러)
    kind: NoteKind = "student"  # 비우면 학생 회기 (4-10)
    content: Content            # 회기 내용 — 민감정보, DB에선 암호화(F5-1b) (필수, 공백을 뺀 한 글자 이상)
    next_plan: str | None = None   # 다음 회기 계획 (선택)

class NoteUpdate(BaseModel):
    """상담일지를 고칠 때 받는 스키마. 전부 선택 - 보낸 칸만 바뀐다. null은 '안 바꿈'으로 본다."""
    held_at: NaiveDatetime | None = None    # 상담한 날짜·시각 (한국 시간)
    kind: NoteKind | None = None            # 학생 회기 ↔ 보호자 상담 (4-10)
    content: Content | None = None          # 회기 내용 — 공백만 보내면 422 (빈 일지로 만들 수 없다)
    next_plan: str | None = None   # 다음 회기 계획 (비우려면 "" 빈 글자를 보낸다)
