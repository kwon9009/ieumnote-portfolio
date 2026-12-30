"""학생 명단. 등록과 수정, CSV 일괄 등록의 규칙.

CSV는 나이스 명단을 엑셀에서 저장한 파일을 기준으로 한다. 열은 이름으로 찾으므로 순서는 상관없고, 모르는 열은 무시한다.
필수 열은 학년, 반, 번호, 이름(또는 성명)이고 학년도는 비워도 된다. UTF-8과 CP949를 모두 읽는다.
틀린 줄이 하나라도 있으면 아무것도 저장하지 않는다. 일부만 들어간 명단은 알아채기 어렵기 때문이다.
"""

from __future__ import annotations

import codecs
import csv
import io
import json
import re
from dataclasses import dataclass
from datetime import date
from typing import TYPE_CHECKING

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from ..core.clock import age_on, now_kst
from ..models import (
    AssessmentRun,
    Case,
    ClassSessionStudent,
    DrawingRecord,
    ExternalResult,
    RiskAlert,
    ScheduleItem,
    SessionNote,
    Student,
    StudentEnrollment,
)
from .student_rows import student_brief

if TYPE_CHECKING:  # schemas가 이 모듈을 import하므로 타입 검사 때만 불러온다
    from ..schemas.student import IntakeFields

HEADERS = {"학년도": "school_year", "학년": "grade", "반": "class_no", "번호": "number", "이름": "name", "성명": "name"}
# '이전 반', '이전 번호' 열이 있으면 지난해 그 자리의 학생을 찾아 새 자리로 옮긴다
PREVIOUS_WORDS = ("이전", "전", "구", "지난", "지난해", "작년", "직전")
NEW_WORDS = ("신", "새", "진급")
for _word in PREVIOUS_WORDS:
    HEADERS.update({f"{_word}학년": "prev_grade", f"{_word}반": "prev_class_no", f"{_word}번호": "prev_number"})
for _word in NEW_WORDS:
    HEADERS.update({f"{_word}학년": "grade", f"{_word}반": "class_no", f"{_word}번호": "number"})
KOREAN = {
    "school_year": "학년도",
    "grade": "학년",
    "class_no": "반",
    "number": "번호",
    "name": "이름",
    "prev_grade": "이전 학년",
    "prev_class_no": "이전 반",
    "prev_number": "이전 번호",
}
REQUIRED = ("grade", "class_no", "number", "name")
# schemas/student.py의 StudentCreate와 같은 범위
RANGES = {"grade": (1, 6), "class_no": (1, 50), "number": (1, 99), "school_year": (2000, 2100)}
RANGES.update({"prev_grade": RANGES["grade"], "prev_class_no": RANGES["class_no"], "prev_number": RANGES["number"]})
NAME_MAX = 30
MAX_ROWS = 3000
MAX_BYTES = 1_000_000
LINKS_MAX_CHARS = 100_000
HEADER_SCAN = 5  # 제목 줄이 위에 있어도 되도록 앞 5줄 안에서 열 이름을 찾는다
EARLIEST_BIRTH = date(1990, 1, 1)
NUMBER = re.compile(r"\s*(\d+)\s*(학년도|학년|반|번)?\s*")  # '2', '02', '2학년', '2026학년도'
PHONE = re.compile(r"\+?[\d\-\s().]{7,30}")  # '010-1234-5678', '02-123-4567', '01012345678'
EXCEL_HINT = "엑셀 파일(.xlsx)은 엑셀에서 'CSV UTF-8'로 다시 저장한 뒤 업로드해 주세요."


class CsvError(Exception):
    """CSV를 받을 수 없는 이유."""

    def __init__(self, problems: list[str]):
        tail = f" (외 {len(problems) - 5}건)" if len(problems) > 5 else ""
        super().__init__(", ".join(problems[:5]) + tail)
        self.problems = problems


@dataclass
class CsvRow:
    line: int  # 파일에서 몇 번째 줄인지
    name: str
    school_year: int
    grade: int
    class_no: int
    number: int
    previous: tuple[int, int, int] | None = None  # 지난해의 (학년, 반, 번호)


def seat_code(grade: int, class_no: int, number: int) -> str:
    """자리를 '2-1-07' 형식으로 바꾼다."""
    return f"{grade}-{class_no}-{number:02d}"


