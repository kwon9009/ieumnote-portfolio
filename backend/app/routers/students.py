"""학생 주소: 내 담당 목록(위험도순) · 전교생 명단 · 등록(한 명 · CSV) · 고치기 (4-9-b).

담당 규칙(결정 93, F18-g): 한 명 등록은 등록한 상담사의 담당 — 학생 목록은 '내가 등록했거나 일을 시작한 학생'만 보인다(담당 없는 학생은 목록에 없다).
명단(CSV)으로만 올린 학생은 담당 없음이고 학급 실시 · 등록 때 이름 확인에 쓰인다. 그 학생에게 접수 · 검사 시작 · 일정 추가를 하면 그 상담사의 학생이 된다(결정 17, deps.claim_student).
"""
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, UploadFile, status
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, load_only, selectinload

from ..core.clock import current_school_year, now_kst
from ..database import get_db
from ..deps import claim_student, get_current_counselor, get_my_student, mine_or_unassigned
from ..models import AuditLog, Counselor, Student
from ..schemas.student import CsvResult, RosterItem, StudentCreate, StudentDetail, StudentListItem, StudentUpdate
from ..services.roster import CsvError, MAX_BYTES, apply_student_fields, find_seat, import_students, parse_students_csv, roster_item, roster_matches, same_name, student_detail
from ..services.student_rows import NO_CASE, RISK_ORDER, build_student_rows  # noqa: F401 — RISK_ORDER · NO_CASE는 예전부터 여기서 가져다 쓴다

router = APIRouter()

SEAT_TAKEN = "이미 있는 자리입니다"  # 자리가 겹칠 때의 글. 내게 보이는 학생이면 뒤에 이름과 자리를 붙이고, 다른 계정의 학생이면 이 글만 (F25-j)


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
    """전교생 명단 (4-9-b): 한 학년도(비우면 올해)의 내 학생과 담당 없는 학생(명단으로만 올린 학생). 학급 실시의 반 명단, 등록 화면이 자리로 이름을 확인하는 자리 (F18-g).
    다른 계정의 학생은 싣지 않는다 (F25-j, 결정 150: 상담사 한 명에 계정 하나, 다른 계정의 학생은 어디에도 알리지 않는다).
    q는 이름의 일부('강') 또는 자리('2' = 2학년 전체, '2-1' = 2학년 1반, '2-1-7'). 점수가 없으니 열람 기록은 남기지 않는다."""
    wanted = q.strip()
    students = (
        db.query(Student)
        .filter(Student.school_year == (year or current_school_year()))
        .filter(mine_or_unassigned(counselor))
        .options(load_only(Student.name, Student.school_year, Student.grade, Student.class_no, Student.number, Student.counselor_id),  # 명단에 싣는 평문 칸만 — 전교생의 관심군 · 자살위험(암호)을 풀지 않는다(F5-1b)
                 selectinload(Student.counselor))
        .order_by(Student.grade, Student.class_no, Student.number)
        .all()
    )
    return [roster_item(student, counselor.id) for student in students if not wanted or roster_matches(student, wanted)]


