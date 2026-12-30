from datetime import datetime, time, timedelta

import pytest

from app.core.clock import now_kst
from app.models import AuditLog, Counselor, Memo, RiskAlert, ScheduleItem
from app.services.builtin_assessments import sync_builtin_assessments


@pytest.fixture(autouse=True)
def builtin_assessments(db):
    """기본 제공 검사를 넣는다."""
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
    """검사를 시작해 답을 저장하고 제출한다."""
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
    """오늘부터 days일 뒤의 hour:minute."""
    return datetime.combine(now_kst().date() + timedelta(days=days), time(hour, minute))


def add_schedule(db, counselor_id, kind, starts_at, student_id=None, status="planned", **extra):
    item = ScheduleItem(
        counselor_id=counselor_id, kind=kind, starts_at=starts_at, student_id=student_id, status=status, **extra
    )
    db.add(item)
    db.commit()
    return item.id


def add_alert(db, student_id, created_at, acknowledged_by=None):
    """실시와 연결되지 않은 알림."""
    alert = RiskAlert(
        student_id=student_id,
        source="assessment_item",
        detail="시험용 알림",
        created_at=created_at,
        acknowledged_by=acknowledged_by,
        acknowledged_at=created_at if acknowledged_by else None,
    )
    db.add(alert)
    db.commit()
    return alert.id


def test_dashboard_requires_login(client):
    assert client.get("/api/dashboard").status_code == 401


def test_students_are_mine_in_risk_order(client, login_as):
    me = login_as("test@school.kr")
    other = login_as("other@school.kr")

    mine = dashboard(client, me)
    theirs = dashboard(client, other)

    assert [row["display_code"] for row in mine["students"]] == ["2-1-07", "3-2-12", "1-2-09", "3-3-21", "2-3-11"]
    assert [row["display_code"] for row in theirs["students"]] == ["1-1-02"]
    assert mine["today"] == now_kst().date().isoformat()


def student_at(db, seat):
    """자리('2-3-11')로 학생을 찾는다."""
    from app.models import Student

    grade, class_no, number = (int(part) for part in seat.split("-"))
    return db.query(Student).filter_by(grade=grade, class_no=class_no, number=number).one()


def test_band_counts_follow_the_table_order(client, login_as, db):
    me = login_as("test@school.kr")
    counts = dashboard(client, me)["counts"]
    assert (counts["suicide_outside"], counts["priority_outside"]) == (0, 0)

    student_at(db, "2-3-11").suicide_risk = True
    student_at(db, "2-3-11").concern_group = "priority"
    student_at(db, "3-3-21").concern_group = "priority"
    student_at(db, "2-1-07").suicide_risk = True
    student_at(db, "3-2-12").concern_group = "priority"
    student_at(db, "1-1-02").suicide_risk = True
    db.commit()

    data = dashboard(client, me)
    assert (data["counts"]["suicide_outside"], data["counts"]["priority_outside"]) == (1, 1)
    assert [row["display_code"] for row in data["students"]][3:5] == ["2-3-11", "3-3-21"]


def test_home_counts_do_not_mention_unassigned_students(client, login_as, db):
    from app.core.clock import current_school_year
    from app.models import Student

    db.add(
        Student(
            name="명단만",
            school_year=current_school_year(),
            grade=1,
            class_no=8,
            number=1,
            counselor_id=None,
            concern_group="priority",
            suicide_risk=True,
        )
    )
    db.commit()

    counts = dashboard(client, login_as("test@school.kr"))["counts"]

    assert set(counts) == {"suicide_outside", "priority_outside", "unacked_alerts", "newest_unacked_id"}
    assert (counts["suicide_outside"], counts["priority_outside"]) == (0, 0)


