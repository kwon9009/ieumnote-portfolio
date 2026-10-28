"""대시보드 주소 시험 (P4 4-1 ①): 내 것만 · 위험도순 · 최근 검사 · 마지막 상담 · 다음 일정 · 위기 띠 · 알림 내역 · 오늘 일정 · 메모 · 열람 기록."""
from datetime import datetime, time, timedelta

import pytest

from app.core.clock import now_kst
from app.models import AuditLog, Counselor, Memo, RiskAlert, ScheduleItem
from app.services.builtin_assessments import sync_builtin_assessments


@pytest.fixture(autouse=True)
def builtin_assessments(db):
    """테스트 DB에 기본 제공 검사를 올려 둔다 (seed와 같은 함수)."""
    sync_builtin_assessments(db)
    db.commit()


def student_id_of(client, headers, code):
    rows = client.get("/api/students", headers=headers).json()
    return next(row["id"] for row in rows if row["display_code"] == code)


def counselor_id_of(db, email):
    return db.query(Counselor).filter(Counselor.email == email).one().id


def start_run(client, headers, code, assessment_id="phq_a"):
    body = {"student_id": student_id_of(client, headers, code), "assessment_id": assessment_id, "mode": "onscreen"}
    return client.post("/api/runs", json=body, headers=headers).json()["id"]


def answer(client, headers, run_id, no, value):
    assert client.put(f"/api/runs/{run_id}/answers/{no}", json={"value": value}, headers=headers).status_code == 204


def submit_run(client, headers, code, values, assessment_id="phq_a"):
    """검사를 시작해 값을 차례로 저장하고 제출한다. 실시 번호를 돌려준다."""
    run_id = start_run(client, headers, code, assessment_id)
    for no, value in enumerate(values, start=1):
        answer(client, headers, run_id, no, value)
    assert client.post(f"/api/runs/{run_id}/submit", headers=headers).status_code == 204
    return run_id


def dashboard(client, headers):
    response = client.get("/api/dashboard", headers=headers)
    assert response.status_code == 200, response.text
    return response.json()


def at(days, hour, minute=0):
    """오늘(한국 시간)로부터 days일 뒤 hour:minute."""
    return datetime.combine(now_kst().date() + timedelta(days=days), time(hour, minute))


def add_schedule(db, counselor_id, kind, starts_at, student_id=None, status="planned", **extra):
    item = ScheduleItem(counselor_id=counselor_id, kind=kind, starts_at=starts_at, student_id=student_id, status=status, **extra)
    db.add(item)
    db.commit()
    return item.id


def add_alert(db, student_id, created_at, acknowledged_by=None):
    """검사 밖의 알림(실시 없음) — 알림 내역의 개수 · 순서를 시험할 때."""
    alert = RiskAlert(student_id=student_id, source="assessment_item", detail="시험용 알림", created_at=created_at,
                      acknowledged_by=acknowledged_by, acknowledged_at=created_at if acknowledged_by else None)
    db.add(alert)
    db.commit()
    return alert.id


# ── 담당 학생 ────────────────────────────────────────────

def test_dashboard_requires_login(client):
    assert client.get("/api/dashboard").status_code == 401


def test_students_are_mine_in_risk_order(client, login_as):
    """담당 학생은 학생 목록(1-2)과 같은 순서(위험도 → 코드)이고 내 학생만."""
    me = login_as("test@school.kr")
    other = login_as("other@school.kr")

    mine = dashboard(client, me)
    theirs = dashboard(client, other)

    assert [row["display_code"] for row in mine["students"]] == ["2-1-07", "3-2-12", "1-2-09", "3-3-21", "2-3-11"]
    assert [row["display_code"] for row in theirs["students"]] == ["1-1-02"]
    assert mine["today"] == now_kst().date().isoformat()


def student_at(db, seat):
    """자리('2-3-11')로 학생 한 명 — 시험이 관심군 칸을 바꿀 때."""
    from app.models import Student
    grade, class_no, number = (int(part) for part in seat.split("-"))
    return db.query(Student).filter_by(grade=grade, class_no=class_no, number=number).one()


