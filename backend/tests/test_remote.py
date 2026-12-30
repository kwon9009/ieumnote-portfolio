from datetime import timedelta

import pytest

from app.core import login_guard
from app.core.clock import now_kst
from app.core.config import LOGIN_MAX_FAILURES
from app.core.security import create_access_token, decode_access_token, decode_take_token
from app.models import AuditLog, RunCode
from app.services.builtin_assessments import sync_builtin_assessments

ME = "test@school.kr"
OTHER = "other@school.kr"


@pytest.fixture(autouse=True)
def builtin_assessments(db):
    sync_builtin_assessments(db)
    db.commit()


def student_id_of(client, headers, code="2-1-07"):
    return next(row["id"] for row in client.get("/api/students", headers=headers).json() if row["display_code"] == code)


def start(client, headers, mode="onscreen", assessment_id="gad_7"):
    response = client.post(
        "/api/runs",
        json={"student_id": student_id_of(client, headers), "assessment_id": assessment_id, "mode": mode},
        headers=headers,
    )
    assert response.status_code == 201, response.text
    return response.json()["id"]


def make_code(client, headers, run_id):
    response = client.post(f"/api/runs/{run_id}/code", headers=headers)
    assert response.status_code == 201, response.text
    return response.json()


def open_code(client, code):
    return client.post("/api/go", json={"code": code})


def take_headers(client, code):
    response = open_code(client, code)
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def test_code_is_six_digits_two_hours_and_only_for_open_onscreen_runs(client, login_as, db):
    me = login_as(ME)
    run_id = start(client, me)
    body = make_code(client, me, run_id)
    assert len(body["code"]) == 6
    assert body["code"].isdigit()
    assert body["code"][0] != "0"
    assert body["opened_at"] is None
    assert body["finished_at"] is None
    assert (body["seen_count"], body["item_count"]) == (0, 7)
    expires = now_kst() + timedelta(hours=2)
    assert abs((db.get(RunCode, 1).expires_at - expires).total_seconds()) < 60
    assert client.get(f"/api/runs/{run_id}/code", headers=me).json()["code"] == body["code"]
    paper = start(client, me, mode="paper")
    assert (
        client.post(f"/api/runs/{paper}/code", headers=me).json()["detail"]
        == "화면 실시만 다른 기기에서 열 수 있습니다."
    )
    assert client.get(f"/api/runs/{paper}/code", headers=me).status_code == 404
    other = login_as(OTHER)
    assert client.post(f"/api/runs/{run_id}/code", headers=other).status_code == 404
    assert client.post(f"/api/runs/{run_id}/code").status_code == 401
    assert [row.action for row in db.query(AuditLog).filter(AuditLog.action == "create_code").all()] == ["create_code"]


def test_student_device_opens_once_answers_and_submits(client, login_as, db):
    me = login_as(ME)
    run_id = start(client, me)
    code = make_code(client, me, run_id)["code"]
    take = take_headers(client, code)
    assert client.get(f"/api/runs/{run_id}/code", headers=me).json()["opened_at"] is not None
    again = open_code(client, code)
    assert again.status_code == 409
    assert again.json()["detail"].startswith("이미 다른 기기에서 연 코드예요")
    form = client.get("/api/take/form", headers=take)
    assert form.status_code == 200
    assert form.json()["run_id"] == run_id
    assert len(form.json()["items"]) == 7
    assert "name" not in form.json()
    assert "cutoff" not in str(form.json())
    for no in range(1, 8):
        assert client.put(f"/api/take/answers/{no}", json={"value": 2}, headers=take).status_code == 204
    status = client.get(f"/api/runs/{run_id}/code", headers=me).json()
    assert (status["seen_count"], status["finished_at"]) == (7, None)
    assert client.post("/api/take/submit", headers=take).status_code == 204
    assert client.get(f"/api/runs/{run_id}/code", headers=me).json()["finished_at"] is not None
    assert client.get(f"/api/runs/{run_id}", headers=me).json()["total_score"] == 14
    assert client.get("/api/take/form", headers=take).status_code == 409
    assert client.get("/api/take/status", headers=take).json() == {"finished": True}
    assert client.post(f"/api/runs/{run_id}/code", headers=me).json()["detail"] == "이미 제출한 검사입니다."
    actions = [
        row.action
        for row in db.query(AuditLog)
        .filter(AuditLog.target_type == "run", AuditLog.target_id == run_id)
        .order_by(AuditLog.id)
        .all()
    ]
    assert actions[:2] == ["create_code", "open_code"]


