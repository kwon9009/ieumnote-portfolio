"""가상 데이터로 DB를 채운다.

    python -m app.seed               # 먼저 alembic upgrade head
    python -m app.seed --bulk 600    # 학생 600명을 더 넣는다(성능 측정용)

실행할 때마다 모든 테이블을 비우고 새로 채운다.
"""

import argparse
import json
import os
import random
from datetime import date, datetime, time, timedelta

from sqlalchemy.orm import Session

from .core.clock import current_school_year, now_kst
from .core.config import APP_ENV, DEMO_PASSWORD
from .core.security import hash_password
from .database import Base, SessionLocal
from .models import (
    Assessment,
    AssessmentRun,
    Case,
    ClassSession,
    Counselor,
    Memo,
    RiskAlert,
    ScheduleItem,
    SchoolSetting,
    SessionNote,
    Student,
    StudentEnrollment,
    Transcript,
)
from .services.builtin_assessments import sync_builtin_assessments
from .services.cases import next_case_no
from .services.roster import set_enrollment_status
from .services.run_summary import administered_suffix
from .services.scoring import score
from .services.settings import DEFAULT_PERIODS

# 성능 측정용 학생(--bulk)
BULK_MAX = 1200
BULK_SURNAMES = "김이박최정강조윤장임한오서신권황안송류홍"
BULK_GIVEN = (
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
)
# (위험도, 상태, 비율)
BULK_CASES = (
    ("crisis", "open", 0.01),
    ("elevated", "open", 0.025),
    ("watch", "monitoring", 0.035),
    ("none", "open", 0.03),
    ("none", "closed", 0.08),
)
# 위험도별 응답 값의 범위
BULK_VALUES = {"crisis": (2, 3), "elevated": (1, 2), "watch": (1, 1), "none": (0, 1)}
BULK_SKIPPED = 8  # 위기 문항을 건너뛴 실시의 수
BULK_HOURS = (9, 10, 11, 13, 14, 15)

# 시연 학교. 반마다 명단이 있고, 두 반은 학급 실시를 마쳤다
# 학년마다 1반부터 4반까지의 마지막 번호
DEMO_CLASS_SIZES = {1: (24, 25, 23, 24), 2: (25, 24, 24, 23), 3: (24, 23, 21, 25)}
DEMO_GIVEN = BULK_GIVEN + (
    "지호",
    "서연",
    "민준",
    "채원",
    "건우",
    "유나",
    "현우",
    "소윤",
    "준서",
    "다은",
    "우진",
    "예린",
    "선우",
    "지안",
    "도현",
    "나은",
    "승민",
    "하은",
    "재윤",
    "수빈",
)
# (학년, 반, 검사, 며칠 전, 세션 코드)
DEMO_SCREENINGS = ((2, 1, "phq_a", 23, "310524"), (2, 2, "gad_7", 22, "310618"))
DEMO_ABSENT = 2  # 그날 참여하지 않은 학생 수
DEMO_LEVELS = ((70, (0, 0, 0, 1)), (22, (0, 1, 1, 2)), (8, (1, 2, 2, 3)))  # (비중, 문항마다 고를 값)
DEMO_HOURS = ((3, 10), (3, 14), (6, 10), (8, 14))  # (며칠 뒤, 시각)
# 학급 실시에서 점수가 가장 높은 두 학생의 상담. (위험도, 상태, 상담구분, 상담일지)
DEMO_FOLLOWUPS = {
    "phq_a": (
        (
            "elevated",
            "open",
            "정신건강",
            (
                (
                    "학급 검사 9번 문항 응답으로 개별 면담. 잠들기 어렵고 의욕이 없다고 함. 죽고 싶다는 생각은 지나가는 정도이고 계획은 없다고 답함. 보호자 연락에 동의.",
                    "보호자 통화, 다음 주 면담",
                ),
                (
                    "보호자 통화 뒤 두 번째 면담. 수면 시간이 조금 늘었고 등교는 유지 중. 반에서 혼자 지내는 시간이 많다고 이야기함.",
                    "담임과 모둠 편성 상의, PHQ-A 재검사",
                ),
                (
                    "모둠 활동 뒤 표정이 밝아졌다고 담임이 전함. 본인도 점심을 같이 먹는 친구가 생겼다고 함.",
                    "2주 뒤 경과 확인",
                ),
            ),
        ),
        (
            "watch",
            "monitoring",
            "학업",
            (
                (
                    "학급 검사 점수가 높은 편이라 개별 면담. 시험을 앞두고 걱정이 많고 두통이 잦다고 함. 수면과 식사는 유지.",
                    "시험 뒤 다시 면담",
                ),
                ("시험이 끝나고 두통이 줄었다고 함. 공부 계획을 함께 조정함.", "한 달 뒤 경과 확인"),
            ),
        ),
    ),
    "gad_7": (
        (
            "watch",
            "open",
            "대인관계",
            (
                (
                    "학급 검사 점수가 높은 편이라 개별 면담. 발표 수업 전날 잠을 설치고 친구들의 시선이 신경 쓰인다고 함.",
                    "긴장 완화 연습, 다음 주 면담",
                ),
                ("호흡 연습을 해 보았고 발표를 마쳤다고 함. 아직 모둠 활동은 부담스럽다고 이야기함.", "GAD-7 재검사"),
            ),
        ),
        (
            "none",
            "closed",
            "진로",
            (
                (
                    "학급 검사 뒤 본인이 찾아옴. 고등학교 진학을 앞두고 막연히 불안하다고 함. 진로 정보를 함께 찾아봄.",
                    "진로 상담 교사 연계",
                ),
            ),
        ),
    ),
}