def test_latest_run_last_note_and_next_schedule(client, login_as, db):
    me = login_as("test@school.kr")
    me_id = counselor_id_of(db, "test@school.kr")
    a07 = student_id_of(client, me, "2-1-07")
    submit_run(client, me, "2-1-07", [1, 1, 1, 0, 0, 0, 0, 0, 0])
    add_schedule(db, me_id, "student", at(-1, 10), student_id=a07, status="done")
    add_schedule(db, me_id, "student", at(0, 0, 1), student_id=a07)
    add_schedule(db, me_id, "student", at(3, 14), student_id=a07)
    add_schedule(db, me_id, "student", at(1, 13), student_id=a07, assessment_id="phq_a")
    add_schedule(db, me_id, "student", at(0, 23, 59), student_id=a07, status="cancelled")
    add_schedule(db, me_id, "student", at(0, 23, 58), student_id=a07, status="done")

    row = next(row for row in dashboard(client, me)["students"] if row["display_code"] == "2-1-07")
    assert (
        row["latest_run"]["assessment_name"],
        row["latest_run"]["total_score"],
        row["latest_run"]["band_label"],
        row["latest_run"]["max_score"],
    ) == ("PHQ-A", 3, "정상 수준", 27)
    assert row["latest_run"]["finished_at"] is not None
    assert row["last_note_at"] == "2026-08-12T14:00:00"
    assert row["next_schedule_at"] == at(1, 13).isoformat()

    start_run(client, me, "2-1-07", "gad_7")
    row = next(row for row in dashboard(client, me)["students"] if row["display_code"] == "2-1-07")
    assert (
        row["latest_run"]["assessment_name"],
        row["latest_run"]["total_score"],
        row["latest_run"]["finished_at"],
    ) == ("GAD-7", None, None)

    no_run = next(row for row in dashboard(client, me)["students"] if row["display_code"] == "2-3-11")
    assert (no_run["latest_run"], no_run["last_note_at"], no_run["next_schedule_at"]) == (None, None, None)


def test_banner_shows_the_newest_unacknowledged_crisis_and_counts_the_rest(client, login_as, db):
    me = login_as("test@school.kr")
    assert dashboard(client, me)["banner"] is None

    submit_run(client, me, "2-1-07", [0, 0, 0, 0, 0, 0, 0, 0, 1])
    banner = dashboard(client, me)["banner"]
    assert (
        banner["alert"]["display_code"],
        banner["alert"]["name"],
        banner["alert"]["level"],
        banner["alert"]["acknowledged_by_name"],
        banner["more"],
    ) == ("2-1-07", "강하루", "crisis", None, 0)

    submit_run(client, me, "3-2-12", [0, 0, 0, 0, 0, 0, 0, 0, 2])
    banner = dashboard(client, me)["banner"]
    assert (banner["alert"]["display_code"], banner["more"]) == ("3-2-12", 1)

    me_id = counselor_id_of(db, "test@school.kr")
    b12_alert = db.query(RiskAlert).filter(RiskAlert.student_id == student_id_of(client, me, "3-2-12")).one()
    b12_alert.acknowledged_by, b12_alert.acknowledged_at = me_id, now_kst()
    db.commit()
    body = dashboard(client, me)
    assert (body["banner"]["alert"]["display_code"], body["banner"]["more"]) == ("2-1-07", 0)
    acked = next(alert for alert in body["alerts"] if alert["display_code"] == "3-2-12")
    assert (acked["acknowledged_by_name"], acked["level"]) == ("테스트상담사", "crisis")

    # 위기 응답을 낮은 답으로 바꾸면 확인 권장이 되어 띠에 오르지 않는다
    run_id = start_run(client, me, "1-2-09")
    answer(client, me, run_id, 9, 1)
    answer(client, me, run_id, 9, 0)
    body = dashboard(client, me)
    lowered = next(alert for alert in body["alerts"] if alert["display_code"] == "1-2-09")
    assert (lowered["level"], lowered["answer_changed"], body["banner"]["alert"]["display_code"]) == (
        "check",
        True,
        "2-1-07",
    )
    assert body["counts"]["unacked_alerts"] == 2
    assert body["counts"]["newest_unacked_id"] == lowered["id"]


