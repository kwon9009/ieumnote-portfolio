"""위기 알림 주소 시험 (P4 4-2): 확인 처리(누가 · 언제, 처음 것이 남음, 내 것만) · 새 알림 폴링(수와 번호만, 열람 기록 없음) ·
머리말 알림 창 목록(F2: 미확인 전부 + 확인한 것 20건씩, 홈 내역과 같은 줄, 열람 기록)."""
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
    """그 학생에게 PHQ-A를 시작해 9번에 1점 → 위기 알림 번호를 돌려준다 (제출은 하지 않는다)."""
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
    """확인하면 누가 · 언제가 남고, 대시보드 띠에서 빠지며 내역 · 결과 화면에 '확인한 사람'으로 보인다."""
    me = login_as("test@school.kr")
    alert_id, run_id = crisis_alert_for(client, me, "2-1-07")
    assert client.get("/api/dashboard", headers=me).json()["banner"]["alert"]["id"] == alert_id

    response = client.post(f"/api/alerts/{alert_id}/ack", headers=me)

    assert response.status_code == 200, response.text
    body = response.json()
    me_id = db.query(Counselor).filter(Counselor.email == "test@school.kr").one().id
    assert (body["id"], body["acknowledged_by"], body["acknowledged_by_name"], body["already_acknowledged"]) == (alert_id, me_id, "테스트상담사", False)
    assert abs(datetime.fromisoformat(body["acknowledged_at"]) - now_kst()) < timedelta(minutes=1)
    dashboard = client.get("/api/dashboard", headers=me).json()
    assert dashboard["banner"] is None
    assert dashboard["counts"]["unacked_alerts"] == 0
    [listed] = dashboard["alerts"]
    assert (listed["acknowledged_by_name"], listed["level"]) == ("테스트상담사", "crisis")  # 확인해도 알림의 '상태'는 그대로 (답이 그대로니까)
    [in_result] = client.get(f"/api/runs/{run_id}", headers=me).json()["alerts"]
    assert (in_result["acknowledged_by_name"], in_result["acknowledged_at"]) == ("테스트상담사", body["acknowledged_at"])


def test_second_acknowledgement_keeps_the_first(client, login_as, db):
    """이미 확인된 알림을 다시 확인해도 처음 사람 · 시각이 그대로 — 처음 본 기록이 중요하다."""
    me = login_as("test@school.kr")
    alert_id, _ = crisis_alert_for(client, me, "2-1-07")
    first = client.post(f"/api/alerts/{alert_id}/ack", headers=me).json()
    db.expire_all()
    db.get(RiskAlert, alert_id).acknowledged_at = datetime.fromisoformat("2026-10-01T09:00:00")  # 시각을 바꿔 두고 다시 눌러 본다
    db.commit()

    again = client.post(f"/api/alerts/{alert_id}/ack", headers=me).json()

    assert (again["already_acknowledged"], again["acknowledged_by"], again["acknowledged_at"]) == (True, first["acknowledged_by"], "2026-10-01T09:00:00")


def test_others_or_missing_alert_is_404_and_untouched(client, login_as, db):
    """남의 학생의 알림이든 없는 번호든 똑같이 404이고, 알림은 그대로 미확인."""
    other = login_as("other@school.kr")
    theirs, _ = crisis_alert_for(client, other, "1-1-02")
    me = login_as("test@school.kr")

    responses = [client.post(f"/api/alerts/{alert_id}/ack", headers=me) for alert_id in (theirs, 9999)]

    assert [r.status_code for r in responses] == [404, 404]
    assert responses[0].json() == responses[1].json() == {"detail": "알림을 찾을 수 없습니다."}
    db.expire_all()
    assert db.get(RiskAlert, theirs).acknowledged_at is None


def test_pending_counts_only_my_unacknowledged_alerts_without_an_audit_row(client, login_as, db):
    """폴링 주소: 미확인 수와 띠에 오를 가장 최근 위기 알림 번호만. 남의 것은 빼고, 답을 낮춘 알림은 '위기'에서 빠지고, 확인하면 0. 열람 기록은 남지 않는다."""
    me = login_as("test@school.kr")
    other = login_as("other@school.kr")
    crisis_alert_for(client, other, "1-1-02")  # 남의 학생 — 내 수에 들어가면 안 된다
    assert pending(client, me) == {"unacked": 0, "crisis_unacked": 0, "newest_crisis_id": None, "newest_unacked_id": None, "backup_attention": None}

    first, _ = crisis_alert_for(client, me, "2-1-07")
    second, second_run = crisis_alert_for(client, me, "3-2-12")
    assert pending(client, me) == {"unacked": 2, "crisis_unacked": 2, "newest_crisis_id": second, "newest_unacked_id": second, "backup_attention": None}

    answer(client, me, second_run, 9, 0)  # 답을 낮춤 → 확인 권장: 미확인이지만 띠엔 오르지 않는다
    assert pending(client, me) == {"unacked": 2, "crisis_unacked": 1, "newest_crisis_id": first, "newest_unacked_id": second, "backup_attention": None}  # 확인 권장도 미확인이다

    client.post(f"/api/alerts/{first}/ack", headers=me)
    assert pending(client, me) == {"unacked": 1, "crisis_unacked": 0, "newest_crisis_id": None, "newest_unacked_id": second, "backup_attention": None}

    # 검사 밖의 알림(실시 없음 — P3 키워드 감지 등)은 답으로 상태를 정할 수 없으니 '위기'로 센다
    outside = RiskAlert(student_id=student_id_of(client, me, "2-1-07"), source="keyword_gate", detail="검사 밖의 신호", created_at=now_kst())
    db.add(outside)
    db.commit()
    assert pending(client, me) == {"unacked": 2, "crisis_unacked": 1, "newest_crisis_id": outside.id, "newest_unacked_id": outside.id, "backup_attention": None}

    db.expire_all()
    assert db.query(AuditLog).filter(AuditLog.action.in_(["view_dashboard", "view_alerts"])).count() == 0  # 폴링은 열람 기록을 남기지 않는다 (결과 열람 view_run은 별개)


