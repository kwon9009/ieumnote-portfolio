"""학생 주소: 내 담당 목록(위험도순) · 전교생 찾기 · 등록(한 명 · CSV) · 고치기 (4-9-b).

담당 규칙(결정 17, 하나뿐): 등록(한 명이든 CSV든)은 담당 없음 — 접수 · 검사 시작 · 일정 추가를 하는 순간 그 상담사의 학생이 된다(deps.claim_student).
홈 표와 학생 목록은 '내가 일을 시작한 학생'만. 등록만 하고 둔 학생은 전교생 찾기에서 찾는다.
"""
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, UploadFile, status
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, load_only, selectinload

from ..core.clock import current_school_year, now_kst
from ..database import get_db
from ..deps import get_current_counselor, get_my_student
from ..models import AuditLog, Counselor, Student
from ..schemas.student import CsvResult, RosterItem, StudentCreate, StudentDetail, StudentListItem, StudentUpdate, UnassignedCounts, UnassignedItem
from ..services.roster import CsvError, MAX_BYTES, check_consent, count_free, find_seat, free_students, import_students, parse_students_csv, roster_item, roster_matches, student_detail, unassigned_order
from ..services.student_rows import NO_CASE, RISK_ORDER, build_student_rows  # noqa: F401 — RISK_ORDER · NO_CASE는 예전부터 여기서 가져다 쓴다

router = APIRouter()


@router.get("/students", response_model=list[StudentListItem])
def list_students(
    counselor: Annotated[Counselor, Depends(get_current_counselor)],
    db: Annotated[Session, Depends(get_db)],
):
    """내 담당 학생 목록 — 홈의 담당 학생 표와 같은 줄(services/student_rows), 위험도순.

    담당 학생 전원의 점수가 한 화면에 나오므로 열람 기록 한 줄(list_students) — 홈(view_dashboard)과 같은 원칙 (4-4).
    검사 시작 화면도 학생 고르기에 이 주소를 쓰므로 그 화면을 열 때도 한 줄 남는다 — 점수는 안 그리지만 응답엔 실려 간다('열람 = 서버가 내준 횟수').
    점수 없는 가벼운 목록 주소는 P5 점검 목록과 같이 미룸.
    """
    # 응답 모양은 커밋 전에 — 커밋하면 줄의 케이스가 만료돼 줄마다 다시 읽는다 (F4-1 측정: 481명에 질의 196번 → 8번, 홈과 같은 까닭)
    rows = [StudentListItem.model_validate(row, from_attributes=True) for row in build_student_rows(db, counselor, now_kst()).rows]
    db.add(AuditLog(counselor_id=counselor.id, action="list_students", target_type="counselor", target_id=counselor.id))
    db.commit()
    return rows


@router.get("/students/roster", response_model=list[RosterItem])
def roster(
    counselor: Annotated[Counselor, Depends(get_current_counselor)],
    db: Annotated[Session, Depends(get_db)],
    q: str = "",
    year: int | None = None,
):
    """전교생 찾기 (4-9-b): 한 학년도(비우면 올해)의 학생 전부, 담당과 무관 — 접수 · 검사 · 일정을 잡으려고 학생을 찾는 자리.
    q는 이름의 일부('강') 또는 자리('2' = 2학년 전체, '2-1' = 2학년 1반, '2-1-7'). 점수가 없으니 열람 기록은 남기지 않는다(명단은 교내에서 비밀이 아니다)."""
    wanted = q.strip()
    students = (
        db.query(Student)
        .filter(Student.school_year == (year or current_school_year()))
        .options(load_only(Student.name, Student.school_year, Student.grade, Student.class_no, Student.number, Student.counselor_id),  # 명단에 싣는 평문 칸만 — 전교생의 관심군 · 자살위험(암호)을 풀지 않는다(F5-1b)
                 selectinload(Student.counselor))
        .order_by(Student.grade, Student.class_no, Student.number)
        .all()
    )
    return [roster_item(student, counselor.id) for student in students if not wanted or roster_matches(student, wanted)]


@router.get("/students/unassigned/counts", response_model=UnassignedCounts)
def unassigned_counts(
    counselor: Annotated[Counselor, Depends(get_current_counselor)],  # 로그인한 상담사만 — 수는 누가 묻든 같다
    db: Annotated[Session, Depends(get_db)],
):
    """담당 없는 학생 수 (F4-2-b): 학생 목록의 '담당 없음' 칩 — 전원 · 관심군 · 우선관리군(자살위험 포함) · 자살위험.
    누구인지 없이 수만이라 열람 기록을 남기지 않는다. 관심군이 실린 목록은 '담당 없음'을 열 때만 받는다(아래, 그때 기록 한 줄).
    홈의 '담당 없는 자살위험 · 우선관리군' 수(F4-3)도 같은 계산(services/roster.count_free)."""
    return UnassignedCounts(**count_free(free_students(db)))