def run(bulk: int = 0) -> None:
    # 테이블을 비우기 전에 확인한다. 설치형(prod) DB는 지우지 않는다
    if not 0 <= bulk <= BULK_MAX:
        raise SystemExit(f"--bulk는 0~{BULK_MAX}명입니다.")
    if bulk and APP_ENV != "dev":
        raise SystemExit(
            "--bulk(측정용 가상 학생)는 개발 PC(APP_ENV=dev)에서만 넣습니다. 시연 서버의 화면이 달라집니다."
        )
    if APP_ENV == "prod" and os.getenv("SEED_FORCE") != "1":
        raise SystemExit(
            "APP_ENV=prod(설치형) DB에는 seed를 돌리지 않습니다. 표를 전부 비웁니다. 정말 필요하면 SEED_FORCE=1 과 함께."
        )
    if APP_ENV != "dev" and DEMO_PASSWORD in ("", "maum1234!"):
        raise SystemExit("APP_ENV가 dev가 아니면 .env의 DEMO_PASSWORD를 기본값(maum1234!)이 아닌 값으로 두세요.")

    db = SessionLocal()

    # 외래 키로 참조하는 테이블부터 지운다
    for table in reversed(Base.metadata.sorted_tables):
        db.execute(table.delete())

    # 기본 제공 검사
    assessment_ids = sync_builtin_assessments(db)

    # 계정마다 자기 자료만 보이는지 확인할 수 있게 상담사를 두 명 만든다. 박지훈은 일정과 메모만 있다
    seoyeon = Counselor(
        email="seoyeon@school.kr",
        name="김서연",
        role="admin",
        password_hash=hash_password(DEMO_PASSWORD),
    )
    jihun = Counselor(
        email="jihun@school.kr",
        name="박지훈",
        password_hash=hash_password(DEMO_PASSWORD),
    )
    db.add_all([seoyeon, jihun])
    db.flush()  # 외래 키로 쓸 id를 받는다

    # 학교 설정
    db.add(
        SchoolSetting(
            id=1,
            name="이음중학교",
            wee="Wee클래스",
            second_term_from="09-01",
            periods=json.dumps(DEFAULT_PERIODS),
            updated_by=seoyeon.id,
            updated_at=now_kst(),
        )
    )

    # 이름을 정해 둔 학생. 반의 나머지 학생은 add_demo_school이 넣는다
    school_year = current_school_year()

    def student(
        seat: str,
        name: str,
        counselor: Counselor | None,
        *,
        birth: str | None = None,
        consent: tuple[str, str] | None = None,
    ) -> Student:
        """seat는 '2-1-07' 형식. counselor가 없으면 담당이 없는 학생이다.

        consent는 (동의일, 'student' 또는 'guardian').
        """
        grade, class_no, number = (int(part) for part in seat.split("-"))
        s = Student(
            name=name,
            school_year=school_year,
            grade=grade,
            class_no=class_no,
            number=number,
            counselor_id=counselor.id if counselor else None,
            birth_date=date.fromisoformat(birth) if birth else None,
            consent_at=date.fromisoformat(consent[0]) if consent else None,
            consent_by=consent[1] if consent else None,
        )
        db.add(s)
        return s

    # 3월 초에 받은 상담 동의. 동의일에 만 14세가 안 된 학생은 보호자가 동의했다
    s_a07 = student("2-1-07", "강하루", seoyeon, birth="2012-03-14", consent=("2026-03-04", "guardian"))
    s_a15 = student("3-1-15", "윤새봄", seoyeon, consent=("2026-03-05", "student"))
    s_b12 = student("3-2-12", "서도담", seoyeon, consent=("2026-04-20", "student"))
    s_c04 = student("1-3-04", "한이든", seoyeon, birth="2013-05-20", consent=("2026-03-06", "guardian"))
    s_d19 = student("2-4-19", "오라온", seoyeon, consent=("2026-05-11", "guardian"))
    s_b09 = student("1-2-09", "임시우", seoyeon, consent=("2026-03-06", "guardian"))
    s_b05 = student("2-2-05", "백다온", seoyeon)  # 상담 동의 확인 전
    s_c21 = student("3-3-21", "류한결", seoyeon, consent=("2026-03-05", "student"))
    student("1-1-02", "문소율", None)  # 명단에만 있는 학생
    s_c11 = student("2-3-11", "정우주", seoyeon)  # 케이스가 없는 학생
    # 정서행동특성검사 관심군
    s_a07.concern_group, s_a07.suicide_risk = "priority", True
    # 녹음 동의. 축어록을 올리려면 필요하다
    s_a07.recording_consent_at, s_a07.recording_consent_note = (
        date(2026, 8, 7),
        "수퍼비전용 녹음, 2026학년도 말까지 보관 뒤 삭제",
    )
    s_a15.concern_group = "priority"
    s_c04.concern_group = "general"
    # 연락처(모두 가상 번호)
    s_a07.phone = "010-0000-0107"
    s_a07.guardians = [
        {"relation": "어머니", "name": "강보라", "phone": "010-0000-1107"},
        {"relation": "아버지", "name": None, "phone": "010-0000-2107"},
    ]
    s_a07.agencies = [
        {
            "kind": "wee_center",
            "name": "○○교육지원청 Wee센터",
            "contact": "담당 상담사",
            "phone": "02-000-0000",
            "referred_on": "2026-06-30",
            "note": "보호자 동의 뒤 심층 상담 의뢰",
        }
    ]
    s_a15.guardians = [{"relation": "어머니", "name": None, "phone": "010-0000-1115"}]
    db.flush()

    # 케이스
    numbers: dict[int, int] = {}

    def case(
        s: Student, risk: str, status: str = "open", opened: str = "2026-05-12", closed: str | None = None
    ) -> Case:
        year = (
            datetime.fromisoformat(opened).year
            if datetime.fromisoformat(opened).month >= 3
            else datetime.fromisoformat(opened).year - 1
        )
        numbers[year] = numbers.get(year, 0) + 1
        c = Case(
            student_id=s.id,
            risk_level=risk,
            status=status,
            case_no=f"{year}-{numbers[year]:03d}",
            opened_at=datetime.fromisoformat(opened),
            closed_at=datetime.fromisoformat(closed) if closed else None,
        )
        db.add(c)
        return c

    c_a07 = case(s_a07, "crisis", opened="2026-05-12")
    case(s_a15, "crisis", opened="2026-04-02")
    case(s_b12, "elevated", opened="2026-06-10")
    case(s_c04, "elevated", opened="2026-06-24")
    case(s_d19, "watch", opened="2026-07-01")
    case(s_b09, "watch", status="monitoring", opened="2026-05-20")
    case(s_b05, "none", opened="2026-07-15")
    case(s_c21, "none", status="closed", opened="2026-03-05", closed="2026-07-20 15:00")
    db.flush()

    # 강하루의 상담일지
    notes = [
        (
            "2026-08-12 14:00",
            "학업 스트레스와 수면 문제가 이어지고 있다. 2학기 개학을 앞두고 불안감 표현이 늘었다. "
            "가족 이야기는 아직 조심스러워한다.",
            "수면 일지 확인, 개학 첫 주 체크인 검사",
        ),
        (
            "2026-07-22 15:00",
            "방학 중 생활 리듬이 많이 무너졌다. 좋아하는 그림 이야기를 할 때는 표정이 밝아진다. "
            "강점 자원으로 활용할 수 있겠다.",
            "생활 리듬 계획표 함께 작성",
        ),
        (
            "2026-06-30 14:00",
            "검사 결과를 함께 살펴봤다. 점수가 오르는 흐름을 본인도 알고 있었다. "
            "보호자 연계 상담의 필요성을 처음 꺼냈다.",
            "보호자 동의 절차 안내",
        ),
        (
            "2026-05-28 15:00",
            "라포 형성 단계. 학교생활 전반과 교우 관계 이야기. 아직 표면적인 대화에 머무르지만 "
            "약속한 시간에 스스로 찾아왔다.",
            "다음 회기에 수면, 식사 등 생활 습관 확인",
        ),
        (
            "2026-05-12 14:00",
            "첫 상담. 담임 의뢰로 시작. 최근 지각이 잦아지고 수업 중 엎드려 있는 일이 늘었다고 한다. "
            "본인은 '그냥 피곤해서'라고 말한다.",
            "정기 상담 일정 합의, 기초 선별검사 안내",
        ),
    ]
    # (방법, 시간, 상담구분)
    neis = [
        ("in_person", 45, "학업"),
        ("in_person", 45, "정신건강"),
        ("in_person", 50, "학업"),
        ("in_person", 45, "대인관계"),
        ("in_person", 45, "학업"),
    ]
    a07_notes = []
    for (held, content, plan), (method, minutes, neis_type) in zip(notes, neis):
        row = SessionNote(
            case_id=c_a07.id,
            student_id=s_a07.id,
            counselor_id=seoyeon.id,
            held_at=datetime.fromisoformat(held),
            content=content,
            next_plan=plan,
            method=method,
            minutes=minutes,
            neis_type=neis_type,
            school_year=s_a07.school_year,
            grade=s_a07.grade,
            class_no=s_a07.class_no,
        )
        db.add(row)
        a07_notes.append(row)
    db.flush()
    # 다섯 번째 상담의 축어록. 확정한 상태라 음성은 없다
    utterances = [
        ("counselor", 758.0, 761.4, "지난주에 잠은 좀 어땠어?", False),
        ("student", 762.1, 768.3, "그냥… 새벽에 자주 깨요. 개학하면 또 그럴 것 같고.", False),
        ("counselor", 769.0, 774.2, "새벽에 깨고, 개학 생각을 하면 더 걱정이 되는구나.", False),
        ("student", 775.0, 778.9, "네. 근데 엄마한테는 말 안 했어요.", True),
        ("counselor", 780.2, 783.5, "엄마한테 말하지 않은 이유가 있을까?", False),
        ("student", 784.4, 789.0, "걱정하실까 봐요. 요즘 엄마도 힘들어 보여서.", False),
        ("counselor", 790.1, 795.3, "네가 엄마를 걱정하고 있네. 힘든 걸 혼자 안고 있었구나.", False),
        ("student", 796.5, 798.0, "…네.", True),
    ]
    db.add(
        Transcript(
            note_id=a07_notes[0].id,
            counselor_id=seoyeon.id,
            source="audio",
            status="confirmed",
            progress=100,
            file_name="5회기_0812.m4a",
            audio_path=None,
            audio_seconds=2472,
            audio_deleted_at=datetime.fromisoformat("2026-08-12 16:12"),
            model_name="turbo",
            segments=[
                {"no": no, "start": start, "end": end, "speaker": speaker, "text": text, "flag": flag, "done": True}
                for no, (speaker, start, end, text, flag) in enumerate(utterances, start=1)
            ],
            transcribed_at=datetime.fromisoformat("2026-08-12 15:56"),
            confirmed_at=datetime.fromisoformat("2026-08-12 16:12"),
            confirmed_by=seoyeon.id,
        )
    )
    # 지운 상담일지
    db.add(
        SessionNote(
            case_id=c_a07.id,
            student_id=s_a07.id,
            counselor_id=seoyeon.id,
            held_at=datetime.fromisoformat("2026-06-30 14:00"),
            content="(중복 입력) 6/30 회기. 위 일지와 같은 내용을 한 번 더 올림",
            next_plan=None,
            minutes=50,
            neis_type="학업",
            school_year=s_a07.school_year,
            grade=s_a07.grade,
            class_no=s_a07.class_no,
            discarded_at=datetime.fromisoformat("2026-07-01 09:10"),
        )
    )

    # 언제 실행해도 오늘 일정이 보이도록 오늘을 기준으로 잡는다
    today = now_kst().date()

    def at(days: int, hour: int, minute: int = 0) -> datetime:
        return datetime.combine(today + timedelta(days=days), time(hour, minute))

    def schedule(
        counselor: Counselor,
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
        **neis,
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
                **neis,
            )
        )

    schedule(seoyeon, "student", -2, 10, 30, student=s_b12)  # 상담일지를 쓰지 않은 지난 일정
    schedule(seoyeon, "other", -2, 13, title="1학년 정서 예방교육", note="1-4반, 학급 단위, 5교시", status="done")
    schedule(seoyeon, "student", -1, 14, student=s_c04)
    schedule(seoyeon, "other", -1, 14, 30, title="또래관계 향상 프로그램", note="2/6회기, 8명, 6교시", status="done")
    schedule(
        seoyeon,
        "admin",
        -1,
        16,
        title="교직원 상담 연수",
        note="시청각실",
        status="done",
        neis_group="연수",
        neis_type="교직원 상담연수",
        minutes=60,
        headcount=24,
        neis_line="학생 정서 위기 신호와 의뢰 절차 연수",
    )
    schedule(seoyeon, "student", 0, 14, student=s_a07, note="검사 먼저, PHQ-A 재검사")
    schedule(seoyeon, "student", 0, 16, student=s_a15, relation="guardian", note="전화")
    schedule(
        seoyeon,
        "program",
        1,
        11,
        title="2-3반 학급 검사",
        assessment_id="gad_7",
        note="4교시 컴퓨터실, 세션 코드 발급 예정",
    )
    schedule(
        seoyeon,
        "student",
        2,
        13,
        student=s_b09,
        assessment_id="gad_7",
        note="검사 결과로 자동 등록됨",
        source="retest_rule",
    )
    schedule(seoyeon, "admin", 2, 15, 30, title="Wee센터 연계 회의", note="윤새봄 3-1-15 의뢰 건")
    schedule(
        seoyeon, "student", 7, 13, student=s_d19, assessment_id="phq_a", note="경미 → 4주 후", source="retest_rule"
    )
    schedule(
        seoyeon, "student", 9, 13, student=s_b12, assessment_id="phq_a", note="중간 → 2주 후", source="retest_rule"
    )
    schedule(jihun, "admin", 0, 15, title="1학년 담임 협의회")  # 다른 상담사의 일정은 보이면 안 된다

    # 메모
    for content in (
        "윤새봄 3-1-15 보호자 연락처 바뀜, 다시 확인하기",
        "9월 첫 주 전 학년 WHO-5 체크인 일정 잡기",
        "상담실 검사지 A4 재고 확인",
    ):
        db.add(Memo(counselor_id=seoyeon.id, content=content))
    db.add(Memo(counselor_id=seoyeon.id, content="개학 첫 주 체크인 검사 명단 정리", done_at=at(-1, 17)))
    db.add(Memo(counselor_id=jihun.id, content="1학년 담임 면담 일정 잡기"))

    # 케이스가 없는 학생의 기록
    db.add(
        SessionNote(
            case_id=None,
            student_id=s_c11.id,
            pre_intake=True,
            counselor_id=seoyeon.id,
            kind="teacher",
            held_at=at(-3, 10, 10),
            content="담임: 최근 말수가 줄고 점심을 자주 거른다고 함. 다음 주에 한 번 보기로",
            method="in_person",
            minutes=10,
            neis_type="정서발달",
            school_year=s_c11.school_year,
            grade=s_c11.grade,
            class_no=s_c11.class_no,
        )
    )

    # 검사 결과와 위기 알림. 점수는 채점 엔진으로 계산한다
    def run(
        student: Student,
        assessment_id: str,
        values: list[int],
        days_ago: int,
        hour: int = 10,
        minute: int = 0,
        mode: str = "onscreen",
        acked: bool = False,
        entered_days_ago: int | None = None,
    ) -> AssessmentRun:
        definition = db.get(Assessment, assessment_id).definition
        # 종이 검사의 시작 시각은 실시일 00:00, 끝난 시각은 입력한 때다
        started = at(-days_ago, 0) if mode == "paper" else at(-days_ago, hour, minute)
        entered = (
            at(-(days_ago if entered_days_ago is None else entered_days_ago), hour, minute)
            if mode == "paper"
            else started
        )
        responses = [
            {"no": no, "value": value, "at": (entered + timedelta(minutes=no)).isoformat()}
            for no, value in enumerate(values, start=1)
        ]
        result = score(definition, responses)
        r = AssessmentRun(
            student_id=student.id,
            assessment_id=assessment_id,
            mode=mode,
            responses=responses,
            total_score=result.total,
            band_label=result.band_label,
            crisis_flag=result.crisis,
            started_at=started,
            finished_at=entered + timedelta(minutes=len(values) + 1),
        )
        db.add(r)
        db.flush()
        for no in result.crisis_items:
            value = responses[no - 1]["value"]
            label = next(option["label"] for option in definition["scale"] if option["value"] == value)
            when = entered + timedelta(minutes=no + 1)
            db.add(
                RiskAlert(
                    student_id=student.id,
                    run_id=r.id,
                    item_no=no,
                    source="assessment_item",
                    detail=f"{definition['name']} {no}번 문항 {label}({value}점){administered_suffix(r)}",
                    created_at=when,
                    acknowledged_by=seoyeon.id if acked else None,
                    acknowledged_at=when + timedelta(minutes=19) if acked else None,
                )
            )
        return r

    run(s_a07, "phq_a", [2, 2, 1, 1, 1, 1, 1, 0, 0], 160, 14)  # 9점(경미)
    run(s_a07, "phq_a", [2, 2, 2, 1, 1, 1, 1, 2, 0], 101, 14)  # 12점(중간)
    run(s_a07, "phq_a", [2, 2, 2, 2, 2, 1, 1, 2, 0], 52, 14)  # 14점(중간)
    # 오늘 17점. 9번 문항이 1점이라 위기 알림이 생긴다. 아직 그 시각이 되지 않았으면 어제로 둔다
    run(s_a07, "phq_a", [2, 3, 3, 2, 1, 2, 1, 2, 1], 0 if now_kst().time() >= time(9, 12) else 1, 9, 2)
    run(s_a15, "phq_a", [3, 3, 3, 2, 2, 2, 2, 2, 2], 8, 11, acked=True)  # 21점(심함), 위기 알림
    run(s_b12, "phq_a", [2, 2, 2, 1, 1, 2, 1, 2, 0], 5, 10)  # 13점(중간)
    run(s_c04, "gad_7", [2, 2, 2, 1, 1, 2, 1], 9, 10)  # 11점(중간)
    run(s_d19, "phq_a", [1, 1, 1, 1, 1, 1, 1, 0, 0], 12, 10)  # 7점(경미)
    run(s_b09, "gad_7", [1, 1, 1, 1, 1, 1, 0], 26, 10)  # 6점(경미)
    # 2점(정상), 종이 검사
    run(s_b05, "gad_7", [1, 1, 0, 0, 0, 0, 0], 20, 10, mode="paper", entered_days_ago=17)
    run(s_c21, "phq_a", [1, 1, 1, 0, 0, 0, 0, 0, 0], 29, 10)  # 3점(정상)
    demo = add_demo_school(db, seoyeon, today)
    past = add_past_students(db, seoyeon, school_year)
    # 지난해의 자리
    add_earlier_seats(
        db,
        school_year - 1,
        ((s_a07, "1-1-05"), (s_a15, "2-2-14"), (s_b12, "2-2-11"), (s_d19, "1-3-20"), (s_c21, "2-1-22")),
    )
    made = add_bulk_school(db, seoyeon, jihun, bulk, today) if bulk else None

    db.commit()

    print(
        f"상담사 {db.query(Counselor).count()}명, "
        f"학생 {db.query(Student).count()}명, "
        f"케이스 {db.query(Case).count()}건, "
        f"상담일지 {db.query(SessionNote).filter(SessionNote.discarded_at.is_(None)).count()}건(지운 일지 {db.query(SessionNote).filter(SessionNote.discarded_at.isnot(None)).count()}건) 생성 완료"
    )
    print(f"기본 제공 검사 {len(assessment_ids)}종: {', '.join(assessment_ids)}")
    print(
        f"일정 {db.query(ScheduleItem).count()}건, 메모 {db.query(Memo).count()}건, 검사 결과 {db.query(AssessmentRun).count()}건, 위기 알림 {db.query(RiskAlert).count()}건 (오늘 {today} 기준)"
    )
    print(
        "데모 계정: seoyeon@school.kr / jihun@school.kr"
        + (f" (비밀번호: {DEMO_PASSWORD})" if APP_ENV == "dev" else " (비밀번호: .env의 DEMO_PASSWORD 값)")
    )
    print(
        f"{seoyeon.name} 담당 학생 수: {db.query(Student).filter(Student.counselor_id == seoyeon.id).count()}명, "
        f"명단에만 있는 학생(담당 없음): {db.query(Student).filter(Student.counselor_id.is_(None)).count()}명"
    )
    print(
        f"시연 학교: 반 명단 {demo['seats']}자리, 학급 실시 {len(DEMO_SCREENINGS)}회에 {demo['joined']}명 참여, 그 뒤 상담으로 이어진 학생 {demo['cases']}명"
    )
    print(f"지난 학생(전출, 졸업) {past}명: 학생 목록의 '지난 학생'에서 보인다")
    if made:
        print(
            f"측정용 가상 학생 {made['owner'] + made['other'] + made['none']}명 포함: {seoyeon.name} {made['owner']}, {jihun.name} {made['other']}, 담당 없음 {made['none']}, "
            f"케이스 {made['cases']}건, 미확인 '확인 권장' 알림 {made['check_alerts']}건"
        )
    db.close()