def check_birth_date(value: date | None) -> date | None:
    """생년월일은 1990년부터 오늘까지만 받는다."""
    if value is not None and not (EARLIEST_BIRTH <= value <= now_kst().date()):
        raise ValueError("생년월일을 확인해 주세요.")
    return value


def check_phone(value: str | None) -> str | None:
    """연락처는 숫자와 하이픈, 괄호, 공백으로 7~30자."""
    if value is None:
        return None
    value = value.strip()
    if not value:
        return None
    if not PHONE.fullmatch(value) or not any(ch.isdigit() for ch in value):
        raise ValueError(f"연락처 '{value}'은(는) 010-1234-5678 처럼 숫자로 적어 주세요.")
    return value


EARLIEST_CONSENT = date(2000, 1, 1)


def check_consent_date(value: date | None) -> date | None:
    """동의일은 2000년부터 오늘까지만 받는다."""
    if value is not None and not (EARLIEST_CONSENT <= value <= now_kst().date()):
        raise ValueError("동의일을 확인해 주세요.")
    return value


def check_ended_on(value: date | None) -> date | None:
    """전출일과 졸업일은 2000년부터 오늘까지만 받는다."""
    if value is not None and not (EARLIEST_CONSENT <= value <= now_kst().date()):
        raise ValueError("학적이 바뀐 날짜를 확인해 주세요.")
    return value


def check_consent(consent_at: date | None, consent_by: str | None, birth_date: date | None) -> None:
    """상담 동의의 규칙.

    동의일과 동의자는 함께 적어야 하고, 만 14세 미만은 보호자만 동의할 수 있다(개인정보 보호법 제22조의2).
    """
    if (consent_at is None) != (consent_by is None):
        raise ValueError("동의일과 동의자를 함께 적어 주세요.")
    if consent_at is None or birth_date is None:
        return
    if consent_at < birth_date:
        raise ValueError("동의일이 생년월일보다 앞입니다.")
    if consent_by == "student" and age_on(birth_date, consent_at) < 14:
        raise ValueError("만 14세 미만은 보호자(법정대리인) 동의가 필요합니다.")


def find_seat(
    db: Session, school_year: int, grade: int, class_no: int, number: int, exclude_id: int | None = None
) -> Student | None:
    """같은 학년도의 같은 자리에 있는 학생."""
    query = db.query(Student).filter(
        Student.school_year == school_year,
        Student.grade == grade,
        Student.class_no == class_no,
        Student.number == number,
    )
    if exclude_id is not None:
        query = query.filter(Student.id != exclude_id)
    return query.first()


def student_detail(student: Student, counselor_id: int) -> dict:
    """학생 정보 응답."""
    return {
        **student_brief(student),
        "school_year": student.school_year,
        "class_no": student.class_no,
        "number": student.number,
        "birth_date": student.birth_date,
        "consent_by": student.consent_by,
        "counselor_name": student.counselor.name if student.counselor else None,
        "is_mine": student.counselor_id == counselor_id,
        "phone": student.phone,
        "guardians": student.guardians or [],
        "agencies": student.agencies or [],
        "gender": student.gender,
        "memo": student.memo,
        "recording_consent_at": student.recording_consent_at,
        "recording_consent_note": student.recording_consent_note,
        "ended_on": student.ended_on,
        "enrollments": [enrollment_line(line) for line in student.enrollments],
    }


def enrollment_line(line: StudentEnrollment) -> dict:
    """학적 이력 한 줄."""
    return {
        "school_year": line.school_year,
        "display_code": seat_code(line.grade, line.class_no, line.number),
        "status": line.status,
        "ended_on": line.ended_on,
    }


