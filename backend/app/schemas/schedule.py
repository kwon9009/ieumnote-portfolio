"""일정 스키마 (4-6). 대시보드 '오늘 · 내일 일정'과 케이스 화면 '다음 일정'이 같은 모양(ScheduleItemOut)을 쓴다."""
from datetime import date, datetime
from typing import Annotated, Literal

from pydantic import BaseModel, Field, NaiveDatetime, StringConstraints, model_validator

from .student import StudentBrief

ScheduleKind = Literal["student", "program", "admin", "other"]  # 유형 4 (결정 64, 다른 상담 도구와 같다): 내담자별 · 프로그램별 · 행정 업무 · 기타
Relation = Literal["student", "guardian", "teacher", "other"]  # 내담자별 일정의 관계 — 상담일지의 kind와 같은 값
Title = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]  # 학생 없는 일정의 이름
Note = Annotated[str, StringConstraints(strip_whitespace=True, max_length=200)]  # 한 줄 메모
STUDENT_KINDS = ("student",)  # 학생 일정 — 학생 표 · 케이스의 '다음 일정'에 붙는 유형. 학생 없이는 못 잡는다


class ScheduleItemOut(BaseModel):
    """일정 한 건 (오늘 · 내일 · 학생의 다음 일정)."""
    id: int
    kind: str  # student | program | admin | other
    relation: str | None  # 내담자별 일정의 관계 (결정 64)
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
    note_id: int | None = None  # 짝이 되는 상담일지 번호 (결정 64) — 없으면 아직 안 쓴 일정(홈의 미작성)


Minutes = Annotated[int, Field(ge=1, le=600)]   # 걸린 시간(분) — 상담일지와 같은 범위
NeisLine = Annotated[str, StringConstraints(strip_whitespace=True, max_length=200)]   # 나이스 상담내용 한 줄 — 상담일지와 같은 길이
Content = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]


class LogCreate(BaseModel):
    """일정과 함께(또는 나중에) 쓰는 상담일지 부분 (결정 64) — 상세 일지 · 다음 계획 · 매체 · 나이스 상담구분 · 간결 일지. 일시 · 관계 · 시간은 일정 쪽 값을 쓴다."""
    content: Content
    next_plan: str | None = None
    method: Literal["in_person", "phone", "online"] = "in_person"
    minutes: Minutes | None = None  # 나중에 붙일 때 일정의 시간을 고쳐 적을 수 있다
    neis_type: str | None = None
    neis_line: NeisLine | None = None


class ScheduleCreate(BaseModel):
    """일정을 잡을 때 받는 모양. 상담사는 토큰에서, 상태(예정) · 출처(직접 등록)는 서버가 정한다."""
    kind: ScheduleKind
    relation: Relation | None = None  # 내담자별이면 관계 — 비우면 학생 본인. 다른 유형엔 두지 않는다
    starts_at: NaiveDatetime  # 한국 시간, 시간대 표시 없이 (상담일지와 같은 규칙 — 끝에 Z가 붙으면 422)
    minutes: Minutes | None = None  # 길이(분) — 끝 시각이 되고, 프로그램별 · 행정 업무는 나이스 상담시간, 내담자별은 함께 쓰는 일지의 시간
    student_id: int | None = None  # 내담자별이면 내 학생 번호
    title: Title | None = None  # 프로그램별 · 행정 업무 · 기타의 이름(일정명)
    assessment_id: str | None = None  # 내담자별(재검사) · 프로그램별(학급 검사)의 검사
    note: Note | None = None  # 한 줄 메모
    log: LogCreate | None = None  # 일지를 함께 쓰면 — 저장과 함께 일정은 완료가 된다 (내담자별만)

    @model_validator(mode="after")
    def student_or_title(self) -> "ScheduleCreate":
        """내담자별은 학생이 있어야 하고, 그 밖은 일정명이 있어야 한다. 관계와 함께 쓰는 일지는 내담자별에만."""
        if self.kind == "student":
            if self.student_id is None:
                raise ValueError("학생을 골라 주세요.")
            if self.relation is None:
                self.relation = "student"
        else:
            if self.student_id is None and self.title is None:
                raise ValueError("학생이나 제목 중 하나는 있어야 합니다.")
            if self.relation is not None:
                raise ValueError("관계는 내담자별 일정에만 둡니다.")
            if self.log is not None:
                raise ValueError("상담일지는 내담자별 일정에만 함께 씁니다.")
        return self


Headcount = Annotated[int, Field(ge=1, le=2000)]   # 상담인원(명) — 전교생 규모까지


class ScheduleUpdate(BaseModel):
    """일정 고치기: 상태(완료 · 취소 · 다시 예정) · 시각 · 메모 · 학생 없는 일정의 나이스 한 줄(F9-a2-①a). 전부 선택 — 보낸 칸만 바뀐다."""
    status: Literal["planned", "done", "cancelled"] | None = None
    relation: Relation | None = None  # 내담자별 일정의 관계 바꾸기 (결정 64)
    starts_at: NaiveDatetime | None = None
    note: Note | None = None  # null은 '안 바꿈', 비우려면 ""
    # 나이스 한 줄 — 학급 검사 · 연계 회의 · 행정 업무만(학생 일정은 상담일지에, '기타'는 나이스에 안 올림 → 422). 중분류는 종류가 하나면 서버가 채운다
    neis_group: str | None = None
    neis_type: str | None = None   # ""는 비우기
    minutes: Minutes | None = None
    headcount: Headcount | None = None
    neis_line: NeisLine | None = None   # ""는 비우기


class HolidayOut(BaseModel):
    """달력에 표시할 공휴일 하루 (F25-c): 날짜와 이름. 이름은 services/holidays.py가 정한다"""
    date: date
    name: str
