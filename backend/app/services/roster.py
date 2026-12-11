"""학생 명단 (4-9-b): 등록 · CSV 일괄 등록 · 전교생 명단의 규칙. 결정 10(실명 · 자리) · 93(등록한 학생은 등록한 상담사의 담당, F18-g) · 17(명단으로만 올린 학생은 담당 없음 — 첫 행동 때 담당).

CSV는 나이스 명단을 엑셀에서 'CSV'로 저장한 파일을 생각한다 — 머리글 줄(앞 5줄 안에 있으면 된다)의 칸 이름으로 찾으므로 순서는 상관없고,
모르는 칸(생년월일 · 성별 · 연락처 등)은 무시한다.
  필수: 학년 · 반 · 번호 · 이름(또는 성명)   선택: 학년도(비우면 화면에서 고른 학년도 — 안 고르면 올해)
일괄 등록은 이 다섯 칸뿐(결정 61) — 생년월일 · 연락처 · 보호자 · 관심군 같은 나머지는 학생 정보 창에서 학생마다 적는다. 나이스 명단을 그대로 올려도 된다.
글자는 UTF-8(BOM 있어도 됨)과 CP949(윈도우 엑셀의 기본 CSV) 둘 다 읽는다. 엑셀 파일(.xlsx)은 받지 않고 CSV로 저장하라고 말한다.
틀린 줄이 하나라도 있으면 아무것도 넣지 않고 줄 번호와 이유를 돌려준다 — 반만 들어간 명단은 상담사가 알아채기 어렵다.
숫자 칸은 '2' · '02' · '2학년' · '2026학년도'만 숫자로 읽고, '2-3' · '1.0' 같은 것은 그 값을 보여 주며 거절한다 — 조용히 다른 자리에 넣지 않게.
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

from ..core.clock import age_on, current_school_year, now_kst
from ..models import (AssessmentRun, Case, ClassSessionStudent, DrawingRecord, ExternalResult, RiskAlert, ScheduleItem, SessionNote, Student,
                      StudentEnrollment)
from .student_rows import student_brief

if TYPE_CHECKING:  # 스키마는 이 모듈의 검사 함수를 가져다 쓰므로 실행 때 서로 불러오면 돈다 — 타입만
    from ..schemas.student import IntakeFields

HEADERS = {"학년도": "school_year", "학년": "grade", "반": "class_no", "번호": "number", "이름": "name", "성명": "name"}  # 다섯 칸뿐 (결정 61)
# 새 학년도 명단의 지난해 자리 (F25-n, 결정 154): '이전 반', '이전 번호' 칸이 있으면 지난해 그 자리의 학생과 잇는다. '이전 학년'은 없어도 된다(비우면 한 학년 아래).
# 머리글은 빈칸을 빼고 견준다('이전 반'과 '이전반'은 같다). 칸 이름은 공식 양식이 없어 흔히 쓰는 말을 함께 받는다(반편성 자료의 '구반, 신반' 같은 말)
PREVIOUS_WORDS = ("이전", "전", "구", "지난", "지난해", "작년", "직전")
NEW_WORDS = ("신", "새", "진급")
for _word in PREVIOUS_WORDS:
    HEADERS.update({f"{_word}학년": "prev_grade", f"{_word}반": "prev_class_no", f"{_word}번호": "prev_number"})
for _word in NEW_WORDS:
    HEADERS.update({f"{_word}학년": "grade", f"{_word}반": "class_no", f"{_word}번호": "number"})
KOREAN = {"school_year": "학년도", "grade": "학년", "class_no": "반", "number": "번호", "name": "이름", "prev_grade": "이전 학년", "prev_class_no": "이전 반", "prev_number": "이전 번호"}
REQUIRED = ("grade", "class_no", "number", "name")
RANGES = {"grade": (1, 6), "class_no": (1, 50), "number": (1, 99), "school_year": (2000, 2100)}  # 스키마(StudentCreate)와 같은 범위
RANGES.update({"prev_grade": RANGES["grade"], "prev_class_no": RANGES["class_no"], "prev_number": RANGES["number"]})
NAME_MAX = 30
MAX_ROWS = 3000  # 한 학교 전교생보다 넉넉하게
MAX_BYTES = 1_000_000
LINKS_MAX_CHARS = 100_000  # 올릴 때 함께 오는 '고른 것'의 글자 수: 3,000줄을 다 골라도 이보다 짧다
HEADER_SCAN = 5  # 머리글은 앞 5줄 안에서 찾는다 — 제목 줄이 위에 있어도 되게
EARLIEST_BIRTH = date(1990, 1, 1)
NUMBER = re.compile(r"\s*(\d+)\s*(학년도|학년|반|번)?\s*")  # '2' · '02' · '2학년' · '2026학년도'
PHONE = re.compile(r"\+?[\d\-\s().]{7,30}")  # '010-1234-5678' · '02-123-4567' · '01012345678' — 숫자 · 하이픈 · 괄호 · 공백만, 7~30자 (F9-a2-②)
EXCEL_HINT = "엑셀 파일(.xlsx)은 엑셀에서 'CSV UTF-8'로 다시 저장한 뒤 업로드해 주세요."


class CsvError(Exception):
    """파일을 받을 수 없는 이유 — 한 줄 문구(처음 5건 + 외 N건). 아무것도 저장하지 않았을 때만 난다."""

    def __init__(self, problems: list[str]):
        tail = f" (외 {len(problems) - 5}건)" if len(problems) > 5 else ""
        super().__init__(", ".join(problems[:5]) + tail)
        self.problems = problems


@dataclass
class CsvRow:
    line: int  # 파일의 몇째 줄인지(따옴표 안 줄바꿈이 있으면 엑셀 행 번호와 어긋날 수 있다) — 틀린 줄 · 겹치는 줄을 알려 줄 때
    name: str
    school_year: int  # 비어 있던 칸은 올해 학년도로 채워져 있다
    grade: int
    class_no: int
    number: int
    previous: tuple[int, int, int] | None = None  # 지난해의 (학년, 반, 번호). '이전 반', '이전 번호' 칸을 적은 줄에만 (F25-n)


def seat_code(grade: int, class_no: int, number: int) -> str:
    """자리 → '2-1-07' (models.Student.display_code와 같은 모양)."""
    return f"{grade}-{class_no}-{number:02d}"


def check_birth_date(value: date | None) -> date | None:
    """생년월일은 1990년부터 오늘까지 — 연도 오타(2103년 · 1900년)를 잡는다."""
    if value is not None and not (EARLIEST_BIRTH <= value <= now_kst().date()):
        raise ValueError("생년월일을 확인해 주세요.")
    return value


def check_phone(value: str | None) -> str | None:
    """연락처는 숫자 · 하이픈 · 괄호 · 공백으로 7~30자 (F9-a2-②) — 이름 · 글이 섞인 칸을 잡는다. 비어 있으면 없음. 스키마(Guardian · Agency · StudentUpdate)가 쓴다 — CSV는 연락처를 읽지 않는다(결정 61)."""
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
    """동의일은 2000년부터 오늘까지 — 연도 오타를 잡는다 (P5-6)."""
    if value is not None and not (EARLIEST_CONSENT <= value <= now_kst().date()):
        raise ValueError("동의일을 확인해 주세요.")
    return value


def check_ended_on(value: date | None) -> date | None:
    """전출일, 졸업일처럼 학적이 바뀐 날은 2000년부터 오늘까지 (F25-m). 연도 오타를 잡는다. 상태는 이미 일어난 일을 적는 칸이라 앞날은 받지 않는다."""
    if value is not None and not (EARLIEST_CONSENT <= value <= now_kst().date()):
        raise ValueError("학적이 바뀐 날짜를 확인해 주세요.")
    return value


def check_consent(consent_at: date | None, consent_by: str | None, birth_date: date | None) -> None:
    """상담 동의 규칙 (P5-6, 결정 22): 동의일 · 동의자는 함께, 동의일은 생년월일 뒤, 만 14세 미만은 보호자(법정대리인)만(법 제22조의2) — 생년월일을 모르면 나이는 보지 않는다."""
    if (consent_at is None) != (consent_by is None):
        raise ValueError("동의일과 동의자를 함께 적어 주세요.")
    if consent_at is None or birth_date is None:
        return
    if consent_at < birth_date:
        raise ValueError("동의일이 생년월일보다 앞입니다.")
    if consent_by == "student" and age_on(birth_date, consent_at) < 14:
        raise ValueError("만 14세 미만은 보호자(법정대리인) 동의가 필요합니다.")


def find_seat(db: Session, school_year: int, grade: int, class_no: int, number: int, exclude_id: int | None = None) -> Student | None:
    """같은 학년도의 같은 자리에 있는 학생 — 등록 · 고치기 전에 409로 알려 주려고. DB 유니크(uq_students_seat)가 최종 안전장치."""
    query = db.query(Student).filter(Student.school_year == school_year, Student.grade == grade,
                                     Student.class_no == class_no, Student.number == number)
    if exclude_id is not None:
        query = query.filter(Student.id != exclude_id)
    return query.first()


def student_detail(student: Student, counselor_id: int) -> dict:
    """등록 · 고치기 응답 (schemas/student.StudentDetail) — 기본 정보 + 자리 칸 + 담당."""
    return {**student_brief(student), "school_year": student.school_year, "class_no": student.class_no, "number": student.number,
            "birth_date": student.birth_date, "consent_by": student.consent_by, "counselor_name": student.counselor.name if student.counselor else None,
            "is_mine": student.counselor_id == counselor_id,
            "phone": student.phone, "guardians": student.guardians or [], "agencies": student.agencies or [], "gender": student.gender, "memo": student.memo,
            "recording_consent_at": student.recording_consent_at, "recording_consent_note": student.recording_consent_note,  # 연락처 묶음 (F9-a2-②) — 비어 있으면 빈 목록
            "ended_on": student.ended_on,  # 전출일, 졸업일처럼 학적이 바뀐 날 (F25-m). 학적 이력의 지금 학년도 줄에서 읽는다
            "enrollments": [enrollment_line(line) for line in student.enrollments]}  # 학적 이력, 늦은 학년도부터 (F25-o)


def enrollment_line(line: StudentEnrollment) -> dict:
    """학적 이력의 한 줄 (schemas/student.EnrollmentLine, F25-o): 그해의 자리와 학적."""
    return {"school_year": line.school_year, "display_code": seat_code(line.grade, line.class_no, line.number), "status": line.status, "ended_on": line.ended_on}


def set_enrollment_status(db: Session, student: Student, changes: dict) -> None:
    """학적 상태와 끝난 날을 학생의 지금 학년도 학적 줄에 적는다 (F25-m, 결정 153). changes에 status나 ended_on이 있을 때만 움직인다.
    보낸 것만 바뀐다: 상태만 보내면 날짜는 그대로, 날짜만 보내면 상태는 그대로. 상태가 재학이면 끝난 날은 늘 비운다.
    학년도를 함께 고친 요청에서는 부른 쪽이 먼저 flush 해서 새 학년도의 줄을 학생 이벤트(models)가 만들게 한다.
    줄을 만드는 곳을 하나로 두려는 순서일 뿐이고, flush가 없어도 결과는 같다(여기서 줄을 만들고 이벤트가 자리를 맞춘다).
    commit은 부른 쪽이 한다."""
    if changes.get("status") is None and "ended_on" not in changes:
        return
    lines = StudentEnrollment.__table__
    current = (lines.c.student_id == student.id) & (lines.c.school_year == student.school_year)
    line = db.execute(select(lines.c.status, lines.c.ended_on).where(current)).first()
    status = changes.get("status") or (line.status if line else "enrolled")
    ended_on = changes["ended_on"] if "ended_on" in changes else (line.ended_on if line else None)
    if status == "enrolled":
        ended_on = None
    if line is None:   # 학적 줄 없이 들어온 학생(앱 밖에서 넣은 줄). 지금 자리로 줄을 만든다
        db.execute(lines.insert().values(student_id=student.id, school_year=student.school_year, grade=student.grade, class_no=student.class_no,
                                         number=student.number, status=status, ended_on=ended_on))
    elif (line.status, line.ended_on) != (status, ended_on):
        db.execute(lines.update().where(current).values(status=status, ended_on=ended_on))
    db.expire(student, ["status", "ended_on"])   # 학생과 함께 읽어 둔 값은 옛 값이다. 다음에 읽을 때 DB에서 다시


def roster_item(student: Student, counselor_id: int) -> dict:
    """전교생 찾기의 한 줄 (schemas/student.RosterItem) — 누구인지 · 자리 · 담당만. student_brief를 쓰지 않는다: 관심군 · 위험 · 동의까지 따라 나간다 (F4-1).
    학적(재학, 전출, 졸업 같은 상태)은 자리와 같은 행정 정보라 싣는다 (F25-m): 지난 학생까지 받은 화면이 이름 뒤에 붙인다."""
    return {"id": student.id, "display_code": student.display_code, "name": student.name, "grade": student.grade, "class_no": student.class_no,
            "counselor_name": student.counselor.name if student.counselor else None, "is_mine": student.counselor_id == counselor_id, "status": student.status}


def roster_matches(student: Student, wanted: str) -> bool:
    """찾기 글자가 '2' · '2-1' · '2-1-7' 꼴이면 자리를 숫자로 앞에서부터 비교(2학년 · 2학년 1반 · 2학년 1반 7번), 아니면 이름 부분 일치.
    글자로 비교하면 '2-1'이 '2-10-05'(10반)까지 잡고 '2-1-7'은 '2-1-07'을 놓친다."""
    parts = wanted.split("-")
    if 1 <= len(parts) <= 3 and all(part.strip().isdigit() for part in parts):
        numbers = [int(part) for part in parts]
        return numbers == [student.grade, student.class_no, student.number][:len(numbers)]
    return wanted in student.name


def same_name(one: str, other: str) -> bool:
    """같은 이름인가 — 공백만 다른 것('강 하루'와 '강하루')은 같다. 등록 화면이 명단의 자리에 있는 학생을 등록할 때 쓴다 (F18-g)."""
    return "".join(one.split()) == "".join(other.split())


def apply_student_fields(student: Student, body: IntakeFields, changes: dict) -> None:
    """등록(F18-g)과 고치기가 함께 쓰는 칸 넣기 — changes(= body.model_dump(exclude_unset=True))에 있는 '보낸 칸'만 바꾼다.
    연락처 묶음(F9-a2-②, 결정 54)은 보낸 그대로, 비우면 NULL. 날짜는 글자로(암호 JSON 칸엔 JSON이 적을 수 있는 값만).
    상담 동의(P5-6)는 동의일 · 동의자 · 생년월일을 함께 본다 — 생년월일만 고쳐도 적힌 동의를 바뀐 생년월일로 다시 본다. 틀리면 ValueError(부른 쪽이 422로)."""
    if "concern_group" in changes:
        student.concern_group = changes["concern_group"]  # null이면 해당 없음 (4-9-d)
    if changes.get("suicide_risk") is not None:
        student.suicide_risk = changes["suicide_risk"]
    if "phone" in changes:
        student.phone = body.phone or None
    if "guardians" in changes:
        student.guardians = [one.model_dump(mode="json") for one in body.guardians or []] or None
    if "agencies" in changes:
        student.agencies = [one.model_dump(mode="json") for one in body.agencies or []] or None
    if "gender" in changes:  # 결정 65
        student.gender = changes["gender"]
    if "memo" in changes:
        student.memo = body.memo or None
    if "recording_consent_at" in changes:  # 녹음 동의 (F12, 가이드 p.18) — 보호자 동의일, null이면 '확인 전'. 축어록 음성 올리기가 이 칸을 본다
        student.recording_consent_at = changes["recording_consent_at"]
    if "recording_consent_note" in changes:
        student.recording_consent_note = body.recording_consent_note or None
    if {"birth_date", "consent_at", "consent_by"} & changes.keys():  # 안 보낸 쪽은 지금 값으로 채워 둘을 함께 본다
        consent_at = changes.get("consent_at", student.consent_at)
        consent_by = changes.get("consent_by", student.consent_by)
        check_consent(consent_at, consent_by, student.birth_date)
        student.consent_at, student.consent_by = consent_at, consent_by


# ── CSV 읽기 ────────────────────────────────────────────────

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
    """'2' · '02' · '2학년' · '2026학년도' → 숫자. 그 밖('2-3' · '1.0')은 값을 보여 주며 거절 — 조용히 다른 자리에 넣지 않게."""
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
    """한 줄의 지난해 자리 (F25-n): 이전 반과 이전 번호를 둘 다 적은 줄만. 둘 다 비었으면 없는 것(신입생, 전입생)이고, 하나만 적었으면 거절한다.
    이전 학년을 비우면 한 학년 아래로 읽는다(진급). 1학년 줄은 한 학년 아래가 없으므로 이전 학년을 함께 적어야 한다(유급)."""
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
    """앞 5줄 안에서 필수 칸 이름이 다 있는 줄을 머리글로 삼는다. 없으면 첫 줄 기준으로 무엇이 빠졌는지 말한다."""
    first_missing: list[str] | None = None
    for _ in range(HEADER_SCAN):
        header = next(reader, None)
        if header is None:
            break
        columns: dict[str, int] = {}
        for index, cell in enumerate(header):
            key = HEADERS.get("".join(cell.split()))  # 빈칸을 빼고 견준다: '이전 반'과 '이전반'
            if key is not None:
                columns.setdefault(key, index)
        missing = [KOREAN[key] for key in REQUIRED if key not in columns]
        if not missing:
            if ("prev_class_no" in columns) != ("prev_number" in columns) or ("prev_grade" in columns and "prev_class_no" not in columns):
                raise CsvError(["이전 반과 이전 번호 칸은 함께 있어야 합니다(이전 학년 칸은 없어도 됩니다)."])
            return columns
        if first_missing is None and any(cell.strip() for cell in header):
            first_missing = missing
    if first_missing is None:
        raise CsvError(["빈 파일입니다."])
    raise CsvError([f"첫 줄(머리글)에 {', '.join(first_missing)} 칸이 없습니다. 필요한 칸은 학년, 반, 번호, 이름이고 학년도는 선택입니다."])


def parse_students_csv(data: bytes, default_year: int, filename: str = "") -> list[CsvRow]:
    """CSV 전체를 읽고 검사한다. 한 줄이라도 틀리면 CsvError(줄 번호 · 이유) — 그때는 아무것도 저장하지 않는다."""
    if len(data) > MAX_BYTES:
        raise CsvError(["파일이 너무 큽니다 (1MB까지)."])
    if data[:2] == b"PK" or filename.lower().endswith((".xlsx", ".xls")):  # 엑셀 파일은 zip(PK)으로 시작한다
        raise CsvError([EXCEL_HINT])
    reader = csv.reader(io.StringIO(decode_csv(data), newline=""))
    parsed: list[CsvRow] = []
    problems: list[str] = []
    seen: dict[tuple, int] = {}  # 자리 → 먼저 나온 줄 — 파일 안에서 겹치는 자리
    seen_previous: dict[tuple, int] = {}  # 지난해 자리 → 먼저 나온 줄 (F25-n): 한 학생을 두 줄이 가리키지 않게
    try:
        columns = find_header(reader)
        for cells in reader:
            line = reader.line_num
            if not any(cell.strip() for cell in cells):
                continue  # 빈 줄은 넘어간다
            if len(parsed) >= MAX_ROWS:
                raise CsvError([f"한 번에 {MAX_ROWS}명까지 업로드할 수 있습니다."])

            def cell(key: str) -> str:
                index = columns.get(key)
                return cells[index].strip() if index is not None and index < len(cells) else ""

            try:
                name = cell("name")
                if not name:
                    raise ValueError("이름이 비어 있습니다.")
                if len(name) > NAME_MAX:
                    raise ValueError(f"이름이 너무 깁니다 ({NAME_MAX}자까지).")
                if any(ch < " " for ch in name):
                    raise ValueError("이름에 줄바꿈 같은 글자가 섞여 있습니다.")
                grade, class_no, number = int_field(cell("grade"), "grade"), int_field(cell("class_no"), "class_no"), int_field(cell("number"), "number")
                school_year = int_field(cell("school_year"), "school_year") if cell("school_year") else default_year  # 비우면 화면에서 고른 학년도 (결정 61)
                previous = previous_seat(cell("prev_grade"), cell("prev_class_no"), cell("prev_number"), grade)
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
                    problems.append(f"{line}줄: {seen_previous[old]}줄과 이전 자리가 같습니다 ({seat_code(*previous)}).")
                else:
                    seen_previous[old] = line
            parsed.append(CsvRow(line, name, school_year, grade, class_no, number, previous))
    except csv.Error:
        raise CsvError([f"{reader.line_num}줄 근처의 파일 모양을 읽을 수 없습니다. 엑셀에서 CSV로 다시 저장해 주세요."]) from None
    if problems:
        raise CsvError(problems)
    if not parsed:
        raise CsvError(["학생 줄이 없습니다 (머리글 아래에 학생을 적어 주세요)."])
    return parsed


def read_links(raw: str | None) -> dict[int, int | None]:
    """올릴 때 양식 칸으로 오는 '고른 것' (F25-n): JSON {"줄 번호": 지난해 학생의 번호 또는 null(새 학생)}. 읽을 수 없으면 ValueError."""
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


# ── 명단 올리기: 줄마다 할 일을 정하고(plan_import), 올릴 때만 적는다(import_students) ──

RECORD_TABLES = (Case, SessionNote, AssessmentRun, ClassSessionStudent, RiskAlert, ExternalResult, DrawingRecord, ScheduleItem)  # 학생에게 붙는 기록들


def has_records(db: Session, student_id: int) -> bool:
    """그 학생에게 붙은 기록이 하나라도 있는가: 케이스, 상담일지, 검사 실시, 학급 실시의 명단, 위기 알림, 외부 검사 결과, 그림검사 기록, 일정."""
    return any(db.query(table.student_id).filter(table.student_id == student_id).first() is not None for table in RECORD_TABLES)


@dataclass
class ImportPlan:
    """명단 한 번에서 줄마다 할 일 (F25-n). 세어 보기(dry_run)와 실제 올리기가 같은 계획을 쓴다."""
    everyone: list[Student]                               # 계획을 세울 때 읽은 학생 전부
    add: list[CsvRow]                                     # 새 줄로 넣을 줄
    link: list[tuple[CsvRow, Student, Student | None]]    # (줄, 지난해의 그 학생, 새 자리에 먼저 와 있던 빈 명단 줄: 없애고 잇는다. 없으면 None)
    pending: list[tuple[CsvRow, list[Student]]]           # (이전 자리로 잇지 못한 줄, 이름이 같은 지난해 학생들): 같은 학생인지 상담사가 고른다
    skipped: int                                          # 이미 있는 줄
    conflicts: list[dict]                                 # 넣지 않고 알리는 줄 (schemas/student.CsvConflict)


def plan_import(db: Session, rows: list[CsvRow], counselor_id: int) -> ImportPlan:
    """줄마다 할 일을 정한다. 아무것도 적지 않는다.

    이전 자리가 없는 줄(전과 같다): 새 자리가 비었으면 넣고, 같은 이름이 앉아 있으면 건너뛰고, 다른 이름이 앉아 있으면 알린다.
    이전 자리가 있는 줄 (F25-n, 결정 154): 지난해 그 자리의 학생이 같은 이름이면 그 학생을 새 자리로 옮긴다(잇기). 학생은 같은 학생으로 남고 기록이 이어진다.
      이름이 다르면 넣지 않고 알린다. 이미 그 자리로 이어진 학생이면 건너뛴다(명단을 다시 올려도 안전하다).
      새 자리에 같은 이름의 빈 명단 줄(담당도 기록도 없는 줄)이 먼저 와 있으면 그 줄을 없애고 잇는다: 이전 자리 없이 먼저 올린 명단을 바로잡는 길이다.
    이전 자리로 잇지 못한 줄에 이름이 같은 지난해 학생이 있으면 넣지 않고 후보와 함께 돌려준다(pending): 동명이인일 수 있어 상담사가 고른다.
      후보는 한 학년 아래의 학생이고(진급), 그런 학생이 없을 때만 같은 학년의 학생이다(유급).
    잇는 학생과 후보는 내 학생과 담당 없는 학생뿐이다. 다른 계정의 학생은 옮기지도 알리지도 않는다(결정 150)."""
    everyone = db.query(Student).all()
    at = {(s.school_year, s.grade, s.class_no, s.number): s for s in everyone}
    by_id = {s.id: s for s in everyone}
    years = {row.school_year for row in rows}

    def visible(student: Student) -> bool:
        return student.counselor_id in (None, counselor_id)

    # 이미 새 학년도로 이어진 학생의 지난해 자리: 학적 이력에서 (지난 학년도, 자리) → 지금은 바로 다음 학년도에 있는 학생
    moved_from: dict[tuple, Student] = {}
    for line in db.query(StudentEnrollment).filter(StudentEnrollment.school_year.in_({year - 1 for year in years})):
        student = by_id.get(line.student_id)
        if student is not None and student.school_year == line.school_year + 1 and visible(student):
            moved_from[(line.school_year, line.grade, line.class_no, line.number)] = student
    # 이름으로 찾는 지난해 학생: (학년도, 빈칸을 뺀 이름) → 아직 그 학년도에 있는 내 학생과 담당 없는 학생
    named: dict[tuple, list[Student]] = {}
    for student in everyone:
        if student.school_year + 1 in years and visible(student):
            named.setdefault((student.school_year, "".join(student.name.split())), []).append(student)

    plan = ImportPlan(everyone, [], [], [], 0, [])
    taken: set[int] = set()  # 이 파일의 어느 줄과 이어진 지난해 학생

    def conflict(row: CsvRow, kind: str, existing_name: str | None = None, previous_code: str | None = None) -> None:
        plan.conflicts.append({"line": row.line, "display_code": seat_code(row.grade, row.class_no, row.number), "name": row.name,
                               "existing_name": existing_name, "kind": kind, "previous_code": previous_code})

    def seat_taken(row: CsvRow, occupant: Student) -> None:  # 다른 계정의 학생이 앉은 자리면 누구인지 알리지 않는다 (결정 150)
        conflict(row, "seat", occupant.name if visible(occupant) else None)

    unlinked: list[CsvRow] = []  # 이전 자리가 없거나, 지난해 그 자리에 아는 학생이 없는 줄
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
        if before.school_year == row.school_year:  # 이미 이어진 학생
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

    free: list[CsvRow] = []  # 새 자리가 비어 있는 줄: 이름이 같은 지난해 학생이 있는지 본다
    for row in unlinked:
        occupant = at.get((row.school_year, row.grade, row.class_no, row.number))
        if occupant is None:
            free.append(row)
        elif occupant.name == row.name:
            plan.skipped += 1  # 이미 있는 학생 — 명단을 다시 올려도 안전하다
        else:
            seat_taken(row, occupant)

    def namesakes(row: CsvRow, grade: int) -> list[Student]:  # 지난해 그 학년의 같은 이름. 이 파일의 다른 줄과 이미 이어진 학생과 졸업한 학생은 뺀다
        found = [s for s in named.get((row.school_year - 1, "".join(row.name.split())), []) if s.id not in taken and s.grade == grade and s.status != "graduated"]
        return sorted(found, key=lambda s: (s.class_no, s.number))

    promoted = {row.line: namesakes(row, row.grade - 1) for row in free}  # 한 학년 아래의 같은 이름 (진급)
    going_up = {s.id for found in promoted.values() for s in found}
    for row in free:
        # 진급 후보가 없을 때만 같은 학년에서 찾는다(유급). 다른 줄의 진급 후보가 된 학생은 내지 않는다: 올라간 학생과 이름이 같은 신입생에게 그 학생을 묻지 않게
        candidates = promoted[row.line] or [s for s in namesakes(row, row.grade) if s.id not in going_up]
        if candidates:
            plan.pending.append((row, candidates))
        else:
            plan.add.append(row)
    return plan


def leavers_of(db: Session, plan: ImportPlan, rows: list[CsvRow], counselor_id: int) -> tuple[int | None, list[Student]]:
    """새 명단에 없는 지난해의 가장 높은 학년 학생들 (F25-n): 한꺼번에 졸업으로 바꿀 수 있는 학생. (그 학년, 학생들)을 돌려준다.
    한 학년도의 명단일 때만 찾는다. 가장 높은 학년은 지난 학년도의 학적 이력 전체에서 찾고(이미 진급했거나 졸업한 학생의 줄도 센다),
    명단에 그보다 높은 학년의 줄이 있으면 졸업 학년이 아니므로 아무도 돌려주지 않는다(학교급은 앱이 모른다).
    아직 재학으로 남은 내 학생과 담당 없는 학생 가운데 이 명단의 어느 줄과도 이어지지 않는 학생만."""
    years = {row.school_year for row in rows}
    if len(years) != 1:
        return None, []
    last = years.pop() - 1
    top = db.query(func.max(StudentEnrollment.grade)).filter(StudentEnrollment.school_year == last).scalar()
    if top is None or any(row.grade > top for row in rows):
        return None, []
    linked = {before.id for _, before, _ in plan.link}
    return top, [s for s in plan.everyone if s.school_year == last and s.grade == top and s.counselor_id in (None, counselor_id)
                 and s.status == "enrolled" and s.id not in linked]


def import_students(db: Session, rows: list[CsvRow], counselor_id: int, dry_run: bool = False,
                    links: dict[int, int | None] | None = None, graduate: bool = False, graduated_on: date | None = None) -> dict:
    """명단을 올린다 (schemas/student.CsvResult). 줄마다 할 일은 plan_import가 정한다.
    새 자리는 담당 없이 넣고(결정 17), 같은 자리 + 같은 이름은 건너뛰고, 같은 자리 + 다른 이름은 쓰지 않고 알려 준다. 일괄 등록은 자리와 이름뿐이다(결정 61).
    dry_run이면 세어 보기만: 화면이 올리기 전에 수와 확인할 줄을 보여 준다(되돌리기가 없으니 미리 본다).
    links는 확인할 줄마다 상담사가 고른 것이다: 줄 번호 → 지난해 학생의 번호(같은 학생) 또는 None(새 학생). 확인할 줄을 빠뜨렸으면 아무것도 넣지 않고 거절한다(CsvError).
    graduate면 새 명단에 없는 지난해 맨 위 학년의 학생을 졸업으로 적는다(graduated_on은 졸업일, 비워도 된다). commit은 부른 쪽이(기록과 함께).
    school_years는 줄들이 실제로 들어가는 학년도다. 화면에서 고른 학년도가 아니다: 학년도 칸에 다른 해를 적은 명단이면 그 해를 알려야 미리 보기가 맞다."""
    plan = plan_import(db, rows, counselor_id)
    result = {"school_years": sorted({row.school_year for row in rows}), "added": len(plan.add), "linked": len(plan.link), "skipped": plan.skipped, "conflicts": plan.conflicts,
              "to_confirm": [], "graduating": None, "graduated": 0}
    if dry_run:
        top, leavers = leavers_of(db, plan, rows, counselor_id)
        leaving = {s.id for s in leavers}  # 후보로 나온 학생이 졸업으로 바뀔 학생이기도 하면 알린다: 같은 학생으로 고르면 졸업하는 수가 그만큼 준다
        result["to_confirm"] = [{"line": row.line, "name": row.name, "display_code": seat_code(row.grade, row.class_no, row.number),
                                 "candidates": [{"id": s.id, "name": s.name, "display_code": s.display_code, "status": s.status, "leaving": s.id in leaving}
                                                for s in candidates]}
                                for row, candidates in plan.pending]
        if leavers:
            result["graduating"] = {"school_year": leavers[0].school_year, "grade": top, "count": len(leavers)}
        return result

    # 확인할 줄: 고른 것을 계획에 넣는다. 맞지 않으면 아무것도 적기 전에 거절한다
    links = links or {}
    waiting = {row.line for row, _ in plan.pending}
    missing = sorted(waiting - set(links))
    if missing:
        raise CsvError([f"{line}줄: 지난해 학생과 같은 학생인지 골라 주세요." for line in missing])
    if set(links) - waiting:
        raise CsvError(["미리 보기와 달라진 줄이 있습니다. 미리 보기를 다시 해 주세요."])
    chosen: dict[int, int] = {}  # 고른 지난해 학생 → 줄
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
        db.add(Student(name=row.name, school_year=row.school_year, grade=row.grade, class_no=row.class_no, number=row.number, counselor_id=None))
    emptied = [occupant for _, _, occupant in plan.link if occupant is not None]
    if emptied:  # 새 자리에 먼저 와 있던 빈 명단 줄을 없앤다. 지우기는 고치기보다 늦게 DB로 가므로 먼저 보낸다(자리 유니크)
        db.execute(delete(StudentEnrollment).where(StudentEnrollment.student_id.in_([s.id for s in emptied])))
        for occupant in emptied:
            db.delete(occupant)
        db.flush()
    for row, student, _ in plan.link:  # 잇기: 같은 학생의 자리를 새 학년도로. 지난해의 학적 줄은 남고 새 줄이 생긴다(models의 학생 이벤트)
        student.school_year, student.grade, student.class_no, student.number = row.school_year, row.grade, row.class_no, row.number
    if graduate:
        _, leavers = leavers_of(db, plan, rows, counselor_id)  # 고른 것까지 이은 뒤에 센다: 같은 학생으로 고른 학생은 졸업하지 않는다
        for student in leavers:
            set_enrollment_status(db, student, {"status": "graduated", "ended_on": graduated_on})
        result["graduated"] = len(leavers)
    result.update(added=len(plan.add), linked=len(plan.link))
    return result