@router.get("/students/unassigned", response_model=list[UnassignedItem])
def unassigned_students(
    counselor: Annotated[Counselor, Depends(get_current_counselor)],
    db: Annotated[Session, Depends(get_db)],
):
    """담당 없는 학생 (F4-2-b): 올해 명단에서 아직 아무도 맡지 않은 학생 — 학생 목록의 '담당 없음' 보기가 열릴 때만 부른다.
    관심군 · 자살위험을 싣고 그 학생들을 앞에 둔다(services/roster.unassigned_order). 담당 없는 학생은 어느 상담사나 열 수 있지만(결정 17)
    관심군은 건강 민감정보라 열람 기록 한 줄(list_unassigned = '담당 없음'을 연 것) — 그래서 기록 없는 명단(roster) · 수(위)와 따로 둔다."""
    rows = [UnassignedItem.model_validate(student, from_attributes=True) for student in sorted(free_students(db), key=unassigned_order)]  # 응답은 커밋 전에 (F4-1)
    db.add(AuditLog(counselor_id=counselor.id, action="list_unassigned", target_type="counselor", target_id=counselor.id))
    db.commit()
    return rows


@router.post("/students", status_code=status.HTTP_201_CREATED, response_model=StudentDetail)
def create_student(
    body: StudentCreate,
    counselor: Annotated[Counselor, Depends(get_current_counselor)],
    db: Annotated[Session, Depends(get_db)],
):
    """학생 한 명 등록 — 담당은 아직 없다(CSV와 같은 규칙 하나: 접수 · 검사 · 일정을 시작하는 사람이 담당). 화면은 등록 뒤 바로 그 학생 화면으로 이어 준다.
    같은 학년도의 같은 자리가 있으면 409(누구인지 알려 준다)."""
    school_year = body.school_year or current_school_year()
    taken = find_seat(db, school_year, body.grade, body.class_no, body.number)
    if taken is not None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=f"이미 있는 자리입니다: {taken.display_code} {taken.name}")
    student = Student(name=body.name, school_year=school_year, grade=body.grade, class_no=body.class_no, number=body.number,
                      birth_date=body.birth_date, counselor_id=None)
    db.add(student)
    try:
        db.flush()
    except IntegrityError:  # 같은 순간 둘이 같은 자리를 넣었다 — DB 유니크가 둘째를 막는다
        db.rollback()
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="이미 있는 자리입니다.")
    db.add(AuditLog(counselor_id=counselor.id, action="create_student", target_type="student", target_id=student.id))
    db.commit()
    db.refresh(student)
    return student_detail(student, counselor.id)


@router.patch("/students/{student_id}", response_model=StudentDetail)
def update_student(
    body: StudentUpdate,
    student: Annotated[Student, Depends(get_my_student)],  # 내 학생 또는 담당 없는 학생 — 남의 학생은 404
    counselor: Annotated[Counselor, Depends(get_current_counselor)],
    db: Annotated[Session, Depends(get_db)],
):
    """이름 · 자리 · 생년월일 · 관심군 · 상담 동의 · 연락처 묶음(F9-a2-②) 고치기 — 보낸 칸만. 자리를 옮길 때 그 자리에 다른 학생이 있으면 409. 고치는 것만으로 담당이 되지는 않는다."""
    changes = body.model_dump(exclude_unset=True)
    # 자리 검사를 먼저 — 학생 행을 고친 뒤 조회하면 세션 설정에 따라 그 변경이 먼저 flush돼 DB 유니크 오류가 날 수 있다
    seat = {key: changes[key] if changes.get(key) is not None else getattr(student, key) for key in ("school_year", "grade", "class_no", "number")}
    taken = find_seat(db, seat["school_year"], seat["grade"], seat["class_no"], seat["number"], exclude_id=student.id)
    if taken is not None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=f"이미 있는 자리입니다: {taken.display_code} {taken.name}")
    for key in ("name", "school_year", "grade", "class_no", "number"):
        if changes.get(key) is not None:
            setattr(student, key, changes[key])
    if "birth_date" in changes:
        student.birth_date = changes["birth_date"]  # null이면 비우기
    if "concern_group" in changes:
        student.concern_group = changes["concern_group"]  # null이면 해당 없음 (4-9-d)
    if changes.get("suicide_risk") is not None:
        student.suicide_risk = changes["suicide_risk"]
    if "phone" in changes:  # 연락처 묶음 (F9-a2-②, 결정 54) — 보낸 그대로, 비우면 NULL. 날짜는 글자로(암호 JSON 칸엔 JSON이 적을 수 있는 값만)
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
    if {"birth_date", "consent_at", "consent_by"} & changes.keys():  # 상담 동의 (P5-6) — 안 보낸 쪽은 지금 값으로 채워 둘을 함께 본다. 생년월일만 고쳐도 적힌 동의를 바뀐 생년월일로 다시 본다(검토)
        consent_at = changes.get("consent_at", student.consent_at)
        consent_by = changes.get("consent_by", student.consent_by)
        try:
            check_consent(consent_at, consent_by, student.birth_date)
        except ValueError as err:
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(err))
        student.consent_at, student.consent_by = consent_at, consent_by
    db.add(AuditLog(counselor_id=counselor.id, action="update_student", target_type="student", target_id=student.id))
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="이미 있는 자리입니다.")
    db.refresh(student)
    return student_detail(student, counselor.id)


