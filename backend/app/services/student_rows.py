"""담당 학생 표의 한 줄 — 학생 목록(1-2 · 4-4)과 홈(4-1)이 같은 줄을 쓴다: 가장 최근 케이스 · 최근 검사 · 최근 상담 · 다음 일정, 위험도순.

한 곳에 두는 이유: 두 화면이 같은 표를 보여 주므로(4-2-d 검토 — 표 모양이 다르면 한눈에 안 읽힌다) 계산도 하나여야 숫자가 어긋나지 않는다.
"""
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import func
from sqlalchemy.orm import Session, load_only, selectinload

from ..models import AssessmentRun, Case, Counselor, ScheduleItem, SessionNote, Student
from .run_summary import newest_first

# 위험도 순서표: 숫자가 작을수록 위로. 표의 순서는 진행 중(위험도순) → 자살위험 · 우선관리군 → 종결(위험도순) → 케이스 없음 — 종결한 위기 케이스가 맨 위에 '위기'로 남지 않게 (4-5 검토)
RISK_ORDER = {"crisis": 0, "elevated": 1, "watch": 2, "none": 3}
NO_CASE = 4  # 예전 표기 — 지금은 아래 row_order가 정한다


def latest_case_of(student: Student) -> Case | None:
    """가장 최근에 연 케이스 (종결 포함). 케이스가 하나도 없으면 None — 학생 코드 링크가 케이스로 갈지 학생 화면으로 갈지 정한다.
    접수 시각이 같으면(같은 초에 접수 → 종결 → 다시 접수) 나중에 만든 것(번호 큰 것) — 케이스는 지우지 않으니 번호가 곧 만든 순서."""
    return max(student.cases, key=lambda case: (case.opened_at, case.id), default=None)


def row_order(row: dict) -> tuple:
    """표의 줄 순서: 진행 중 케이스(위험도순) → 정서행동 관심군의 자살위험 · 우선관리군(진행 중 케이스가 없는) → 종결한 케이스(위험도순) → 케이스 없음.
    같으면 자리순(학년 · 반 · 번호) — 학생을 자리순으로 받아 두고 안정 정렬(sort는 같은 키의 순서를 지킨다)에 맡긴다.
    관심군을 올리는 까닭(F4-2): 표를 쪽으로 나누면 뒤쪽 줄은 사실상 안 보인다 — 아직 케이스를 열지 않은 자살위험 학생이 마지막 쪽에 묻히지 않게."""
    case = row["latest_case"]
    if case is not None and case.status != "closed":
        return (0, RISK_ORDER[case.risk_level])
    if row["suicide_risk"] or row["concern_group"] == "priority":
        return (1, 0 if row["suicide_risk"] else 1)
    if case is not None:
        return (2, RISK_ORDER[case.risk_level])
    return (3, 0)


def band_counts(rows: list[dict]) -> dict:
    """홈 표 위 관심군 수 (F4-3): 진행 중 케이스가 없는 자살위험 · 우선관리군 — 표의 줄 순서(row_order)와 같은 갈래(진행 중 바로 뒤로 앞당긴 줄)라
    첫 쪽에서 안 보여도 수로 보인다. 쪽과 상관없이 담당 전체. 관심군은 파이썬에서 센다(결정 32)."""
    outside = [0, 0]  # 자살위험 · 우선관리군
    for row in rows:
        group, rank = row_order(row)
        if group == 1 and row["status"] == "enrolled":  # 지난 학생(전출, 졸업처럼 재학이 아닌 학생)은 세지 않는다 (F25-m): 상담을 잡을 수 없는 학생이다
            outside[rank] += 1
    return {"suicide_outside": outside[0], "priority_outside": outside[1]}


def student_brief(student: Student) -> dict:
    """다른 응답 안에 싣는 학생 기본 정보 (schemas/student.StudentBrief) — 손으로 조립하던 곳이 셋이라 한 곳에 (4-9)."""
    return {"id": student.id, "display_code": student.display_code, "name": student.name, "grade": student.grade,
            "concern_group": student.concern_group, "suicide_risk": student.suicide_risk, "consent_at": student.consent_at,
            "under_14": student.under_14,  # 보호자 동의만 받을 수 있는 학생(모델 속성) — 머리 태그 · 학생 정보 칸 (P5-6)
            "status": student.status}  # 학적 상태 (F25-m): 학적 이력의 지금 학년도 줄에서 학생과 함께 읽힌다


@dataclass
class StudentRows:
    rows: list[dict]  # 위험도순 — StudentListItem 모양
    students: list[Student]
    runs_by_id: dict[int, AssessmentRun]  # 이 학생들의 검사 실시 전부 — 홈이 알림 상태를 계산할 때 다시 쓴다