def test_band_counts_follow_the_table_order(client, login_as, db):
    """표 위 관심군 수 (F4-3): 진행 중 케이스가 없는 자살위험 · 우선관리군 — 표의 줄 순서와 같은 갈래(진행 중 바로 뒤의 줄).
    진행 중 케이스가 있는 학생은 관심군이어도 세지 않고(표에서 위험도 자리), 남의 학생도 세지 않는다."""
    me = login_as("test@school.kr")
    counts = dashboard(client, me)["counts"]
    assert (counts["suicide_outside"], counts["priority_outside"]) == (0, 0)

    student_at(db, "2-3-11").suicide_risk = True  # 케이스 없음 — '학생 정보'가 저장하는 자살위험 모양(우선관리군 + 자살위험), 자살위험으로 한 번만
    student_at(db, "2-3-11").concern_group = "priority"
    student_at(db, "3-3-21").concern_group = "priority"  # 종결 케이스만
    student_at(db, "2-1-07").suicide_risk = True  # 진행 중 위기 + 자살위험 — 세지 않는다(표에서 위기 자리)
    student_at(db, "3-2-12").concern_group = "priority"  # 진행 중 주의 + 우선관리군 — 세지 않는다(표에서 주의 자리)
    student_at(db, "1-1-02").suicide_risk = True  # 다른 상담사의 학생 — 세지 않는다
    db.commit()

    data = dashboard(client, me)
    assert (data["counts"]["suicide_outside"], data["counts"]["priority_outside"]) == (1, 1)
    assert [row["display_code"] for row in data["students"]][3:5] == ["2-3-11", "3-3-21"]  # 띠가 센 줄 = 표에서 진행 중 바로 뒤의 줄


def test_home_counts_unassigned_flagged_like_the_chip(client, login_as, db):
    """홈의 '담당 없는 자살위험 · 우선관리군' 수 (F4-3): 학생 목록 '담당 없음' 칩과 같은 계산(올해 · 담당 없음) — 자살위험과 우선관리군(자살위험이 아닌)을 나눠.
    누구인지 없이 수만이라 다른 상담사도 같은 수, 접수하면 빠진다. 담당 없는 학생 목록은 싣지 않으므로 list_unassigned 기록도 없다."""
    from app.core.clock import current_school_year
    from app.models import Student
    year = current_school_year()
    for name, number, group, suicide in [("일반", 1, "general", False), ("우선", 2, "priority", False), ("자살만", 3, None, True), ("없음", 4, None, False),
                                         ("자살우선", 6, "priority", True)]:
        db.add(Student(name=name, school_year=year, grade=1, class_no=8, number=number, counselor_id=None, concern_group=group, suicide_risk=suicide))
    db.add(Student(name="작년", school_year=year - 1, grade=1, class_no=8, number=5, counselor_id=None, concern_group="priority"))
    db.commit()
    me, other = login_as("test@school.kr"), login_as("other@school.kr")

    def flagged(headers):
        counts = dashboard(client, headers)["counts"]
        return counts["unassigned_suicide"], counts["unassigned_priority"]

    chip = client.get("/api/students/unassigned/counts", headers=me).json()
    assert flagged(me) == (2, 1) == (chip["suicide"], chip["urgent"] - chip["suicide"])
    assert flagged(other) == (2, 1)

    priority_id = db.query(Student).filter_by(name="우선").one().id
    assert client.post(f"/api/students/{priority_id}/cases", json={}, headers=me).status_code == 201
    assert flagged(me) == (2, 0)
    assert db.query(AuditLog).filter_by(action="list_unassigned").count() == 0


