"""학생 API. 담당 학생 목록, 명단, 등록, CSV 일괄 등록, 수정.

직접 등록한 학생은 등록한 상담사의 담당이 된다. 명단(CSV)으로만 올린 학생은 담당이 없고,
상담이나 검사를 처음 시작한 상담사가 담당이 된다(deps.claim_student).
"""

from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, Form, HTTPException, Query, UploadFile, status
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, load_only, selectinload

from ..core.clock import current_school_year, now_kst
from ..database import get_db
from ..deps import claim_student, get_current_counselor, get_my_student, mine_or_unassigned
from ..models import AuditLog, Counselor, Student, StudentEnrollment
from ..schemas.student import CsvResult, RosterItem, StudentCreate, StudentDetail, StudentListItem, StudentUpdate
from ..services.roster import (
    MAX_BYTES,
    CsvError,
    apply_student_fields,
    check_ended_on,
    find_seat,
    import_students,
    parse_students_csv,
    read_links,
    roster_item,
    roster_matches,
    same_name,
    seat_code,
    set_enrollment_status,
    student_detail,
)
from ..services.student_rows import build_student_rows

router = APIRouter()

SEAT_TAKEN = "이미 있는 자리입니다"  # 다른 상담사의 학생이면 이름 없이 이 문장만 보여 준다


@router.get("/students", response_model=list[StudentListItem])
def list_students(
    counselor: Annotated[Counselor, Depends(get_current_counselor)],
    db: Annotated[Session, Depends(get_db)],
):
    """담당 학생 목록(위험도순). 전출, 졸업한 학생도 status와 함께 준다. 점수가 포함되므로 열람 기록을 남긴다."""
    # 커밋하면 케이스가 만료돼 줄마다 다시 조회하므로 응답을 먼저 만든다
    rows = [
        StudentListItem.model_validate(row, from_attributes=True)
        for row in build_student_rows(db, counselor, now_kst(), history=True).rows
    ]
    db.add(AuditLog(counselor_id=counselor.id, action="list_students", target_type="counselor", target_id=counselor.id))
    db.commit()
    return rows


@router.get("/students/roster", response_model=list[RosterItem])
def roster(
    counselor: Annotated[Counselor, Depends(get_current_counselor)],
    db: Annotated[Session, Depends(get_db)],
    q: str = "",
    year: int | None = None,
    past: bool = False,
):
    """한 학년도의 명단. 내 학생과 담당이 없는 학생만 보인다.

    q는 이름의 일부 또는 자리('2', '2-1', '2-1-7'). past=true면 전출, 졸업한 학생도 함께 준다.
    """
    wanted = q.strip()
    query = (
        db.query(Student)
        .filter(Student.school_year == (year or current_school_year()))
        .filter(mine_or_unassigned(counselor))
    )
    if not past:
        query = query.filter(Student.status == "enrolled")
    students = (
        query
        # 암호화한 칸은 복호화하지 않도록 필요한 칸만 읽는다
        .options(
            load_only(
                Student.name,
                Student.school_year,
                Student.grade,
                Student.class_no,
                Student.number,
                Student.counselor_id,
                Student.status,
            ),
            selectinload(Student.counselor),
        )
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
    """학생을 등록한다.

    같은 자리에 명단으로 올린 같은 이름의 학생이 있으면 새로 만들지 않고 내 담당으로 바꾼다.
    그 자리의 이름이 다르거나 이미 내 학생이면 409.
    """
    school_year = body.school_year or current_school_year()
    changes = body.model_dump(exclude_unset=True)
    taken = find_seat(db, school_year, body.grade, body.class_no, body.number)
    if taken is not None:
        if taken.counselor_id not in (None, counselor.id):
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=f"{SEAT_TAKEN}.")
        if not same_name(taken.name, body.name):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT, detail=f"{SEAT_TAKEN}: {taken.name} {taken.display_code}"
            )
        if taken.counselor_id == counselor.id:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"이미 등록한 학생입니다: {taken.name} {taken.display_code}",
            )
        student = taken
        claim_student(db, student, counselor)
        student.name = body.name
        if "birth_date" in changes:
            student.birth_date = changes["birth_date"]
        action = "update_student"
    else:
        student = Student(
            name=body.name,
            school_year=school_year,
            grade=body.grade,
            class_no=body.class_no,
            number=body.number,
            birth_date=body.birth_date,
            counselor_id=counselor.id,
        )
        db.add(student)
        try:
            db.flush()
        except IntegrityError:  # 같은 순간 같은 자리에 등록한 경우. DB 유니크 제약이 막는다
            db.rollback()
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=f"{SEAT_TAKEN}.")
        action = "create_student"
    try:
        apply_student_fields(student, body, changes)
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
    student: Annotated[Student, Depends(get_my_student)],
    counselor: Annotated[Counselor, Depends(get_current_counselor)],
    db: Annotated[Session, Depends(get_db)],
):
    """학생 정보를 고친다. 보낸 칸만 바뀐다. 옮기려는 자리에 다른 학생이 있으면 409."""
    changes = body.model_dump(exclude_unset=True)
    # 학생을 고치기 전에 자리부터 확인한다. 고친 뒤에 조회하면 변경이 먼저 flush돼 유니크 오류가 날 수 있다
    seat = {
        key: changes[key] if changes.get(key) is not None else getattr(student, key)
        for key in ("school_year", "grade", "class_no", "number")
    }
    taken = find_seat(db, seat["school_year"], seat["grade"], seat["class_no"], seat["number"], exclude_id=student.id)
    if taken is not None:
        hidden = taken.counselor_id not in (None, counselor.id)
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"{SEAT_TAKEN}." if hidden else f"{SEAT_TAKEN}: {taken.name} {taken.display_code}",
        )
    for key in ("name", "school_year", "grade", "class_no", "number"):
        if changes.get(key) is not None:
            setattr(student, key, changes[key])
    if "birth_date" in changes:
        student.birth_date = changes["birth_date"]
    try:
        apply_student_fields(student, body, changes)
    except ValueError as err:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(err))
    db.add(AuditLog(counselor_id=counselor.id, action="update_student", target_type="student", target_id=student.id))
    try:
        if changes.get("status") is not None or "ended_on" in changes:
            db.flush()  # 학년도를 함께 고쳤으면 이때 새 학년도의 학적 줄이 생긴다
            set_enrollment_status(db, student, changes)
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
    links: Annotated[str | None, Form()] = None,
    graduate: bool = False,
    graduated_on: date | None = None,
):
    """학생 명단(CSV)을 올린다. UTF-8과 CP949를 모두 읽는다.

    틀린 줄이 하나라도 있으면 아무것도 저장하지 않고 줄 번호와 이유를 돌려준다(422).
    같은 자리에 같은 이름이면 건너뛰고, 이름이 다르면 겹침 목록으로 돌려준다.
    '이전 반', '이전 번호' 칸이 있으면 지난해 학생을 새 자리로 옮긴다.
    dry_run=1이면 세어 보기만 한다. links는 이름이 같은 지난해 학생 가운데 고른 결과다({"줄 번호": 학생 id 또는 null}).
    graduate=1이면 새 명단에 없는 지난해 최고 학년 학생을 졸업으로 적는다.
    """
    school_year = school_year or current_school_year()
    try:
        rows = parse_students_csv(file.file.read(MAX_BYTES + 1), school_year, file.filename or "")
        picked = read_links(links)
        check_ended_on(graduated_on)
    except (CsvError, ValueError) as error:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(error))
    try:
        result = import_students(
            db, rows, counselor.id, dry_run=dry_run, links=picked, graduate=graduate, graduated_on=graduated_on
        )
        if dry_run:
            return result
        db.add(
            AuditLog(
                counselor_id=counselor.id, action="import_students", target_type="counselor", target_id=counselor.id
            )
        )
        db.commit()
    except CsvError as error:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(error))
    except IntegrityError:  # 그사이 같은 자리가 먼저 등록된 경우. 아무것도 저장되지 않는다
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="같은 자리가 방금 등록되었습니다. 명단을 다시 업로드해 주세요."
        )
    return result