def add_earlier_seats(db: Session, year: int, seats: tuple[tuple[Student, str], ...]) -> None:
    """지난 학년도의 학적 줄을 넣는다. 자리는 '1-1-05' 형식."""
    db.flush()
    for student, code in seats:
        grade, class_no, number = (int(part) for part in code.split("-"))
        db.execute(
            StudentEnrollment.__table__.insert().values(
                student_id=student.id, school_year=year, grade=grade, class_no=class_no, number=number
            )
        )


def add_past_students(db: Session, owner: Counselor, year: int) -> int:
    """전출한 학생과 졸업한 학생을 한 명씩 넣는다."""
    people = (
        # (자리, 이름, 학년도, 학적, 끝난 날, 상담 동의, 위험도, 시작일, 종결일, 상담일지)
        (
            (2, 2, 25),
            "채은결",
            year,
            "transferred",
            date(2026, 10, 16),
            (date(2026, 3, 5), "guardian"),
            "watch",
            "2026-04-14 14:00",
            "2026-10-16 16:00",
            (
                (
                    "2026-04-14 14:00",
                    "첫 상담. 새 학년 반에서 어울릴 친구를 찾지 못했다고 함. 쉬는 시간에 혼자 있는 일이 많다고 함.",
                    "점심시간 또래 활동 안내",
                    "대인관계",
                ),
                (
                    "2026-10-16 15:00",
                    "전학을 앞둔 마지막 상담. 새 학교에 대한 걱정과 기대를 함께 이야기함. 그동안 해 온 것을 스스로 정리함.",
                    None,
                    "대인관계",
                ),
            ),
        ),
        (
            (3, 1, 12),
            "남지안",
            year - 1,
            "graduated",
            date(2026, 2, 12),
            (date(2025, 3, 6), "student"),
            "none",
            "2025-09-03 14:00",
            "2026-01-08 15:00",
            (
                (
                    "2025-09-03 14:00",
                    "첫 상담. 고등학교 진학을 앞두고 성적 걱정이 크다고 함.",
                    "공부 시간표를 함께 짜기",
                    "학업",
                ),
                ("2026-01-08 14:00", "졸업 전 종결 상담. 진학할 학교가 정해져 마음이 놓였다고 함.", None, "학업"),
            ),
        ),
    )
    for (grade, class_no, number), name, school_year, status, ended_on, (
        consent_at,
        consent_by,
    ), risk, opened, closed, notes in people:
        student = Student(
            name=name,
            school_year=school_year,
            grade=grade,
            class_no=class_no,
            number=number,
            counselor_id=owner.id,
            consent_at=consent_at,
            consent_by=consent_by,
        )
        db.add(student)
        db.flush()
        opened_at = datetime.fromisoformat(opened)
        case = Case(
            student_id=student.id,
            risk_level=risk,
            status="closed",
            case_no=next_case_no(db, opened_at),
            opened_at=opened_at,
            closed_at=datetime.fromisoformat(closed),
        )
        db.add(case)
        db.flush()
        for held, content, plan, neis_type in notes:
            db.add(
                SessionNote(
                    case_id=case.id,
                    student_id=student.id,
                    counselor_id=owner.id,
                    held_at=datetime.fromisoformat(held),
                    content=content,
                    next_plan=plan,
                    method="in_person",
                    minutes=45,
                    neis_type=neis_type,
                    school_year=school_year,
                    grade=grade,
                    class_no=class_no,
                )
            )
        set_enrollment_status(db, student, {"status": status, "ended_on": ended_on})
    return len(people)


