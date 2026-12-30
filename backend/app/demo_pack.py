"""계정 하나에 가상 데이터를 더한다. 있는 데이터는 지우지 않는다.

    python -m app.demo_pack test01@school.kr --students 12

이름과 번호는 모두 지어낸 것이고, 점수는 채점 엔진으로 계산한다.
"""

import argparse
import random
import sys
from datetime import date, datetime, time, timedelta

from sqlalchemy.orm import Session

from .core.clock import current_school_year, now_kst
from .database import SessionLocal
from .models import (
    Assessment,
    AssessmentRun,
    Case,
    Counselor,
    Memo,
    RiskAlert,
    ScheduleItem,
    SessionNote,
    Student,
    StudentEnrollment,
)
from .services.builtin_assessments import sync_builtin_assessments
from .services.cases import next_case_no
from .services.neis import types_for
from .services.roster import set_enrollment_status
from .services.run_summary import administered_suffix
from .services.scoring import score

SURNAMES = "김이박최정강조윤장임한오서신권황안송류홍전고문양손배백허유남심노하곽성차주우구"
GIVEN = (
    "하린",
    "서준",
    "도윤",
    "지우",
    "민서",
    "예준",
    "수아",
    "시우",
    "은호",
    "주원",
    "연우",
    "아린",
    "다인",
    "태오",
    "하윤",
    "로운",
    "새별",
    "이안",
    "온유",
    "가람",
    "지호",
    "유나",
    "건우",
    "채원",
    "현우",
    "서윤",
    "민준",
    "지안",
    "예린",
    "승우",
    "다은",
    "시온",
    "준서",
    "하율",
    "도현",
    "소율",
)
# (내용, 다음 계획, 상담 대상, 상담구분)
NOTES = [
    (
        "첫 상담. 담임 의뢰. 최근 결석이 잦고 수업 중 엎드려 있는 일이 늘었다고 함. 본인은 피곤해서 그렇다고 함.",
        "정기 상담 일정 합의, 기초 선별검사 안내",
        "student",
        "학업",
    ),
    (
        "라포 형성 단계. 학교생활 전반과 교우 관계 이야기. 표면적인 대화에 머무르지만 약속한 시간에 스스로 찾아옴.",
        "다음 회기에 수면, 식사 등 생활 습관 확인",
        "student",
        "대인관계",
    ),
    (
        "친한 친구와 다툰 뒤 점심을 혼자 먹는다고 함. 사과하고 싶지만 방법을 모르겠다고 함. 말하는 동안 손을 계속 만지작거리는 모습이 관찰됨.",
        "역할 연습으로 사과 문장 만들어 보기",
        "student",
        "대인관계",
    ),
    (
        "시험 기간이 다가오며 잠을 줄이고 있다고 함. 성적이 떨어지면 부모님이 실망할 것 같다고 함.",
        "공부 시간표를 함께 짜고 수면 시간 지키기 약속",
        "student",
        "학업",
    ),
    (
        "보호자 전화 상담. 집에서 말수가 줄고 방에만 있는다고 함. 학교에서의 모습(친구와 잘 지냄)을 전달하니 안심하는 듯함.",
        "2주 뒤 보호자 재통화",
        "guardian",
        "정신건강",
    ),
    (
        "검사 결과를 함께 봄. 점수가 오른 흐름을 본인도 알고 있다고 함. 보호자와 이야기하는 것을 아직 꺼림.",
        "보호자 동의 절차 안내",
        "student",
        "정신건강",
    ),
    (
        "진로 이야기. 하고 싶은 것이 없다고 하면서도 그림 그릴 때 시간이 빨리 간다고 함. 표정이 밝아지는 것이 관찰됨.",
        "흥미 검사 결과와 연결해 다음 회기 이야기",
        "student",
        "진로",
    ),
    (
        "동생과의 갈등으로 집에 들어가기 싫다고 함. 부모님이 늘 동생 편이라고 느낀다고 함.",
        "가족 안에서 내 자리 그려 보기",
        "student",
        "가족",
    ),
    (
        "온라인 게임 시간이 늘어 늦게 잔다고 함. 줄이고 싶은 마음은 있다고 함. 스스로 정한 목표(자정 전 종료)를 적어 감.",
        "일주일 기록표 확인",
        "student",
        "학업",
    ),
    (
        "담임 면담. 수업 태도는 좋아졌으나 모둠 활동에서 빠지려 한다고 함.",
        "모둠 활동 전 미리 역할 정해 주기 제안",
        "teacher",
        "대인관계",
    ),
    (
        "지난주 약속(수면 시간)을 사흘 지켰다고 함. 지키지 못한 날의 이유를 함께 살펴봄. 스스로 대안을 말함.",
        "다음 주까지 닷새 목표",
        "student",
        "정신건강",
    ),
    (
        "자기 전 생각이 많아 잠들기 어렵다고 함. 걱정 노트(적어 두고 덮기)를 소개하니 해 보겠다고 함.",
        "걱정 노트 사용 확인",
        "student",
        "정신건강",
    ),
]
CLOSING = (
    "상담 종결 회기. 처음보다 학교 오는 것이 덜 힘들다고 함. 필요하면 다시 오겠다고 함.",
    "한 달 뒤 안부 확인",
    "student",
    "정신건강",
)
MEMOS = (
    "다음 주 학급 검사 명단 정리",
    "상담실 검사지 재고 확인",
    "보호자 연락처 바뀐 학생 확인",
    "Wee센터 의뢰 서류 회신 기다리는 중",
    "2학기 또래상담 모집 안내문",
)
PROGRAMS = ("또래관계 향상 프로그램", "학습 코칭 소집단", "1학년 적응 집단상담", "진로 탐색 워크숍")
ADMIN = ("교직원 상담 연수", "Wee센터 연계 회의", "학부모 상담 주간 준비", "상담 통계 보고")
RISKS = (("crisis", 0.10), ("elevated", 0.25), ("watch", 0.30), ("none", 0.35))
ASSESSMENTS = ("phq_a", "gad_7")


