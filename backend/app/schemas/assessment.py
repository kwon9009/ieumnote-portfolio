"""검사 목록 스키마"""
from pydantic import BaseModel


class AssessmentListItem(BaseModel):
    """검사 시작 화면의 한 줄 — 무엇을 하는 검사인지와 길이. 문항 · 채점 규칙은 담지 않는다."""
    id: str  # 예: "phq_a" — 검사를 시작할 때 이 값을 보낸다
    name: str  # 예: "PHQ-A"
    full_name: str | None  # 예: "Patient Health Questionnaire for Adolescents (청소년 우울 선별검사)"
    topic: str | None  # 예: "우울"
    item_count: int  # 문항 수
    minutes: int | None  # 대략 걸리는 시간(분)
    has_crisis_item: bool  # 위기 문항이 있는가 — 상담사가 미리 알고 시작하도록 ('위기 문항 포함')
    builtin: bool  # 기본 제공 검사인가 (아니면 내가 등록한 검사)
    printable: bool  # 인쇄용 검사지를 만들 수 있는가 (F8, 결정 29 — 정의 파일의 print_allowed)
    interview: bool = False  # 상담사가 묻고 바로 입력하는 면담형 검사인가 (F23-a, P4 Screener): 종이 검사지를 나눠 주지 않는다
    interview_sheet: bool = False  # 상담사가 손으로 적는 면담 검사지를 뽑을 수 있는가 (F23-b)
    supervised: bool = False  # 상담사 옆에서만 실시하는 검사인가 (F23-e): 다른 기기와 학급 실시를 열 수 없다
    source: str | None  # 출처 · 사용 조건 한 줄 (F18-b, 결정 88) — 기본 제공은 정의의 print_source, 등록 검사는 등록자가 적은 근거
    modes: list[str]  # 허용 실시 방식 (F18-c, 결정 89): "onscreen"(화면 · 다른 기기 · 학급) · "paper"(종이 · 면담). 종이만인 검사는 화면 줄이 흐려진다