def set_enrollment_status(db: Session, student: Student, changes: dict) -> None:
    """학적 상태와 끝난 날을 지금 학년도의 학적 줄에 적는다. 보낸 값만 바꾸고, 재학이면 끝난 날은 비운다.

    학년도를 함께 고칠 때는 먼저 flush해서 새 학년도의 줄이 생긴 뒤에 부른다.
    """
    if changes.get("status") is None and "ended_on" not in changes:
        return
    lines = StudentEnrollment.__table__
    current = (lines.c.student_id == student.id) & (lines.c.school_year == student.school_year)
    line = db.execute(select(lines.c.status, lines.c.ended_on).where(current)).first()
    status = changes.get("status") or (line.status if line else "enrolled")
    ended_on = changes["ended_on"] if "ended_on" in changes else (line.ended_on if line else None)
    if status == "enrolled":
        ended_on = None
    if line is None:  # 학적 줄이 없는 학생이면 지금 자리로 만든다
        db.execute(
            lines.insert().values(
                student_id=student.id,
                school_year=student.school_year,
                grade=student.grade,
                class_no=student.class_no,
                number=student.number,
                status=status,
                ended_on=ended_on,
            )
        )
    elif (line.status, line.ended_on) != (status, ended_on):
        db.execute(lines.update().where(current).values(status=status, ended_on=ended_on))
    db.expire(student, ["status", "ended_on"])  # 학생과 함께 읽어 둔 값은 예전 값이므로 다음에 다시 읽게 한다


def roster_item(student: Student, counselor_id: int) -> dict:
    """명단 한 줄."""
    return {
        "id": student.id,
        "display_code": student.display_code,
        "name": student.name,
        "grade": student.grade,
        "class_no": student.class_no,
        "counselor_name": student.counselor.name if student.counselor else None,
        "is_mine": student.counselor_id == counselor_id,
        "status": student.status,
    }


def roster_matches(student: Student, wanted: str) -> bool:
    """검색어가 '2', '2-1', '2-1-7' 형식이면 자리로, 아니면 이름으로 찾는다.

    글자로 비교하면 '2-1'이 10반('2-10-05')까지 찾으므로 숫자로 비교한다.
    """
    parts = wanted.split("-")
    if 1 <= len(parts) <= 3 and all(part.strip().isdigit() for part in parts):
        numbers = [int(part) for part in parts]
        return numbers == [student.grade, student.class_no, student.number][: len(numbers)]
    return wanted in student.name


def same_name(one: str, other: str) -> bool:
    """같은 이름인지. 띄어쓰기는 무시한다."""
    return "".join(one.split()) == "".join(other.split())


def apply_student_fields(student: Student, body: IntakeFields, changes: dict) -> None:
    """등록과 수정에서 함께 쓰는 칸을 저장한다. 보낸 칸만 바뀐다.

    생년월일만 고쳐도 상담 동의를 다시 확인한다. 맞지 않으면 ValueError.
    """
    if "concern_group" in changes:
        student.concern_group = changes["concern_group"]
    if changes.get("suicide_risk") is not None:
        student.suicide_risk = changes["suicide_risk"]
    if "phone" in changes:
        student.phone = body.phone or None
    if "guardians" in changes:
        student.guardians = [one.model_dump(mode="json") for one in body.guardians or []] or None
    if "agencies" in changes:
        student.agencies = [one.model_dump(mode="json") for one in body.agencies or []] or None
    if "gender" in changes:
        student.gender = changes["gender"]
    if "memo" in changes:
        student.memo = body.memo or None
    if "recording_consent_at" in changes:
        student.recording_consent_at = changes["recording_consent_at"]
    if "recording_consent_note" in changes:
        student.recording_consent_note = body.recording_consent_note or None
    # 보내지 않은 쪽은 지금 값으로 함께 확인한다
    if {"birth_date", "consent_at", "consent_by"} & changes.keys():
        consent_at = changes.get("consent_at", student.consent_at)
        consent_by = changes.get("consent_by", student.consent_by)
        check_consent(consent_at, consent_by, student.birth_date)
        student.consent_at, student.consent_by = consent_at, consent_by


def decode_csv(data: bytes) -> str:
    if data.startswith(codecs.BOM_UTF8):
        return data.decode("utf-8-sig")
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        try:
            return data.decode("cp949")
        except UnicodeDecodeError:
            raise CsvError([f"파일의 글자를 읽을 수 없습니다. {EXCEL_HINT}"]) from None


def int_field(raw: str, key: str) -> int:
    """'2', '02', '2학년' 같은 값을 숫자로 바꾼다. '2-3'이나 '1.0'은 다른 자리에 들어가지 않게 거절한다."""
    if not raw.strip():
        raise ValueError(f"{KOREAN[key]} 칸이 비어 있습니다.")
    found = NUMBER.fullmatch(raw)
    if not found:
        raise ValueError(f"{KOREAN[key]} 칸의 '{raw}'을(를) 숫자로 읽을 수 없습니다.")
    value = int(found.group(1))
    low, high = RANGES[key]
    if not low <= value <= high:
        raise ValueError(f"{KOREAN[key]}은(는) {low}~{high} 사이여야 합니다 ('{raw}').")
    return value