def test_latest_run_last_note_and_next_schedule(client, login_as, db):
    """최근 검사는 가장 최근에 시작한 것(제출 전이면 점수 없음), 마지막 상담은 일지 중 가장 늦은 상담 일시, 다음 일정은 앞으로 가장 가까운 것."""
    me = login_as("test@school.kr")
    me_id = counselor_id_of(db, "test@school.kr")
    a07 = student_id_of(client, me, "2-1-07")
    submit_run(client, me, "2-1-07", [1, 1, 1, 0, 0, 0, 0, 0, 0])  # 3점 정상
    add_schedule(db, me_id, "counseling", at(-1, 10), student_id=a07, status="done")  # 지난 것은 '다음'이 아니다
    add_schedule(db, me_id, "counseling", at(0, 0, 1), student_id=a07)  # 오늘 00:01 — 지났는데 아직 '예정'인 채로 남은 것도 '다음'이 아니다
    add_schedule(db, me_id, "counseling", at(3, 14), student_id=a07)
    add_schedule(db, me_id, "retest", at(1, 13), student_id=a07, assessment_id="phq_a")  # 더 가까운 것
    add_schedule(db, me_id, "counseling", at(0, 23, 59), student_id=a07, status="cancelled")  # 더 가깝지만 취소된 것 — '다음'이 아니다
    add_schedule(db, me_id, "counseling", at(0, 23, 58), student_id=a07, status="done")  # 앞당겨 끝낸 것도 아니다

    row = next(row for row in dashboard(client, me)["students"] if row["display_code"] == "2-1-07")
    assert (row["latest_run"]["assessment_name"], row["latest_run"]["total_score"], row["latest_run"]["band_label"], row["latest_run"]["max_score"]) == ("PHQ-A", 3, "정상 수준", 27)
    assert row["latest_run"]["finished_at"] is not None
    assert row["last_note_at"] == "2026-08-12T14:00:00"
    assert row["next_schedule_at"] == at(1, 13).isoformat()

    start_run(client, me, "2-1-07", "gad_7")  # 새로 시작한 검사(제출 전)가 '최근 검사'가 된다
    row = next(row for row in dashboard(client, me)["students"] if row["display_code"] == "2-1-07")
    assert (row["latest_run"]["assessment_name"], row["latest_run"]["total_score"], row["latest_run"]["finished_at"]) == ("GAD-7", None, None)

    no_run = next(row for row in dashboard(client, me)["students"] if row["display_code"] == "2-3-11")
    assert (no_run["latest_run"], no_run["last_note_at"], no_run["next_schedule_at"]) == (None, None, None)


# ── 위기 띠 · 알림 내역 ─────────────────────────────────────

def test_banner_shows_the_newest_unacknowledged_crisis_and_counts_the_rest(client, login_as, db):
    """띠는 아직 확인하지 않은 '위기' 상태 알림만: 가장 최근 1건 + 외 N건. 확인한 알림 · 답을 낮춘 알림(확인 권장)은 띠에 오르지 않고 내역에만."""
    me = login_as("test@school.kr")
    assert dashboard(client, me)["banner"] is None

    submit_run(client, me, "2-1-07", [0, 0, 0, 0, 0, 0, 0, 0, 1])  # 9번 1점 → 위기
    banner = dashboard(client, me)["banner"]
    assert (banner["alert"]["display_code"], banner["alert"]["name"], banner["alert"]["level"], banner["alert"]["acknowledged_by_name"], banner["more"]) == ("2-1-07", "강하루", "crisis", None, 0)

    submit_run(client, me, "3-2-12", [0, 0, 0, 0, 0, 0, 0, 0, 2])  # 더 최근의 위기
    banner = dashboard(client, me)["banner"]
    assert (banner["alert"]["display_code"], banner["more"]) == ("3-2-12", 1)

    # 3-2-12의 알림을 확인 처리하면 (확인 처리 주소는 4-2 — 여기선 DB에서) 띠는 다시 2-1-07
    me_id = counselor_id_of(db, "test@school.kr")
    b12_alert = db.query(RiskAlert).filter(RiskAlert.student_id == student_id_of(client, me, "3-2-12")).one()
    b12_alert.acknowledged_by, b12_alert.acknowledged_at = me_id, now_kst()
    db.commit()
    body = dashboard(client, me)
    assert (body["banner"]["alert"]["display_code"], body["banner"]["more"]) == ("2-1-07", 0)
    acked = next(alert for alert in body["alerts"] if alert["display_code"] == "3-2-12")
    assert (acked["acknowledged_by_name"], acked["level"]) == ("테스트상담사", "crisis")

    # 위기 보기를 골랐다가 낮춘 학생: 알림은 남지만 '확인 권장'이라 띠에는 오르지 않는다
    run_id = start_run(client, me, "1-2-09")
    answer(client, me, run_id, 9, 1)
    answer(client, me, run_id, 9, 0)
    body = dashboard(client, me)
    lowered = next(alert for alert in body["alerts"] if alert["display_code"] == "1-2-09")
    assert (lowered["level"], lowered["answer_changed"], body["banner"]["alert"]["display_code"]) == ("check", True, "2-1-07")
    assert body["counts"]["unacked_alerts"] == 2  # 2-1-07(위기) + 1-2-09(확인 권장) — 확인한 3-2-12는 빼고
    assert body["counts"]["newest_unacked_id"] == lowered["id"]  # 수준과 상관없이 가장 최근 미확인


