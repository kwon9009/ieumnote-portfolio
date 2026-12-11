"""학생 주소: 내 담당 목록(위험도순) · 전교생 명단 · 등록(한 명 · CSV) · 고치기 (4-9-b).

담당 규칙(결정 93, F18-g): 한 명 등록은 등록한 상담사의 담당 — 학생 목록은 '내가 등록했거나 일을 시작한 학생'만 보인다(담당 없는 학생은 목록에 없다).
명단(CSV)으로만 올린 학생은 담당 없음이고 학급 실시 · 등록 때 이름 확인에 쓰인다. 그 학생에게 접수 · 검사 시작 · 일정 추가를 하면 그 상담사의 학생이 된다(결정 17, deps.claim_student).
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
from ..services.roster import (CsvError, MAX_BYTES, apply_student_fields, check_ended_on, find_seat, import_students, parse_students_csv, read_links, roster_item,
                               roster_matches, same_name, seat_code, set_enrollment_status, student_detail)
from ..services.student_rows import NO_CASE, RISK_ORDER, build_student_rows  # noqa: F401 — RISK_ORDER · NO_CASE는 예전부터 여기서 가져다 쓴다

router = APIRouter()

SEAT_TAKEN = "이미 있는 자리입니다"  # 자리가 겹칠 때의 글. 내게 보이는 학생이면 뒤에 이름과 자리를 붙이고, 다른 계정의 학생이면 이 글만 (F25-j)


@router.get("/students", response_model=list[StudentListItem])
def list_students(
    counselor: Annotated[Counselor, Depends(get_current_counselor)],
    db: Annotated[Session, Depends(get_db)],
):
    """내 담당 학생 목록 — 홈의 담당 학생 표와 같은 줄(services/student_rows), 위험도순.
    지난 학생(전출, 졸업처럼 재학이 아닌 학생)도 함께 준다 (F25-m): 줄의 status로 화면이 평소 탭과 '지난 학생' 탭을 가르고, 학생 고르기는 이름을 치면 지난 학생도 찾는다.
    줄마다 학적 이력(enrollments)이 실린다 (F25-o, 결정 155): 화면의 '학년도 고르기'가 그해에 다닌 학생을 그해의 자리로 보여 준다.

    담당 학생 전원의 점수가 한 화면에 나오므로 열람 기록 한 줄(list_students) — 홈(view_dashboard)과 같은 원칙 (4-4).
    검사 시작 화면도 학생 고르기에 이 주소를 쓰므로 그 화면을 열 때도 한 줄 남는다 — 점수는 안 그리지만 응답엔 실려 간다('열람 = 서버가 내준 횟수').
    점수 없는 가벼운 목록 주소는 P5 점검 목록과 같이 미룸.
    """
    # 응답 모양은 커밋 전에 — 커밋하면 줄의 케이스가 만료돼 줄마다 다시 읽는다 (F4-1 측정: 481명에 질의 196번 → 8번, 홈과 같은 까닭)
    rows = [StudentListItem.model_validate(row, from_attributes=True) for row in build_student_rows(db, counselor, now_kst(), history=True).rows]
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
    """전교생 명단 (4-9-b): 한 학년도(비우면 올해)의 내 학생과 담당 없는 학생(명단으로만 올린 학생). 학급 실시의 반 명단, 등록 화면이 자리로 이름을 확인하는 자리 (F18-g).
    다른 계정의 학생은 싣지 않는다 (F25-j, 결정 150: 상담사 한 명에 계정 하나, 다른 계정의 학생은 어디에도 알리지 않는다).
    지난 학생(전출, 졸업처럼 재학이 아닌 학생)도 싣지 않는다 (F25-m, 결정 153): 명단은 지금 그 반에 다니는 학생이다. 지난 학생의 기록은 학생 목록의 '지난 학생'에서 찾는다.
    past=true면 지난 학생도 학적과 함께 싣는다: 등록 화면이 그 자리의 주인을 확인할 때(전출한 학생의 자리가 빈 자리로 보이지 않게), 외부 검사 결과를 지난 학생에게 적을 때.
    q는 이름의 일부('강') 또는 자리('2' = 2학년 전체, '2-1' = 2학년 1반, '2-1-7'). 점수가 없으니 열람 기록은 남기지 않는다."""
    wanted = q.strip()
    query = db.query(Student).filter(Student.school_year == (year or current_school_year())).filter(mine_or_unassigned(counselor))
    if not past:
        query = query.filter(Student.status == "enrolled")
    students = (
        query
        .options(load_only(Student.name, Student.school_year, Student.grade, Student.class_no, Student.number, Student.counselor_id, Student.status),  # 명단에 싣는 평문 칸만 — 전교생의 관심군 · 자살위험(암호)을 풀지 않는다(F5-1b)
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
    자리를 옮길 때 그 자리에 다른 학생이 있으면 409. 고치는 것만으로 담당이 되지는 않는다.
    학적(status, ended_on)을 보내면 지금 학년도의 학적 줄에 적는다 (F25-m, 결정 153). 재학이 아닌 학생은 '지난 학생'이 되어 평소 목록과 반 명단에서 빠진다. 기록은 그대로 남는다."""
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
        if changes.get("status") is not None or "ended_on" in changes:
            db.flush()  # 자리 바뀜을 먼저 DB에 보낸다. 학년도를 함께 고쳤으면 이때 새 학년도의 학적 줄이 생기고(models의 학생 이벤트), 학적은 그 줄에 적힌다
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
    """CSV 일괄 등록 (4-9-b · 결정 61): 머리글 '학년 · 반 · 번호 · 이름(또는 성명)' 필수, '학년도' 선택(비우면 화면에서 고른 school_year — 안 고르면 올해), 다른 칸(생년월일 · 연락처 · 성별 …)은 무시.
    UTF-8 · CP949 둘 다. 명단은 자리와 이름뿐 — 올린 학생은 담당 없음(학생 목록엔 안 보인다, 결정 93)이고 학급 실시의 반 명단과 등록 화면의 이름 확인에 쓰인다.
    틀린 줄이 하나라도 있으면 아무것도 넣지 않고 줄 번호와 이유를 돌려준다(422). 등록하거나 첫 행동을 하면 담당이 된다 (결정 17 · 93).
    같은 자리 + 같은 이름은 건너뛰고(명단을 다시 올려도 안전), 같은 자리 + 다른 이름은 쓰지 않고 겹침 목록으로 돌려준다.
    dry_run=1이면 세어 보기만 하고 아무것도 넣지 않는다 — 올리기 전에 "N명 추가 · M명 건너뜀 · K건 겹침"을 보여 주려고(되돌리기가 없으니 미리 본다).
    새 학년도 명단으로 잇기 (F25-n, 결정 154): '이전 반', '이전 번호' 칸이 있는 줄은 지난해 그 자리의 학생을 새 자리로 옮긴다(같은 학생으로 남아 기록이 이어진다).
    그렇게 잇지 못한 줄에 이름이 같은 지난해 학생이 있으면 세어 보기가 후보와 함께 돌려주고(to_confirm), 올릴 때 links(양식 칸, JSON: {"줄 번호": 지난해 학생 번호 또는 null})로 고른 것을 받는다.
    graduate=1이면 새 명단에 없는 지난해 맨 위 학년의 학생을 졸업으로 적는다(graduated_on은 졸업일, 비워도 된다)."""
    school_year = school_year or current_school_year()  # 화면에서 고른 학년도 (결정 61) — 학년도 칸을 비운 줄에 적용
    try:
        rows = parse_students_csv(file.file.read(MAX_BYTES + 1), school_year, file.filename or "")
        picked = read_links(links)
        check_ended_on(graduated_on)
    except (CsvError, ValueError) as error:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(error))
    try:
        result = import_students(db, rows, counselor.id, dry_run=dry_run, links=picked, graduate=graduate, graduated_on=graduated_on)
        if dry_run:
            return result
        db.add(AuditLog(counselor_id=counselor.id, action="import_students", target_type="counselor", target_id=counselor.id))
        db.commit()
    except CsvError as error:  # 확인할 줄을 빠뜨렸거나 미리 보기와 달라졌다. 아무것도 적기 전에 거절된다
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(error))
    except IntegrityError:  # 같은 순간 같은 자리가 먼저 들어갔다 — DB 유니크가 막았고 아무것도 들어가지 않았다. 빈 명단 줄을 없애는 길은 올리는 도중에 DB로 보내므로(import_students) 거기서 막힐 수도 있다
        db.rollback()
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="같은 자리가 방금 등록되었습니다. 명단을 다시 업로드해 주세요.")
    return result