@router.post("/students", status_code=status.HTTP_201_CREATED, response_model=StudentDetail)
def create_student(
    body: StudentCreate,
    counselor: Annotated[Counselor, Depends(get_current_counselor)],
    db: Annotated[Session, Depends(get_db)],
):
    """학생 한 명 등록 (F18-g, 결정 93): 등록한 학생은 등록한 상담사의 담당이라 바로 학생 목록에 보인다. 학생 정보 창과 같은 칸(성별 · 정서행동특성검사 · 동의 · 연락처 · 메모)을 함께 받는다.
    같은 학년도의 같은 자리에 명단(CSV)으로만 올라온 같은 이름의 학생이 있으면 새 줄을 만들지 않고 그 학생을 내 담당으로 삼아 칸을 채운다 — 명단의 학생을 등록하는 길.
    그 자리의 이름이 다르면 409(누구인지 알려 준다). 이미 내 학생이어도 409. 그 자리가 다른 계정의 학생이면 '이미 있는 자리'라고만 답한다(누구인지, 누구의 학생인지 알리지 않는다. F25-j, 결정 150).
    화면은 등록 뒤 바로 그 학생 화면으로 이어 준다."""
    school_year = body.school_year or current_school_year()
    changes = body.model_dump(exclude_unset=True)  # 보낸 칸만 — 명단의 학생을 등록할 때 안 보낸 칸은 그대로 둔다
    taken = find_seat(db, school_year, body.grade, body.class_no, body.number)
    if taken is not None:
        if taken.counselor_id not in (None, counselor.id):   # 다른 계정의 학생: 자리가 차 있다는 것만
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=f"{SEAT_TAKEN}.")
        if not same_name(taken.name, body.name):
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=f"{SEAT_TAKEN}: {taken.name} {taken.display_code}")
        if taken.counselor_id == counselor.id:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=f"이미 등록한 학생입니다: {taken.name} {taken.display_code}")
        student = taken
        claim_student(db, student, counselor)  # 명단의 학생을 내 담당으로 (기록 claim_student). 같은 순간 다른 계정이 먼저 맡았으면 404
        student.name = body.name  # 공백만 다른 이름은 적은 대로
        if "birth_date" in changes:
            student.birth_date = changes["birth_date"]
        action = "update_student"
    else:
        student = Student(name=body.name, school_year=school_year, grade=body.grade, class_no=body.class_no, number=body.number,
                          birth_date=body.birth_date, counselor_id=counselor.id)
        db.add(student)
        try:
            db.flush()
        except IntegrityError:  # 같은 순간 둘이 같은 자리를 넣었다 — DB 유니크가 둘째를 막는다
            db.rollback()
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=f"{SEAT_TAKEN}.")
        action = "create_student"
    try:
        apply_student_fields(student, body, changes)  # 학생 정보 창과 같은 칸 (상담 동의 규칙이 틀리면 ValueError)
    except ValueError as err:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(err))
    db.add(AuditLog(counselor_id=counselor.id, action=action, target_type="student", target_id=student.id))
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
    """이름 · 자리 · 생년월일 · 관심군 · 상담 동의 · 연락처 묶음(F9-a2-②) 고치기 — 보낸 칸만(공통 칸은 등록과 같은 services/roster.apply_student_fields).
    자리를 옮길 때 그 자리에 다른 학생이 있으면 409. 고치는 것만으로 담당이 되지는 않는다."""
    changes = body.model_dump(exclude_unset=True)
    # 자리 검사를 먼저 — 학생 행을 고친 뒤 조회하면 세션 설정에 따라 그 변경이 먼저 flush돼 DB 유니크 오류가 날 수 있다
    seat = {key: changes[key] if changes.get(key) is not None else getattr(student, key) for key in ("school_year", "grade", "class_no", "number")}
    taken = find_seat(db, seat["school_year"], seat["grade"], seat["class_no"], seat["number"], exclude_id=student.id)
    if taken is not None:   # 다른 계정의 학생이 있는 자리면 누구인지 알리지 않는다 (F25-j)
        hidden = taken.counselor_id not in (None, counselor.id)
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=f"{SEAT_TAKEN}." if hidden else f"{SEAT_TAKEN}: {taken.name} {taken.display_code}")
    for key in ("name", "school_year", "grade", "class_no", "number"):
        if changes.get(key) is not None:
            setattr(student, key, changes[key])
    if "birth_date" in changes:
        student.birth_date = changes["birth_date"]  # null이면 비우기
    try:
        apply_student_fields(student, body, changes)  # 관심군 · 연락처 묶음 · 성별 · 메모 · 녹음 동의 · 상담 동의(P5-6)
    except ValueError as err:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(err))
    db.add(AuditLog(counselor_id=counselor.id, action="update_student", target_type="student", target_id=student.id))
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=f"{SEAT_TAKEN}.")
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
    UTF-8 · CP949 둘 다. 명단은 자리와 이름뿐 — 올린 학생은 담당 없음(학생 목록엔 안 보인다, 결정 93)이고 학급 실시의 반 명단과 등록 화면의 이름 확인에 쓰인다.
    틀린 줄이 하나라도 있으면 아무것도 넣지 않고 줄 번호와 이유를 돌려준다(422). 등록하거나 첫 행동을 하면 담당이 된다 (결정 17 · 93).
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
    except IntegrityError:  # 같은 순간 같은 자리가 먼저 들어갔다 — DB 유니크가 막았고 아무것도 들어가지 않았다
        db.rollback()
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="같은 자리가 방금 등록되었습니다. 명단을 다시 올려 주세요.")
    return result


@router.get("/students/{student_id}", response_model=StudentDetail)
def read_student(
    student: Annotated[Student, Depends(get_my_student)],  # 내 학생 또는 담당 없는 학생 — 남의 학생은 404
    counselor: Annotated[Counselor, Depends(get_current_counselor)],
    db: Annotated[Session, Depends(get_db)],
):
    """학생 한 명의 기본 정보 (4-9-d) — '학생 정보' 칸이 이름 · 자리 · 생년월일 · 관심군 · 연락처 묶음(F9-a2-②)을 채우려고. 생년월일 · 관심군 · 연락처가 있으니 접속기록을 남긴다(view_student, P5-4).
    주소 순서: /students/roster 가 먼저 등록돼 있어 'roster'가 학생 번호로 읽히지 않는다."""
    db.add(AuditLog(counselor_id=counselor.id, action="view_student", target_type="student", target_id=student.id))
    db.commit()
    return student_detail(student, counselor.id)