def pick_type(kind: str, hint: str) -> str | None:
    """상담 대상의 목록에서 힌트와 맞는 상담구분을 고른다."""
    allowed = list(types_for(kind))
    if not allowed:
        return None
    for name in allowed:
        if hint in name:
            return name
    return allowed[0]


ROSTER_CLASS = 10  # 학생이 이만큼 있는 반은 명단이 있는 것으로 본다


def free_seats(db: Session, year: int, rng: random.Random, count: int) -> list[tuple[int, int, int]]:
    """비어 있는 자리 count개. 명단이 있는 반이면 마지막 번호 뒤에 이어 붙인다."""
    taken = {
        (row.grade, row.class_no, row.number)
        for row in db.query(Student.grade, Student.class_no, Student.number).filter(Student.school_year == year)
    }
    last: dict[tuple[int, int], int] = {}
    size: dict[tuple[int, int], int] = {}
    for grade, class_no, number in taken:
        last[(grade, class_no)] = max(last.get((grade, class_no), 0), number)
        size[(grade, class_no)] = size.get((grade, class_no), 0) + 1
    classes = sorted(key for key, members in size.items() if members >= ROSTER_CLASS)
    if classes:
        seats = []
        for _ in range(count):
            key = rng.choice(classes)
            last[key] += 1
            seats.append((*key, last[key]))
        return seats
    seats = []
    tries = 0
    while len(seats) < count and tries < 5000:
        tries += 1
        seat = (rng.randint(1, 3), rng.randint(1, 8), rng.randint(1, 30))
        if seat in taken:
            continue
        taken.add(seat)
        seats.append(seat)
    return seats


