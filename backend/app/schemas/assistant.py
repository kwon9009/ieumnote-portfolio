"""AI 도우미 (F13, 결정 83): 일지 초안 · 축어록 요약의 주고받는 모양. 초안은 저장되지 않는다 — 상담사가 검토해 칸에 넣을 때 상담일지로 저장된다."""
from typing import Annotated

from pydantic import BaseModel, StringConstraints

from .note import NoteKind


class AssistantStatusOut(BaseModel):
    available: bool
    model: str
    reason: str | None   # 쓸 수 없을 때 할 일 한 줄(Ollama 설치 · 모델 받기)
    label: str | None    # 내장 엔진 모델의 구분 이름(경량 · 균형 · 고성능, F20-a). 바깥 서버의 모델이면 None — 화면은 그때 model을 그대로 보인다


class DraftIn(BaseModel):
    """일지 초안 요청 — 지금 양식에 적은 것들. 누구의 것인지는 note_id(고치기 — 그 회기의 확정 축어록을 인용) › case_id › student_id(새 일지) 중 하나"""
    student_id: int | None = None
    case_id: int | None = None
    note_id: int | None = None
    memo: Annotated[str, StringConstraints(strip_whitespace=True, max_length=20_000)] = ""   # 상세 일지 칸에 적은 메모 — 열 글자는 있어야 한다(없으면 422)
    kind: NoteKind = "student"
    neis_type: str | None = None


class DraftOut(BaseModel):
    content: str   # 상세 일지 초안
    neis_line: str   # 나이스용 간결 일지(이름 없이, 200자). '다음 계획'은 모델이 쓰지 않는다 — 상담사 몫
    sources: list[str]   # 근거 — 무엇을 보고 썼나(이번 회기 메모 · 지난 회기 기록 N건 · 확정한 축어록 N줄)
    warnings: list[str]   # 진단 표현이 섞였을 때의 안내
    model: str
    seconds: float


class SummaryOut(BaseModel):
    summary: str
    sources: list[str]
    warnings: list[str]
    model: str
    seconds: float
