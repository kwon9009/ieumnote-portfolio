from pydantic import BaseModel


class AssessmentListItem(BaseModel):
    """검사 시작 화면의 목록. 문항과 채점 규칙은 넣지 않는다."""

    id: str  # 예: "phq_a"
    name: str  # 예: "PHQ-A"
    full_name: str | None
    topic: str | None
    item_count: int
    minutes: int | None  # 예상 소요 시간(분)
    has_crisis_item: bool
    builtin: bool
    printable: bool
    interview: bool = False  # 상담사가 묻고 입력하는 면담형 검사
    interview_sheet: bool = False
    supervised: bool = False  # 상담사 옆에서만 실시하는 검사
    source: str | None
    modes: list[str]  # "onscreen", "paper"
