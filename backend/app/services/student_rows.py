"""담당 학생 표의 줄. 홈과 학생 목록이 함께 쓴다."""

from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import func
from sqlalchemy.orm import Session, load_only, selectinload

from ..models import AssessmentRun, Case, Counselor, ScheduleItem, SessionNote, Student
from .run_summary import newest_first

# 숫자가 작을수록 위에 보인다
RISK_ORDER = {"crisis": 0, "elevated": 1, "watch": 2, "none": 3}
NO_CASE = 4


def latest_case_of(student: Student) -> Case | None:
    """가장 최근에 연 케이스. 없으면 None."""
    return max(student.cases, key=lambda case: (case.opened_at, case.id), default=None)


def row_order(row: dict) -> tuple:
    """표의 순서. 진행 중(위험도순), 자살위험과 우선관리군, 종결, 케이스 없음 순.

    표가 여러 페이지로 나뉘어서, 아직 케이스가 없는 위험 학생이 뒤 페이지로 밀리지 않게 한다.
    """
    case = row["latest_case"]
    if case is not None and case.status != "closed":
        return (0, RISK_ORDER[case.risk_level])
    if row["suicide_risk"] or row["concern_group"] == "priority":
        return (1, 0 if row["suicide_risk"] else 1)
    if case is not None:
        return (2, RISK_ORDER[case.risk_level])
    return (3, 0)


def band_counts(rows: list[dict]) -> dict:
    """진행 중인 케이스가 없는 자살위험, 우선관리군 학생 수."""
    outside = [0, 0]
    for row in rows:
        group, rank = row_order(row)
        if group == 1 and row["status"] == "enrolled":  # 전출, 졸업한 학생은 세지 않는다
            outside[rank] += 1
    return {"suicide_outside": outside[0], "priority_outside": outside[1]}


def student_brief(student: Student) -> dict:
    """다른 응답에 함께 싣는 학생 정보."""
    return {
        "id": student.id,
        "display_code": student.display_code,
        "name": student.name,
        "grade": student.grade,
        "concern_group": student.concern_group,
        "suicide_risk": student.suicide_risk,
        "consent_at": student.consent_at,
        "under_14": student.under_14,
        "status": student.status,
    }


@dataclass
class StudentRows:
    rows: list[dict]
    students: list[Student]
    runs_by_id: dict[int, AssessmentRun]  # 알림 상태를 계산할 때 다시 쓴다


def build_student_rows(db: Session, counselor: Counselor, now: datetime, history: bool = False) -> StudentRows:
    """내 담당 학생 전체의 표. 전출, 졸업한 학생도 포함한다.

    history면 학적 이력도 함께 읽는다(학생 목록의 학년도 선택).
    """
    from .roster import enrollment_line

    lines = (selectinload(Student.enrollments),) if history else ()
    students = (
        db.query(Student)
        .filter(Student.counselor_id == counselor.id)
        # 케이스는 한 번에 읽고(N+1 방지) 필요한 칸만 복호화한다
        .options(
            selectinload(Student.cases).options(
                load_only(Case.student_id, Case.status, Case.risk_level, Case.opened_at, Case.closed_at),
            ),
            *lines,
        )
        # row_order에서 순서가 같으면 자리순
        .order_by(Student.grade, Student.class_no, Student.number, Student.school_year.desc(), Student.id)
        .all()
    )
    student_ids = [student.id for student in students]

    # 실시일이 늦은 순이라 학생마다 처음 나오는 것이 최근 검사다
    runs = (
        db.query(AssessmentRun)
        .filter(AssessmentRun.student_id.in_(student_ids))
        .options(selectinload(AssessmentRun.assessment))
        .order_by(*newest_first())
        .all()
    )
    latest_run: dict[int, AssessmentRun] = {}
    for run in runs:
        latest_run.setdefault(run.student_id, run)

    # 학생마다 가장 가까운 예정 일정
    next_schedule: dict[int, datetime] = {}
    for item in (
        db.query(ScheduleItem)
        .filter(
            ScheduleItem.counselor_id == counselor.id, ScheduleItem.status == "planned", ScheduleItem.starts_at >= now
        )
        .filter(ScheduleItem.student_id.in_(student_ids))
        .order_by(ScheduleItem.starts_at, ScheduleItem.id)
        .all()
    ):
        next_schedule.setdefault(item.student_id, item.starts_at)

    # 학생과 한 상담만 최근 상담으로 본다. 보호자 통화나 담임 상담은 뺀다
    last_note: dict[int, datetime] = dict(
        db.query(SessionNote.student_id, func.max(SessionNote.held_at))
        .filter(
            SessionNote.student_id.in_(student_ids), SessionNote.kind == "student", SessionNote.discarded_at.is_(None)
        )
        .group_by(SessionNote.student_id)
        .all()
    )

    rows = []
    for student in students:
        latest_case = latest_case_of(student)
        run = latest_run.get(student.id)
        rows.append(
            {
                **student_brief(student),
                "school_year": student.school_year,
                "gender": student.gender,
                "latest_case": latest_case,
                "latest_run": {
                    "id": run.id,
                    "assessment_name": run.assessment.name,
                    "total_score": run.total_score,
                    # 초안처럼 정의가 완성되지 않은 검사면 비어 있다
                    "max_score": run.assessment.definition.get("scoring", {}).get("max_score"),
                    "band_label": run.band_label,
                    "started_at": run.started_at,
                    "finished_at": run.finished_at,
                }
                if run
                else None,
                "last_note_at": last_note.get(student.id),
                "next_schedule_at": next_schedule.get(student.id),
                "enrollments": [enrollment_line(line) for line in student.enrollments] if history else [],
            }
        )
    rows.sort(key=row_order)
    return StudentRows(rows=rows, students=students, runs_by_id={run.id: run for run in runs})
