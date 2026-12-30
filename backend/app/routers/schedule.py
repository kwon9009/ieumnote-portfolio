"""일정 API. 조회, 등록, 수정, 일정에서 상담일지 쓰기."""

from datetime import date, datetime, time, timedelta
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session, selectinload

from ..core.clock import now_kst
from ..database import get_db
from ..deps import claim_student, get_current_counselor, get_my_student, mine_or_unassigned, usable_assessments
from ..models import Assessment, AuditLog, Case, Counselor, ScheduleItem, SessionNote, Student
from ..schemas.note import NoteCreate, NoteOut
from ..schemas.schedule import HolidayOut, LogCreate, ScheduleCreate, ScheduleItemOut, ScheduleUpdate
from ..services.cases import start_case
from ..services.holidays import holidays_between
from ..services.neis import check_schedule_neis
from ..services.schedules import program_default_group, schedule_out
from .notes import new_note

router = APIRouter()

SCHEDULE_HORIZON_DAYS = 365  # 오늘에서 이보다 먼 날짜는 연도를 잘못 적은 것으로 본다
RANGE_MAX_DAYS = 62  # 달력 한 달(최대 42칸)보다 조금 넉넉하게


NEIS_FIELDS = ("neis_group", "neis_type", "minutes", "headcount", "neis_line")


def check_starts_at(starts_at: datetime) -> None:
    """일시가 오늘에서 앞뒤 1년 안인지 확인한다. 뒤늦게 적는 상담도 있어 지난 날짜도 받는다.

    화면의 날짜 칸도 같은 범위를 쓴다(format.scheduleRange).
    """
    today = now_kst().date()
    earliest = today - timedelta(days=SCHEDULE_HORIZON_DAYS)
    latest = today + timedelta(days=SCHEDULE_HORIZON_DAYS)
    if not earliest <= starts_at.date() <= latest:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail="일정은 앞뒤 1년 안에서만 잡을 수 있습니다."
        )


def get_my_schedule_item(
    item_id: int,
    counselor: Annotated[Counselor, Depends(get_current_counselor)],
    db: Annotated[Session, Depends(get_db)],
) -> ScheduleItem:
    """내 일정이면 돌려준다. 아니면 404."""
    item = db.query(ScheduleItem).filter(ScheduleItem.id == item_id, ScheduleItem.counselor_id == counselor.id).first()
    if item is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="일정을 찾을 수 없습니다.")
    return item


@router.get("/schedule", response_model=list[ScheduleItemOut])
def list_schedule(
    counselor: Annotated[Counselor, Depends(get_current_counselor)],
    db: Annotated[Session, Depends(get_db)],
    start: Annotated[date, Query(alias="from")],  # from은 파이썬 예약어
    end: Annotated[date, Query(alias="to")],
):
    """기간 안의 내 일정(시각순). 취소한 일정은 빼고, 두 달이 넘으면 422."""
    if end < start or (end - start).days > RANGE_MAX_DAYS:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail="기간은 두 달 안에서만 조회할 수 있습니다."
        )
    items = (
        db.query(ScheduleItem)
        .filter(ScheduleItem.counselor_id == counselor.id, ScheduleItem.status != "cancelled")
        .filter(
            ScheduleItem.starts_at >= datetime.combine(start, time.min),
            ScheduleItem.starts_at < datetime.combine(end + timedelta(days=1), time.min),
        )
        .options(
            selectinload(ScheduleItem.student), selectinload(ScheduleItem.assessment), selectinload(ScheduleItem.log)
        )
        .order_by(ScheduleItem.starts_at, ScheduleItem.id)
        .all()
    )
    return [schedule_out(item) for item in items]


@router.get("/holidays", response_model=list[HolidayOut])
def list_holidays(
    _counselor: Annotated[Counselor, Depends(get_current_counselor)],
    start: Annotated[date, Query(alias="from")],
    end: Annotated[date, Query(alias="to")],
):
    """달력에 표시할 공휴일."""
    if end < start or (end - start).days > RANGE_MAX_DAYS:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail="기간은 두 달 안에서만 조회할 수 있습니다."
        )
    return [HolidayOut(date=day, name=name) for day, name in holidays_between(start, end)]


@router.post("/schedule", status_code=status.HTTP_201_CREATED, response_model=ScheduleItemOut)
def create_schedule(
    body: ScheduleCreate,
    counselor: Annotated[Counselor, Depends(get_current_counselor)],
    db: Annotated[Session, Depends(get_db)],
):
    """일정을 등록한다. 상담일지를 함께 보내면 완료된 일정이 된다."""
    check_starts_at(body.starts_at)
    if body.student_id is not None:
        mine = db.query(Student).filter(Student.id == body.student_id, mine_or_unassigned(counselor)).first()
        if mine is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="학생을 찾을 수 없습니다.")
        claim_student(db, mine, counselor)
    if body.assessment_id is not None:
        if usable_assessments(db, counselor).filter(Assessment.id == body.assessment_id).first() is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="검사를 찾을 수 없습니다.")
    item = ScheduleItem(
        counselor_id=counselor.id,
        student_id=body.student_id,
        kind=body.kind,
        relation=body.relation,
        title=body.title,
        assessment_id=body.assessment_id,
        starts_at=body.starts_at,
        ends_at=body.starts_at + timedelta(minutes=body.minutes) if body.minutes else None,
        minutes=body.minutes if body.kind in ("program", "admin") else None,
        note=body.note or None,
        status="planned",
        source="manual",
    )
    db.add(item)
    if body.log is not None:
        db.flush()
        attach_log(db, item, body.log, counselor, minutes=body.minutes)
    db.commit()
    db.refresh(item)
    return schedule_out(item)