def test_alerts_are_newest_first_capped_and_only_mine(client, login_as, db):
    """알림 내역은 최근 것부터 최대 20건. 띠의 '외 N건'은 20건 너머까지 센다. 남의 학생 알림은 보이지 않는다."""
    me = login_as("test@school.kr")
    a07 = student_id_of(client, me, "2-1-07")
    others_student = student_id_of(client, login_as("other@school.kr"), "1-1-02")
    ids = [add_alert(db, a07, at(0, 9) + timedelta(minutes=i)) for i in range(22)]
    add_alert(db, others_student, at(0, 12))

    body = dashboard(client, me)

    assert [alert["id"] for alert in body["alerts"]] == ids[::-1][:20]
    assert (body["banner"]["alert"]["id"], body["banner"]["more"]) == (ids[-1], 21)
    assert body["counts"]["unacked_alerts"] == 22  # 배지는 내역 20건이 아니라 전체를 센다
    assert body["counts"]["newest_unacked_id"] == ids[-1]
    assert all(alert["display_code"] == "2-1-07" for alert in body["alerts"])


# ── 일정 · 메모 ──────────────────────────────────────────

def test_schedule_is_today_and_tomorrow_only_mine_not_cancelled(client, login_as, db):
    """오늘 · 내일 일정만 시각순. 어제 · 취소한 것 · 남의 일정은 빠진다. 모레부터는 '이후 일정'(later)으로 따로. 학생 · 검사 이름이 붙는다."""
    me = login_as("test@school.kr")
    me_id = counselor_id_of(db, "test@school.kr")
    other_id = counselor_id_of(db, "other@school.kr")
    a07 = student_id_of(client, me, "2-1-07")
    add_schedule(db, me_id, "counseling", at(-1, 10), student_id=a07, status="done")
    tomorrow = add_schedule(db, me_id, "class_test", at(1, 11), title="2-3반 학급 검사", assessment_id="gad_7", note="4교시 컴퓨터실")
    today = add_schedule(db, me_id, "counseling", at(0, 14), student_id=a07, note="검사 먼저")
    add_schedule(db, me_id, "meeting", at(0, 16), title="취소된 회의", status="cancelled")
    later_retest = add_schedule(db, me_id, "retest", at(2, 13), student_id=a07, assessment_id="phq_a")  # 모레 → '이후 일정'
    far_done = add_schedule(db, me_id, "counseling", at(30, 10), student_id=a07, status="done")  # 한 달 뒤인데 완료 — 이후 일정에 흐리게(되돌리기)
    add_schedule(db, me_id, "meeting", at(5, 10), title="취소된 회의", status="cancelled")
    add_schedule(db, other_id, "counseling", at(0, 15))
    add_schedule(db, other_id, "counseling", at(3, 15))

    body = dashboard(client, me)
    schedule = body["schedule"]

    assert [item["id"] for item in schedule] == [today, tomorrow]
    assert [item["id"] for item in body["later"]] == [later_retest, far_done]  # 모레부터 시각순 — 취소 · 남의 것은 빠진다
    assert (schedule[0]["student"]["display_code"], schedule[0]["student"]["name"], schedule[0]["kind"], schedule[0]["note"], schedule[0]["assessment_name"]) == ("2-1-07", "강하루", "counseling", "검사 먼저", None)
    assert (schedule[1]["student"], schedule[1]["title"], schedule[1]["assessment_name"], schedule[1]["assessment_id"]) == (None, "2-3반 학급 검사", "GAD-7", "gad_7")


