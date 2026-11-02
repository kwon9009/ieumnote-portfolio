"""일정 한 건을 화면 모양(schemas/schedule.ScheduleItemOut)으로 — 대시보드와 일정 주소가 같이 쓴다 (4-6).

한 곳에 두는 이유: 홈의 '오늘 · 내일 일정'과 케이스 화면의 '다음 일정', 방금 잡은 일정의 응답이 같은 모양이어야 화면 부품 하나로 그린다.
"""
from ..models import ScheduleItem


def schedule_out(item: ScheduleItem) -> dict:
    return {
        "id": item.id,
        "kind": item.kind,
        "title": item.title,
        "student": item.student,
        "assessment_name": item.assessment.name if item.assessment else None,
        "assessment_id": item.assessment_id,
        "starts_at": item.starts_at,
        "ends_at": item.ends_at,
        "note": item.note,
        "status": item.status,
        "source": item.source,
        "done_at": item.done_at,
        "neis_group": item.neis_group,   # 학생 없는 일정의 나이스 한 줄 (F9-a2-①a)
        "neis_type": item.neis_type,
        "minutes": item.minutes,
        "headcount": item.headcount,
        "neis_line": item.neis_line,
    }
