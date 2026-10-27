"""가상 데이터 시드 — 화면 시안에 나오는 학생·케이스·일지·일정·메모·검사 결과·위기 알림을 DB에 넣고, 기본 제공 검사도 올린다.

실행: backend 폴더에서  python -m app.seed   (표는 먼저 alembic upgrade head로 만들어 둔다)
주의: 실행할 때마다 표 안의 데이터를 전부 지우고 새로 채운다 (개발용 DB니까 괜찮다).

"""
import os
from datetime import date, datetime, time, timedelta

from .core.clock import current_school_year, now_kst
from .core.config import APP_ENV, DEMO_PASSWORD  # 데모 계정 비밀번호는 설정에서 (시연 서버는 .env에 다른 값)
from .core.security import hash_password
from .database import Base, SessionLocal
from .models import Assessment, AssessmentRun, Case, Counselor, Memo, RiskAlert, ScheduleItem, SessionNote, Student
from .services.builtin_assessments import sync_builtin_assessments
from .services.run_summary import administered_suffix
from .services.scoring import score


def run() -> None:
    # 안전장치 둘 — 표를 비우기 전에 (P5-1 검토): 설치형(prod) DB는 seed로 지우지 않는다, demo · prod의 데모 비밀번호는 기본값이면 안 된다
    if APP_ENV == "prod" and os.getenv("SEED_FORCE") != "1":
        raise SystemExit("APP_ENV=prod(설치형) DB에는 seed를 돌리지 않습니다 — 표를 전부 비웁니다. 정말 필요하면 SEED_FORCE=1 과 함께.")
    if APP_ENV != "dev" and DEMO_PASSWORD in ("", "maum1234!"):
        raise SystemExit("APP_ENV가 dev가 아니면 .env의 DEMO_PASSWORD를 기본값(maum1234!)이 아닌 값으로 두세요.")

    db = SessionLocal()

    # 표는 Alembic이 만든다(alembic upgrade head). seed는 표 안의 데이터만 비우고 다시 채운다
    # 다른 표를 가리키는 표(자식)부터 지워야 해서, 만드는 순서(sorted_tables)를 거꾸로 돈다
    for table in reversed(Base.metadata.sorted_tables):
        db.execute(table.delete())

    # ── 기본 제공 검사 (data/assessments/*.json을 확인한 뒤 올림) ──
    assessment_ids = sync_builtin_assessments(db)

    # ── 상담사 2명 ──────────────────────────────────────────
    seoyeon = Counselor(
        email="seoyeon@school.kr", name="김서연",
        password_hash=hash_password(DEMO_PASSWORD),
    )
    jihun = Counselor(
        email="jihun@school.kr", name="박지훈",
        password_hash=hash_password(DEMO_PASSWORD),
    )
    db.add_all([seoyeon, jihun])
    db.flush()  # 여기까지를 DB에 반영해서 id를 발급받는다 (아래에서 FK로 써야 하므로)

    # ── 학생 10명 — 자리(학년-반-번호)와 가상 이름. 코드 '2-1-07'은 저장하지 않고 자리에서 계산된다 (4-9) ──
    #    이름은 전부 지어낸 것(시연 뱃지 '가상 데이터'). 실제 학생 명단은 정식으로 쓰기 전까지 어디에도 넣지 않는다
    school_year = current_school_year()

    def student(seat: str, name: str, counselor: Counselor, *, birth: str | None = None, consent: tuple[str, str] | None = None) -> Student:
        """seat = '2-1-07'. birth = 생년월일, consent = (동의일, 'student' | 'guardian') — 상담 동의 (P5-6); 없으면 '확인 전'"""
        grade, class_no, number = (int(part) for part in seat.split("-"))
        s = Student(name=name, school_year=school_year, grade=grade, class_no=class_no, number=number, counselor_id=counselor.id,
                    birth_date=date.fromisoformat(birth) if birth else None,
                    consent_at=date.fromisoformat(consent[0]) if consent else None, consent_by=consent[1] if consent else None)
        db.add(s)
        return s

    # 상담 동의 (P5-6): 3월 초 동의서 — 2012 · 2013년생은 동의일에 만 12 · 13세(14세 미만)라 보호자(법정대리인). 백다온 · 정우주는 '확인 전'(머리에 태그)
    s_a07 = student("2-1-07", "강하루", seoyeon, birth="2012-03-14", consent=("2026-03-04", "guardian"))
    s_a15 = student("3-1-15", "윤새봄", seoyeon, consent=("2026-03-05", "student"))
    s_b12 = student("3-2-12", "서도담", seoyeon, consent=("2026-04-20", "student"))
    s_c04 = student("1-3-04", "한이든", seoyeon, birth="2013-05-20", consent=("2026-03-06", "guardian"))
    s_d19 = student("2-4-19", "오라온", seoyeon, consent=("2026-05-11", "guardian"))
    s_b09 = student("1-2-09", "임시우", seoyeon, consent=("2026-03-06", "guardian"))
    s_b05 = student("2-2-05", "백다온", seoyeon)   # 상담 동의 확인 전
    s_c21 = student("3-3-21", "류한결", seoyeon, consent=("2026-03-05", "student"))
    s_a02 = student("1-1-02", "문소율", jihun, consent=("2026-03-04", "guardian"))   # 케이스 없는 학생
    student("2-3-11", "정우주", seoyeon)  # 케이스 없는 학생
    # 정서행동특성검사 관심군 (4-9-d) — 시연 화면에 뱃지 세 가지가 보이게
    s_a07.concern_group, s_a07.suicide_risk = "priority", True
    s_a15.concern_group = "priority"
    s_c04.concern_group = "general"
    db.flush()

    # ── 케이스 ─────────────────────────────────────────────
    def case(s: Student, risk: str, status: str = "open", opened: str = "2026-05-12", closed: str | None = None) -> Case:
        c = Case(student_id=s.id, risk_level=risk, status=status,
                 opened_at=datetime.fromisoformat(opened),
                 closed_at=datetime.fromisoformat(closed) if closed else None)  # 종결한 케이스는 종결 시각도 (4-5: 종결 주소가 찍는 것과 같은 모양)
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

    # ── 2-1-07 강하루의 상담 일지 5건 (케이스 상세 시안 내용 그대로) ──
    notes = [
        ("2026-08-12 14:00",
         "학업 스트레스와 수면 문제가 이어지고 있다. 2학기 개학을 앞두고 불안감 표현이 늘었다. "
         "가족 이야기는 아직 조심스러워한다.",
         "수면 일지 확인, 개학 첫 주 체크인 검사"),
        ("2026-07-22 15:00",
         "방학 중 생활 리듬이 많이 무너졌다. 좋아하는 그림 이야기를 할 때는 표정이 밝아진다 — "
         "강점 자원으로 활용할 수 있겠다.",
         "생활 리듬 계획표 함께 작성"),
        ("2026-06-30 14:00",
         "검사 결과를 함께 살펴봤다. 점수가 오르는 흐름을 본인도 알고 있었다. "
         "보호자 연계 상담의 필요성을 처음 꺼냈다.",
         "보호자 동의 절차 안내"),
        ("2026-05-28 15:00",
         "라포 형성 단계. 학교생활 전반과 교우 관계 이야기. 아직 표면적인 대화에 머무르지만 "
         "약속한 시간에 스스로 찾아왔다.",
         "다음 회기에 수면·식사 등 생활 습관 확인"),
        ("2026-05-12 14:00",
         "첫 상담. 담임 의뢰로 시작. 최근 지각이 잦아지고 수업 중 엎드려 있는 일이 늘었다고 한다. "
         "본인은 '그냥 피곤해서'라고 말한다.",
         "정기 상담 일정 합의, 기초 선별검사 안내"),
    ]
    for held, content, plan in notes:
        db.add(SessionNote(case_id=c_a07.id, counselor_id=seoyeon.id,
                           held_at=datetime.fromisoformat(held),
                           content=content, next_plan=plan))
    # 지운 일지(폐기 대기) 예시 — 같은 회기를 두 번 올렸다가 지운 것. 케이스 아래 '지운 일지 1건 보기'에 남는다 (P5-5)
    db.add(SessionNote(case_id=c_a07.id, counselor_id=seoyeon.id, held_at=datetime.fromisoformat("2026-06-30 14:00"),
                       content="(중복 입력) 6/30 회기 — 위 일지와 같은 내용을 한 번 더 올림", next_plan=None,
                       discarded_at=datetime.fromisoformat("2026-07-01 09:10")))

    # ── 일정 (대시보드 '오늘 일정' · ⑪ 주간 일정 시안) — 시연이 언제든 '오늘'에 걸리도록 오늘(한국 시간) 기준으로 잡는다 ──
    today = now_kst().date()

    def at(days: int, hour: int, minute: int = 0) -> datetime:  # 오늘로부터 days일 뒤 hour:minute
        return datetime.combine(today + timedelta(days=days), time(hour, minute))

    def schedule(counselor: Counselor, kind: str, days: int, hour: int, minute: int = 0, *, student: Student | None = None,
                 title: str | None = None, assessment_id: str | None = None, note: str | None = None,
                 status: str = "planned", source: str = "manual") -> None:
        db.add(ScheduleItem(counselor_id=counselor.id, student_id=student.id if student else None, kind=kind, title=title,
                            assessment_id=assessment_id, starts_at=at(days, hour, minute), note=note, status=status, source=source))

    # 시안의 WHO-5는 아직 기본 제공 검사가 아니라 GAD-7로 대신한다
    schedule(seoyeon, "counseling", -2, 10, 30, student=s_b12)  # 지났는데 아직 '예정' — 일지를 안 쓴 상담. 홈 '지난 일정'에 보인다 (4-7)
    schedule(seoyeon, "other", -2, 13, title="1학년 정서 예방교육", note="1-4반 · 학급 단위 · 5교시", status="done")
    schedule(seoyeon, "counseling", -1, 14, student=s_c04)  # 지난 일정 둘째 (어제)
    schedule(seoyeon, "other", -1, 14, 30, title="또래관계 향상 프로그램", note="2 / 6회기 · 8명 · 6교시", status="done")
    schedule(seoyeon, "counseling", 0, 14, student=s_a07, note="검사 먼저 — PHQ-A 재검사")  # 오늘
    schedule(seoyeon, "guardian", 0, 16, student=s_a15, note="전화")
    schedule(seoyeon, "class_test", 1, 11, title="2-3반 학급 검사", assessment_id="gad_7", note="4교시 컴퓨터실 · 세션 코드 발급 예정")  # 내일
    schedule(seoyeon, "retest", 2, 13, student=s_b09, assessment_id="gad_7", note="검사 결과로 자동 등록됨", source="retest_rule")
    schedule(seoyeon, "meeting", 2, 15, 30, title="Wee센터 연계 회의", note="3-1-15 윤새봄 의뢰 건")
    schedule(seoyeon, "retest", 7, 13, student=s_d19, assessment_id="phq_a", note="경미 → 4주 후", source="retest_rule")
    schedule(seoyeon, "retest", 9, 13, student=s_b12, assessment_id="phq_a", note="중간 → 2주 후", source="retest_rule")
    schedule(jihun, "counseling", 0, 15, student=s_a02)  # 박지훈의 일정 — 김서연 대시보드에 보이면 안 된다

    # ── 메모 (대시보드 체크 목록 시안) ──
    for content in ("3-1-15 윤새봄 보호자 연락처 바뀜 — 다시 확인하기", "9월 첫 주 전 학년 WHO-5 체크인 일정 잡기", "상담실 검사지 A4 재고 확인"):
        db.add(Memo(counselor_id=seoyeon.id, content=content))
    db.add(Memo(counselor_id=seoyeon.id, content="개학 첫 주 체크인 검사 명단 정리", done_at=at(-1, 17)))  # 끝낸 메모 하나
    db.add(Memo(counselor_id=jihun.id, content="1-1-02 문소율 담임 면담 요청"))  # 박지훈의 메모

    # ── 검사 결과 · 위기 알림 (대시보드 '최근 검사' · 알림 내역 · 추이 시안) — 오늘 기준 날짜. 점수는 채점 엔진으로 계산해 넣는다
    #    (손으로 적은 총점이 응답과 어긋나지 않게). 9번에 1점 이상이면 엔진이 위기로 보고, 알림은 응답 시각에 맞춰 넣는다
    def run(student: Student, assessment_id: str, values: list[int], days_ago: int, hour: int = 10, minute: int = 0,
            mode: str = "onscreen", acked: bool = False, entered_days_ago: int | None = None) -> AssessmentRun:
        definition = db.get(Assessment, assessment_id).definition
        # 종이 입력은 실시일(days_ago) 00:00이 시작, 상담사가 입력(채점)한 날(entered_days_ago) hour:minute이 끝 (4-2-b).
        # 화면 실시는 시작 시각부터 문항마다 1분
        started = at(-days_ago, 0) if mode == "paper" else at(-days_ago, hour, minute)
        entered = at(-(days_ago if entered_days_ago is None else entered_days_ago), hour, minute) if mode == "paper" else started
        responses = [{"no": no, "value": value, "at": (entered + timedelta(minutes=no)).isoformat()} for no, value in enumerate(values, start=1)]
        result = score(definition, responses)
        r = AssessmentRun(student_id=student.id, assessment_id=assessment_id, mode=mode, responses=responses,
                          total_score=result.total, band_label=result.band_label, crisis_flag=result.crisis,
                          started_at=started, finished_at=entered + timedelta(minutes=len(values) + 1))
        db.add(r)
        db.flush()
        for no in result.crisis_items:
            value = responses[no - 1]["value"]
            label = next(option["label"] for option in definition["scale"] if option["value"] == value)
            when = entered + timedelta(minutes=no + 1)
            db.add(RiskAlert(student_id=student.id, run_id=r.id, item_no=no, source="assessment_item",
                             detail=f"{definition['name']} {no}번 문항 · {label} ({value}점){administered_suffix(r)}", created_at=when,
                             acknowledged_by=seoyeon.id if acked else None,
                             acknowledged_at=when + timedelta(minutes=19) if acked else None))
        return r

    run(s_a07, "phq_a", [2, 2, 1, 1, 1, 1, 1, 0, 0], 160, 14)   # 9점 경미 (추이의 첫 점)
    run(s_a07, "phq_a", [2, 2, 2, 1, 1, 1, 1, 2, 0], 101, 14)   # 12점 중간
    run(s_a07, "phq_a", [2, 2, 2, 2, 2, 1, 1, 2, 0], 52, 14)    # 14점 중간
    run(s_a07, "phq_a", [2, 3, 3, 2, 1, 2, 1, 2, 1], 0, 9, 2)   # 오늘 09:02 — 17점 다소 심한 · 9번 1점 → 미확인 위기 알림 (09:12)
    run(s_a15, "phq_a", [3, 3, 3, 2, 2, 2, 2, 2, 2], 8, 11, acked=True)  # 21점 심한 · 9번 2점 → 위기 알림, 김서연 확인
    run(s_b12, "phq_a", [2, 2, 2, 1, 1, 2, 1, 2, 0], 5, 10)     # 13점 중간
    run(s_c04, "gad_7", [2, 2, 2, 1, 1, 2, 1], 9, 10)           # 11점 중간
    run(s_d19, "phq_a", [1, 1, 1, 1, 1, 1, 1, 0, 0], 12, 10)    # 7점 경미
    run(s_b09, "gad_7", [1, 1, 1, 1, 1, 1, 0], 26, 10)          # 6점 경미 (시안의 WHO-5 '보통' 자리)
    run(s_b05, "gad_7", [1, 1, 0, 0, 0, 0, 0], 20, 10, mode="paper", entered_days_ago=17)  # 2점 정상 — 종이 입력 (실시 20일 전, 사흘 뒤 입력)
    run(s_c21, "phq_a", [1, 1, 1, 0, 0, 0, 0, 0, 0], 29, 10)    # 3점 정상

    db.commit()

    # 확인 출력
    print(f"상담사 {db.query(Counselor).count()}명, "
          f"학생 {db.query(Student).count()}명, "
          f"케이스 {db.query(Case).count()}건, "
          f"상담일지 {db.query(SessionNote).filter(SessionNote.discarded_at.is_(None)).count()}건(지운 일지 {db.query(SessionNote).filter(SessionNote.discarded_at.isnot(None)).count()}건) 생성 완료")
    print(f"기본 제공 검사 {len(assessment_ids)}종: {', '.join(assessment_ids)}")
    print(f"일정 {db.query(ScheduleItem).count()}건, 메모 {db.query(Memo).count()}건, 검사 결과 {db.query(AssessmentRun).count()}건, 위기 알림 {db.query(RiskAlert).count()}건 (오늘 {today} 기준)")
    print(f"데모 계정: seoyeon@school.kr / jihun@school.kr" + (f" (비밀번호: {DEMO_PASSWORD})" if APP_ENV == "dev" else " (비밀번호: .env의 DEMO_PASSWORD 값)"))
    print(f"{seoyeon.name} 담당 학생 수: {db.query(Student).filter(Student.counselor_id == seoyeon.id).count()}명")
    print(f"{jihun.name} 담당 학생 수: {db.query(Student).filter(Student.counselor_id == jihun.id).count()}명")
    db.close()


if __name__ == "__main__":
    run()
