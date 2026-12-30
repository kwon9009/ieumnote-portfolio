"""일정 응답을 만든다."""

from ..models import ScheduleItem


def program_default_group(item: ScheduleItem) -> str | None:
    """프로그램 일정의 기본 중분류. 검사가 있으면 심리검사, 없으면 프로그램 운영."""
    if item.kind != "program":
        return None
    return "심리검사" if item.assessment_id else "프로그램 운영"


def schedule_out(item: ScheduleItem) -> dict:
    return {
        "id": item.id,
        "kind": item.kind,
        "relation": item.relation,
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
        "neis_group": item.neis_group,
        "neis_type": item.neis_type,
        "minutes": item.minutes,
        "headcount": item.headcount,
        "neis_line": item.neis_line,
        "note_id": item.log.id if item.log is not None else None,
    }
