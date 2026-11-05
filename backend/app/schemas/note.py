# note.py : 상담일지 스키마 정의 파일

"""상담일지 스키마"""
from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, Field, NaiveDatetime, StringConstraints

# 회기 내용: 앞뒤 공백을 지운 뒤 한 글자 이상 — 공백만 친 일지("   ")가 저장되지 않게 (2026-10-22 재검토)
Content = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
# 누구와 (4-10 · F9-a, 결정 18 · 38): 학생 · 보호자 · 담임/교사 · 기타 — 회기 번호는 학생만 센다. 나이스 중분류가 여기서 정해진다(학생 → 개인상담,
# 보호자 → 학부모상담, 담임/교사 → 교원 자문). 담임 상의는 케이스를 열 일이 아닌 때가 많아 F9-a2의 '기록 한 줄'과도 같은 값을 쓴다
NoteKind = Literal["student", "guardian", "teacher", "other"]
# 방법 — 나이스 상담매체: 대면 · 전화 · 온라인 (F9-a)
NoteMethod = Literal["in_person", "phone", "online"]
# 걸린 시간(분) — 나이스 상담시간. 1분~10시간. 비우면 '아직 안 채움'(저장은 막지 않는다 — 내보내기의 '채울 줄')
Minutes = Annotated[int, Field(ge=1, le=600)]
# 나이스 한 줄 — 상담내용 칸에 들어갈 짧은 글(이름 없이). 비우면 내보낼 때 '대인관계 관련 개인상담'처럼 자동(F9-b)
NeisLine = Annotated[str, StringConstraints(strip_whitespace=True, max_length=200)]

class NoteOut(BaseModel):
    """상담일지 한 건."""
    id: int
    held_at: datetime   # 상담한 날짜.시각
    kind: NoteKind      # 누구와 (4-10 · F9-a)
    content: str        # 회기 내용 — 민감정보, DB에선 암호화(F5-1b)
    next_plan: str | None   # 다음 회기 계획
    method: NoteMethod       # 방법 (F9-a)
    minutes: int | None      # 걸린 시간(분) — 비어 있으면 아직 안 채움
    neis_type: str | None    # 나이스 상담구분 — '누구와'에 맞는 목록(data/neis_types.json)의 값. 암호화(결정 32 — '자해 및 자살' 같은 값)
    neis_line: str | None    # 나이스 한 줄 — 암호화
    case_id: int | None = None  # 어느 상담(케이스)에 붙었나 — 비어 있으면 접수 전 기록 (결정 65: 첫 학생 회기가 상담을 시작하면 채워진다)
    case_id: int | None = None  # 어느 상담(케이스)에 붙었나 — 비어 있으면 접수 전 기록 (결정 65: 첫 학생 회기가 상담을 시작하면 채워진다)
    schedule_id: int | None = None  # 짝이 되는 일정 (결정 64) — 이행 전 일지는 비어 있을 수 있다
    pre_intake: bool = False  # 케이스 없이 적은 '기록 한 줄'인가 (F9-a2-①b, 결정 53) — 접수 뒤 케이스에 붙어도 '접수 전 기록'으로 보이고 회기를 세지 않는다
    discarded_at: datetime | None = None  # 지운 시각 — 살아 있는 일지는 null, 케이스의 '지운 일지' 목록에서만 값이 있다 (P5-5)
    transcript_status: str | None = None  # 회기의 축어록 상태 (F12): null(없음) · queued · running · done · failed · confirmed — 케이스 화면의 '축어록' 링크 글자

class NoteCreate(BaseModel):
    """새 상담일지를 만들 때 받는 스키마. 케이스(또는 학생)와 작성자는 여기서 받지 않는다 (주소와 토큰에서 정해진다). 그날의 자리(학년도 · 학년 · 반)는 서버가 학생에서 채운다.
    케이스 없는 학생의 '기록 한 줄'(F9-a2-①b)도 같은 모양 — content가 메모 한 줄이다."""
    held_at: NaiveDatetime      # 상담한 날짜·시각 (필수, 한국 시간 - 끝에 Z 같은 시간대 표시가 붙으면 422 에러)
    kind: NoteKind = "student"  # 비우면 학생 (4-10)
    content: Content            # 회기 내용 — 민감정보, DB에선 암호화(F5-1b) (필수, 공백을 뺀 한 글자 이상)
    next_plan: str | None = None   # 다음 회기 계획 (선택)
    method: NoteMethod = "in_person"   # 비우면 대면 — 화면은 보호자면 전화를 미리 고른다
    minutes: Minutes | None = None
    neis_type: str | None = None   # 목록에 없는 값 · 다른 '누구와'의 값은 422 (services/neis.check_neis_type)
    neis_line: NeisLine | None = None

class NoteUpdate(BaseModel):
    """상담일지를 고칠 때 받는 스키마. 전부 선택 - 보낸 칸만 바뀐다. null은 '안 바꿈'으로 본다."""
    held_at: NaiveDatetime | None = None    # 상담한 날짜·시각 (한국 시간)
    kind: NoteKind | None = None            # 누구와 — 바꾸면 상담구분이 새 목록에 맞아야 한다(아니면 422 — 화면은 함께 보낸다)
    content: Content | None = None          # 회기 내용 — 공백만 보내면 422 (빈 일지로 만들 수 없다)
    next_plan: str | None = None   # 다음 회기 계획 (비우려면 "" 빈 글자를 보낸다)
    method: NoteMethod | None = None
    minutes: Minutes | None = None   # 비울 수는 없다(한 번 적은 시간은 고치기만) — 0분이 없으니 빈 값과 '안 바꿈'을 가르지 않는다
    neis_type: str | None = None     # 비우려면 "" (null은 '안 바꿈')
    neis_line: NeisLine | None = None   # 비우려면 "" (null은 '안 바꿈') — 200자까지
