"""실적 내보내기 (F9-b, 결정 56 · 75): 나이스 업로드 파일 — 「2025 위(Wee) 클래스 및 센터 운영 가이드」 p.129 [서식 3]의 16열 · 값 그대로(이름 없음),
상담관리대장(이름 있는 결재 붙임, 같은 가이드 p.80 서식), 검사 결과 파일 · 실적 집계(F9-c — 공식 양식이 아닌 자료 파일 · 대조용 집계, 결정 81), 학생별 상담기록(같은 가이드 p.130 [서식 4] 상담 일지 칸 배치) · 상담 사실 확인서(17개 시도교육청
「가정형 위(Wee)센터 매뉴얼」 자료 24-12 [2-Ⅱ-8], F9-b-③ 결정 76). 나이스 화면의 콤보 글자(성별 · 매체 · 소속)는 실물 양식으로 확인 전.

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
from sqlalchemy.orm import Session, joinedload, selectinload

from ..core.clock import school_year_of
from ..models import AssessmentRun, Counselor, DrawingRecord, ExternalResult, ScheduleItem, SessionNote, Student
from . import neis as neis_service
from .forms import default_spec
from .run_summary import total_prorated
from .settings import school_values   # 대장의 학교 이름 (F14-a)

NEIS_COLUMNS = ["상담분류", "Wee설치여부", "대분류", "중분류", "상담구분", "상담인원", "학년도", "상담일자", "학년", "성별",
                "상담제목", "상담내용", "상담시간(시)", "상담시간(분)", "상담사소속", "상담매체구분"]   # 가이드 p.129 순서 — 왼쪽부터 순서대로여야 나이스 콤보가 맞는다
COLUMN_WIDTHS = [10, 12, 8, 12, 16, 9, 8, 11, 8, 6, 13, 40, 11, 11, 13, 12]
GENDER_LABEL = {"M": "남", "F": "여"}   # 성별 글자 — 가이드 p.129 예시 '남' · '혼성', p.135 예시 '여자'(엇갈림) — 실물 양식으로 확인 전
HEADCOUNT_GROUPS = ("집단상담", "심리검사", "프로그램 운영", "연수")   # 인원을 꼭 적어야 하는 중분류 — 그 밖(자기 계발 · 직무 계발 · 교내외 의뢰 · 교원 자문)은 1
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
    student_label: str | None     # 화면용 '강하루 2-1-07' — 파일엔 안 들어간다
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
    """비운 한 줄의 자동 문장 — '대인관계 관련 개인상담'(개인상담 · 집단상담 · 교원 자문 · 프로그램 운영), 그 밖은 '학부모상담 - 학생관련상담'"""
    if group in ("개인상담", "집단상담", "교원 자문", "프로그램 운영"):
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
        key=f"note:{note.id}", held_at=note.held_at, who=neis_service.KIND_LABEL[note.kind], student_label=f"{student.name} {student.display_code}",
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
    """16열 엑셀(가이드 p.129) — 첫 줄은 열 이름(굵게). 상담인원 · 학년도 · 상담일자(20240502) · 상담시간은 숫자, 학년은 '1학년' 글자(가이드 예시 그대로)"""
    book = Workbook()
    sheet = book.active
    sheet.title = "상담현황"
    sheet.append(NEIS_COLUMNS)
    for cell in sheet[1]:
        cell.font = Font(bold=True)
    for row in rows:
        minutes = row.minutes or 0
        sheet.append([
            category, wee, row.category, row.group, row.neis_type, row.headcount, row.school_year, int(row.held_at.strftime("%Y%m%d")),
            f"{row.grade}학년" if row.grade is not None else None, row.gender, row.title, row.line, minutes // 60, minutes % 60, affiliation, row.method,
        ])
    for index, width in enumerate(COLUMN_WIDTHS, start=1):
        sheet.column_dimensions[sheet.cell(row=1, column=index).column_letter].width = width
    buffer = BytesIO()
    book.save(buffer)
    return buffer.getvalue()


# ── 상담관리대장 (F9-b-②, 결정 41 · 56): 한국청소년정책연구원 양식(「2025 위(Wee) 클래스 및 센터 운영 가이드」 p.80) ──
# 연번 · 상담 일시 · NEIS 상담제목 · 내담자(학년-반-번호, 성명) · 상담주제(중분류 › 상담구분) · 상담의견 · 조치계획. 월 단위 '0000년 OO월 상담관리대장', 학교장 내부결재 붙임.
# 줄은 대분류 '상담'의 상담일지만(학생 본인 → 개인상담, 보호자 → 학부모상담 — p.80 각주 '대분류 상담에 해당'; 교원 자문 · '기타'는 안 든다, 접수 전 기록은 든다).
# 학생 없는 일정(집단상담 · 연수)은 참여 학생 이름을 두지 않아 대장에 없다(가이드 서식 3 팁은 집단의 이름을 뒤에 덧붙인다 — 다음에).
# 상담의견은 나이스 한 줄(비우면 자동 문장), 조치계획은 다음 계획 — 상세 일지는 결재 문서에 넣지 않는다(최소 정보, 결정 41). 위기 조치 칸은 앱에 아직 없어 조치계획에 섞지 않는다.
# 대장의 열은 양식(services/forms.py, F9-b-④)을 따른다 — 기본은 p.80 서식 9칸(내담자 · 상담주제는 두 칸씩). 엑셀 열 너비는 자료 키마다, 직접 적는 빈 칸은 14
LEDGER_COLUMNS = [field["label"] for field in default_spec("ledger")["groups"][0]["fields"] if field["show"]]
LEDGER_WIDTHS = {"no": 6, "when": 26, "title": 18, "seat": 14, "name": 10, "group": 12, "neis_type": 16, "opinion": 40, "plan": 30, "target": 10, "method": 16, "minutes": 10, "case_no": 12}
WEEKDAY = "월화수목금토일"


@dataclass
class LedgerRow:
    no: int
    held_at: datetime
    minutes: int | None
    title: str | None             # NEIS 상담제목 — 나이스 파일을 만들기 전엔 비어 있다
    student_id: int
    case_id: int | None
    case_no: str | None           # 고유번호 '2026-001'
    seat: str                     # 그날의 학년-반 '2-1' — 서식의 '(학교)-학년-반', 학교 설정에 이름이 있으면 '이음중학교-2-1'(F14-a)
    student_name: str
    group: str | None
    neis_type: str | None
    opinion: str | None           # 상담의견 — 나이스 한 줄 또는 자동 문장
    plan: str | None              # 조치계획 — 다음 계획
    target: str                   # 학생 · 보호자 — 양식의 '더 보일 수 있는 칸'(F9-b-④)
    method: str                   # 대면 · 비대면(전화) · 비대면(온라인)

    def out(self) -> dict:
        return dict(self.__dict__)


def when_text(held_at: datetime, minutes: int | None) -> str:
    """'2026.10.29.(목) 14:00~14:45' — 가이드 예시 '2025.3.10.(월) 9:00~10:00'의 꼴. 시간을 안 적었으면 시작 시각만"""
    start = f"{held_at.year}.{held_at.month:02d}.{held_at.day:02d}.({WEEKDAY[held_at.weekday()]}) {held_at:%H:%M}"
    return start if minutes is None else f"{start}~{held_at + timedelta(minutes=minutes):%H:%M}"


def period_label(start: date, end: date, title: str = "상담관리대장") -> str:
    """대장 제목: 한 달이면 '2026년 10월 상담관리대장', 아니면 '2026.10.01~2026.11.03 상담관리대장' — 문서 이름은 양식의 제목(F9-b-④)"""
    if start.day == 1 and end == (date(start.year + start.month // 12, start.month % 12 + 1, 1) - timedelta(days=1)):
        return f"{start.year}년 {start.month}월 {title}"
    return f"{start:%Y.%m.%d}~{end:%Y.%m.%d} {title}"


def ledger_rows(db: Session, counselor: Counselor, start: date, end: date) -> list[LedgerRow]:
    """기간(날짜 포함) 안의 내 상담일지 — 일시순, 연번은 1부터"""
    notes = (db.query(SessionNote).options(joinedload(SessionNote.student), joinedload(SessionNote.case))
                     .filter(SessionNote.counselor_id == counselor.id, SessionNote.discarded_at.is_(None), SessionNote.kind.in_(("student", "guardian")),
                     SessionNote.held_at >= datetime.combine(start, time.min), SessionNote.held_at < datetime.combine(end + timedelta(days=1), time.min))
             .order_by(SessionNote.held_at, SessionNote.id).all())
    school = school_values(db)["name"]   # 서식의 '(학교)-학년-반' — 학교 이름이 있으면 앞에 붙인다(F14-a)
    rows = []
    for no, note in enumerate(notes, start=1):
        kind = neis_service.neis_types()["kinds"][note.kind]
        student = note.student
        grade = note.grade if note.grade is not None else student.grade
        class_no = note.class_no if note.class_no is not None else student.class_no
        opinion = note.neis_line
        if opinion is None and note.neis_type is not None:
            opinion = auto_line(kind["group"], note.neis_type)
        rows.append(LedgerRow(
            no=no, held_at=note.held_at, minutes=note.minutes, title=note.neis_title, student_id=student.id, case_id=note.case_id,
            case_no=note.case.case_no if note.case is not None else None, seat=f"{school}-{grade}-{class_no}" if school else f"{grade}-{class_no}", student_name=student.name,
            group=kind["group"], neis_type=note.neis_type, opinion=opinion, plan=note.next_plan,
            target="학생" if note.kind == "student" else "보호자", method=METHOD_LABEL[note.method],
        ))
    return rows


def _sheet(title: str, columns: list[str], widths: list[int]):
    """제목 줄(굵게) · 빈 줄 · 열 이름 줄(굵게)로 시작하는 시트 — 대장 · 명단이 같은 꼴"""
    book = Workbook()
    sheet = book.active
    sheet.title = title[:31]   # 엑셀 시트 이름은 31자까지
    sheet.append([title])
    sheet["A1"].font = Font(bold=True, size=13)
    sheet.append([])
    sheet.append(columns)
    for cell in sheet[3]:
        cell.font = Font(bold=True)
    for index, width in enumerate(widths, start=1):
        sheet.column_dimensions[sheet.cell(row=3, column=index).column_letter].width = width
    return book, sheet


def _bytes(book) -> bytes:
    buffer = BytesIO()
    book.save(buffer)
    return buffer.getvalue()


def ledger_cells(row: LedgerRow, hide_names: bool) -> dict[str, object]:
    """대장 한 줄의 값을 자료 키마다 — 화면(LedgerExport)과 엑셀이 같은 키를 본다"""
    return {"no": row.no, "when": when_text(row.held_at, row.minutes), "title": row.title, "seat": row.seat, "name": None if hide_names else row.student_name,
            "group": row.group, "neis_type": row.neis_type, "opinion": row.opinion, "plan": row.plan, "target": row.target, "method": row.method,
            "minutes": row.minutes, "case_no": row.case_no}


def ledger_workbook(rows: list[LedgerRow], title: str, hide_names: bool, spec: dict | None = None) -> bytes:
    """대장 엑셀 — 결재 붙임용. 열은 양식(F9-b-④)의 보이는 칸 차례로, 직접 적는 빈 칸은 비운다. hide_names면 성명 칸을 비운다(다른 사람에게 보여 줄 때)"""
    fields = [field for field in (spec or default_spec("ledger"))["groups"][0]["fields"] if field["show"]]
    book, sheet = _sheet(title, [field["label"] for field in fields], [LEDGER_WIDTHS.get(field["source"] or "", 14) for field in fields])
    for row in rows:
        cells = ledger_cells(row, hide_names)
        sheet.append([cells.get(field["source"]) if field["source"] is not None else None for field in fields])
    return _bytes(book)


# ── 학생별 상담기록 · 상담 사실 확인서 (F9-b-③, 결정 76) ──
# 학생별 상담기록: 한 학생의 상담(케이스) · 사례개념화 · 상담일지 전부를 시간순으로 — 보관 · 인수인계용 인쇄(비전자문서). 회기마다 가이드 [서식 4] 상담 일지(예시)의 칸 배치
# (상담회기 · 상담일시 · 상담방법 · 상담대상 · 상담유형 · 상담영역 · 상담주제 · 상담내용 · 향후계획). 서식 4의 '상담영역' 9칸은 나이스 상담구분과 체계가 달라 바꿔 적지 않고
# 나이스 상담구분을 그대로 적는다(결정 75 — 내 판단으로 매핑하지 않는다). 상담 사실 확인서: 공통 매뉴얼 [2-Ⅱ-8]의 칸 — 인적 사항(성명 · 성별 · 학교 · 학년/반) ·
# 상담 확인 내용(요청 기관 및 문서 번호 · 상담 일시 · 상담기관 및 상담장소 · 주요상담내용 · 참고사항) · 확인 문구 · 날짜 · 확인자 서명 · 학교장. 외부 제출용이라 상세 일지는 싣지 않는다.
FORM4_TARGET = {"student": "본인", "guardian": "보호자", "teacher": "담임교사", "other": "기타"}   # 서식 4 '상담대상'의 네 칸
METHOD_LABEL = {"in_person": "대면", "phone": "비대면(전화)", "online": "비대면(온라인)"}            # 서식 4 '상담방법' — 대면 / 비대면(방법)


def student_record(db: Session, student: Student, start: date | None = None, end: date | None = None) -> dict:
    """학생 하나의 기록 — 케이스(사례개념화 포함) 시작순, 살아 있는 일지 시간순(작성자 누구든). 회기 번호는 케이스마다 학생 회기(접수 전 기록 제외)만 센다(4-10)"""
    notes = (db.query(SessionNote).options(joinedload(SessionNote.counselor))
             .filter(SessionNote.student_id == student.id, SessionNote.discarded_at.is_(None)))
    if start is not None:
        notes = notes.filter(SessionNote.held_at >= datetime.combine(start, time.min))
    if end is not None:
        notes = notes.filter(SessionNote.held_at < datetime.combine(end + timedelta(days=1), time.min))
    notes = notes.order_by(SessionNote.held_at, SessionNote.id).all()
    numbered = _session_numbers(db, student.id)
    rows = []
    for note in notes:
        kind = neis_service.neis_types()["kinds"][note.kind]
        topic = note.neis_line
        if topic is None and kind["group"] is not None and note.neis_type is not None:
            topic = auto_line(kind["group"], note.neis_type)
        rows.append({
            "id": note.id, "case_id": note.case_id, "session_no": numbered.get(note.id), "held_at": note.held_at, "minutes": note.minutes,
            "kind": note.kind, "target": FORM4_TARGET[note.kind], "method": METHOD_LABEL[note.method], "group": kind["group"], "neis_type": note.neis_type,
            "topic": topic, "content": note.content, "next_plan": note.next_plan, "pre_intake": note.pre_intake,
            "author": note.counselor.name if note.counselor is not None else None,
        })
    cases = [{"id": case.id, "case_no": case.case_no, "status": case.status, "opened_at": case.opened_at, "closed_at": case.closed_at,
              "summary": case.summary, "formulation": case.formulation}
             for case in sorted(student.cases, key=lambda c: (c.opened_at, c.id))]
    return {"student": _record_student(student), "cases": cases, "notes": rows, "start": start, "end": end}


def _record_student(student: Student) -> dict:
    return {"id": student.id, "name": student.name, "display_code": student.display_code, "seat": f"{student.grade}-{student.class_no}",
            "school_year": student.school_year, "gender": GENDER_LABEL.get(student.gender or ""), "birth_date": student.birth_date,
            "counselor_name": student.counselor.name if student.counselor is not None else None}


def _session_numbers(db: Session, student_id: int) -> dict[int, int]:
    """일지 번호 → 회기 번호(케이스마다 1부터, 학생 회기 · 접수 전 기록 제외 · 시간순). 기간을 잘라 보여 줘도 번호는 전체에서 센다"""
    numbers: dict[int, int] = {}
    counters: dict[int, int] = {}
    for note in (db.query(SessionNote).filter(SessionNote.student_id == student_id, SessionNote.discarded_at.is_(None), SessionNote.kind == "student",
                                                SessionNote.pre_intake.is_(False), SessionNote.case_id.isnot(None))
                 .order_by(SessionNote.held_at, SessionNote.id)):
        counters[note.case_id] = counters.get(note.case_id, 0) + 1
        numbers[note.id] = counters[note.case_id]
    return numbers


def certificate(db: Session, student: Student, start: date, end: date) -> dict:
    """상담 사실 확인서의 재료 — 기간의 회기 일시(학생 · 보호자 · 교사 구분)와 상담구분 묶음. 상세 내용은 싣지 않는다(외부 제출용)"""
    record = student_record(db, student, start, end)
    sessions = [{"held_at": row["held_at"], "minutes": row["minutes"], "kind": row["kind"], "target": row["target"], "neis_type": row["neis_type"]}
                for row in record["notes"] if row["kind"] != "other"]
    counts = {kind: sum(1 for row in sessions if row["kind"] == kind) for kind in ("student", "guardian", "teacher")}
    types = []
    for row in sessions:
        if row["kind"] == "student" and row["neis_type"] and row["neis_type"] not in types:
            types.append(row["neis_type"])
    return {"student": record["student"], "sessions": sessions, "counts": counts, "types": types, "start": start, "end": end}


# ── 검사 결과 파일 · 실적 집계 (F9-c, 결정 81) ──
# 검사 결과 파일: 내 담당 학생의 마친 실시를 실시일순 한 줄씩 — 실시일은 started_at의 날짜(종이 입력은 적은 실시일 00:00, 화면 · 학급은 시작한 날, 4-2-b).
#   공식 양식이 아닌 자료 파일이라 열은 저장된 값 그대로(연번 · 실시일 · 학년 · 반 · 번호 · 이름 · 검사 · 방식 · 총점 · 수준 · 위기 응답) — 새 분류 · 해석은 넣지 않는다(결정 75).
# 실적 집계: 공식 통계는 나이스가 [상담관리]-[상담현황]에서 자동으로 만든다(가이드 p.81). 여기 집계는 나이스에 올린 줄과 대조하고
#   다면평가 '학생 또는 학부모 상담실적'(교육공무원 승진규정 별지 제4호의2)의 수를 셀 때 쓰는 보조 — 나이스 분류(data/neis_types.json 순서)별 건수 · 인원 · 시간(분),
#   학생 · 보호자 상담 횟수, 상담한 학생 수, 올린 줄 · 채울 줄, 검사별 실시 수 · 위기 응답 수, 외부 검사 결과 수. 그래프 · 공시 화면은 만들지 않는다(조사 7-5).
# 점수 · 수준 · 위기는 암호 칸이라 기간 · 담당만 SQL로 거르고 나머지는 읽은 뒤 파이썬에서 센다(encryption-backup.md 3-1).
RESULT_MODE = {"paper": "종이", "onscreen": "화면", "class": "학급"}   # labels.ts MODE_SHORT_LABEL과 같은 글자
RESULT_COLUMNS = ["연번", "실시일", "학년", "반", "번호", "이름", "검사", "방식", "총점", "수준", "위기 응답"]
RESULT_WIDTHS = [6, 12, 6, 6, 6, 10, 24, 7, 10, 14, 10]
SUMMARY_COLUMNS = ["대분류", "중분류", "상담구분", "건수", "인원", "시간(분)"]
SUMMARY_WIDTHS = [12, 14, 22, 8, 8, 10]


@dataclass
class ResultRow:
    """검사 결과 파일의 한 줄 — 화면(ResultsExport)과 엑셀이 같은 값을 본다"""
    no: int
    run_id: int
    administered_on: date
    student_id: int
    seat: str                 # '2-1-07' (지금 자리)
    student_name: str
    assessment_name: str
    mode: str                 # 종이 · 화면 · 학급
    total_score: int | None   # 답을 다 하지 않아 총점이 없으면 비어 있다
    prorated: bool            # 비례 환산한 총점인가
    band_label: str | None
    crisis: bool

    def out(self) -> dict:
        return dict(self.__dict__)


@dataclass
class SummaryLine:
    """집계 한 줄 — 분류 셋이 다 None이면 '분류 없음'(채울 줄), category가 '합계'면 합계"""
    category: str | None
    group: str | None
    neis_type: str | None
    count: int = 0
    headcount: int = 0
    minutes: int = 0

    def add(self, row: NeisRow) -> None:
        self.count += 1
        self.headcount += row.headcount or 0
        self.minutes += row.minutes or 0


def _my_runs(db: Session, counselor: Counselor, start: date, end: date) -> list[AssessmentRun]:
    """기간(실시일, 날짜 포함) 안 내 담당 학생의 실시 전부 — 실시일순"""
    return (db.query(AssessmentRun).options(joinedload(AssessmentRun.student), joinedload(AssessmentRun.assessment))
            .join(Student, AssessmentRun.student_id == Student.id)
            .filter(Student.counselor_id == counselor.id,
                    AssessmentRun.started_at >= datetime.combine(start, time.min), AssessmentRun.started_at < datetime.combine(end + timedelta(days=1), time.min))
            .order_by(AssessmentRun.started_at, AssessmentRun.id).all())


def result_rows(db: Session, counselor: Counselor, start: date, end: date) -> tuple[list[ResultRow], int]:
    """마친 실시는 줄로, 아직 답하는 중인 실시(finished_at 없음)는 수만 — 파일에 넣지 않는다"""
    rows: list[ResultRow] = []
    unfinished = 0
    for run in _my_runs(db, counselor, start, end):
        if run.finished_at is None:
            unfinished += 1
            continue
        student = run.student
        rows.append(ResultRow(no=len(rows) + 1, run_id=run.id, administered_on=run.started_at.date(), student_id=student.id, seat=student.display_code,
                              student_name=student.name, assessment_name=run.assessment.name, mode=RESULT_MODE.get(run.mode, run.mode),
                              total_score=run.total_score, prorated=total_prorated(run), band_label=run.band_label, crisis=bool(run.crisis_flag)))
    return rows, unfinished


def results_workbook(rows: list[ResultRow], title: str, hide_names: bool) -> bytes:
    """검사 결과 엑셀 — 화면 표와 같은 값, 학년 · 반 · 번호는 따로(정렬하기 쉽게). hide_names면 이름 칸을 비운다. 환산 총점은 '12 (환산)'"""
    book, sheet = _sheet(title, RESULT_COLUMNS, RESULT_WIDTHS)
    for row in rows:
        grade, class_no, number = (int(part) for part in row.seat.split("-"))
        total: object = f"{row.total_score} (환산)" if row.prorated else row.total_score
        sheet.append([row.no, row.administered_on.isoformat(), grade, class_no, number, None if hide_names else row.student_name, row.assessment_name, row.mode,
                      total, row.band_label, "있음" if row.crisis else None])
    return _bytes(book)


def summary(db: Session, counselor: Counselor, start: date, end: date) -> dict:
    """기간의 실적 집계 — 나이스 줄(일지 · 완료 일정)을 분류 파일 순서대로 세고, 분류가 빈 줄은 끝에 한 줄로. 검사 · 외부 검사는 내 담당 학생 기준"""
    rows = neis_rows(db, counselor, start, end, pending=False)
    lines: dict[tuple, SummaryLine] = {}
    for category, groups in neis_service.neis_types()["tree"].items():
        for group, types in groups.items():
            for neis_type in types:
                lines[(category, group, neis_type)] = SummaryLine(category, group, neis_type)
    blank = SummaryLine(None, None, None)
    total = SummaryLine("합계", None, None)
    for row in rows:
        lines.get((row.category, row.group, row.neis_type), blank).add(row)
        total.add(row)
    kinds = [row.source.kind for row in rows if row.note_id is not None]
    tests: dict[str, list[int]] = {}
    for run in _my_runs(db, counselor, start, end):
        if run.finished_at is None:
            continue
        counts = tests.setdefault(run.assessment.name, [0, 0])
        counts[0] += 1
        counts[1] += int(bool(run.crisis_flag))
    external = (db.query(ExternalResult).join(Student, ExternalResult.student_id == Student.id)
                .filter(Student.counselor_id == counselor.id,
                        ExternalResult.administered_at >= datetime.combine(start, time.min), ExternalResult.administered_at < datetime.combine(end + timedelta(days=1), time.min))
                .count())
    drawings = (db.query(DrawingRecord).join(Student, DrawingRecord.student_id == Student.id)
                .filter(Student.counselor_id == counselor.id, DrawingRecord.tested_on >= start, DrawingRecord.tested_on <= end).count())  # 그림검사 기록(F18-d)
    return {
        "title": period_label(start, end, "실적 집계"),
        "lines": [line.__dict__ for line in lines.values() if line.count > 0] + ([blank.__dict__] if blank.count > 0 else []),
        "total": total.__dict__,
        "student_sessions": kinds.count("student"), "guardian_sessions": kinds.count("guardian"),
        "students": len({row.student_id for row in rows if row.student_id is not None}),
        "uploaded": sum(row.uploaded_at is not None for row in rows), "fill": sum(not row.ready for row in rows),
        "assessments": [{"name": name, "count": count, "crisis": crisis} for name, (count, crisis) in sorted(tests.items())],
        "external": external,
        "drawings": drawings,
    }


def summary_workbook(data: dict) -> bytes:
    """실적 집계 엑셀 — 분류별 표 · 합계, 상담 횟수 줄, 검사별 표. 화면과 같은 수"""
    book, sheet = _sheet(data["title"], SUMMARY_COLUMNS, SUMMARY_WIDTHS)
    for line in data["lines"]:
        sheet.append([line["category"] or "분류 없음", line["group"], line["neis_type"], line["count"], line["headcount"], line["minutes"]])
    sheet.append(["합계", None, None, data["total"]["count"], data["total"]["headcount"], data["total"]["minutes"]])
    sheet.append([])
    sheet.append(["학생 상담", data["student_sessions"], "회"])
    sheet.append(["보호자 상담", data["guardian_sessions"], "회"])
    sheet.append(["상담한 학생", data["students"], "명"])
    sheet.append(["나이스 업로드 완료", data["uploaded"], "미입력 항목 있음", data["fill"]])
    sheet.append([])
    sheet.append(["검사", "실시", "위기 응답"])
    for test in data["assessments"]:
        sheet.append([test["name"], test["count"], test["crisis"]])
    sheet.append(["외부 검사 결과", data["external"], "건"])
    sheet.append(["그림검사 기록", data["drawings"], "건"])
    return _bytes(book)