def test_overdue_is_past_planned_within_two_weeks(client, login_as, db):
    """지난 일정 = 오늘 0시 전 · 2주 안 · 아직 '예정'인 내 학생 일정(개인상담 · 보호자 상담 · 재검사, 시각순). 완료 · 취소 · 2주 넘은 것 · 오늘 것 · 남의 것 · 회의는 빠진다 (4-7)."""
    me = login_as("test@school.kr")
    me_id = counselor_id_of(db, "test@school.kr")
    other_id = counselor_id_of(db, "other@school.kr")
    a07 = student_id_of(client, me, "2-1-07")
    old = add_schedule(db, me_id, "counseling", at(-14, 0), student_id=a07)  # 2주 전 0시 — 경계, 보인다
    yesterday = add_schedule(db, me_id, "guardian", at(-1, 14), student_id=a07)
    add_schedule(db, me_id, "counseling", at(-15, 23, 59), student_id=a07)  # 그 1분 전 — 2주 넘음, 조용히 빠진다
    add_schedule(db, me_id, "meeting", at(-2, 11), title="지난 회의")  # 학생 일정이 아니다 — 지나도 안 보인다
    add_schedule(db, me_id, "counseling", at(-1, 9), student_id=a07, status="done")  # 끝낸 것
    add_schedule(db, me_id, "meeting", at(-1, 11), title="취소된 회의", status="cancelled")
    today_early = add_schedule(db, me_id, "counseling", at(0, 0, 1), student_id=a07)  # 오늘 — 지난 일정이 아니라 오늘 일정
    add_schedule(db, other_id, "counseling", at(-1, 10))

    body = dashboard(client, me)

    assert [item["id"] for item in body["overdue"]] == [old, yesterday]
    assert [item["id"] for item in body["schedule"]] == [today_early]


def test_memos_are_mine_open_first_then_done(client, login_as, db):
    """메모는 내 것만: 아직 안 한 것(오래된 순) → 끝낸 것(최근에 끝낸 순)."""
    me = login_as("test@school.kr")
    me_id = counselor_id_of(db, "test@school.kr")
    other_id = counselor_id_of(db, "other@school.kr")
    first = Memo(counselor_id=me_id, content="첫 메모")
    done_early = Memo(counselor_id=me_id, content="일찍 끝냄", done_at=at(-2, 9))
    second = Memo(counselor_id=me_id, content="둘째 메모")
    done_late = Memo(counselor_id=me_id, content="늦게 끝냄", done_at=at(-1, 9))
    db.add_all([first, done_early, second, done_late, Memo(counselor_id=other_id, content="남의 메모")])
    db.commit()

    memos = dashboard(client, me)["memos"]

    assert [memo["content"] for memo in memos] == ["첫 메모", "둘째 메모", "늦게 끝냄", "일찍 끝냄"]


def test_opening_the_dashboard_leaves_an_audit_row(client, login_as, db):
    """대시보드를 열면 열람 기록 한 줄(view_dashboard) — 담당 학생 전원의 점수가 한 화면에 나오므로."""
    me = login_as("test@school.kr")

    dashboard(client, me)

    db.expire_all()
    [log] = db.query(AuditLog).filter(AuditLog.action == "view_dashboard").all()
    assert (log.target_type, log.target_id, log.counselor_id) == ("counselor", counselor_id_of(db, "test@school.kr"), counselor_id_of(db, "test@school.kr"))