def open_case_of(db: Session, student_id: int) -> Case | None:
    """진행 중인 케이스. 없으면 None."""
    return db.query(Case).filter(Case.student_id == student_id, Case.status != "closed").first()


def attach_log(
    db: Session, item: ScheduleItem, log: LogCreate, counselor: Counselor, *, minutes: int | None
) -> SessionNote:
    """일정에 상담일지를 붙이고 완료로 바꾼다. 진행 중인 케이스가 없으면 접수 전 기록이 된다."""
    if item.kind != "student" or item.student is None:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail="상담일지는 내담자별 일정에만 씁니다."
        )
    if item.status == "cancelled":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="취소한 일정입니다. 다시 예정으로 돌린 뒤 쓰세요."
        )
    if item.log is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="이 일정에는 이미 상담일지가 있습니다. 그 일지를 수정해 주세요.",
        )
    case = open_case_of(db, item.student_id)
    note_in = NoteCreate(
        held_at=item.starts_at,
        kind=item.relation or "student",
        content=log.content,
        next_plan=log.next_plan,
        method=log.method,
        minutes=log.minutes if log.minutes is not None else minutes,
        neis_type=log.neis_type,
        neis_line=log.neis_line,
    )
    note = new_note(note_in, item.student, counselor, case_id=case.id if case else None)
    note.schedule = item
    claim_student(db, item.student, counselor)
    if case is None and note.kind == "student":  # 학생과 한 첫 상담이면 바로 케이스를 연다
        case = start_case(db, item.student, item.starts_at)
        note.case_id, note.pre_intake = case.id, False
        db.add(AuditLog(counselor_id=counselor.id, action="open_case", target_type="case", target_id=case.id))
    db.add(note)
    item.status = "done"
    item.done_at = now_kst()
    if note.minutes is not None:
        item.ends_at = item.starts_at + timedelta(minutes=note.minutes)
    return note


@router.post("/schedule/{item_id}/log", status_code=status.HTTP_201_CREATED, response_model=NoteOut)
def write_log(
    body: LogCreate,
    item: Annotated[ScheduleItem, Depends(get_my_schedule_item)],
    counselor: Annotated[Counselor, Depends(get_current_counselor)],
    db: Annotated[Session, Depends(get_db)],
):
    """예정된 일정에 상담일지를 쓴다. 일정 하나에 일지는 하나만 쓸 수 있다."""
    note = attach_log(db, item, body, counselor, minutes=body.minutes)
    db.commit()
    db.refresh(note)
    return note


@router.patch("/schedule/{item_id}", response_model=ScheduleItemOut)
def update_schedule(
    body: ScheduleUpdate,
    item: Annotated[ScheduleItem, Depends(get_my_schedule_item)],
    db: Annotated[Session, Depends(get_db)],
):
    """일정을 고친다. 보낸 칸만 바뀐다. 삭제 API는 없고, 잘못 잡은 일정은 취소로 바꾼다."""
    changes = body.model_dump(exclude_unset=True)
    if changes.get("status") is not None:
        if changes["status"] != item.status:
            item.done_at = now_kst() if changes["status"] == "done" else None
        item.status = changes["status"]
    if changes.get("relation") is not None:
        if item.kind != "student":
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail="관계는 내담자별 일정에만 둡니다."
            )
        item.relation = changes["relation"]
        if item.log is not None:
            item.log.kind = changes["relation"]
    if changes.get("starts_at") is not None:
        check_starts_at(changes["starts_at"])  # 지난 일정을 완료하거나 취소할 때는 범위를 확인하지 않는다
        item.starts_at = changes["starts_at"]
        if item.log is not None:
            item.log.held_at = changes["starts_at"]
    if changes.get("note") is not None:
        item.note = changes["note"] or None
    if any(field in changes for field in NEIS_FIELDS):
        group_after = changes.get("neis_group", item.neis_group) or None
        type_after = changes.get("neis_type", item.neis_type) or None
        item.neis_group = check_schedule_neis(
            item.kind, group_after, type_after, default_group=program_default_group(item)
        )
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
    """학생의 예정된 일정(오늘 0시 이후, 가까운 순)."""
    items = (
        db.query(ScheduleItem)
        .filter(
            ScheduleItem.counselor_id == counselor.id,
            ScheduleItem.student_id == student.id,
            ScheduleItem.status == "planned",
            ScheduleItem.starts_at >= datetime.combine(now_kst().date(), time.min),
        )
        .options(selectinload(ScheduleItem.assessment), selectinload(ScheduleItem.log))
        .order_by(ScheduleItem.starts_at, ScheduleItem.id)
        .all()
    )
    return [schedule_out(item) for item in items]