def test_alert_list_shows_all_my_unacked_then_acked_with_the_home_row(client, login_as, db):
    """머리말 알림 창(F2, 피드백 ①): 미확인은 전부(최근 것부터) · 확인한 것은 한 장 · 남의 학생 것은 빠진다.
    줄은 홈 알림 내역과 같은 모양 · 같은 상태 계산(답을 낮추면 '확인 권장 · 답 바뀜'). 열 때마다 열람 기록 한 줄(view_alerts)."""
    me = login_as("test@school.kr")
    other = login_as("other@school.kr")
    crisis_alert_for(client, other, "1-1-02")  # 남의 학생 — 내 창에 나오면 안 된다
    first, _ = crisis_alert_for(client, me, "2-1-07")
    second, second_run = crisis_alert_for(client, me, "3-2-12")
    third, _ = crisis_alert_for(client, me, "2-1-07")
    answer(client, me, second_run, 9, 0)  # 답을 낮춤 → 확인 권장(답 바뀜), 여전히 미확인
    client.post(f"/api/alerts/{first}/ack", headers=me)

    body = alerts_page(client, me)

    assert [row["id"] for row in body["unacked"]] == [third, second]
    assert [row["id"] for row in body["acked"]] == [first]
    assert body["more"] is False
    assert body["acked"][0]["acknowledged_by_name"] == "테스트상담사"
    assert next(row for row in body["unacked"] if row["id"] == second)["level"] == "check"
    home = {row["id"]: row for row in client.get("/api/dashboard", headers=me).json()["alerts"]}
    assert all(row == home[row["id"]] for row in body["unacked"] + body["acked"])  # 홈 내역과 같은 줄 (학생 코드 · 이름 · 케이스 · 상태 · 확인한 사람)
    db.expire_all()
    assert db.query(AuditLog).filter(AuditLog.action == "view_alerts").count() == 1


def test_alert_list_pages_acknowledged_alerts_by_time_then_number(client, login_as, db):
    """확인한 알림은 20건씩 — 앞 장의 마지막 번호로 이어 받는다. 만든 시각이 같으면 번호가 큰 것이 먼저(홈과 같은 순서)라
    같은 시각의 알림이 장 경계에 걸쳐도 빠지거나 겹치지 않는다. '더 보기'에는 미확인이 다시 오지 않고, 부를 때마다 열람 기록 한 줄."""
    me = login_as("test@school.kr")
    me_id = db.query(Counselor).filter(Counselor.email == "test@school.kr").one().id
    student = student_id_of(client, me, "2-1-07")
    base = now_kst().replace(microsecond=0)
    for i in range(25):  # 확인한 알림 25건 — 18번째부터 7건은 같은 시각이라 20번째 경계가 그 안에 걸린다
        created = base - timedelta(minutes=min(i, 18))
        db.add(RiskAlert(student_id=student, source="keyword_gate", detail=f"신호 {i}", created_at=created, acknowledged_by=me_id, acknowledged_at=base))
    db.add(RiskAlert(student_id=student, source="keyword_gate", detail="아직 미확인", created_at=base - timedelta(days=3)))
    db.commit()
    acked_order = [alert.id for alert in db.query(RiskAlert).filter(RiskAlert.acknowledged_at.is_not(None))
                   .order_by(RiskAlert.created_at.desc(), RiskAlert.id.desc()).all()]

    first = alerts_page(client, me)
    assert [row["detail"] for row in first["unacked"]] == ["아직 미확인"]  # 오래된 미확인도 맨 위에 — 확인한 알림 뒤로 묻히지 않는다
    assert ([row["id"] for row in first["acked"]], first["more"]) == (acked_order[:20], True)
    second = alerts_page(client, me, before=first["acked"][-1]["id"])
    assert (second["unacked"], [row["id"] for row in second["acked"]], second["more"]) == ([], acked_order[20:], False)
    db.expire_all()
    assert db.query(AuditLog).filter(AuditLog.action == "view_alerts").count() == 2


def test_alert_list_cursor_must_be_my_alert(client, login_as, db):
    """이어 받기의 기준 번호도 내 학생의 알림이어야 한다 — 남의 것이든 없는 번호든 같은 404, 0 이하는 422. 열람 기록은 남지 않는다."""
    other = login_as("other@school.kr")
    theirs, _ = crisis_alert_for(client, other, "1-1-02")
    me = login_as("test@school.kr")

    responses = [client.get(f"/api/alerts?before={number}", headers=me) for number in (theirs, 9999)]

    assert [r.status_code for r in responses] == [404, 404]
    assert responses[0].json() == responses[1].json() == {"detail": "알림을 찾을 수 없습니다."}
    assert client.get("/api/alerts?before=0", headers=me).status_code == 422
    db.expire_all()
    assert db.query(AuditLog).filter(AuditLog.action == "view_alerts").count() == 0