def add_demo_school(db: Session, owner: Counselor, today: date) -> dict[str, int]:
    """시연 학교를 만든다. 3개 학년 4개 반의 명단과 학급 실시를 마친 두 반의 기록.

    난수의 시드를 고정해 항상 같은 데이터가 나온다.
    """
    rng = random.Random(2026)
    year = current_school_year()
    placed = {
        (one.grade, one.class_no, one.number): one for one in db.query(Student).filter(Student.school_year == year)
    }
    avoid = {one.name for one in placed.values()} | {one.name for one in db.query(Counselor)}

    # 반 명단. 같은 반에 같은 이름이 없게 한다
    roster: dict[tuple[int, int], list[Student]] = {}
    for grade, sizes in DEMO_CLASS_SIZES.items():
        for class_no, size in enumerate(sizes, start=1):
            members = roster.setdefault((grade, class_no), [])
            used: set[str] = set()
            for number in range(1, size + 1):
                if (grade, class_no, number) in placed:
                    continue
                name = rng.choice(BULK_SURNAMES) + rng.choice(DEMO_GIVEN)
                while name in used or name in avoid:
                    name = rng.choice(BULK_SURNAMES) + rng.choice(DEMO_GIVEN)
                used.add(name)
                members.append(
                    Student(
                        name=name, school_year=year, grade=grade, class_no=class_no, number=number, counselor_id=None
                    )
                )
    db.add_all([one for members in roster.values() for one in members])
    db.flush()

    # 학급 실시. 참여한 학생은 owner의 담당이 된다
    tests = {one.id: one for one in db.query(Assessment).filter(Assessment.id.in_([row[2] for row in DEMO_SCREENINGS]))}
    midnight = datetime.combine(today, time(0))
    hours = iter(DEMO_HOURS)
    joined = cases = 0
    for grade, class_no, test_id, days_ago, code in DEMO_SCREENINGS:
        test = tests[test_id]
        day = today - timedelta(days=days_ago)
        while day.weekday() >= 5:
            day -= timedelta(days=1)
        opened = datetime.combine(day, time(10))
        session = ClassSession(
            counselor_id=owner.id,
            assessment_id=test.id,
            school_year=year,
            grade=grade,
            class_no=class_no,
            code=code,
            expires_at=opened + timedelta(hours=3),
            closed_at=opened + timedelta(minutes=40),
            created_at=opened,
        )
        db.add(session)
        db.flush()
        members = roster[(grade, class_no)]
        absent = set(rng.sample(range(len(members)), DEMO_ABSENT))
        answered = []  # (합계, 학생, {문항 번호: 값})
        for index, one in enumerate(members):
            if index in absent:
                continue
            level = rng.choices([values for _, values in DEMO_LEVELS], weights=[weight for weight, _ in DEMO_LEVELS])[0]
            values = {
                item["no"]: 0 if test.id == "phq_a" and item["no"] == 9 else rng.choice(level)
                for item in test.definition["items"]
            }
            answered.append((sum(values.values()), one, values))
        ranked = sorted(answered, key=lambda row: (-row[0], row[1].number))
        if test.id == "phq_a":
            ranked[0][2][9] = 1  # 위기 문항(9번)에 1점을 줘서 알림을 만든다
        for index, (_, one, values) in enumerate(answered):
            started = opened + timedelta(minutes=3 + index % 4)
            responses = [
                {"no": no, "value": value, "at": (started + timedelta(minutes=no)).isoformat()}
                for no, value in values.items()
            ]
            result = score(test.definition, responses)
            run = AssessmentRun(
                student_id=one.id,
                assessment_id=test.id,
                mode="class",
                session_id=session.id,
                responses=responses,
                total_score=result.total,
                band_label=result.band_label,
                crisis_flag=result.crisis,
                started_at=started,
                finished_at=started + timedelta(minutes=len(responses) + 1),
            )
            one.counselor_id = owner.id
            db.add(run)
            db.flush()
            for no in result.crisis_items:
                label = next(option["label"] for option in test.definition["scale"] if option["value"] == values[no])
                db.add(
                    RiskAlert(
                        student_id=one.id,
                        run_id=run.id,
                        item_no=no,
                        source="assessment_item",
                        detail=f"{test.name} {no}번 문항 {label}({values[no]}점){administered_suffix(run)}",
                        created_at=run.finished_at,
                        acknowledged_by=owner.id,
                        acknowledged_at=run.finished_at + timedelta(minutes=35),
                    )
                )
        joined += len(answered)

        # 상담을 시작한 두 학생
        intake = day + timedelta(days=1)
        while intake.weekday() >= 5:
            intake += timedelta(days=1)
        for (_, one, _), (risk, status, neis_type, notes) in zip(ranked, DEMO_FOLLOWUPS[test.id]):
            opened_at = datetime.combine(intake, time(14))
            closed_at = opened_at + timedelta(days=7, hours=1) if status == "closed" else None
            case = Case(
                student_id=one.id,
                risk_level=risk,
                status=status,
                case_no=next_case_no(db, opened_at),
                opened_at=opened_at,
                closed_at=closed_at,
            )
            db.add(case)
            db.flush()
            one.consent_at, one.consent_by = intake, "guardian"
            for k, (content, plan) in enumerate(notes):
                held = opened_at + timedelta(days=7 * k)
                if held >= (closed_at or midnight):
                    break
                db.add(
                    SessionNote(
                        case_id=case.id,
                        student_id=one.id,
                        counselor_id=owner.id,
                        held_at=held,
                        content=content,
                        next_plan=plan,
                        method="in_person",
                        minutes=40,
                        neis_type=neis_type,
                        school_year=year,
                        grade=grade,
                        class_no=class_no,
                    )
                )
            if status != "closed":
                days, hour = next(hours)
                when = today + timedelta(days=days)
                while when.weekday() >= 5:
                    when += timedelta(days=1)
                db.add(
                    ScheduleItem(
                        counselor_id=owner.id,
                        student_id=one.id,
                        kind="student",
                        relation="student",
                        starts_at=datetime.combine(when, time(hour)),
                        status="planned",
                        source="manual",
                    )
                )
            cases += 1
    db.flush()
    return {
        "seats": sum(DEMO_CLASS_SIZES[grade][class_no - 1] for grade, class_no in roster),
        "joined": joined,
        "cases": cases,
    }