def test_alerts_are_newest_first_capped_and_only_mine(client, login_as, db):
    me = login_as("test@school.kr")
    a07 = student_id_of(client, me, "2-1-07")
    others_student = student_id_of(client, login_as("other@school.kr"), "1-1-02")
    ids = [add_alert(db, a07, at(0, 9) + timedelta(minutes=i)) for i in range(22)]
    add_alert(db, others_student, at(0, 12))

    body = dashboard(client, me)

    assert [alert["id"] for alert in body["alerts"]] == ids[::-1][:20]
    assert (body["banner"]["alert"]["id"], body["banner"]["more"]) == (ids[-1], 21)
    assert body["counts"]["unacked_alerts"] == 22
    assert body["counts"]["newest_unacked_id"] == ids[-1]
    assert all(alert["display_code"] == "2-1-07" for alert in body["alerts"])


def test_schedule_is_today_and_tomorrow_only_mine_not_cancelled(client, login_as, db):
    me = login_as("test@school.kr")
    me_id = counselor_id_of(db, "test@school.kr")
    other_id = counselor_id_of(db, "other@school.kr")
    a07 = student_id_of(client, me, "2-1-07")
    add_schedule(db, me_id, "student", at(-1, 10), student_id=a07, status="done")
    tomorrow = add_schedule(
        db, me_id, "program", at(1, 11), title="2-3반 학급 검사", assessment_id="gad_7", note="4교시 컴퓨터실"
    )
    today = add_schedule(db, me_id, "student", at(0, 14), student_id=a07, note="검사 먼저")
    add_schedule(db, me_id, "admin", at(0, 16), title="취소된 회의", status="cancelled")
    later_retest = add_schedule(db, me_id, "student", at(2, 13), student_id=a07, assessment_id="phq_a")
    far_done = add_schedule(db, me_id, "student", at(30, 10), student_id=a07, status="done")
    add_schedule(db, me_id, "admin", at(5, 10), title="취소된 회의", status="cancelled")
    add_schedule(db, other_id, "student", at(0, 15))
    add_schedule(db, other_id, "student", at(3, 15))

    body = dashboard(client, me)
    schedule = body["schedule"]

    assert [item["id"] for item in schedule] == [today, tomorrow]
    assert [item["id"] for item in body["later"]] == [later_retest, far_done]
    assert (
        schedule[0]["student"]["display_code"],
        schedule[0]["student"]["name"],
        schedule[0]["kind"],
        schedule[0]["note"],
        schedule[0]["assessment_name"],
    ) == ("2-1-07", "강하루", "student", "검사 먼저", None)
    assert (
        schedule[1]["student"],
        schedule[1]["title"],
        schedule[1]["assessment_name"],
        schedule[1]["assessment_id"],
    ) == (None, "2-3반 학급 검사", "GAD-7", "gad_7")


def test_overdue_is_past_planned_within_two_weeks(client, login_as, db):
    me = login_as("test@school.kr")
    me_id = counselor_id_of(db, "test@school.kr")
    other_id = counselor_id_of(db, "other@school.kr")
    a07 = student_id_of(client, me, "2-1-07")
    old = add_schedule(db, me_id, "student", at(-14, 0), student_id=a07)
    yesterday = add_schedule(db, me_id, "student", at(-1, 14), student_id=a07, relation="guardian")
    add_schedule(db, me_id, "student", at(-15, 23, 59), student_id=a07)
    add_schedule(db, me_id, "admin", at(-2, 11), title="지난 회의")
    add_schedule(db, me_id, "student", at(-1, 9), student_id=a07, status="done")
    add_schedule(db, me_id, "admin", at(-1, 11), title="취소된 회의", status="cancelled")
    today_early = add_schedule(db, me_id, "student", at(0, 0, 1), student_id=a07)
    add_schedule(db, other_id, "student", at(-1, 10))

    body = dashboard(client, me)

    assert [item["id"] for item in body["overdue"]] == [old, yesterday]
    assert [item["id"] for item in body["schedule"]] == [today_early]