def start_paper(client, headers, code, administered_on=None, assessment_id="gad_7"):
    body = {"student_id": student_id_of(client, headers, code), "assessment_id": assessment_id, "mode": "paper"}
    if administered_on is not None:
        body["administered_on"] = administered_on
    return client.post("/api/runs", json=body, headers=headers).json()["id"]


def latest_run_of(client, headers, code):
    row = next(row for row in dashboard(client, headers)["students"] if row["display_code"] == code)
    return row["latest_run"]["id"], row["latest_run"]["assessment_name"]


def test_alerts_carry_the_case_id_for_the_band_link(client, login_as):
    """띠 · 알림 내역의 학생 코드는 케이스로 간다(4-4): 알림에 그 학생의 가장 최근 케이스 번호를 싣는다. 케이스 없는 학생이면 null."""
    me = login_as("test@school.kr")
    a07 = next(row for row in client.get("/api/students", headers=me).json() if row["display_code"] == "2-1-07")
    run_id = start_run(client, me, "2-1-07")
    answer(client, me, run_id, 9, 1)  # 위기 응답 → 알림
    c11_run = start_run(client, me, "2-3-11")
    answer(client, me, c11_run, 9, 2)

    body = dashboard(client, me)

    assert body["banner"]["alert"]["case_id"] == a07["latest_case"]["id"] or body["banner"]["alert"]["case_id"] is None  # 띠는 가장 최근 알림 (아래에서 각각 확인)
    by_code = {alert["display_code"]: alert for alert in body["alerts"]}
    assert by_code["2-1-07"]["case_id"] == a07["latest_case"]["id"]
    assert by_code["2-3-11"]["case_id"] is None


def test_latest_run_follows_the_administered_date(client, login_as):
    """'최근 검사'는 실시일(날짜) 기준 — 오늘 화면으로 실시한 검사가 있으면 그 뒤에 입력한 '지난주 종이 검사'는 최근 검사가 아니고,
    오늘 실시한 종이 검사(시작 시각 00:00)를 그 뒤에 입력하면 그것이 최근 검사다 (4-2-b, 이력과 같은 순서)."""
    me = login_as("test@school.kr")
    screen = submit_run(client, me, "2-1-07", [0, 0, 0, 0, 0, 0, 0, 0, 0])
    january_paper = start_paper(client, me, "2-1-07", "2026-01-10")

    assert latest_run_of(client, me, "2-1-07") == (screen, "PHQ-A")
    assert january_paper != screen

    today_paper = start_paper(client, me, "2-1-07")  # 실시일 생략 = 오늘

    assert latest_run_of(client, me, "2-1-07") == (today_paper, "GAD-7")


def test_overdue_keeps_items_done_today_greyed(client, login_as, db):
    """지난 일정을 오늘 완료하면 홈에서 사라지지 않고 흐리게 남는다(status done, 되돌리기) — 어제 완료한 것 · 완료 시각이 없는 옛 완료는 빠진다 (F1, 피드백 ⑪)."""
    me = login_as("test@school.kr")
    me_id = counselor_id_of(db, "test@school.kr")
    a07 = student_id_of(client, me, "2-1-07")
    planned = add_schedule(db, me_id, "counseling", at(-2, 10), student_id=a07)
    done_now = add_schedule(db, me_id, "counseling", at(-1, 14), student_id=a07)
    add_schedule(db, me_id, "guardian", at(-3, 9), student_id=a07, status="done", done_at=at(-1, 18))  # 어제 완료
    add_schedule(db, me_id, "retest", at(-4, 9), student_id=a07, status="done")  # 완료 시각 없음(이행 전)

    assert client.patch(f"/api/schedule/{done_now}", json={"status": "done"}, headers=me).status_code == 200
    assert [(item["id"], item["status"]) for item in dashboard(client, me)["overdue"]] == [(planned, "planned"), (done_now, "done")]

    assert client.patch(f"/api/schedule/{done_now}", json={"status": "planned"}, headers=me).status_code == 200
    assert [(item["id"], item["status"]) for item in dashboard(client, me)["overdue"]] == [(planned, "planned"), (done_now, "planned")]