def add_bulk_school(db: Session, owner: Counselor, other: Counselor, total: int, today: date) -> dict[str, int]:
    """성능 측정용 학생을 total명 더 넣는다. total이 같으면 항상 같은 데이터가 나온다."""
    rng = random.Random(total)
    year = current_school_year()
    taken = {(s.grade, s.class_no, s.number) for s in db.query(Student).filter(Student.school_year == year)}
    seats = [
        (grade, class_no, number)
        for class_no in range(1, 21)
        for grade in (1, 2, 3)
        for number in range(1, 26)
        if (grade, class_no, number) not in taken
    ][:total]  # 세 학년에 고루 나눈다

    # 학생. 담당 80%, 다른 상담사 5%, 담당 없음 15%
    students = []
    for grade, class_no, number in seats:
        pick, concern = rng.random(), rng.random()
        students.append(
            Student(
                name=rng.choice(BULK_SURNAMES) + rng.choice(BULK_GIVEN),
                school_year=year,
                grade=grade,
                class_no=class_no,
                number=number,
                counselor_id=owner.id if pick < 0.8 else other.id if pick < 0.85 else None,
                suicide_risk=concern < 0.01,
                concern_group="priority" if concern < 0.025 else "general" if concern < 0.065 else None,
            )
        )
    db.add_all(students)
    db.flush()

    # 케이스
    mine = [s for s in students if s.counselor_id == owner.id]
    rng.shuffle(mine)
    plan = [(risk, status) for risk, status, share in BULK_CASES for _ in range(round(len(mine) * share))]
    risk_of: dict[int, str] = {}  # {학생 id: 케이스 위험도}
    cases = []
    for s, (risk, status) in zip(mine, plan):
        opened = datetime.combine(today - timedelta(days=rng.randint(20, 200)), time(9))
        cases.append(
            Case(
                student_id=s.id,
                risk_level=risk,
                status=status,
                opened_at=opened,
                closed_at=opened + timedelta(days=rng.randint(10, 15), hours=6) if status == "closed" else None,
            )
        )
        s.consent_at, s.consent_by = opened.date(), "guardian"
        risk_of[s.id] = risk
    db.add_all(cases)
    db.flush()

    # 상담일지
    midnight = datetime.combine(today, time(0))
    for c in cases:
        for k in range(rng.randint(1, 5)):
            held = c.opened_at + timedelta(days=7 * k, hours=5)
            if held >= (c.closed_at or midnight):
                break
            db.add(
                SessionNote(
                    case_id=c.id,
                    student_id=c.student_id,
                    counselor_id=owner.id,
                    held_at=held,
                    content=f"측정용 가상 회기 기록 {k + 1}",
                    minutes=45,
                    neis_type="학업",
                )
            )

    # 검사
    tests = {one.id: one for one in db.query(Assessment).filter(Assessment.id.in_(("phq_a", "gad_7")))}
    calm = [s for s in mine if risk_of.get(s.id) != "crisis"]
    skippers = {s.id for s in rng.sample(calm, min(BULK_SKIPPED, len(calm)))}
    runs = []
    for s in students:
        if s.counselor_id is None:
            continue
        risk, skip = risk_of.get(s.id, "none"), s.id in skippers
        test = tests["phq_a" if skip or risk == "crisis" or rng.random() < 0.6 else "gad_7"]
        started = datetime.combine(today - timedelta(days=3 if skip else rng.randint(3, 180)), time(10))
        responses = []
        for item in test.definition["items"]:
            at = (started + timedelta(minutes=item["no"])).isoformat()
            if test.id == "phq_a" and item["no"] == 9:
                responses.append(
                    {"no": 9, "skipped": True, "at": at}
                    if skip
                    else {"no": 9, "value": rng.randint(1, 2) if risk == "crisis" else 0, "at": at}
                )
            else:
                responses.append({"no": item["no"], "value": rng.randint(*BULK_VALUES[risk]), "at": at})
        result = score(test.definition, responses)
        runs.append(
            (
                AssessmentRun(
                    student_id=s.id,
                    assessment_id=test.id,
                    mode="onscreen",
                    responses=responses,
                    total_score=result.total,
                    band_label=result.band_label,
                    crisis_flag=result.crisis,
                    started_at=started,
                    finished_at=started + timedelta(minutes=len(responses) + 1),
                ),
                result,
                skip,
            )
        )
    db.add_all([r for r, _, _ in runs])
    db.flush()

    # 알림
    for r, result, skip in runs:
        test = tests[r.assessment_id]
        if skip:
            db.add(
                RiskAlert(
                    student_id=r.student_id,
                    run_id=r.id,
                    item_no=9,
                    source="crisis_item_skipped",
                    detail=f"{test.name} 9번 문항 무응답{administered_suffix(r)}",
                    created_at=r.finished_at,
                )
            )
        for no in result.crisis_items:
            value = r.responses[no - 1]["value"]
            label = next(option["label"] for option in test.definition["scale"] if option["value"] == value)
            db.add(
                RiskAlert(
                    student_id=r.student_id,
                    run_id=r.id,
                    item_no=no,
                    source="assessment_item",
                    detail=f"{test.name} {no}번 문항 {label}({value}점){administered_suffix(r)}",
                    created_at=r.finished_at,
                    acknowledged_by=owner.id,
                    acknowledged_at=r.finished_at + timedelta(minutes=30),
                )
            )

    # 다음 일정
    for c in cases:
        if c.status == "closed" or rng.random() >= 0.4:
            continue
        day = today + timedelta(days=rng.randint(2, 20))
        while day.weekday() >= 5:
            day += timedelta(days=1)
        db.add(
            ScheduleItem(
                counselor_id=owner.id,
                student_id=c.student_id,
                kind="student",
                relation="student",
                starts_at=datetime.combine(day, time(rng.choice(BULK_HOURS))),
                status="planned",
                source="manual",
            )
        )
    db.flush()
    return {
        "owner": len(mine),
        "other": sum(s.counselor_id == other.id for s in students),
        "none": sum(s.counselor_id is None for s in students),
        "cases": len(cases),
        "check_alerts": len(skippers),
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="가상 데이터 시드: 표를 비우고 시연 데이터를 넣는다")
    parser.add_argument(
        "--bulk",
        type=int,
        default=0,
        metavar="N",
        help="전교생 규모 측정용 가상 학생 N명을 더 넣는다 (예: 600, 개발 PC에서만)",
    )
    run(parser.parse_args().bulk)
