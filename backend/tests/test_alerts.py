from datetime import datetime, timedelta

import pytest

from app.core.clock import now_kst
from app.models import AuditLog, Counselor, RiskAlert
from app.services.builtin_assessments import sync_builtin_assessments


@pytest.fixture(autouse=True)
def builtin_assessments(db):
    sync_builtin_assessments(db)
    db.commit()


def student_id_of(client, headers, code):
    rows = client.get("/api/students", headers=headers).json()
    return next(row["id"] for row in rows if row["display_code"] == code)


def start_run(client, headers, code, assessment_id="phq_a"):
    body = {"student_id": student_id_of(client, headers, code), "assessment_id": assessment_id, "mode": "onscreen"}
    return client.post("/api/runs", json=body, headers=headers).json()["id"]


def answer(client, headers, run_id, no, value):
    assert client.put(f"/api/runs/{run_id}/answers/{no}", json={"value": value}, headers=headers).status_code == 204


def crisis_alert_for(client, headers, code):
    """PHQ-A 9번에 1점으로 답해 위기 알림을 만들고 그 번호를 돌려준다."""
    run_id = start_run(client, headers, code)
    answer(client, headers, run_id, 9, 1)
    body = client.get(f"/api/runs/{run_id}", headers=headers).json()
    [alert] = body["alerts"]
    return alert["id"], run_id


def alerts_page(client, headers, before=None):
    response = client.get("/api/alerts" if before is None else f"/api/alerts?before={before}", headers=headers)
    assert response.status_code == 200, response.text
    return response.json()


def pending(client, headers):
    response = client.get("/api/alerts/pending", headers=headers)
    assert response.status_code == 200, response.text
    return response.json()


def test_alert_endpoints_require_login(client):
    assert client.post("/api/alerts/1/ack").status_code == 401
    assert client.get("/api/alerts/pending").status_code == 401
    assert client.get("/api/alerts").status_code == 401


def test_acknowledging_records_who_and_when_and_clears_the_banner(client, login_as, db):
    me = login_as("test@school.kr")
    alert_id, run_id = crisis_alert_for(client, me, "2-1-07")
    assert client.get("/api/dashboard", headers=me).json()["banner"]["alert"]["id"] == alert_id

    response = client.post(f"/api/alerts/{alert_id}/ack", headers=me)

    assert response.status_code == 200, response.text
    body = response.json()
    me_id = db.query(Counselor).filter(Counselor.email == "test@school.kr").one().id
    assert (body["id"], body["acknowledged_by"], body["acknowledged_by_name"], body["already_acknowledged"]) == (
        alert_id,
        me_id,
        "테스트상담사",
        False,
    )
    assert abs(datetime.fromisoformat(body["acknowledged_at"]) - now_kst()) < timedelta(minutes=1)
    dashboard = client.get("/api/dashboard", headers=me).json()
    assert dashboard["banner"] is None
    assert dashboard["counts"]["unacked_alerts"] == 0
    [listed] = dashboard["alerts"]
    assert (listed["acknowledged_by_name"], listed["level"]) == ("테스트상담사", "crisis")
    [in_result] = client.get(f"/api/runs/{run_id}", headers=me).json()["alerts"]
    assert (in_result["acknowledged_by_name"], in_result["acknowledged_at"]) == (
        "테스트상담사",
        body["acknowledged_at"],
    )


def test_second_acknowledgement_keeps_the_first(client, login_as, db):
    me = login_as("test@school.kr")
    alert_id, _ = crisis_alert_for(client, me, "2-1-07")
    first = client.post(f"/api/alerts/{alert_id}/ack", headers=me).json()
    db.expire_all()
    db.get(RiskAlert, alert_id).acknowledged_at = datetime.fromisoformat("2026-10-01T09:00:00")
    db.commit()

    again = client.post(f"/api/alerts/{alert_id}/ack", headers=me).json()

    assert (again["already_acknowledged"], again["acknowledged_by"], again["acknowledged_at"]) == (
        True,
        first["acknowledged_by"],
        "2026-10-01T09:00:00",
    )


def test_others_or_missing_alert_is_404_and_untouched(client, login_as, db):
    other = login_as("other@school.kr")
    theirs, _ = crisis_alert_for(client, other, "1-1-02")
    me = login_as("test@school.kr")

    responses = [client.post(f"/api/alerts/{alert_id}/ack", headers=me) for alert_id in (theirs, 9999)]

    assert [r.status_code for r in responses] == [404, 404]
    assert responses[0].json() == responses[1].json() == {"detail": "알림을 찾을 수 없습니다."}
    db.expire_all()
    assert db.get(RiskAlert, theirs).acknowledged_at is None


