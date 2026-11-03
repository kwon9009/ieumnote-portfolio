"""실적 내보내기 (F9-b, 결정 56): 나이스 업로드 파일 — 이름 없는 줄 18열(다른 상담 도구 열 순서로 시작, 실제 업로드 양식으로 확인).

줄의 원천 둘: 상담일지(살아 있는 것 — '기타'는 나이스 분류가 없어 뺀다, 접수 전 기록은 들어간다)와
학생 없는 일정(프로그램별 · 행정 업무 가운데 완료한 것 — 한 일정 = 나이스 줄 하나, 결정 40).
암호 칸(상담구분 · 한 줄)은 SQL로 거르지 못하므로 기간 · 상담사 · 상태만 SQL로 거르고, 나머지(채울 줄 · 이름 검사 · 자동 문장)는 읽은 뒤 파이썬에서 본다(encryption-backup.md 3-1).

'채울 줄': 상담구분 · 걸린 시간 · 중분류 · 상담인원이 비었거나 한 줄에 이름 · 학생 코드가 섞인 줄 — 파일에 넣지 않고 화면에 까닭과 함께 보인다.
이름 검사는 화면(NoteForm.namesInLine)과 같은 규칙을 전교생 이름(성을 뺀 이름 + 조사 포함)으로 다시 한다 — 다른 학생 이름이 섞이는 것은 화면이 모른다.
상담제목은 '날짜_번호'(20261029_1, 결정 39)로 파일을 만들 때 매기고 그 뒤로 바꾸지 않는다 — 파일에 들어가야 하므로 '올렸음'을 누를 때가 아니라 파일 때 매긴다.
"""
import re
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from io import BytesIO

from openpyxl import Workbook
from openpyxl.styles import Font
from sqlalchemy.orm import Session, joinedload

from ..core.clock import school_year_of
from ..models import Counselor, ScheduleItem, SessionNote, Student
from . import neis as neis_service

NEIS_COLUMNS = ["상담분류", "Wee설치여부", "대분류", "중분류", "상담구분", "상담인원", "학년도", "상담일자", "학년", "성별",
                "상담제목", "상담내용", "상담시간(시)", "상담시간(분)", "상담사소속", "상담매체구분", "상담시작시각", "상담종료시각"]
COLUMN_WIDTHS = [10, 11, 8, 11, 16, 9, 8, 12, 6, 6, 13, 40, 11, 11, 13, 12, 12, 12]
GENDER_LABEL = {"M": "남", "F": "여"}   # 성별 글자 — 가이드 예시는 '여'(p.129), 실물 양식으로 확인
HEADCOUNT_GROUPS = ("집단상담", "심리검사", "프로그램운영", "연수")   # 인원을 꼭 적어야 하는 중분류 — 그 밖(자기계발 · 직무계발 · 교내외의뢰 · 교원 자문)은 1
SCHEDULE_WHO = {"program": "프로그램", "admin": "행정 업무"}
SEAT_CODE = re.compile(r"(?<!\d)\d-\d{1,2}-\d{1,2}(?!\d)")   # '2-1-07' 꼴 (NoteForm.SEAT_CODE와 같다)
CLASS_WORDS = re.compile(r"\d학년 ?\d{1,2}반")
PARTICLES = "(가|이|는|은|을|를|와|과|의|에게|도|랑)"   # 이름만 부르는 꼴('하루가 …') — 조사가 붙을 때만

ISSUE_TYPE, ISSUE_MINUTES, ISSUE_GROUP, ISSUE_HEADCOUNT, ISSUE_NAME = "상담구분", "걸린 시간", "중분류", "상담인원", "한 줄에 이름"


@dataclass
class NeisRow:
    """나이스 줄 하나 — 파일의 18열이 될 값과 화면이 볼 상태. source는 그 줄의 원본(일지 · 일정) — 제목 · 올림 표시를 그 줄에 적는다"""
    key: str                      # "note:12" · "schedule:7"
    held_at: datetime
    who: str                      # 화면용: 학생 본인 · 보호자 · 교사 · 프로그램 · 행정 업무
    student_label: str | None     # 화면용 '2-1-07 강하루' — 파일엔 안 들어간다
    category: str | None
    group: str | None
    neis_type: str | None
    headcount: int | None
    school_year: int
    grade: int | None
    gender: str | None            # '남' · '여'
    title: str | None
    line: str | None              # 적은 한 줄 또는 자동 문장
    auto: bool                    # 한 줄이 자동 문장인가
    minutes: int | None
    method: str                   # 나이스 상담매체 글자
    uploaded_at: datetime | None
    issues: list[str] = field(default_factory=list)
    case_id: int | None = None
    student_id: int | None = None
    note_id: int | None = None
    schedule_id: int | None = None
    source: object = field(default=None, repr=False, compare=False)

    @property
    def ready(self) -> bool:
        return not self.issues

    def out(self) -> dict:
        """화면 응답 — 원본 객체는 뺀다"""
        return {name: value for name, value in self.__dict__.items() if name != "source"}