def build_student_rows(db: Session, counselor: Counselor, now: datetime, history: bool = False) -> StudentRows:
    """내 학생 전부의 표 줄. 권한 필터는 DB에서 — 처음부터 내 학생만.
    지난 학생(전출, 졸업처럼 재학이 아닌 학생)도 들어 있다 (F25-m): 줄의 status로 화면이 가른다. 기록을 찾고 서류를 뽑을 때는 지난 학생도 골라야 하기 때문이다.
    history면 줄마다 학적 이력(enrollments)을 싣는다 (F25-o): 학생 목록의 '학년도 고르기'가 쓴다. 홈은 쓰지 않으니 읽지 않는다."""
    from .roster import enrollment_line  # roster가 이 모듈(student_brief)을 가져다 쓰므로 여기서 불러온다
    lines = (selectinload(Student.enrollments),) if history else ()
    students = (
        db.query(Student)
        .filter(Student.counselor_id == counselor.id)
        .options(selectinload(Student.cases).options(  # 케이스를 한꺼번에 (N+1 방지) — 표가 쓰는 칸만 읽는다(F5-1b: 쓰지 않는 값을 풀면 느리고, 하나만 깨져도 홈이 멈춘다)
            load_only(Case.student_id, Case.status, Case.risk_level, Case.opened_at, Case.closed_at),  # 케이스 요약은 풀지 않는다
        ), *lines)
        .order_by(Student.grade, Student.class_no, Student.number, Student.school_year.desc(), Student.id)  # 자리순 — row_order의 동점 순서 (옛 학년도의 같은 자리는 뒤로)
        .all()
    )
    student_ids = [student.id for student in students]

    # 검사 실시: 실시일이 늦은 것부터(같은 날이면 나중에 만든 것) — 학생마다 처음 만나는 것이 '최근 검사'. 이력과 같은 순서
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

    # 학생마다 앞으로 가장 가까운 일정 (예정인 것만 — 지났는데 '예정'인 채 남은 것은 '다음'이 아니다)
    next_schedule: dict[int, datetime] = {}
    for item in (
        db.query(ScheduleItem)
        .filter(ScheduleItem.counselor_id == counselor.id, ScheduleItem.status == "planned", ScheduleItem.starts_at >= now)
        .filter(ScheduleItem.student_id.in_(student_ids))
        .order_by(ScheduleItem.starts_at, ScheduleItem.id)
        .all()
    ):
        next_schedule.setdefault(item.student_id, item.starts_at)

    # 최근 상담 = 살아 있는 학생 회기 가운데 가장 늦은 상담 일시 — 케이스 밖의 '기록 한 줄'(F9-a2-①b)도 학생과 했으면 상담이다. 보호자 통화 · 담임 상의는 세지 않는다 (4-10).
    # 일지 표에서 학생별 최댓값만 묻는다(내용은 읽지 않는다) — 일지는 늘 학생을 아니 케이스를 거치지 않는다
    last_note: dict[int, datetime] = dict(
        db.query(SessionNote.student_id, func.max(SessionNote.held_at))
        .filter(SessionNote.student_id.in_(student_ids), SessionNote.kind == "student", SessionNote.discarded_at.is_(None))
        .group_by(SessionNote.student_id)
        .all()
    )

    rows = []
    for student in students:
        latest_case = latest_case_of(student)
        run = latest_run.get(student.id)
        rows.append({
            **student_brief(student),  # 번호 · 코드 · 이름 · 학년 · 관심군 · 동의 — 케이스 상세의 학생 모양과 한 곳에서(칸이 늘 때 빠뜨리지 않게, P5-6 검토)
            "school_year": student.school_year,  # 표의 학년도 · 성별 칸 (F18-g) — 목록 줄에만
            "gender": student.gender,
            "latest_case": latest_case,
            "latest_run": {
                "id": run.id,
                "assessment_name": run.assessment.name,
                "total_score": run.total_score,
                "max_score": run.assessment.definition.get("scoring", {}).get("max_score"),  # 정의가 불완전한 검사(등록기 초안)면 비어 있다
                "band_label": run.band_label,
                "started_at": run.started_at,
                "finished_at": run.finished_at,
            } if run else None,
            "last_note_at": last_note.get(student.id),
            "next_schedule_at": next_schedule.get(student.id),
            "enrollments": [enrollment_line(line) for line in student.enrollments] if history else [],
        })
    rows.sort(key=row_order)
    return StudentRows(rows=rows, students=students, runs_by_id={run.id: run for run in runs})