def previous_seat(raw_grade: str, raw_class: str, raw_number: str, grade: int) -> tuple[int, int, int] | None:
    """지난해 자리. 이전 학년을 비우면 한 학년 아래로 본다."""
    if not raw_class and not raw_number:
        return None
    if not raw_class or not raw_number:
        raise ValueError("이전 반과 이전 번호를 함께 적어 주세요.")
    class_no, number = int_field(raw_class, "prev_class_no"), int_field(raw_number, "prev_number")
    if raw_grade:
        return int_field(raw_grade, "prev_grade"), class_no, number
    if grade <= 1:
        raise ValueError("1학년 줄에 이전 반과 이전 번호가 있습니다. 이전 학년을 함께 적어 주세요.")
    return grade - 1, class_no, number


def find_header(reader) -> dict[str, int]:
    """앞 5줄 안에서 필수 열이 모두 있는 줄을 찾는다."""
    first_missing: list[str] | None = None
    for _ in range(HEADER_SCAN):
        header = next(reader, None)
        if header is None:
            break
        columns: dict[str, int] = {}
        for index, cell in enumerate(header):
            key = HEADERS.get("".join(cell.split()))  # '이전 반'과 '이전반'을 같게 본다
            if key is not None:
                columns.setdefault(key, index)
        missing = [KOREAN[key] for key in REQUIRED if key not in columns]
        if not missing:
            if ("prev_class_no" in columns) != ("prev_number" in columns) or (
                "prev_grade" in columns and "prev_class_no" not in columns
            ):
                raise CsvError(["이전 반과 이전 번호 칸은 함께 있어야 합니다(이전 학년 칸은 없어도 됩니다)."])
            return columns
        if first_missing is None and any(cell.strip() for cell in header):
            first_missing = missing
    if first_missing is None:
        raise CsvError(["빈 파일입니다."])
    raise CsvError(
        [
            f"첫 줄(머리글)에 {', '.join(first_missing)} 칸이 없습니다. 필요한 칸은 학년, 반, 번호, 이름이고 학년도는 선택입니다."
        ]
    )


def parse_students_csv(data: bytes, default_year: int, filename: str = "") -> list[CsvRow]:
    """CSV를 읽고 검사한다."""
    if len(data) > MAX_BYTES:
        raise CsvError(["파일이 너무 큽니다 (1MB까지)."])
    if data[:2] == b"PK" or filename.lower().endswith((".xlsx", ".xls")):  # xlsx 파일은 zip(PK)으로 시작한다
        raise CsvError([EXCEL_HINT])
    reader = csv.reader(io.StringIO(decode_csv(data), newline=""))
    parsed: list[CsvRow] = []
    problems: list[str] = []
    seen: dict[tuple, int] = {}  # 파일 안에서 겹치는 자리를 찾는다
    seen_previous: dict[tuple, int] = {}  # 한 학생을 두 줄이 가리키지 않게 한다
    try:
        columns = find_header(reader)

        def cell(cells: list[str], key: str) -> str:
            index = columns.get(key)
            return cells[index].strip() if index is not None and index < len(cells) else ""

        def number_in(cells: list[str], key: str) -> int:
            return int_field(cell(cells, key), key)

        for cells in reader:
            line = reader.line_num
            if not any(text.strip() for text in cells):
                continue
            if len(parsed) >= MAX_ROWS:
                raise CsvError([f"한 번에 {MAX_ROWS}명까지 업로드할 수 있습니다."])
            try:
                name = cell(cells, "name")
                if not name:
                    raise ValueError("이름이 비어 있습니다.")
                if len(name) > NAME_MAX:
                    raise ValueError(f"이름이 너무 깁니다 ({NAME_MAX}자까지).")
                if any(ch < " " for ch in name):
                    raise ValueError("이름에 줄바꿈 같은 글자가 섞여 있습니다.")
                grade = number_in(cells, "grade")
                class_no = number_in(cells, "class_no")
                number = number_in(cells, "number")
                school_year = number_in(cells, "school_year") if cell(cells, "school_year") else default_year
                previous = previous_seat(
                    cell(cells, "prev_grade"), cell(cells, "prev_class_no"), cell(cells, "prev_number"), grade
                )
            except ValueError as error:
                problems.append(f"{line}줄: {error}")
                continue
            seat = (school_year, grade, class_no, number)
            if seat in seen:
                problems.append(f"{line}줄: {seen[seat]}줄과 같은 자리입니다 ({seat_code(grade, class_no, number)}).")
            else:
                seen[seat] = line
            if previous is not None:
                old = (school_year, *previous)
                if old in seen_previous:
                    problems.append(
                        f"{line}줄: {seen_previous[old]}줄과 이전 자리가 같습니다 ({seat_code(*previous)})."
                    )
                else:
                    seen_previous[old] = line
            parsed.append(CsvRow(line, name, school_year, grade, class_no, number, previous))
    except csv.Error:
        raise CsvError(
            [f"{reader.line_num}줄 근처의 파일 모양을 읽을 수 없습니다. 엑셀에서 CSV로 다시 저장해 주세요."]
        ) from None
    if problems:
        raise CsvError(problems)
    if not parsed:
        raise CsvError(["학생 줄이 없습니다 (머리글 아래에 학생을 적어 주세요)."])
    return parsed