@router.delete("/students/{student_id}/enrollments/{school_year}", response_model=StudentDetail)
def delete_enrollment(
    school_year: int,
    student: Annotated[Student, Depends(get_my_student)],
    counselor: Annotated[Counselor, Depends(get_current_counselor)],
    db: Annotated[Session, Depends(get_db)],
):
    """학적 이력 한 줄을 지운다.

    지금 학년도의 줄을 지우면 학생이 앞 학년도의 자리로 돌아간다. 그 자리가 찼거나 이력이 한 줄뿐이면 409.
    """
    lines = (
        db.query(StudentEnrollment)
        .filter(StudentEnrollment.student_id == student.id)
        .order_by(StudentEnrollment.school_year.desc())
        .all()
    )
    target = next((line for line in lines if line.school_year == school_year), None)
    if target is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="학적 이력에 없는 학년도입니다.")
    if school_year == student.school_year:
        back = next((line for line in lines if line.school_year < school_year), None)
        if back is None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT, detail="학적 이력이 한 줄뿐이라 삭제할 수 없습니다."
            )
        taken = find_seat(db, back.school_year, back.grade, back.class_no, back.number)
        if taken is not None:
            hidden = taken.counselor_id not in (None, counselor.id)
            where = f"{back.school_year}학년도 {seat_code(back.grade, back.class_no, back.number)}"
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"돌아갈 자리({where})에 다른 학생이 있습니다."
                if hidden
                else f"돌아갈 자리({where})에 {taken.name} 학생이 있습니다.",
            )
        # 더 늦은 학년도의 줄은 models._follow_seat_change가 지운다
        student.school_year, student.grade, student.class_no, student.number = (
            back.school_year,
            back.grade,
            back.class_no,
            back.number,
        )
    else:
        db.delete(target)
    db.add(AuditLog(counselor_id=counselor.id, action="delete_enrollment", target_type="student", target_id=student.id))
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=f"{SEAT_TAKEN}.")
    db.refresh(student)
    return student_detail(student, counselor.id)


@router.get("/students/{student_id}", response_model=StudentDetail)
def read_student(
    student: Annotated[Student, Depends(get_my_student)],
    counselor: Annotated[Counselor, Depends(get_current_counselor)],
    db: Annotated[Session, Depends(get_db)],
):
    """학생 한 명의 기본 정보. 열람 기록을 남긴다."""
    db.add(AuditLog(counselor_id=counselor.id, action="view_student", target_type="student", target_id=student.id))
    db.commit()
    return student_detail(student, counselor.id)