def test_memos_are_mine_open_first_then_done(client, login_as, db):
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
    me = login_as("test@school.kr")

    dashboard(client, me)

    db.expire_all()
    [log] = db.query(AuditLog).filter(AuditLog.action == "view_dashboard").all()
    assert (log.target_type, log.target_id, log.counselor_id) == (
        "counselor",
        counselor_id_of(db, "test@school.kr"),
        counselor_id_of(db, "test@school.kr"),
    )


def start_paper(client, headers, code, administered_on=None, assessment_id="gad_7"):
    body = {"student_id": student_id_of(client, headers, code), "assessment_id": assessment_id, "mode": "paper"}
    if administered_on is not None:
        body["administered_on"] = administered_on
    return client.post("/api/runs", json=body, headers=headers).json()["id"]


def latest_run_of(client, headers, code):
    row = next(row for row in dashboard(client, headers)["students"] if row["display_code"] == code)
    return row["latest_run"]["id"], row["latest_run"]["assessment_name"]


def test_alerts_carry_the_case_id_for_the_band_link(client, login_as):
    me = login_as("test@school.kr")
    a07 = next(row for row in client.get("/api/students", headers=me).json() if row["display_code"] == "2-1-07")
    run_id = start_run(client, me, "2-1-07")
    answer(client, me, run_id, 9, 1)
    c11_run = start_run(client, me, "2-3-11")
    answer(client, me, c11_run, 9, 2)

    body = dashboard(client, me)

    assert body["banner"]["alert"]["case_id"] == a07["latest_case"]["id"] or body["banner"]["alert"]["case_id"] is None
    by_code = {alert["display_code"]: alert for alert in body["alerts"]}
    assert by_code["2-1-07"]["case_id"] == a07["latest_case"]["id"]
    assert by_code["2-3-11"]["case_id"] is None


def test_latest_run_follows_the_administered_date(client, login_as):
    me = login_as("test@school.kr")
    screen = submit_run(client, me, "2-1-07", [0, 0, 0, 0, 0, 0, 0, 0, 0])
    january_paper = start_paper(client, me, "2-1-07", "2026-01-10")

    assert latest_run_of(client, me, "2-1-07") == (screen, "PHQ-A")
    assert january_paper != screen

    today_paper = start_paper(client, me, "2-1-07")

    assert latest_run_of(client, me, "2-1-07") == (today_paper, "GAD-7")


def test_overdue_keeps_items_done_today_greyed(client, login_as, db):
    me = login_as("test@school.kr")
    me_id = counselor_id_of(db, "test@school.kr")
    a07 = student_id_of(client, me, "2-1-07")
    planned = add_schedule(db, me_id, "student", at(-2, 10), student_id=a07)
    done_now = add_schedule(db, me_id, "student", at(-1, 14), student_id=a07)
    add_schedule(
        db, me_id, "student", at(-3, 9), student_id=a07, relation="guardian", status="done", done_at=at(-1, 18)
    )
    add_schedule(db, me_id, "student", at(-4, 9), student_id=a07, status="done")

    assert client.patch(f"/api/schedule/{done_now}", json={"status": "done"}, headers=me).status_code == 200
    assert [(item["id"], item["status"]) for item in dashboard(client, me)["overdue"]] == [
        (planned, "planned"),
        (done_now, "done"),
    ]

    assert client.patch(f"/api/schedule/{done_now}", json={"status": "planned"}, headers=me).status_code == 200
    assert [(item["id"], item["status"]) for item in dashboard(client, me)["overdue"]] == [
        (planned, "planned"),
        (done_now, "planned"),
    ]