def read_links(raw: str | None) -> dict[int, int | None]:
    """확인할 줄마다 고른 학생을 읽는다. {"줄 번호": 학생 id 또는 null(새 학생)} 형식."""
    if raw is None or not raw.strip():
        return {}
    problem = ValueError("고른 값을 읽을 수 없습니다. 미리 보기를 다시 해 주세요.")
    if len(raw) > LINKS_MAX_CHARS:
        raise problem
    try:
        data = json.loads(raw)
    except (ValueError, RecursionError):
        raise problem from None
    if not isinstance(data, dict):
        raise problem
    picked: dict[int, int | None] = {}
    for key, value in data.items():
        if not key.isdecimal() or not (value is None or type(value) is int):
            raise problem
        picked[int(key)] = value
    return picked


RECORD_TABLES = (
    Case,
    SessionNote,
    AssessmentRun,
    ClassSessionStudent,
    RiskAlert,
    ExternalResult,
    DrawingRecord,
    ScheduleItem,
)


def has_records(db: Session, student_id: int) -> bool:
    """학생에게 남은 기록이 있는지."""
    return any(
        db.query(table.student_id).filter(table.student_id == student_id).first() is not None for table in RECORD_TABLES
    )


@dataclass
class ImportPlan:
    """명단을 올릴 때 줄마다 할 일."""

    everyone: list[Student]
    add: list[CsvRow]  # 새로 등록할 줄
    link: list[tuple[CsvRow, Student, Student | None]]  # (줄, 지난해 학생, 새 자리에 먼저 등록된 빈 명단 줄)
    pending: list[tuple[CsvRow, list[Student]]]  # (줄, 이름이 같은 지난해 학생들). 상담사가 고른다
    skipped: int  # 이미 등록된 줄의 수
    conflicts: list[dict]


