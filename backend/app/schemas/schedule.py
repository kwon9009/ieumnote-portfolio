"""일정 스키마 (4-6). 대시보드 '오늘 · 내일 일정'과 케이스 화면 '다음 일정'이 같은 모양(ScheduleItemOut)을 쓴다."""
from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, Field, NaiveDatetime, StringConstraints, model_validator

from .student import StudentBrief

ScheduleKind = Literal["counseling", "guardian", "retest", "class_test", "meeting", "admin", "other"]  # admin(행정 업무)은 F9-a2-①a — 학생 없는 일 가운데 나이스에 올리는 것(결정 52)
Title = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]  # 학생 없는 일정의 이름
Note = Annotated[str, StringConstraints(strip_whitespace=True, max_length=200)]  # 한 줄 메모
STUDENT_KINDS = ("counseling", "guardian", "retest")  # 학생 일정 — 학생 표 · 케이스의 '다음 일정'에 붙는 종류. 학생 없이는 못 잡는다


class ScheduleItemOut(BaseModel):
    """일정 한 건 (오늘 · 내일 · 학생의 다음 일정)."""
    id: int
    kind: str  # counseling | guardian | retest | class_test | meeting | other
    title: str | None
    student: StudentBrief | None
    assessment_name: str | None
    assessment_id: str | None  # 재검사 줄의 '검사 시작' 링크가 검사를 고른 채로 열려고 (4-7)
    starts_at: datetime
    ends_at: datetime | None
    note: str | None
    status: str  # planned | done | cancelled (대시보드 · 다음 일정은 cancelled를 보내지 않는다)
    source: str  # manual | retest_rule
    done_at: datetime | None  # 완료한 시각 (F1) — 월간 일정 화면의 '지난 일정' 칸이 오늘 완료한 줄을 흐리게 남길 때 본다(결정 60, 홈 '지난 일정'과 같은 규칙). 예정이면 None
    # 학생 없는 일정의 나이스 한 줄 (F9-a2-①a, 결정 40): 학급 검사 · 연계 회의 · 행정 업무를 완료할 때. 학생 일정 · 기타는 늘 비어 있다
    neis_group: str | None
    neis_type: str | None
    minutes: int | None
    headcount: int | None
    neis_line: str | None


class ScheduleCreate(BaseModel):
    """일정을 잡을 때 받는 모양. 상담사는 토큰에서, 상태(예정) · 출처(직접 등록)는 서버가 정한다."""
    kind: ScheduleKind
    starts_at: NaiveDatetime  # 한국 시간, 시간대 표시 없이 (상담일지와 같은 규칙 — 끝에 Z가 붙으면 422)
    student_id: int | None = None  # 학생 일정이면 내 학생 번호
    title: Title | None = None  # 학생 없는 일정(학급 검사 · 회의 · 기타)의 이름
    assessment_id: str | None = None  # 재검사 · 학급 검사의 검사
    note: Note | None = None

    @model_validator(mode="after")
    def student_or_title(self) -> "ScheduleCreate":
        """학생 일정(개인상담 · 보호자 상담 · 재검사)은 학생이 있어야 한다 — 제목만 적으면 학생 표 · 케이스의 '다음 일정'에 안 붙는다.
        그 밖(학급 검사 · 회의 · 기타)은 학생이나 제목으로 부른다 — 둘 다 없으면 화면에 보여 줄 이름이 없다."""
        if self.kind in STUDENT_KINDS and self.student_id is None:
            raise ValueError("학생을 골라 주세요.")
        if self.student_id is None and self.title is None:
            raise ValueError("학생이나 제목 중 하나는 있어야 합니다.")
        return self


Minutes = Annotated[int, Field(ge=1, le=600)]   # 걸린 시간(분) — 상담일지와 같은 범위
Headcount = Annotated[int, Field(ge=1, le=2000)]   # 상담인원(명) — 전교생 규모까지
NeisLine = Annotated[str, StringConstraints(strip_whitespace=True, max_length=200)]   # 나이스 상담내용 한 줄 — 상담일지와 같은 길이


class ScheduleUpdate(BaseModel):
    """일정 고치기: 상태(완료 · 취소 · 다시 예정) · 시각 · 메모 · 학생 없는 일정의 나이스 한 줄(F9-a2-①a). 전부 선택 — 보낸 칸만 바뀐다."""
    status: Literal["planned", "done", "cancelled"] | None = None
    starts_at: NaiveDatetime | None = None
    note: Note | None = None  # null은 '안 바꿈', 비우려면 ""
    # 나이스 한 줄 — 학급 검사 · 연계 회의 · 행정 업무만(학생 일정은 상담일지에, '기타'는 나이스에 안 올림 → 422). 중분류는 종류가 하나면 서버가 채운다
    neis_group: str | None = None
    neis_type: str | None = None   # ""는 비우기
    minutes: Minutes | None = None
    headcount: Headcount | None = None
    neis_line: NeisLine | None = None   # ""는 비우기