def test_student_device_form_has_the_same_shape_as_the_onscreen_form(client, login_as):
    me = login_as(ME)
    run_id = start(client, me)
    take = take_headers(client, make_code(client, me, run_id)["code"])
    device = client.get("/api/take/form", headers=take).json()
    assert device == client.get(f"/api/runs/{run_id}/form", headers=me).json()
    assert all(set(item) == {"no", "text"} for item in device["items"])
    assert "gate" not in device


def test_take_token_cannot_reach_counselor_routes_and_vice_versa(client, login_as):
    me = login_as(ME)
    run_id = start(client, me)
    take = take_headers(client, make_code(client, me, run_id)["code"])
    for path in ("/api/auth/me", "/api/students", f"/api/runs/{run_id}", f"/api/runs/{run_id}/form", "/api/dashboard"):
        assert client.get(path, headers=take).status_code == 401, path
    assert client.put(f"/api/runs/{run_id}/answers/1", json={"value": 1}, headers=take).status_code == 401
    assert client.get("/api/take/form", headers=me).status_code == 401
    assert client.get("/api/take/form").status_code == 401
    token = take["Authorization"].split()[1]
    assert decode_access_token(token) is None
    assert decode_take_token(token)[0] == run_id
    assert decode_take_token(create_access_token(1)) is None


def test_new_code_invalidates_the_old_one_and_its_token(client, login_as, db):
    me = login_as(ME)
    run_id = start(client, me)
    first = make_code(client, me, run_id)["code"]
    take = take_headers(client, first)
    second = make_code(client, me, run_id)["code"]
    assert second != first
    assert client.get("/api/take/form", headers=take).status_code == 401
    assert open_code(client, first).status_code == 404
    assert client.get(f"/api/runs/{run_id}/code", headers=me).json()["opened_at"] is None
    assert db.query(RunCode).filter(RunCode.run_id == run_id).count() == 1
    take2 = take_headers(client, second)
    assert client.get("/api/take/form", headers=take2).status_code == 200


def test_wrong_expired_and_spaced_codes(client, login_as, db):
    me = login_as(ME)
    run_id = start(client, me)
    code = make_code(client, me, run_id)["code"]
    wrong = open_code(client, "000000")
    assert wrong.status_code == 404
    assert wrong.json()["detail"].startswith("코드가 맞지 않거나 시간이 지났어요")
    assert open_code(client, "12").status_code == 422
    spaced = f"{code[:3]} {code[3:]}"
    assert open_code(client, spaced).status_code == 200
    row = db.query(RunCode).filter(RunCode.run_id == run_id).one()
    row.opened_at = None
    row.expires_at = now_kst() - timedelta(minutes=1)
    db.commit()
    assert open_code(client, code).status_code == 404


def test_too_many_wrong_codes_lock_the_device_for_a_while(client, login_as):
    me = login_as(ME)
    run_id = start(client, me)
    code = make_code(client, me, run_id)["code"]
    for _ in range(LOGIN_MAX_FAILURES):
        response = open_code(client, "999999" if code != "999999" else "999998")
        assert response.status_code in (404, 429)
    locked = open_code(client, code)
    assert locked.status_code == 429
    assert "여러 번 틀렸어요" in locked.json()["detail"]
    assert "Retry-After" in locked.headers
    login_guard._failures.clear()
    assert open_code(client, code).status_code == 200


def test_an_empty_run_with_a_code_can_be_deleted(client, login_as, db):
    """run_codes가 실시를 참조하고 있어 500이 나던 경우."""
    me = login_as(ME)
    run_id = start(client, me)
    make_code(client, me, run_id)
    assert client.delete(f"/api/runs/{run_id}", headers=me).status_code == 204
    assert db.query(RunCode).filter(RunCode.run_id == run_id).count() == 0
    assert client.get(f"/api/runs/{run_id}", headers=me).status_code == 404
    opened = start(client, me)
    assert open_code(client, make_code(client, me, opened)["code"]).status_code == 200
    assert client.delete(f"/api/runs/{opened}", headers=me).status_code == 204
    answered = start(client, me)
    take = take_headers(client, make_code(client, me, answered)["code"])
    assert client.put("/api/take/answers/1", json={"value": 1}, headers=take).status_code == 204
    refused = client.delete(f"/api/runs/{answered}", headers=me)
    assert refused.status_code == 409
    assert "답이 저장된 검사" in refused.json()["detail"]
    db.expire_all()
    assert db.query(RunCode).filter(RunCode.run_id == answered).count() == 1