def plan_import(db: Session, rows: list[CsvRow], counselor_id: int) -> ImportPlan:
    """줄마다 할 일을 정한다. 저장은 하지 않는다.

    - 이전 자리가 없으면 빈 자리는 등록하고, 같은 이름이 있으면 건너뛰고, 다른 이름이 있으면 겹침으로 알린다.
    - 이전 자리가 있으면 지난해 그 자리의 학생이 같은 이름일 때 새 자리로 옮긴다.
    - 옮기지 못한 줄에 이름이 같은 지난해 학생이 있으면 상담사가 고르도록 후보를 돌려준다(pending).
      후보는 한 학년 아래에서 먼저 찾고, 없으면 같은 학년에서 찾는다(유급).
    """
    everyone = db.query(Student).all()
    at = {(s.school_year, s.grade, s.class_no, s.number): s for s in everyone}
    by_id = {s.id: s for s in everyone}
    years = {row.school_year for row in rows}

    def visible(student: Student) -> bool:
        return student.counselor_id in (None, counselor_id)

    # 이미 새 학년도로 옮긴 학생의 지난해 자리
    moved_from: dict[tuple, Student] = {}
    for line in db.query(StudentEnrollment).filter(StudentEnrollment.school_year.in_({year - 1 for year in years})):
        student = by_id.get(line.student_id)
        if student is not None and student.school_year == line.school_year + 1 and visible(student):
            moved_from[(line.school_year, line.grade, line.class_no, line.number)] = student
    # 지난해 학생을 이름으로 찾기 위한 표
    named: dict[tuple, list[Student]] = {}
    for student in everyone:
        if student.school_year + 1 in years and visible(student):
            named.setdefault((student.school_year, "".join(student.name.split())), []).append(student)

    plan = ImportPlan(everyone, [], [], [], 0, [])
    taken: set[int] = set()  # 이 파일의 다른 줄과 이미 연결된 학생

    def conflict(row: CsvRow, kind: str, existing_name: str | None = None, previous_code: str | None = None) -> None:
        plan.conflicts.append(
            {
                "line": row.line,
                "display_code": seat_code(row.grade, row.class_no, row.number),
                "name": row.name,
                "existing_name": existing_name,
                "kind": kind,
                "previous_code": previous_code,
            }
        )

    def seat_taken(row: CsvRow, occupant: Student) -> None:  # 다른 상담사의 학생이면 누구인지 알리지 않는다
        conflict(row, "seat", occupant.name if visible(occupant) else None)

    unlinked: list[CsvRow] = []
    for row in rows:
        if row.previous is None:
            unlinked.append(row)
            continue
        old = (row.school_year - 1, *row.previous)
        before = next((s for s in (at.get(old), moved_from.get(old)) if s is not None and visible(s)), None)
        if before is None:
            unlinked.append(row)
            continue
        if not same_name(before.name, row.name):
            conflict(row, "previous_name", before.name, seat_code(*row.previous))
            continue
        if before.school_year == row.school_year:  # 이미 옮긴 학생
            if (before.grade, before.class_no, before.number) == (row.grade, row.class_no, row.number):
                plan.skipped += 1
            else:
                conflict(row, "moved", None, before.display_code)
            continue
        occupant = at.get((row.school_year, row.grade, row.class_no, row.number))
        if occupant is None:
            plan.link.append((row, before, None))
        elif not same_name(occupant.name, row.name):
            seat_taken(row, occupant)
            continue
        elif occupant.counselor_id is None and not has_records(db, occupant.id):
            plan.link.append((row, before, occupant))
        else:
            conflict(row, "occupied", None, seat_code(*row.previous))
            continue
        taken.add(before.id)

    free: list[CsvRow] = []
    for row in unlinked:
        occupant = at.get((row.school_year, row.grade, row.class_no, row.number))
        if occupant is None:
            free.append(row)
        elif occupant.name == row.name:
            plan.skipped += 1  # 같은 명단을 다시 올려도 된다
        else:
            seat_taken(row, occupant)

    def namesakes(row: CsvRow, grade: int) -> list[Student]:
        found = [
            s
            for s in named.get((row.school_year - 1, "".join(row.name.split())), [])
            if s.id not in taken and s.grade == grade and s.status != "graduated"
        ]
        return sorted(found, key=lambda s: (s.class_no, s.number))

    promoted = {row.line: namesakes(row, row.grade - 1) for row in free}  # 한 학년 아래의 같은 이름
    going_up = {s.id for found in promoted.values() for s in found}
    for row in free:
        # 진급한 학생이 없을 때만 같은 학년에서 찾는다(유급). 다른 줄의 후보가 된 학생은 뺀다
        candidates = promoted[row.line] or [s for s in namesakes(row, row.grade) if s.id not in going_up]
        if candidates:
            plan.pending.append((row, candidates))
        else:
            plan.add.append(row)
    return plan


def leavers_of(
    db: Session, plan: ImportPlan, rows: list[CsvRow], counselor_id: int
) -> tuple[int | None, list[Student]]:
    """새 명단에 없는 지난해 최고 학년 학생. (학년, 학생들)을 돌려준다.

    명단에 그보다 높은 학년이 있으면 졸업 학년이 아니므로 빈 목록을 돌려준다.
    """
    years = {row.school_year for row in rows}
    if len(years) != 1:
        return None, []
    last = years.pop() - 1
    top = db.query(func.max(StudentEnrollment.grade)).filter(StudentEnrollment.school_year == last).scalar()
    if top is None or any(row.grade > top for row in rows):
        return None, []
    linked = {before.id for _, before, _ in plan.link}
    return top, [
        s
        for s in plan.everyone
        if s.school_year == last
        and s.grade == top
        and s.counselor_id in (None, counselor_id)
        and s.status == "enrolled"
        and s.id not in linked
    ]


