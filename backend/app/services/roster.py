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
import re
from dataclasses import dataclass
from datetime import date
from types import SimpleNamespace
from typing import TYPE_CHECKING

from sqlalchemy.orm import Session

from ..core.clock import age_on, current_school_year, now_kst
from ..models import Student
from .student_rows import student_brief

if TYPE_CHECKING:  # 스키마는 이 모듈의 검사 함수를 가져다 쓰므로 실행 때 서로 불러오면 돈다 — 타입만
    from ..schemas.student import IntakeFields

HEADERS = {"학년도": "school_year", "학년": "grade", "반": "class_no", "번호": "number", "이름": "name", "성명": "name"}  # 다섯 칸뿐 (결정 61)
KOREAN = {"school_year": "학년도", "grade": "학년", "class_no": "반", "number": "번호", "name": "이름"}
REQUIRED = ("grade", "class_no", "number", "name")
RANGES = {"grade": (1, 6), "class_no": (1, 50), "number": (1, 99), "school_year": (2000, 2100)}  # 스키마(StudentCreate)와 같은 범위
NAME_MAX = 30
MAX_ROWS = 3000  # 한 학교 전교생보다 넉넉하게
MAX_BYTES = 1_000_000
HEADER_SCAN = 5  # 머리글은 앞 5줄 안에서 찾는다 — 제목 줄이 위에 있어도 되게
EARLIEST_BIRTH = date(1990, 1, 1)
NUMBER = re.compile(r"\s*(\d+)\s*(학년도|학년|반|번)?\s*")  # '2' · '02' · '2학년' · '2026학년도'
PHONE = re.compile(r"\+?[\d\-\s().]{7,30}")  # '010-1234-5678' · '02-123-4567' · '01012345678' — 숫자 · 하이픈 · 괄호 · 공백만, 7~30자 (F9-a2-②)
EXCEL_HINT = "엑셀 파일(.xlsx)은 엑셀에서 'CSV UTF-8'로 다시 저장한 뒤 올려 주세요."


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
            "recording_consent_at": student.recording_consent_at, "recording_consent_note": student.recording_consent_note}  # 연락처 묶음 (F9-a2-②) — 비어 있으면 빈 목록


def roster_item(student: Student, counselor_id: int) -> dict:
    """전교생 찾기의 한 줄 (schemas/student.RosterItem) — 누구인지 · 자리 · 담당만. student_brief를 쓰지 않는다: 관심군 · 위험 · 동의까지 따라 나간다 (F4-1)."""
    return {"id": student.id, "display_code": student.display_code, "name": student.name, "grade": student.grade, "class_no": student.class_no,
            "counselor_name": student.counselor.name if student.counselor else None, "is_mine": student.counselor_id == counselor_id}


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


def find_header(reader) -> dict[str, int]:
    """앞 5줄 안에서 필수 칸 이름이 다 있는 줄을 머리글로 삼는다. 없으면 첫 줄 기준으로 무엇이 빠졌는지 말한다."""
    first_missing: list[str] | None = None
    for _ in range(HEADER_SCAN):
        header = next(reader, None)
        if header is None:
            break
        columns: dict[str, int] = {}
        for index, cell in enumerate(header):
            key = HEADERS.get(cell.strip())
            if key is not None:
                columns.setdefault(key, index)
        missing = [KOREAN[key] for key in REQUIRED if key not in columns]
        if not missing:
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
    try:
        columns = find_header(reader)
        for cells in reader:
            line = reader.line_num
            if not any(cell.strip() for cell in cells):
                continue  # 빈 줄은 넘어간다
            if len(parsed) >= MAX_ROWS:
                raise CsvError([f"한 번에 {MAX_ROWS}명까지 올릴 수 있습니다."])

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
            except ValueError as error:
                problems.append(f"{line}줄: {error}")
                continue
            seat = (school_year, grade, class_no, number)
            if seat in seen:
                problems.append(f"{line}줄: {seen[seat]}줄과 같은 자리입니다 ({seat_code(grade, class_no, number)}).")
            else:
                seen[seat] = line
            parsed.append(CsvRow(line, name, school_year, grade, class_no, number))
    except csv.Error:
        raise CsvError([f"{reader.line_num}줄 근처의 파일 모양을 읽을 수 없습니다. 엑셀에서 CSV로 다시 저장해 주세요."]) from None
    if problems:
        raise CsvError(problems)
    if not parsed:
        raise CsvError(["학생 줄이 없습니다 (머리글 아래에 학생을 적어 주세요)."])
    return parsed


def import_students(db: Session, rows: list[CsvRow], default_year: int, dry_run: bool = False) -> dict:
    """새 자리는 담당 없이 넣고(결정 17), 같은 자리 + 같은 이름은 건너뛰고, 같은 자리 + 다른 이름은 쓰지 않고 알려 준다.
    같은 자리 + 같은 이름이면 파일의 다른 칸으로 무엇도 고치지 않는다 — 일괄 등록은 자리와 이름뿐(결정 61), 나머지는 학생 정보 창에서.
    dry_run이면 세어 보기만 — 화면이 "N명 추가 · M명 건너뜀 · K건 겹침 — 올릴까요?"를 먼저 보여 줄 수 있게. commit은 부른 쪽이(기록과 함께)."""
    existing = {(s.school_year, s.grade, s.class_no, s.number): s for s in db.query(Student).all()}
    added = skipped = 0
    conflicts = []
    for row in rows:
        key = (row.school_year, row.grade, row.class_no, row.number)
        found = existing.get(key)
        if found is None:
            if dry_run:
                existing[key] = SimpleNamespace(name=row.name)
            else:
                student = Student(name=row.name, school_year=row.school_year, grade=row.grade, class_no=row.class_no, number=row.number, counselor_id=None)
                db.add(student)
                existing[key] = student
            added += 1
        elif found.name == row.name:
            skipped += 1  # 이미 있는 학생 — 명단을 다시 올려도 안전하다
        else:
            conflicts.append({"line": row.line, "display_code": seat_code(row.grade, row.class_no, row.number),
                              "name": row.name, "existing_name": found.name})
    return {"school_year": default_year, "added": added, "skipped": skipped, "conflicts": conflicts}
