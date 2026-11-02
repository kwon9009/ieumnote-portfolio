"""일정 주소 (4-6): 잡기 · 고치기(완료 · 취소 · 시각 · 메모) · 학생의 다음 일정 · 기간 조회(4-11). 내 일정만 — 남의 것은 없는 것처럼 404."""
from datetime import date, datetime, time, timedelta
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session, selectinload

from ..core.clock import now_kst
from ..database import get_db
from ..deps import claim_student, get_current_counselor, get_my_student, mine_or_unassigned, usable_assessments
from ..models import Assessment, Counselor, ScheduleItem, Student
from ..schemas.schedule import ScheduleCreate, ScheduleItemOut, ScheduleUpdate
from ..services.neis import check_schedule_neis
from ..services.schedules import schedule_out

router = APIRouter()

SCHEDULE_HORIZON_DAYS = 365  # 오늘에서 앞뒤로 이보다 먼 날짜는 연도 오타로 본다 (결정 30 — 지난 날짜도 이 안이면 된다)
RANGE_MAX_DAYS = 62  # 기간 조회 상한 — 월간 격자(최대 42칸) + 여유. 1년 치를 한 번에 당기지 않게 (4-11)


NEIS_FIELDS = ("neis_group", "neis_type", "minutes", "headcount", "neis_line")   # 학생 없는 일정의 나이스 한 줄 (F9-a2-①a)


def check_starts_at(starts_at: datetime) -> None:
    """일시의 범위: 오늘에서 앞뒤 1년 안. 지난 날짜도 된다(결정 30, 2026-10-27 결정 — 4-6의 '오늘 0시부터'를 풀었다):
    상담은 미뤄지거나 당겨져 지난 일정도 옮기게 되고, 깜빡하거나 실수로 못 적은 지난 상담 · 회의는 뒤늦게라도 적을 길이 있어야 한다.
    지난 날짜의 학생 일정은 홈 '지난 일정'(2주 안)과 월간 화면에 보여 '일지 쓰기' · 완료 · 취소로 이어진다. 1년 넘게 떨어진 날짜는 거의 연도 오타다.
    화면의 일시 칸도 같은 범위를 min · max로 미리 보인다(format.scheduleRange)."""
    today = now_kst().date()
    earliest = today - timedelta(days=SCHEDULE_HORIZON_DAYS)
    latest = today + timedelta(days=SCHEDULE_HORIZON_DAYS)
    if not earliest <= starts_at.date() <= latest:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail="일정은 앞뒤 1년 안에서만 잡을 수 있습니다.")


def get_my_schedule_item(
    item_id: int,
    counselor: Annotated[Counselor, Depends(get_current_counselor)],
    db: Annotated[Session, Depends(get_db)],
) -> ScheduleItem:
    """주소의 item_id가 '내 일정'이면 돌려준다. 없거나 남의 것이면 똑같이 404."""
    item = db.query(ScheduleItem).filter(ScheduleItem.id == item_id, ScheduleItem.counselor_id == counselor.id).first()
    if item is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="일정을 찾을 수 없습니다.")
    return item


@router.get("/schedule", response_model=list[ScheduleItemOut])
def list_schedule(
    counselor: Annotated[Counselor, Depends(get_current_counselor)],
    db: Annotated[Session, Depends(get_db)],
    start: Annotated[date, Query(alias="from")],  # from 은 파이썬 예약어라 이름만 바꿔 받는다
    end: Annotated[date, Query(alias="to")],
):
    """기간 조회 (4-11): from 0시 ≤ 시각 < to 다음 날 0시의 내 일정, 취소 빼고(홈과 같은 규칙), 시각순 — 두 달 넘으면 422, 열람 기록 없음(일정은 메모 급)."""
    if end < start or (end - start).days > RANGE_MAX_DAYS:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail="기간은 두 달 안에서만 조회할 수 있습니다.")
    items = (
        db.query(ScheduleItem)
        .filter(ScheduleItem.counselor_id == counselor.id, ScheduleItem.status != "cancelled")
        .filter(ScheduleItem.starts_at >= datetime.combine(start, time.min), ScheduleItem.starts_at < datetime.combine(end + timedelta(days=1), time.min))
        .options(selectinload(ScheduleItem.student), selectinload(ScheduleItem.assessment))
        .order_by(ScheduleItem.starts_at, ScheduleItem.id)
        .all()
    )
    return [schedule_out(item) for item in items]