def test_pending_counts_only_my_unacknowledged_alerts_without_an_audit_row(client, login_as, db):
    me = login_as("test@school.kr")
    other = login_as("other@school.kr")
    crisis_alert_for(client, other, "1-1-02")
    assert pending(client, me) == {
        "unacked": 0,
        "crisis_unacked": 0,
        "newest_crisis_id": None,
        "newest_unacked_id": None,
        "backup_attention": None,
    }

    first, _ = crisis_alert_for(client, me, "2-1-07")
    second, second_run = crisis_alert_for(client, me, "3-2-12")
    assert pending(client, me) == {
        "unacked": 2,
        "crisis_unacked": 2,
        "newest_crisis_id": second,
        "newest_unacked_id": second,
        "backup_attention": None,
    }

    answer(client, me, second_run, 9, 0)
    assert pending(client, me) == {
        "unacked": 2,
        "crisis_unacked": 1,
        "newest_crisis_id": first,
        "newest_unacked_id": second,
        "backup_attention": None,
    }

    client.post(f"/api/alerts/{first}/ack", headers=me)
    assert pending(client, me) == {
        "unacked": 1,
        "crisis_unacked": 0,
        "newest_crisis_id": None,
        "newest_unacked_id": second,
        "backup_attention": None,
    }

    # 실시와 연결되지 않은 알림은 위기로 센다
    outside = RiskAlert(
        student_id=student_id_of(client, me, "2-1-07"),
        source="keyword_gate",
        detail="검사 밖의 신호",
        created_at=now_kst(),
    )
    db.add(outside)
    db.commit()
    assert pending(client, me) == {
        "unacked": 2,
        "crisis_unacked": 1,
        "newest_crisis_id": outside.id,
        "newest_unacked_id": outside.id,
        "backup_attention": None,
    }

    db.expire_all()
    assert db.query(AuditLog).filter(AuditLog.action.in_(["view_dashboard", "view_alerts"])).count() == 0


def test_alert_list_shows_all_my_unacked_then_acked_with_the_home_row(client, login_as, db):
    me = login_as("test@school.kr")
    other = login_as("other@school.kr")
    crisis_alert_for(client, other, "1-1-02")
    first, _ = crisis_alert_for(client, me, "2-1-07")
    second, second_run = crisis_alert_for(client, me, "3-2-12")
    third, _ = crisis_alert_for(client, me, "2-1-07")
    answer(client, me, second_run, 9, 0)
    client.post(f"/api/alerts/{first}/ack", headers=me)

    body = alerts_page(client, me)

    assert [row["id"] for row in body["unacked"]] == [third, second]
    assert [row["id"] for row in body["acked"]] == [first]
    assert body["more"] is False
    assert body["acked"][0]["acknowledged_by_name"] == "테스트상담사"
    assert next(row for row in body["unacked"] if row["id"] == second)["level"] == "check"
    home = {row["id"]: row for row in client.get("/api/dashboard", headers=me).json()["alerts"]}
    assert all(row == home[row["id"]] for row in body["unacked"] + body["acked"])
    db.expire_all()
    assert db.query(AuditLog).filter(AuditLog.action == "view_alerts").count() == 1


def test_alert_list_pages_acknowledged_alerts_by_time_then_number(client, login_as, db):
    me = login_as("test@school.kr")
    me_id = db.query(Counselor).filter(Counselor.email == "test@school.kr").one().id
    student = student_id_of(client, me, "2-1-07")
    base = now_kst().replace(microsecond=0)
    for i in range(25):
        created = base - timedelta(minutes=min(i, 18))
        db.add(
            RiskAlert(
                student_id=student,
                source="keyword_gate",
                detail=f"신호 {i}",
                created_at=created,
                acknowledged_by=me_id,
                acknowledged_at=base,
            )
        )
    db.add(
        RiskAlert(student_id=student, source="keyword_gate", detail="아직 미확인", created_at=base - timedelta(days=3))
    )
    db.commit()
    acked_order = [
        alert.id
        for alert in db.query(RiskAlert)
        .filter(RiskAlert.acknowledged_at.is_not(None))
        .order_by(RiskAlert.created_at.desc(), RiskAlert.id.desc())
        .all()
    ]

    first = alerts_page(client, me)
    assert [row["detail"] for row in first["unacked"]] == ["아직 미확인"]
    assert ([row["id"] for row in first["acked"]], first["more"]) == (acked_order[:20], True)
    second = alerts_page(client, me, before=first["acked"][-1]["id"])
    assert (second["unacked"], [row["id"] for row in second["acked"]], second["more"]) == ([], acked_order[20:], False)
    db.expire_all()
    assert db.query(AuditLog).filter(AuditLog.action == "view_alerts").count() == 2


def test_alert_list_cursor_must_be_my_alert(client, login_as, db):
    other = login_as("other@school.kr")
    theirs, _ = crisis_alert_for(client, other, "1-1-02")
    me = login_as("test@school.kr")

    responses = [client.get(f"/api/alerts?before={number}", headers=me) for number in (theirs, 9999)]

    assert [r.status_code for r in responses] == [404, 404]
    assert responses[0].json() == responses[1].json() == {"detail": "알림을 찾을 수 없습니다."}
    assert client.get("/api/alerts?before=0", headers=me).status_code == 422
    db.expire_all()
    assert db.query(AuditLog).filter(AuditLog.action == "view_alerts").count() == 0
