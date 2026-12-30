from datetime import timedelta

from sqlalchemy import text

from app.core.clock import now_kst
from app.models import AuditLog, ExternalResult, Student

ME = "test@school.kr"
OTHER = "other@school.kr"
SECRET = "SECRET-외부 해석 비밀"
BODY = {
    "test_name": "MMPI-A",
    "administered_on": "2026-09-01",
    "agency": "○○ Wee센터",
    "scores": [{"scale": "D(우울)", "value": "71"}, {"scale": "Pt(강박)", "value": "68"}],
    "summary": "우울, 강박 척도가 높음. " + SECRET,
}


def student_id_of(client, headers, code):
    rows = client.get("/api/students/roster", headers=headers).json()
    return next(row["id"] for row in rows if row["display_code"] == code)


def create(client, headers, student_id, **changes):
    response = client.post(f"/api/students/{student_id}/external-results", json={**BODY, **changes}, headers=headers)
    assert response.status_code == 201, response.text
    return response.json()


def listed(client, headers, student_id):
    response = client.get(f"/api/students/{student_id}/runs", headers=headers)
    assert response.status_code == 200, response.text
    return response.json()["external_results"]


def test_create_lists_in_history_newest_first_and_logs(client, login_as, db):
    me = login_as(ME)
    haru = student_id_of(client, me, "2-1-07")
    first = create(client, me, haru)
    assert {
        key: first[key]
        for key in ("student_id", "test_name", "administered_on", "agency", "scores", "summary", "recorded_by_name")
    } == {
        "student_id": haru,
        "test_name": "MMPI-A",
        "administered_on": "2026-09-01",
        "agency": "○○ Wee센터",
        "scores": [{"scale": "D(우울)", "value": "71"}, {"scale": "Pt(강박)", "value": "68"}],
        "summary": BODY["summary"],
        "recorded_by_name": "테스트상담사",
    }
    later = create(
        client, me, haru, test_name="JTCI", administered_on="2026-10-15", scores=[], summary=None, agency=None
    )
    rows = listed(client, me, haru)
    assert [row["id"] for row in rows] == [later["id"], first["id"]]
    assert rows[0]["scores"] == []
    assert rows[0]["summary"] is None
    assert rows[0]["agency"] is None
    actions = [row.action for row in db.query(AuditLog).filter(AuditLog.target_type == "result").all()]
    assert actions == ["create_result", "create_result"]


def test_trims_and_blank_fields_become_null(client, login_as):
    me = login_as(ME)
    haru = student_id_of(client, me, "2-1-07")
    saved = create(
        client, me, haru, test_name="  SCT ", agency="  ", summary=" \n", scores=[{"scale": " HTP ", "value": " 높음 "}]
    )
    assert (saved["test_name"], saved["agency"], saved["summary"], saved["scores"]) == (
        "SCT",
        None,
        None,
        [{"scale": "HTP", "value": "높음"}],
    )


def test_update_and_delete(client, login_as, db):
    me = login_as(ME)
    haru = student_id_of(client, me, "2-1-07")
    saved = create(client, me, haru)
    response = client.patch(
        f"/api/external-results/{saved['id']}",
        json={**BODY, "summary": "고친 요약", "scores": [{"scale": "D", "value": "60"}]},
        headers=me,
    )
    assert response.status_code == 200, response.text
    assert (response.json()["summary"], response.json()["scores"], response.json()["recorded_by_name"]) == (
        "고친 요약",
        [{"scale": "D", "value": "60"}],
        "테스트상담사",
    )
    assert listed(client, me, haru)[0]["summary"] == "고친 요약"
    assert client.delete(f"/api/external-results/{saved['id']}", headers=me).status_code == 204
    assert listed(client, me, haru) == []
    assert client.delete(f"/api/external-results/{saved['id']}", headers=me).status_code == 404
    actions = [
        row.action for row in db.query(AuditLog).filter(AuditLog.target_type == "result").order_by(AuditLog.id).all()
    ]
    assert actions == ["create_result", "update_result", "delete_result"]


def test_dates_and_lengths_are_checked(client, login_as):
    me = login_as(ME)
    haru = student_id_of(client, me, "2-1-07")
    tomorrow = (now_kst().date() + timedelta(days=1)).isoformat()
    response = client.post(
        f"/api/students/{haru}/external-results", json={**BODY, "administered_on": tomorrow}, headers=me
    )
    assert response.status_code == 422
    assert response.json()["detail"] == "실시일은 오늘 이후일 수 없습니다."
    response = client.post(
        f"/api/students/{haru}/external-results", json={**BODY, "administered_on": "0226-09-01"}, headers=me
    )
    assert response.status_code == 422
    assert (
        client.post(f"/api/students/{haru}/external-results", json={**BODY, "test_name": ""}, headers=me).status_code
        == 422
    )
    assert (
        client.post(
            f"/api/students/{haru}/external-results",
            json={**BODY, "scores": [{"scale": "D", "value": "7"}] * 41},
            headers=me,
        ).status_code
        == 422
    )
    assert (
        client.post(
            f"/api/students/{haru}/external-results", json={**BODY, "summary": "x" * 4001}, headers=me
        ).status_code
        == 422
    )
    today = now_kst().date().isoformat()
    assert (
        client.post(
            f"/api/students/{haru}/external-results", json={**BODY, "administered_on": today}, headers=me
        ).status_code
        == 201
    )


def test_only_my_students(client, login_as, db):
    me, other = login_as(ME), login_as(OTHER)
    haru = student_id_of(client, me, "2-1-07")
    saved = create(client, me, haru)
    assert client.post(f"/api/students/{haru}/external-results", json=BODY, headers=other).status_code == 404
    assert client.get(f"/api/students/{haru}/runs", headers=other).status_code == 404
    assert client.patch(f"/api/external-results/{saved['id']}", json=BODY, headers=other).status_code == 404
    assert client.delete(f"/api/external-results/{saved['id']}", headers=other).status_code == 404
    assert client.post(f"/api/students/{haru}/external-results", json=BODY).status_code == 401
    assert db.get(ExternalResult, saved["id"]) is not None


def test_recording_claims_an_unassigned_student(client, login_as, db):
    me = login_as(ME)
    free = Student(name="담당없음", school_year=now_kst().year, grade=1, class_no=9, number=1, counselor_id=None)
    db.add(free)
    db.commit()
    create(client, me, free.id)
    db.expire_all()
    assert db.get(Student, free.id).counselor_id is not None


def test_scores_and_summary_are_encrypted_at_rest(client, login_as, db):
    me = login_as(ME)
    haru = student_id_of(client, me, "2-1-07")
    saved = create(client, me, haru)
    raw = db.execute(text("SELECT scores, summary FROM external_results WHERE id = :id"), {"id": saved["id"]}).one()
    assert SECRET not in str(raw[1])
    assert "D(우울)" not in str(raw[0])
    assert listed(client, me, haru)[0]["summary"] == BODY["summary"]


def test_old_score_shape_still_lists(client, login_as, db):
    me = login_as(ME)
    haru = student_id_of(client, me, "2-1-07")
    from datetime import datetime

    db.add(
        ExternalResult(
            student_id=haru,
            test_name="MMPI-A",
            administered_at=datetime(2026, 8, 1),
            scores=[{"scale": "D", "t": 71}],
            summary=None,
            recorded_by=1,
        )
    )
    db.commit()
    rows = listed(client, me, haru)
    assert rows[0]["scores"] == [{"scale": "D", "value": "71"}]
    assert rows[0]["administered_on"] == "2026-08-01"