@router.post("/students/csv", response_model=CsvResult)
def import_students_csv(
    file: UploadFile,
    counselor: Annotated[Counselor, Depends(get_current_counselor)],
    db: Annotated[Session, Depends(get_db)],
    dry_run: bool = False,
    school_year: Annotated[int | None, Query(ge=2000, le=2100)] = None,
):
    """CSV 일괄 등록 (4-9-b · 결정 61): 머리글 '학년 · 반 · 번호 · 이름(또는 성명)' 필수, '학년도' 선택(비우면 화면에서 고른 school_year — 안 고르면 올해), 다른 칸(생년월일 · 연락처 · 성별 …)은 무시.
    UTF-8 · CP949 둘 다. 일괄 등록은 자리와 이름뿐 — 나머지는 학생 정보 창에서 학생마다 적는다.
    틀린 줄이 하나라도 있으면 아무것도 넣지 않고 줄 번호와 이유를 돌려준다(422). 올린 학생은 담당 없음 — 첫 행동 때 담당이 된다 (결정 17).
    같은 자리 + 같은 이름은 건너뛰고(명단을 다시 올려도 안전), 같은 자리 + 다른 이름은 쓰지 않고 겹침 목록으로 돌려준다.
    dry_run=1이면 세어 보기만 하고 아무것도 넣지 않는다 — 올리기 전에 "N명 추가 · M명 건너뜀 · K건 겹침"을 보여 주려고(되돌리기가 없으니 미리 본다)."""
    school_year = school_year or current_school_year()  # 화면에서 고른 학년도 (결정 61) — 학년도 칸을 비운 줄에 적용
    try:
        rows = parse_students_csv(file.file.read(MAX_BYTES + 1), school_year, file.filename or "")
    except CsvError as error:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(error))
    result = import_students(db, rows, school_year, dry_run=dry_run)
    if dry_run:
        return result
    db.add(AuditLog(counselor_id=counselor.id, action="import_students", target_type="counselor", target_id=counselor.id))
    try:
        db.commit()
    except IntegrityError:  # 같은 순간 다른 상담사가 같은 자리를 올렸다 — DB 유니크가 막았고 아무것도 들어가지 않았다
        db.rollback()
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="같은 순간에 다른 상담사가 같은 자리를 등록했습니다. 명단을 다시 올려 주세요.")
    return result


@router.get("/students/{student_id}", response_model=StudentDetail)
def read_student(
    student: Annotated[Student, Depends(get_my_student)],  # 내 학생 또는 담당 없는 학생 — 남의 학생은 404
    counselor: Annotated[Counselor, Depends(get_current_counselor)],
    db: Annotated[Session, Depends(get_db)],
):
    """학생 한 명의 기본 정보 (4-9-d) — '학생 정보' 칸이 이름 · 자리 · 생년월일 · 관심군 · 연락처 묶음(F9-a2-②)을 채우려고. 생년월일 · 관심군 · 연락처가 있으니 접속기록을 남긴다(view_student, P5-4).
    주소 순서: /students/roster · /students/unassigned 가 먼저 등록돼 있어 'roster' · 'unassigned'가 학생 번호로 읽히지 않는다."""
    db.add(AuditLog(counselor_id=counselor.id, action="view_student", target_type="student", target_id=student.id))
    db.commit()
    return student_detail(student, counselor.id)