def auto_line(group: str, neis_type: str) -> str:
    """비운 한 줄의 자동 문장 — '대인관계 관련 개인상담'(개인상담 · 집단상담 · 교원 자문 · 프로그램운영), 그 밖은 '학부모상담 - 학생관련상담'"""
    if group in ("개인상담", "집단상담", "교원 자문", "프로그램운영"):
        return f"{neis_type} 관련 {group}"
    return f"{group} - {neis_type}"


def category_of(group: str | None) -> str | None:
    """중분류 → 대분류 (data/neis_types.json tree — 중분류 이름은 대분류를 넘어 겹치지 않는다)"""
    if group is None:
        return None
    for category, groups in neis_service.neis_types().get("tree", {}).items():
        if group in groups:
            return category
    return None


def names_in_line(line: str, names: list[str]) -> bool:
    """한 줄에 학생 코드 · 학년반 · 이름(성을 뺀 이름 + 조사)이 섞였나 — 화면의 규칙을 전교생 이름으로"""
    if SEAT_CODE.search(line) or CLASS_WORDS.search(line):
        return True
    for name in names:
        if len(name) < 2:
            continue
        if name in line:
            return True
        given = name[1:] if len(name) >= 3 else name
        if re.search(re.escape(given) + PARTICLES, line):
            return True
    return False


def _student_names(db: Session) -> list[str]:
    return [name for (name,) in db.query(Student.name).distinct()]


def _note_row(note: SessionNote, names: list[str]) -> NeisRow:
    kind = neis_service.neis_types()["kinds"][note.kind]
    group = kind["group"]
    issues = []
    if note.neis_type is None:
        issues.append(ISSUE_TYPE)
    if note.minutes is None:
        issues.append(ISSUE_MINUTES)
    line, auto = note.neis_line, False
    if line is None and note.neis_type is not None:
        line, auto = auto_line(group, note.neis_type), True
    if line is not None and not auto and names_in_line(line, names):
        issues.append(ISSUE_NAME)
    student = note.student
    return NeisRow(
        key=f"note:{note.id}", held_at=note.held_at, who=neis_service.KIND_LABEL[note.kind], student_label=f"{student.display_code} {student.name}",
        category=kind["category"], group=group, neis_type=note.neis_type, headcount=1,
        school_year=note.school_year if note.school_year is not None else school_year_of(note.held_at.date()),
        grade=note.grade if note.grade is not None else student.grade, gender=GENDER_LABEL.get(student.gender or ""),
        title=note.neis_title, line=line, auto=auto, minutes=note.minutes, method=neis_service.neis_types()["methods"][note.method],
        uploaded_at=note.neis_uploaded_at, issues=issues, case_id=note.case_id, student_id=note.student_id, note_id=note.id, source=note,
    )


def _schedule_row(item: ScheduleItem, names: list[str]) -> NeisRow:
    issues = []
    if item.neis_group is None:
        issues.append(ISSUE_GROUP)
    if item.neis_type is None:
        issues.append(ISSUE_TYPE)
    minutes = item.minutes
    if minutes is None:
        issues.append(ISSUE_MINUTES)
    headcount = item.headcount
    if headcount is None:
        if item.neis_group in HEADCOUNT_GROUPS:
            issues.append(ISSUE_HEADCOUNT)
        else:
            headcount = 1
    line, auto = item.neis_line, False
    if line is None and item.neis_group is not None and item.neis_type is not None:
        line, auto = auto_line(item.neis_group, item.neis_type), True
    if line is not None and not auto and names_in_line(line, names):
        issues.append(ISSUE_NAME)
    return NeisRow(
        key=f"schedule:{item.id}", held_at=item.starts_at, who=SCHEDULE_WHO.get(item.kind, item.kind), student_label=item.title,
        category=category_of(item.neis_group), group=item.neis_group, neis_type=item.neis_type, headcount=headcount,
        school_year=school_year_of(item.starts_at.date()), grade=None, gender=None,
        title=item.neis_title, line=line, auto=auto, minutes=minutes, method=neis_service.neis_types()["methods"]["in_person"],
        uploaded_at=item.neis_uploaded_at, issues=issues, schedule_id=item.id, source=item,
    )