def values_for(risk: str, assessment_id: str, rng: random.Random, items: int) -> list[int]:
    """위험도에 맞는 응답 값. PHQ-A 9번은 위기일 때만 1 이상."""
    low, high = {"crisis": (2, 3), "elevated": (1, 2), "watch": (0, 2), "none": (0, 1)}[risk]
    values = [rng.randint(low, high) for _ in range(items)]
    if assessment_id == "phq_a":
        values[8] = rng.randint(1, 2) if risk == "crisis" else 0
    return values


def add_pack(db: Session, counselor: Counselor, *, students: int = 12, rng_seed: int | None = None) -> dict[str, int]:
    """상담사 한 명에게 가상 데이터를 넣고 만든 개수를 돌려준다."""
    rng = random.Random(rng_seed)
    year = current_school_year()
    today = now_kst().date()

    def at(days: int, hour: int, minute: int = 0) -> datetime:
        return datetime.combine(today + timedelta(days=days), time(hour, minute))

    made = {
        "students": 0,
        "cases": 0,
        "notes": 0,
        "schedule": 0,
        "memos": 0,
        "runs": 0,
        "alerts": 0,
        "past": 0,
        "earlier": 0,
    }
    assessments = {aid: db.get(Assessment, aid) for aid in ASSESSMENTS}
    assessments = {aid: row for aid, row in assessments.items() if row is not None}

    rows: list[Student] = []
    for grade, class_no, number in free_seats(db, year, rng, students):
        birth = date(2026 - grade - 12, rng.randint(1, 12), rng.randint(1, 28))
        consented = rng.random() < 0.85
        student = Student(
            name=rng.choice(SURNAMES) + rng.choice(GIVEN),
            school_year=year,
            grade=grade,
            class_no=class_no,
            number=number,
            counselor_id=counselor.id,
            birth_date=birth,
            consent_at=date(2026, 3, rng.randint(3, 14)) if consented else None,
            consent_by=("guardian" if consented else None),
        )
        if rng.random() < 0.15:
            student.concern_group = rng.choice(("priority", "general"))
        if rng.random() < 0.5:
            student.guardians = [
                {
                    "relation": rng.choice(("어머니", "아버지")),
                    "name": None,
                    "phone": f"010-0000-{rng.randint(1000, 9999)}",
                }
            ]
        db.add(student)
        rows.append(student)
    db.flush()
    made["students"] = len(rows)
    # 지난해의 자리도 넣어 학적 이력이 보이게 한다
    taken = {
        tuple(seat)
        for seat in db.query(StudentEnrollment.grade, StudentEnrollment.class_no, StudentEnrollment.number).filter(
            StudentEnrollment.school_year == year - 1
        )
    }
    for student in (one for one in rows if one.grade >= 2):
        if made["earlier"] == 4:
            break
        seat = (student.grade - 1, student.class_no, student.number)
        if seat in taken:
            continue
        db.execute(
            StudentEnrollment.__table__.insert().values(
                student_id=student.id, school_year=year - 1, grade=seat[0], class_no=seat[1], number=seat[2]
            )
        )
        taken.add(seat)
        made["earlier"] += 1

    with_case: list[tuple[Student, Case]] = []
    for index, student in enumerate(rows):
        if index > 0 and rng.random() > 0.6:
            continue
        pick, acc = rng.random(), 0.0
        risk = "none"
        for name, weight in RISKS:
            acc += weight
            if pick <= acc:
                risk = name
                break
        opened = at(-rng.randint(20, 150), rng.choice((10, 13, 14, 15)))
        status = "closed" if rng.random() < 0.15 else ("monitoring" if rng.random() < 0.12 else "open")
        if index == 0:
            risk, status = "crisis", "open"  # 위기 케이스가 하나는 있어야 위기 알림이 화면에 보인다
        case = Case(
            student_id=student.id,
            risk_level=risk,
            status=status,
            case_no=next_case_no(db, opened),
            opened_at=opened,
            closed_at=(at(-rng.randint(1, 10), 15) if status == "closed" else None),
        )
        if status == "closed":
            case.risk_level = "none"
        db.add(case)
        db.flush()
        with_case.append((student, case))
    made["cases"] = len(with_case)
    # 종결한 학생 한 명은 전출한 것으로 둔다
    left = next(((student, case) for student, case in with_case if case.status == "closed"), None)
    if left is not None:
        set_enrollment_status(db, left[0], {"status": "transferred", "ended_on": left[1].closed_at.date()})
        made["past"] = 1

    pool = list(range(len(NOTES)))
    for student, case in with_case:
        count = rng.randint(2, 5)
        span = max(1, (min(today, (case.closed_at or now_kst()).date()) - case.opened_at.date()).days)
        days = sorted(rng.sample(range(0, span + 1), min(count, span + 1)))
        picks = rng.sample(pool, min(count, len(pool)))
        for index, (offset, which) in enumerate(zip(days, picks)):
            content, plan, kind, hint = (
                NOTES[which] if not (case.status == "closed" and index == len(days) - 1) else CLOSING
            )
            held = datetime.combine(
                case.opened_at.date() + timedelta(days=offset), time(rng.choice((10, 11, 13, 14, 15)), 0)
            )
            db.add(
                SessionNote(
                    case_id=case.id,
                    student_id=student.id,
                    counselor_id=counselor.id,
                    kind=kind,
                    held_at=held,
                    content=content,
                    next_plan=plan,
                    method="phone" if kind == "guardian" else "in_person",
                    minutes=rng.choice((30, 40, 45, 50)),
                    neis_type=pick_type(kind, hint),
                    school_year=student.school_year,
                    grade=student.grade,
                    class_no=student.class_no,
                )
            )
            made["notes"] += 1
    # 케이스가 없는 학생의 기록
    without = [student for student in rows if all(student is not s for s, _ in with_case)]
    if without:
        student = without[0]
        db.add(
            SessionNote(
                case_id=None,
                student_id=student.id,
                pre_intake=True,
                counselor_id=counselor.id,
                kind="teacher",
                held_at=at(-2, 10, 10),
                content="담임: 최근 말수가 줄고 점심을 자주 거른다고 함. 다음 주에 한 번 보기로.",
                method="in_person",
                minutes=10,
                neis_type=pick_type("teacher", "정서"),
                school_year=student.school_year,
                grade=student.grade,
                class_no=student.class_no,
            )
        )
        made["notes"] += 1

    open_cases = [(s, c) for s, c in with_case if c.status != "closed"]
    rng.shuffle(open_cases)

    def schedule(
        kind: str,
        days: int,
        hour: int,
        minute: int = 0,
        *,
        student: Student | None = None,
        relation: str | None = None,
        title: str | None = None,
        assessment_id: str | None = None,
        note: str | None = None,
        status: str = "planned",
        source: str = "manual",
    ) -> None:
        db.add(
            ScheduleItem(
                counselor_id=counselor.id,
                student_id=student.id if student else None,
                kind=kind,
                relation=relation or ("student" if kind == "student" else None),
                title=title,
                assessment_id=assessment_id,
                starts_at=at(days, hour, minute),
                note=note,
                status=status,
                source=source,
            )
        )
        made["schedule"] += 1

    if len(open_cases) >= 1:
        schedule("student", 0, 10, student=open_cases[0][0])
        schedule("student", -1, 14, student=open_cases[0][0])  # 상담일지를 쓰지 않은 지난 일정
    if len(open_cases) >= 2:
        schedule("student", 0, 14, student=open_cases[1][0], relation="guardian", note="전화")
        if "phq_a" in assessments:
            schedule(
                "student",
                7,
                13,
                student=open_cases[1][0],
                assessment_id="phq_a",
                note="경미 → 4주 후",
                source="retest_rule",
            )
    if len(open_cases) >= 3:
        schedule("student", 3, 11, student=open_cases[2][0])
    schedule("program", 1, 11, title=rng.choice(PROGRAMS), note="4교시, 8명")
    schedule("program", -3, 14, 30, title=rng.choice(PROGRAMS), note="2/6회기", status="done")
    schedule("admin", 2, 15, 30, title=rng.choice(ADMIN))

    for content in rng.sample(MEMOS, 3):
        db.add(Memo(counselor_id=counselor.id, content=content))
    db.add(Memo(counselor_id=counselor.id, content="검사지 인쇄", done_at=at(-1, 17)))
    made["memos"] = 4

    def run(student: Student, risk: str, assessment_id: str, days_ago: int, acked: bool) -> None:
        definition = assessments[assessment_id].definition
        items = len(definition["items"])
        values = values_for(risk, assessment_id, rng, items)
        paper = rng.random() < 0.2
        hour = rng.choice((9, 10, 11, 13, 14))
        started = at(-days_ago, 0) if paper else at(-days_ago, hour)
        entered = at(-max(0, days_ago - 2), hour) if paper else started
        responses = [
            {"no": no, "value": value, "at": (entered + timedelta(minutes=no)).isoformat()}
            for no, value in enumerate(values, start=1)
        ]
        result = score(definition, responses)
        row = AssessmentRun(
            student_id=student.id,
            assessment_id=assessment_id,
            mode="paper" if paper else "onscreen",
            responses=responses,
            total_score=result.total,
            band_label=result.band_label,
            crisis_flag=result.crisis,
            started_at=started,
            finished_at=entered + timedelta(minutes=items + 1),
        )
        db.add(row)
        db.flush()
        made["runs"] += 1
        for no in result.crisis_items:
            value = responses[no - 1]["value"]
            label = next(option["label"] for option in definition["scale"] if option["value"] == value)
            when = entered + timedelta(minutes=no + 1)
            db.add(
                RiskAlert(
                    student_id=student.id,
                    run_id=row.id,
                    item_no=no,
                    source="assessment_item",
                    detail=f"{definition['name']} {no}번 문항 {label}({value}점){administered_suffix(row)}",
                    created_at=when,
                    acknowledged_by=counselor.id if acked else None,
                    acknowledged_at=when + timedelta(minutes=19) if acked else None,
                )
            )
            made["alerts"] += 1

    if assessments:
        for student, case in with_case:
            risk = case.risk_level if case.status != "closed" else "none"
            count = rng.randint(1, 3)
            days = sorted(rng.sample(range(1, 150), count), reverse=True)
            for index, days_ago in enumerate(days):
                latest = index == len(days) - 1
                assessment_id = rng.choice(list(assessments))
                if latest and risk == "crisis" and "phq_a" in assessments:
                    assessment_id = "phq_a"  # 9번 문항 알림이 생기도록 위기 케이스의 최근 검사는 PHQ-A로 한다
                run(student, risk, assessment_id, days_ago if not latest else rng.randint(0, 6), acked=not latest)
        for student in without:
            if rng.random() < 0.3:
                run(student, "none", rng.choice(list(assessments)), rng.randint(5, 60), acked=True)
    db.flush()
    return made


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="app.demo_pack", description="체험 계정에 가상 데이터 묶음 더하기(지우지 않는다)"
    )
    parser.add_argument("email")
    parser.add_argument("--students", type=int, default=12)
    parser.add_argument("--seed", type=int, default=None)
    args = parser.parse_args(argv)
    if not 1 <= args.students <= 60:
        print("--students 는 1~60")
        return 2
    db = SessionLocal()
    try:
        counselor = db.query(Counselor).filter(Counselor.email == args.email.strip().lower()).first()
        if counselor is None:
            print("없는 상담사입니다:", args.email)
            return 2
        sync_builtin_assessments(db)  # 검사가 없는 새 DB에서도 쓸 수 있게 한다
        made = add_pack(db, counselor, students=args.students, rng_seed=args.seed)
        db.commit()
    finally:
        db.close()
    print(
        f"{args.email}: 학생 {made['students']}, 상담 {made['cases']}, 일지 {made['notes']}, 일정 {made['schedule']}, 메모 {made['memos']}, 검사 결과 {made['runs']}, 위기 알림 {made['alerts']}"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