@router.delete("/students/{student_id}/enrollments/{school_year}", response_model=StudentDetail)
def delete_enrollment(
    school_year: int,
    student: Annotated[Student, Depends(get_my_student)],  # 내 학생 또는 담당 없는 학생 — 남의 학생은 404
    counselor: Annotated[Counselor, Depends(get_current_counselor)],
    db: Annotated[Session, Depends(get_db)],
):
    """학적 이력의 한 줄을 지운다 (F25-o, 결정 155). 잘못 생긴 줄을 바로잡는 길이다: 학년도를 잘못 넣었다가 고친 학생에게 남은 줄, 명단을 올리다 다른 학생과 잘못 이어진 줄.
    지난 학년도의 줄은 그 줄만 없어진다. 지금 학년도의 줄을 지우면 학생이 바로 앞 학년도의 자리로 돌아간다. 그 자리에 지금 다른 학생이 앉아 있으면 409.
    앞 학년도의 줄이 없으면(이력이 한 줄뿐이면) 지울 수 없다: 학생에게는 지금 자리가 있어야 한다. 케이스, 일지, 검사 기록은 건드리지 않는다."""
    lines = db.query(StudentEnrollment).filter(StudentEnrollment.student_id == student.id).order_by(StudentEnrollment.school_year.desc()).all()
    target = next((line for line in lines if line.school_year == school_year), None)
    if target is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="학적 이력에 없는 학년도입니다.")
    if school_year == student.school_year:
        back = next((line for line in lines if line.school_year < school_year), None)  # 바로 앞 학년도의 줄(늦은 학년도부터 읽었다)
        if back is None:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="학적 이력이 한 줄뿐이라 삭제할 수 없습니다.")
        taken = find_seat(db, back.school_year, back.grade, back.class_no, back.number)  # 학생의 지금 자리는 더 늦은 학년도라 여기서 자기가 잡히지 않는다
        if taken is not None:   # 다른 계정의 학생이 있는 자리면 누구인지 알리지 않는다 (F25-j)
            hidden = taken.counselor_id not in (None, counselor.id)
            where = f"{back.school_year}학년도 {seat_code(back.grade, back.class_no, back.number)}"
            raise HTTPException(status_code=status.HTTP_409_CONFLICT,
                                detail=f"돌아갈 자리({where})에 다른 학생이 있습니다." if hidden else f"돌아갈 자리({where})에 {taken.name} 학생이 있습니다.")
        # 학생의 자리를 앞 학년도로 되돌린다. 그보다 늦은 학년도의 줄은 학생 이벤트가 지운다(models._follow_seat_change)
        student.school_year, student.grade, student.class_no, student.number = back.school_year, back.grade, back.class_no, back.number
    else:
        db.delete(target)
    db.add(AuditLog(counselor_id=counselor.id, action="delete_enrollment", target_type="student", target_id=student.id))
    try:
        db.commit()
    except IntegrityError:  # 같은 순간에 그 자리가 찼다
        db.rollback()
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=f"{SEAT_TAKEN}.")
    db.refresh(student)
    return student_detail(student, counselor.id)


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