def neis_rows(db: Session, counselor: Counselor, start: date | None, end: date | None, pending: bool) -> list[NeisRow]:
    """내 나이스 줄 — 기간(날짜 포함, 비우면 제한 없음) 안의 일지 · 완료한 일정. pending이면 아직 안 올린 줄만. 일시순"""
    notes = db.query(SessionNote).options(joinedload(SessionNote.student)).filter(
        SessionNote.counselor_id == counselor.id, SessionNote.discarded_at.is_(None), SessionNote.kind != "other")
    items = db.query(ScheduleItem).filter(
        ScheduleItem.counselor_id == counselor.id, ScheduleItem.status == "done", ScheduleItem.kind.in_(("program", "admin")))
    if start is not None:
        notes = notes.filter(SessionNote.held_at >= datetime.combine(start, time.min))
        items = items.filter(ScheduleItem.starts_at >= datetime.combine(start, time.min))
    if end is not None:
        notes = notes.filter(SessionNote.held_at < datetime.combine(end + timedelta(days=1), time.min))
        items = items.filter(ScheduleItem.starts_at < datetime.combine(end + timedelta(days=1), time.min))
    if pending:
        notes = notes.filter(SessionNote.neis_uploaded_at.is_(None))
        items = items.filter(ScheduleItem.neis_uploaded_at.is_(None))
    names = _student_names(db)
    rows = [_note_row(note, names) for note in notes] + [_schedule_row(item, names) for item in items]
    rows.sort(key=lambda row: (row.held_at, row.key))
    return rows


def _title_seq(db: Session, counselor: Counselor, day: str) -> int:
    """그 날짜에 이미 매긴 제목의 가장 큰 번호 — 일지 · 일정 둘 다(평문 칸이라 SQL로)"""
    prefix = f"{day}_"
    titles = [t for (t,) in db.query(SessionNote.neis_title).filter(SessionNote.counselor_id == counselor.id, SessionNote.neis_title.like(prefix + "%"))]
    titles += [t for (t,) in db.query(ScheduleItem.neis_title).filter(ScheduleItem.counselor_id == counselor.id, ScheduleItem.neis_title.like(prefix + "%"))]
    numbers = [int(t[len(prefix):]) for t in titles if t[len(prefix):].isdigit()]
    return max(numbers, default=0)


def assign_titles(db: Session, counselor: Counselor, rows: list[NeisRow]) -> None:
    """제목이 없는 줄에 '날짜_번호'를 매겨 원본(일지 · 일정)에 적는다 — 같은 날짜는 매긴 번호 다음부터, 일시순. commit은 부르는 쪽"""
    next_no: dict[str, int] = {}
    for row in rows:
        if row.title is not None:
            continue
        day = row.held_at.strftime("%Y%m%d")
        if day not in next_no:
            next_no[day] = _title_seq(db, counselor, day) + 1
        row.title = f"{day}_{next_no[day]}"
        next_no[day] += 1
        row.source.neis_title = row.title


def neis_workbook(rows: list[NeisRow], category: str, wee: str, affiliation: str) -> bytes:
    """18열 엑셀 — 첫 줄은 열 이름(굵게), 값은 전부 글자 · 숫자(날짜 서식 없음 — 나이스 양식이 글자를 받는다)"""
    book = Workbook()
    sheet = book.active
    sheet.title = "상담현황"
    sheet.append(NEIS_COLUMNS)
    for cell in sheet[1]:
        cell.font = Font(bold=True)
    for row in rows:
        minutes = row.minutes or 0
        sheet.append([
            category, wee, row.category, row.group, row.neis_type, row.headcount, row.school_year, row.held_at.strftime("%Y-%m-%d"),
            row.grade, row.gender, row.title, row.line, minutes // 60, minutes % 60, affiliation, row.method,
            row.held_at.strftime("%H:%M"), (row.held_at + timedelta(minutes=minutes)).strftime("%H:%M"),
        ])
    for index, width in enumerate(COLUMN_WIDTHS, start=1):
        sheet.column_dimensions[sheet.cell(row=1, column=index).column_letter].width = width
    buffer = BytesIO()
    book.save(buffer)
    return buffer.getvalue()