def import_students(
    db: Session,
    rows: list[CsvRow],
    counselor_id: int,
    dry_run: bool = False,
    links: dict[int, int | None] | None = None,
    graduate: bool = False,
    graduated_on: date | None = None,
) -> dict:
    """명단을 올린다. 줄마다 할 일은 plan_import가 정한다.

    dry_run이면 저장하지 않고 결과만 돌려준다.
    links는 확인할 줄마다 고른 학생이다({줄 번호: 지난해 학생 id 또는 None}). 빠진 줄이 있으면 CsvError.
    graduate면 새 명단에 없는 지난해 최고 학년 학생을 졸업으로 적는다.
    """
    plan = plan_import(db, rows, counselor_id)
    result = {
        "school_years": sorted({row.school_year for row in rows}),
        "added": len(plan.add),
        "linked": len(plan.link),
        "skipped": plan.skipped,
        "conflicts": plan.conflicts,
        "to_confirm": [],
        "graduating": None,
        "graduated": 0,
    }
    if dry_run:
        top, leavers = leavers_of(db, plan, rows, counselor_id)
        leaving = {s.id for s in leavers}  # 같은 학생으로 고르면 졸업하는 학생 수가 줄어든다
        result["to_confirm"] = [
            {
                "line": row.line,
                "name": row.name,
                "display_code": seat_code(row.grade, row.class_no, row.number),
                "candidates": [
                    {
                        "id": s.id,
                        "name": s.name,
                        "display_code": s.display_code,
                        "status": s.status,
                        "leaving": s.id in leaving,
                    }
                    for s in candidates
                ],
            }
            for row, candidates in plan.pending
        ]
        if leavers:
            result["graduating"] = {"school_year": leavers[0].school_year, "grade": top, "count": len(leavers)}
        return result

    # 고른 결과를 먼저 확인한다. 맞지 않으면 아무것도 저장하지 않는다
    links = links or {}
    waiting = {row.line for row, _ in plan.pending}
    missing = sorted(waiting - set(links))
    if missing:
        raise CsvError([f"{line}줄: 지난해 학생과 같은 학생인지 골라 주세요." for line in missing])
    if set(links) - waiting:
        raise CsvError(["미리 보기와 달라진 줄이 있습니다. 미리 보기를 다시 해 주세요."])
    chosen: dict[int, int] = {}
    for row, candidates in plan.pending:
        pick = links[row.line]
        if pick is None:
            plan.add.append(row)
            continue
        student = next((s for s in candidates if s.id == pick), None)
        if student is None:
            raise CsvError([f"{row.line}줄: 고른 학생이 지난해 명단에 없습니다. 미리 보기를 다시 해 주세요."])
        if pick in chosen:
            raise CsvError([f"{row.line}줄: {chosen[pick]}줄과 같은 지난해 학생을 골랐습니다."])
        chosen[pick] = row.line
        plan.link.append((row, student, None))

    for row in plan.add:
        db.add(
            Student(
                name=row.name,
                school_year=row.school_year,
                grade=row.grade,
                class_no=row.class_no,
                number=row.number,
                counselor_id=None,
            )
        )
    emptied = [occupant for _, _, occupant in plan.link if occupant is not None]
    if emptied:  # 자리 유니크 제약에 걸리지 않도록 빈 명단 줄을 먼저 지운다
        db.execute(delete(StudentEnrollment).where(StudentEnrollment.student_id.in_([s.id for s in emptied])))
        for occupant in emptied:
            db.delete(occupant)
        db.flush()
    # 지난해의 학적 줄은 남고 새 학년도의 줄이 생긴다(models._follow_seat_change)
    for row, student, _ in plan.link:
        student.school_year, student.grade, student.class_no, student.number = (
            row.school_year,
            row.grade,
            row.class_no,
            row.number,
        )
    if graduate:
        _, leavers = leavers_of(db, plan, rows, counselor_id)  # 학생을 모두 옮긴 뒤에 센다
        for student in leavers:
            set_enrollment_status(db, student, {"status": "graduated", "ended_on": graduated_on})
        result["graduated"] = len(leavers)
    result.update(added=len(plan.add), linked=len(plan.link))
    return result