@router.post("/schedule", status_code=status.HTTP_201_CREATED, response_model=ScheduleItemOut)
def create_schedule(
    body: ScheduleCreate,
    counselor: Annotated[Counselor, Depends(get_current_counselor)],
    db: Annotated[Session, Depends(get_db)],
):
    """일정 잡기. 학생 일정이면 내 학생이어야 한다(아니면 404 — 있다는 것도 알려 주지 않는다). 검사는 내가 쓸 수 있는 것만.
    상태는 '예정', 출처는 '직접 등록' — 검사 결과로 자동 잡히는 재검사(retest_rule)는 나중(⑪)."""
    check_starts_at(body.starts_at)
    if body.student_id is not None:
        mine = db.query(Student).filter(Student.id == body.student_id, mine_or_unassigned(counselor)).first()
        if mine is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="학생을 찾을 수 없습니다.")
        claim_student(db, mine, counselor)  # 담당 없는 학생이면 일정을 잡는 내가 담당이 된다 (결정 17)
    if body.assessment_id is not None:
        if usable_assessments(db, counselor).filter(Assessment.id == body.assessment_id).first() is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="검사를 찾을 수 없습니다.")
    item = ScheduleItem(
        counselor_id=counselor.id, student_id=body.student_id, kind=body.kind, title=body.title,
        assessment_id=body.assessment_id, starts_at=body.starts_at, note=body.note or None, status="planned", source="manual",
    )
    db.add(item)
    db.commit()
    db.refresh(item)
    return schedule_out(item)


@router.patch("/schedule/{item_id}", response_model=ScheduleItemOut)
def update_schedule(
    body: ScheduleUpdate,
    item: Annotated[ScheduleItem, Depends(get_my_schedule_item)],
    db: Annotated[Session, Depends(get_db)],
):
    """완료 · 취소 · 다시 예정, 시각 · 메모 고치기. 보낸 칸만 바뀐다.
    지우는 주소는 없다 — 잘못 잡은 일정은 취소하면 화면에서 사라진다(기록은 남는다)."""
    changes = body.model_dump(exclude_unset=True)
    if changes.get("status") is not None:
        if changes["status"] != item.status:  # 완료한 시각 — 홈 '지난 일정'이 오늘 완료한 것을 흐리게 남긴다 (F1). 다시 예정 · 취소면 비운다
            item.done_at = now_kst() if changes["status"] == "done" else None
        item.status = changes["status"]
    if changes.get("starts_at") is not None:
        check_starts_at(changes["starts_at"])  # 시각을 옮길 때만 범위를 본다 — 지난 일정을 완료 · 취소하는 것은 그대로
        item.starts_at = changes["starts_at"]
    if changes.get("note") is not None:
        item.note = changes["note"] or None  # ""는 비우기
    if any(field in changes for field in NEIS_FIELDS):   # 학생 없는 일정의 나이스 한 줄 (F9-a2-①a) — 보낸 칸만, 중분류 · 상담구분은 바뀐 뒤의 짝으로 본다
        group_after = changes.get("neis_group", item.neis_group) or None
        type_after = changes.get("neis_type", item.neis_type) or None   # ""는 비우기
        item.neis_group = check_schedule_neis(item.kind, group_after, type_after)
        item.neis_type = type_after
        if "minutes" in changes:
            item.minutes = changes["minutes"]
        if "headcount" in changes:
            item.headcount = changes["headcount"]
        if "neis_line" in changes:
            item.neis_line = changes["neis_line"] or None
    db.commit()
    db.refresh(item)
    return schedule_out(item)


@router.get("/students/{student_id}/schedule", response_model=list[ScheduleItemOut])
def list_student_schedule(
    student: Annotated[Student, Depends(get_my_student)],
    counselor: Annotated[Counselor, Depends(get_current_counselor)],
    db: Annotated[Session, Depends(get_db)],
):
    """이 학생의 예정 일정 — 오늘 0시부터, 가까운 순 (케이스 화면의 '다음 일정'). 오늘 0시부터라
    오늘 지난 시각으로 뒤늦게 적은 일정도 바로 보인다. 어제 이전의 '예정'은 빼고(2주 안의 것은 홈 '지난 일정'에 보인다). 학생 표의 next_schedule_at(지금 이후 가장 가까운 한 건)은 그대로."""
    items = (
        db.query(ScheduleItem)
        .filter(ScheduleItem.counselor_id == counselor.id, ScheduleItem.student_id == student.id,
                ScheduleItem.status == "planned", ScheduleItem.starts_at >= datetime.combine(now_kst().date(), time.min))
        .options(selectinload(ScheduleItem.assessment))
        .order_by(ScheduleItem.starts_at, ScheduleItem.id)
        .all()
    )
    return [schedule_out(item) for item in items]
